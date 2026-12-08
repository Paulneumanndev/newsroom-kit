"""Optional AI drafting with Claude: suggest community posts that stay grounded in the article.

Grounding works in two steps:
1. Claude must return, for every post, the exact sentences from the article that
   support it (structured output, JSON schema enforced by the API).
2. This module verifies every quoted sentence really occurs in the article text.
   Drafts with quotes that cannot be found are rejected, not "fixed".

Requires `pip install "newsroom-kit[ai]"` and credentials (`ant auth login` or ANTHROPIC_API_KEY).
"""
from __future__ import annotations

import json
import re

from .article import Article
from .community import Post
from .config import Publication

MODEL = "claude-opus-5-5"

SCHEMA = {
    "type": "object",
    "properties": {
        "posts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "community": {"type": "string"},
                    "kind": {"type": "string", "enum": ["link", "text"]},
                    "title": {"type": "string"},
                    "text": {"type": "string"},
                    "comment": {"type": "string"},
                    "evidence": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["community", "kind", "title", "text", "comment", "evidence"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["posts"],
    "additionalProperties": False,
}

SYSTEM = """You help a small editorial team share their own article with online communities.
You write drafts a human will review and post by hand.

Rules:
- Pick at most 3 communities, only from the catalog given. Fewer good fits beat more weak ones.
- Match the community's language and allowed post kind.
- Every title is different and written for that community. Factual, no clickbait, no exclamation marks, no all caps.
- Do not claim anything the article does not say. Lead with its strongest concrete statement.
- For a link post, put context in "comment"; for a text post, the article URL must appear in "text".
- Include the disclosure sentence verbatim in "text" or "comment".
- Never ask for upvotes or shares.
- In "evidence", copy 1-3 sentences from the article word for word that support the title and text."""


def _norm(s: str) -> str:
    s = s.replace("“", '"').replace("”", '"').replace("„", '"').replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", s).strip().lower()


def ungrounded(evidence: list[str], article: Article) -> list[str]:
    """Evidence sentences that do not occur verbatim (modulo quotes/whitespace) in the article."""
    haystack = _norm(article.full_text)
    return [e for e in evidence if _norm(e).rstrip(".") not in haystack]


def draft_posts(article: Article, pub: Publication, catalog: dict[str, dict]) -> tuple[list[Post], list[str]]:
    import anthropic  # optional dependency

    lang = article.language or "en"
    prompt = (
        f"Article URL: {article.url}\nLanguage: {lang}\n"
        f"Disclosure sentence: {pub.disclosure.get(lang, next(iter(pub.disclosure.values())))}\n\n"
        f"Community catalog:\n{json.dumps(list(catalog.values()), ensure_ascii=False, indent=1)}\n\n"
        f"<article>\n{article.full_text}\n</article>"
    )
    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("The model declined this request.")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Response was cut off (max_tokens).")
    data = json.loads(next(b.text for b in response.content if b.type == "text"))

    posts, rejected = [], []
    for item in data["posts"]:
        missing = ungrounded(item["evidence"], article)
        if missing:
            rejected.append(f"[{item['community']}] rejected, quote not found in article: {missing[0][:80]}…")
            continue
        posts.append(Post(url=article.url, **item))
    return posts, rejected
