"""newsroom-kit command line.

  newsroom fetch URL -o article.json
  newsroom newsletter article.json -o out/ [--image-url URL]
  newsroom posts article.json --catalog communities.json (--drafts posts.json | --ai) -o out/
  newsroom posted COMMUNITY URL
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import article as art
from . import community, newsletter, themes
from .config import Publication


def _out(path: str) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def cmd_fetch(a, pub):
    result = art.load(a.url)
    Path(a.output).write_text(result.to_json(), encoding="utf-8")
    print(f"{result.title}\n{len(result.paragraphs)} paragraphs, language: {result.language}, translations: {result.translations or '-'}")


def cmd_newsletter(a, pub):
    article = art.Article.from_json(Path(a.article).read_text(encoding="utf-8"))
    mail = newsletter.build(article, pub, paragraphs=a.paragraphs, image_url=a.image_url, theme=a.theme)
    out = _out(a.output)
    (out / "mail.html").write_text(mail.html, encoding="utf-8")
    (out / "mail.txt").write_text(mail.text, encoding="utf-8")
    (out / "subject.txt").write_text(mail.subject + "\n", encoding="utf-8")
    print("Subject:", mail.subject)
    if mail.problems:
        print("PROBLEMS:\n- " + "\n- ".join(mail.problems))
        return 1
    print("Checks: ok")


def cmd_posts(a, pub):
    article = art.Article.from_json(Path(a.article).read_text(encoding="utf-8"))
    catalog = community.load_catalog(a.catalog)
    notes = []
    if a.ai:
        from .drafting import draft_posts
        posts, notes = draft_posts(article, pub, catalog)
    else:
        raw = json.loads(Path(a.drafts).read_text(encoding="utf-8"))
        posts = [community.Post(**p) for p in raw["posts"]]
    errors, warnings = community.check(posts, pub, catalog, community.load_history(a.history), article.language)
    out = _out(a.output)
    (out / "posts.json").write_text(json.dumps({"posts": [p.__dict__ for p in posts]}, ensure_ascii=False, indent=2), encoding="utf-8")
    for line in notes + warnings:
        print("WARNING:", line)
    if errors:
        print("ERRORS (page not built):\n- " + "\n- ".join(errors))
        return 1
    (out / "posts.html").write_text(community.render(posts, article.title, notes + warnings, pub), encoding="utf-8")
    print(f"{len(posts)} drafts -> {out / 'posts.html'}")


def cmd_posted(a, pub):
    community.record(a.history, a.community, a.url)
    print(f"Recorded r/{a.community} in {a.history}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="newsroom", description="Distribute a published article: newsletter + community drafts.")
    p.add_argument("--config", help="publication settings (TOML)")
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fetch", help="fetch an article into JSON")
    f.add_argument("url")
    f.add_argument("-o", "--output", default="article.json")
    f.set_defaults(func=cmd_fetch)

    n = sub.add_parser("newsletter", help="build the newsletter mail")
    n.add_argument("article")
    n.add_argument("-o", "--output", default="out")
    n.add_argument("--paragraphs", type=int, default=4)
    n.add_argument("--image-url", help="hero image, already uploaded to your image host")
    n.add_argument("--theme", choices=sorted(themes.THEMES), help="email theme for this send")
    n.set_defaults(func=cmd_newsletter)

    s = sub.add_parser("posts", help="check community drafts and build a review page")
    s.add_argument("article")
    s.add_argument("--catalog", required=True)
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--drafts", help="hand-written posts.json")
    g.add_argument("--ai", action="store_true", help="let Claude draft grounded posts")
    s.add_argument("--history", default="post_history.csv")
    s.add_argument("-o", "--output", default="out")
    s.set_defaults(func=cmd_posts)

    r = sub.add_parser("posted", help="record a post you made (for the cooldown)")
    r.add_argument("community")
    r.add_argument("url")
    r.add_argument("--history", default="post_history.csv")
    r.set_defaults(func=cmd_posted)

    a = p.parse_args(argv)
    return a.func(a, Publication.load(a.config)) or 0


if __name__ == "__main__":
    sys.exit(main())
