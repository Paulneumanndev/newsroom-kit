"""Community post drafts (Reddit-style) with hard rules against spammy self-promotion.

The tool never posts. It renders a review page with one card per community and a
button that opens the platform's own submit form, pre-filled. A human reads, edits
and clicks "post".
"""
from __future__ import annotations

import csv
import datetime as dt
import html
import json
import re
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

from . import themes
from .config import Publication

MAX_POSTS = 3
COOLDOWN_DAYS = 14
BEGGING = re.compile(r"\b(upvote|please share|bitte teilen|hochvoten)\b", re.I)


@dataclass
class Post:
    community: str
    kind: str  # "link" or "text"
    url: str
    title: str
    text: str = ""
    comment: str = ""  # first own comment (context, disclosure)
    evidence: list[str] = field(default_factory=list)  # article sentences backing the post (AI drafts)


def load_catalog(path: str | Path) -> dict[str, dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {c["name"].lower(): c for c in data["communities"]}


def load_history(path: str | Path) -> list[tuple[dt.date, str]]:
    p = Path(path)
    if not p.exists():
        return []
    with p.open(encoding="utf-8") as f:
        return [(dt.date.fromisoformat(row["date"]), row["community"].lower()) for row in csv.DictReader(f)]


def record(path: str | Path, community: str, url: str, today: dt.date | None = None) -> None:
    p = Path(path)
    new = not p.exists()
    with p.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "community", "url"])
        w.writerow([(today or dt.date.today()).isoformat(), community, url])


def check(posts: list[Post], pub: Publication, catalog: dict[str, dict], history: list[tuple[dt.date, str]],
          language: str | None, today: dt.date | None = None) -> tuple[list[str], list[str]]:
    """Return (errors, warnings). Errors block the build."""
    today = today or dt.date.today()
    errors, warnings = [], []
    if len(posts) > MAX_POSTS:
        errors.append(f"{len(posts)} posts; at most {MAX_POSTS} per article")
    titles = [p.title.strip().lower() for p in posts]
    if len(set(titles)) != len(titles):
        errors.append("identical titles across communities (looks like spam)")
    for p in posts:
        tag = f"[{p.community}]"
        entry = catalog.get(p.community.lower())
        if entry is None:
            errors.append(f"{tag} not in catalog; add it after reading its rules")
            continue
        if not pub.owns(p.url):
            errors.append(f"{tag} link does not point to {pub.domain}")
        if p.kind == "text" and p.url not in p.text:
            errors.append(f"{tag} text post without the article link")
        if p.kind not in ("link", "text") or (entry.get("kind", "both") != "both" and entry["kind"] != p.kind):
            errors.append(f"{tag} post kind '{p.kind}' not allowed there")
        if "!" in p.title:
            errors.append(f"{tag} exclamation mark in title")
        if p.title.isupper():
            errors.append(f"{tag} all-caps title")
        if BEGGING.search(" ".join([p.title, p.text, p.comment])):
            errors.append(f"{tag} asks for votes or shares")
        if not any(d.lower() in (p.text + p.comment).lower() for d in pub.disclosure.values()):
            errors.append(f"{tag} no disclosure that you are affiliated with {pub.name}")
        if language and entry.get("language") and entry["language"] != language:
            warnings.append(f"{tag} community language {entry['language']} ≠ article language {language}")
        if not entry.get("rules_checked"):
            warnings.append(f"{tag} rules never checked by a human; read them before posting")
        if entry.get("risk") == "high":
            warnings.append(f"{tag} high removal risk: {entry.get('notes', '')}".strip())
        recent = [d for d, c in history if c == p.community.lower() and (today - d).days < COOLDOWN_DAYS]
        if recent:
            warnings.append(f"{tag} already used on {max(recent)}; wait {COOLDOWN_DAYS} days between posts")
    return errors, warnings


def submit_url(p: Post) -> str:
    params = {"title": p.title}
    if p.kind == "link":
        params["url"] = p.url
    else:
        params["selftext"] = "true"
        params["text"] = p.text
    return f"https://old.reddit.com/r/{urllib.parse.quote(p.community)}/submit?" + urllib.parse.urlencode(params)


CARD = """<section class="card"><h2>r/{community} <small>{kind}</small></h2>
<label>Title</label><pre>{title}</pre>{text}{comment}
<a class="btn" href="{submit}" target="_blank" rel="noopener">Open submit form</a></section>"""

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Community drafts – {title}</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:760px;margin:40px auto;padding:0 16px;color:#111}}
.card{{border:1px solid #ddd;border-left:6px solid {accent};padding:16px 20px;margin:20px 0}}
pre{{white-space:pre-wrap;background:#f6f6f6;padding:10px;font:inherit}}label{{font-size:12px;text-transform:uppercase;color:#666}}
.btn{{display:inline-block;background:{accent};color:#fff;padding:10px 16px;text-decoration:none;font-weight:bold}}
.warn{{background:#fff7e0;border:1px solid #f0c36d;padding:10px 14px}}small{{color:#888;font-weight:normal}}</style>
<h1>{title}</h1><p>Review every draft, read the community rules, then post by hand. Nothing here posts automatically.</p>
{warnings}{cards}</html>"""


def render(posts: list[Post], article_title: str, warnings: list[str], pub: Publication) -> str:
    e = lambda s: html.escape(s)
    cards = "".join(CARD.format(
        community=e(p.community), kind=e(p.kind), title=e(p.title),
        text=f"<label>Text</label><pre>{e(p.text)}</pre>" if p.text else "",
        comment=f"<label>First comment</label><pre>{e(p.comment)}</pre>" if p.comment else "",
        submit=e(submit_url(p))) for p in posts)
    warn = ('<div class="warn"><strong>Warnings</strong><ul>' + "".join(f"<li>{e(w)}</li>" for w in warnings) + "</ul></div>") if warnings else ""
    return PAGE.format(title=e(article_title), accent=themes.get(pub.theme, pub.accent).accent, warnings=warn, cards=cards)
