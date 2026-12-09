"""Web demo backend: paste an article URL, get the newsletter preview, the checks and
(optionally) grounded community drafts.

Shared by the Vercel function (api/run.py) and a local dev server:

    python -m newsroom_kit.web            # http://localhost:8787
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.parse
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import article as art
from . import community, newsletter, themes
from .config import Publication

art.PUBLIC_ONLY = True  # URLs come from strangers: no localhost, no private networks

MAX_AI_CHARS = 60_000      # longer articles are refused for AI drafting, never cut silently
AI_PER_IP_PER_HOUR = 5     # best effort per instance; the hard cap is the API spend limit
AI_PER_DAY = 200

DEMO_CATALOG = {c["name"].lower(): c for c in [
    {"name": "journalism", "language": "en", "topics": ["media", "press"], "kind": "link", "risk": "medium", "rules_checked": None},
    {"name": "technology", "language": "en", "topics": ["tech", "ai", "internet"], "kind": "link", "risk": "high", "rules_checked": None,
     "notes": "Very large; strict on blogspam."},
    {"name": "privacy", "language": "en", "topics": ["surveillance", "data protection"], "kind": "both", "risk": "medium", "rules_checked": None},
    {"name": "europe", "language": "en", "topics": ["eu", "european politics"], "kind": "link", "risk": "medium", "rules_checked": None},
    {"name": "geopolitics", "language": "en", "topics": ["international", "conflicts"], "kind": "link", "risk": "high", "rules_checked": None,
     "notes": "Requires a submission statement as first comment."},
    {"name": "science", "language": "en", "topics": ["research", "studies"], "kind": "link", "risk": "high", "rules_checked": None,
     "notes": "Peer-reviewed sources only."},
    {"name": "de", "language": "de", "topics": ["deutschland", "inland"], "kind": "link", "risk": "high", "rules_checked": None},
    {"name": "de_IAmA", "language": "de", "topics": ["interviews"], "kind": "text", "risk": "medium", "rules_checked": None},
]}

_lock = threading.Lock()
_hits: dict[str, list[float]] = {}
_day: list[float] = []


def _allow_ai(ip: str) -> str | None:
    """Return a reason if this request may not use AI drafting."""
    if os.environ.get("DEMO_AI_ENABLED") != "1":
        return "AI drafting is switched off on this server."
    now = time.time()
    with _lock:
        _day[:] = [t for t in _day if now - t < 86_400]
        mine = _hits.setdefault(ip, [])
        mine[:] = [t for t in mine if now - t < 3_600]
        if len(_day) >= AI_PER_DAY:
            return "Daily AI limit of this demo reached. Try again tomorrow."
        if len(mine) >= AI_PER_IP_PER_HOUR:
            return "Hourly AI limit reached. Try again later."
        mine.append(now)
        _day.append(now)
    return None


def publication_for(a: art.Article) -> Publication:
    """The demo treats the article's own site as 'your publication'."""
    host = urllib.parse.urlparse(a.url).hostname or "example.org"
    domain = host.removeprefix("www.")
    name = domain.split(".")[0].replace("-", " ").title()
    image_host = urllib.parse.urlparse(a.image).hostname if a.image else domain
    return Publication(
        name=name, domain=domain, home_url=f"https://{host}/", esp="phplist", image_host=image_host or domain,
        disclosure={"en": f"Disclosure: I work for {name}.", "de": f"Offenlegung: Ich arbeite für {name}."},
    )


def run(payload: dict, ip: str = "?") -> tuple[int, dict]:
    url = str(payload.get("url", "")).strip()
    if not url:
        return 400, {"error": "Please enter an article URL."}
    try:
        a = art.load(url)
    except art.BlockedURL as e:
        return 400, {"error": str(e)}
    except Exception as e:  # network errors, non-article pages
        return 422, {"error": f"Could not read an article at that address ({type(e).__name__})."}

    pub = publication_for(a)
    theme = payload.get("theme") if payload.get("theme") in themes.THEMES else themes.DEFAULT
    mail = newsletter.build(a, pub, image_url=a.image, theme=theme)
    result = {
        "article": asdict(a),
        "theme": theme,
        "themes": [{"slug": t.slug, "label": t.label, "description": t.description,
                    "swatch": [t.band, t.paper, t.accent],
                    "html": newsletter.build(a, pub, image_url=a.image, theme=t.slug).html}
                   for t in themes.THEMES.values()],
        "newsletter": {"subject": mail.subject, "html": mail.html, "text": mail.text, "problems": mail.problems},
        "posts": None,
    }
    if payload.get("ai"):
        reason = _allow_ai(ip)
        if reason is None and len(a.full_text) > MAX_AI_CHARS:
            reason = f"Article is longer than {MAX_AI_CHARS:,} characters; the demo does not shorten texts silently."
        if reason:
            result["posts"] = {"skipped": reason}
        else:
            from .drafting import draft_posts
            try:
                posts, rejected = draft_posts(a, pub, DEMO_CATALOG)
            except Exception as e:
                result["posts"] = {"skipped": f"AI drafting failed ({type(e).__name__})."}
            else:
                errors, warnings = community.check(posts, pub, DEMO_CATALOG, [], a.language)
                result["posts"] = {
                    "drafts": [{**p.__dict__, "submit_url": community.submit_url(p)} for p in posts],
                    "rejected": rejected, "errors": errors, "warnings": warnings,
                }
    return 200, result


class Handler(BaseHTTPRequestHandler):
    """Serves /api/run (POST) and, locally, the static page."""
    static_root = Path(__file__).resolve().parent.parent / "public"

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if not self.path.startswith("/api/run"):
            return self._send(404, b"not found", "text/plain")
        length = int(self.headers.get("Content-Length") or 0)
        if length > 10_000:
            return self._send(413, b'{"error":"Request too large"}', "application/json")
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            payload = {}
        ip = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
        code, data = run(payload if isinstance(payload, dict) else {}, ip)
        self._send(code, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
             ".woff2": "font/woff2", ".svg": "image/svg+xml", ".png": "image/png", ".txt": "text/plain; charset=utf-8", ".ico": "image/x-icon", ".xml": "application/xml; charset=utf-8"}

    def do_GET(self):
        """Local dev server. Never leaves the public folder."""
        if self.path == "/api/status":
            return self._send(200, json.dumps({"ai": os.environ.get("DEMO_AI_ENABLED") == "1"}).encode(), "application/json")
        name = self.path.split("?", 1)[0].lstrip("/") or "index.html"
        root = self.static_root.resolve()
        target = (root / name).resolve()
        if target.is_dir():
            target = target / "index.html"
        if root not in target.parents or not target.is_file() or target.suffix not in self.TYPES:
            return self._send(404, b"not found", "text/plain")
        self._send(200, target.read_bytes(), self.TYPES[target.suffix])


SECURITY_HEADERS = [
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
     "img-src * data:; frame-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'"),
]


def app(environ, start_response):
    """WSGI entry point for hosting (Vercel and any WSGI server): /api/run plus the static page."""
    method, path = environ.get("REQUEST_METHOD", "GET"), environ.get("PATH_INFO", "/")

    def reply(code: int, body: bytes, ctype: str):
        status = {200: "200 OK", 400: "400 Bad Request", 404: "404 Not Found", 405: "405 Method Not Allowed",
                  413: "413 Payload Too Large", 429: "429 Too Many Requests"}.get(code, f"{code} Error")
        start_response(status, [("Content-Type", ctype), ("Content-Length", str(len(body))), *SECURITY_HEADERS])
        return [body]

    if path == "/api/status":
        return reply(200, json.dumps({"ai": os.environ.get("DEMO_AI_ENABLED") == "1"}).encode(), "application/json")
    if path.startswith("/api/run"):
        if method != "POST":
            return reply(405, b"POST only", "text/plain")
        length = int(environ.get("CONTENT_LENGTH") or 0)
        if length > 10_000:
            return reply(413, b'{"error":"Request too large"}', "application/json")
        try:
            payload = json.loads(environ["wsgi.input"].read(length) or b"{}")
        except ValueError:
            payload = {}
        ip = (environ.get("HTTP_X_FORWARDED_FOR") or environ.get("REMOTE_ADDR") or "").split(",")[0].strip()
        code, data = run(payload if isinstance(payload, dict) else {}, ip)
        return reply(code, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")
    if method not in ("GET", "HEAD"):
        return reply(405, b"not allowed", "text/plain")
    root = Handler.static_root.resolve()
    target = (root / (path.lstrip("/") or "index.html")).resolve()
    if target.is_dir():
        target = target / "index.html"
    if root not in target.parents or not target.is_file() or target.suffix not in Handler.TYPES:
        return reply(404, b"not found", "text/plain")
    return reply(200, target.read_bytes(), Handler.TYPES[target.suffix])


def serve(port: int = 8787) -> None:
    print(f"newsroom-kit demo on http://localhost:{port}  (AI drafting: {'on' if os.environ.get('DEMO_AI_ENABLED') == '1' else 'off'})")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    serve(int(os.environ.get("PORT", 8787)))
