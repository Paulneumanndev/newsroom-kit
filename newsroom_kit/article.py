"""Fetch a published article and normalise it into a small JSON structure.

Strategy:
1. If the site runs WordPress, use its public REST API (clean title, excerpt, body).
2. Otherwise fall back to the page's HTML: <title>/og:title, og:description,
   og:image and the <p> elements inside <article> (or the whole page).

Only the Python standard library is used, so the fetcher runs anywhere.
"""
from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
import ssl
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field

USER_AGENT = "newsroom-kit/0.1 (+https://github.com/Paulneumanndev/newsroom-kit)"
MIN_PARAGRAPH = 40  # shorter <p> blocks are usually captions, bylines or buttons


@dataclass
class Article:
    url: str
    title: str
    lead: str = ""
    paragraphs: list[str] = field(default_factory=list)
    image: str | None = None
    image_alt: str = ""
    language: str | None = None
    categories: list[str] = field(default_factory=list)
    translations: dict[str, str] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)

    @classmethod
    def from_json(cls, text: str) -> "Article":
        return cls(**json.loads(text))

    @property
    def full_text(self) -> str:
        return "\n\n".join([self.title, self.lead, *self.paragraphs])


def _ssl_context() -> ssl.SSLContext:
    # python.org builds on macOS ship without system certificates; certifi fixes that everywhere.
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


# Set to True when URLs come from untrusted users (e.g. the web demo): only public
# http(s) hosts may be fetched, also after redirects. Blocks requests to localhost,
# private networks and cloud metadata endpoints (SSRF).
PUBLIC_ONLY = False
MAX_BYTES = 3_000_000


class BlockedURL(ValueError):
    pass


def check_public(url: str) -> None:
    parts = urllib.parse.urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise BlockedURL("Only http(s) URLs are allowed")
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
    except socket.gaierror:
        raise BlockedURL(f"Host not found: {parts.hostname}")
    for info in infos:
        if not ipaddress.ip_address(info[4][0].split("%")[0]).is_global:
            raise BlockedURL("This address is not reachable from here")


class _GuardedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, timeout: float = 30) -> str:
    handlers = [urllib.request.HTTPSHandler(context=_ssl_context())]
    if PUBLIC_ONLY:
        check_public(url)
        handlers.append(_GuardedRedirects())
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with opener.open(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        data = resp.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("Page too large")
        return data.decode(charset, errors="replace")


def clean(fragment: str) -> str:
    """HTML fragment -> plain text with collapsed whitespace."""
    text = re.sub(r"<sup>.*?</sup>", "", fragment, flags=re.S)  # footnote markers
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _meta(page: str, prop: str) -> str | None:
    for pattern in (
        rf'<meta[^>]+(?:property|name)="{re.escape(prop)}"[^>]+content="([^"]*)"',
        rf'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="{re.escape(prop)}"',
    ):
        m = re.search(pattern, page, re.I)
        if m:
            return html.unescape(m.group(1)).strip()
    return None


def paragraphs_from_html(fragment: str) -> list[str]:
    out = []
    for raw in re.findall(r"<p[^>]*>(.*?)</p>", fragment, re.S | re.I):
        text = clean(raw)
        if len(text) >= MIN_PARAGRAPH:
            out.append(text)
    return out


def translations_from_html(page: str) -> dict[str, str]:
    """hreflang alternates, e.g. {"en": "...", "de": "..."}."""
    found = {}
    for tag in re.findall(r"<link[^>]+hreflang=[^>]+>", page, re.I):
        href = re.search(r'href="([^"]+)"', tag)
        lang = re.search(r'hreflang="([^"]+)"', tag)
        if href and lang and lang.group(1) != "x-default":
            found[lang.group(1)] = href.group(1)
    return found


def _wordpress(url: str, page: str) -> Article | None:
    api = re.search(r'<link[^>]+rel="https://api\.w\.org/"[^>]+href="([^"]+)"', page)
    if not api:
        return None
    slug = [p for p in urllib.parse.urlparse(url).path.split("/") if p]
    if not slug:
        return None
    query = urllib.parse.urlencode({"slug": slug[-1], "_fields": "link,title,excerpt,content,_links,_embedded", "_embed": "wp:term"})
    try:
        posts = json.loads(fetch(api.group(1).rstrip("/") + "/wp/v2/posts?" + query))
    except (OSError, ValueError):
        return None
    if not posts:
        return None
    post = posts[0]
    terms = post.get("_embedded", {}).get("wp:term", [])
    categories = [t["name"] for group in terms for t in group if t.get("taxonomy") == "category"]
    return Article(
        url=post.get("link", url),
        title=clean(post["title"]["rendered"]),
        lead=clean(post["excerpt"]["rendered"]),
        paragraphs=paragraphs_from_html(post["content"]["rendered"]),
        categories=categories,
    )


def load(url: str) -> Article:
    """Fetch and normalise an article from a URL."""
    page = fetch(url)
    article = _wordpress(url, page)
    if article is None:
        body = re.search(r"<article\b.*?</article>", page, re.S | re.I)
        title = _meta(page, "og:title") or clean((re.search(r"<title>(.*?)</title>", page, re.S | re.I) or [None, ""])[1])
        article = Article(
            url=_meta(page, "og:url") or url,
            title=title,
            lead=_meta(page, "og:description") or _meta(page, "description") or "",
            paragraphs=paragraphs_from_html(body.group(0) if body else page),
        )
    article.image = article.image or _meta(page, "og:image")
    article.image_alt = article.image_alt or _meta(page, "og:image:alt") or ""
    lang = re.search(r'<html[^>]+lang="([a-zA-Z-]+)"', page)
    article.language = article.language or (lang.group(1).split("-")[0].lower() if lang else None)
    article.translations = article.translations or translations_from_html(page)
    if not article.paragraphs:
        raise ValueError(f"No article text found at {url}")
    return article
