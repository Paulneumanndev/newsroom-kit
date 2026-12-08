"""Turn an Article into a bulletproof HTML newsletter (plus plain-text part and subject).

Rules that come from real production mistakes, enforced by `check()`:
- every button points to the article on the publication's own domain
- no unknown merge tags (they would render as literal text)
- unsubscribe link is present
- no Google Fonts, no images from third-party hosts (privacy / GDPR)
- no empty links
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from importlib.resources import files

from .article import Article
from . import themes
from .config import DEFAULT_TEXTS, ESP_TAGS, Publication
from .themes import Theme

@dataclass
class Mail:
    subject: str
    html: str
    text: str
    problems: list[str]


def esc(text: str, theme: Theme | None = None) -> str:
    """Escape text; **bold** becomes <strong>."""
    out = html.escape(text, quote=False)
    font = f"font-family:{theme.head_font};" if theme else ""
    return re.sub(r"\*\*(.+?)\*\*", lambda m: f'<strong style="{font}font-weight:bold;">{m.group(1)}</strong>', out)


def _note(pub: Publication, lang: str, th: Theme) -> str:
    text = pub.note.get(lang)
    if not text:
        return ""
    return (f'<tr><td class="px" bgcolor="{th.band}" style="padding:22px 40px 0 40px;background-color:{th.band};">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{th.paper}" '
            f'style="background-color:{th.paper};border:1px solid {th.rule};border-left:4px solid {th.accent};"><tr><td style="padding:14px 18px;">'
            f'<p style="margin:0;font-family:{th.body_font};font-size:16px;line-height:25px;color:{th.text};">{esc(text, th)}</p>'
            f'</td></tr></table></td></tr>')


def _hero(article: Article, image_url: str | None) -> str:
    if not image_url:
        return ""
    alt = html.escape(article.image_alt or article.title, quote=True)
    return (f'<tr><td style="padding:0;font-size:0;line-height:0;"><a href="{article.url}"><img src="{image_url}" width="600" '
            f'alt="{alt}" class="fluid" style="display:block;width:600px;height:auto;max-width:100%;border:0;"></a></td></tr>')


def build(article: Article, pub: Publication, *, paragraphs: int = 4, image_url: str | None = None,
          lang: str | None = None, theme: str | None = None) -> Mail:
    """Render the mail. `image_url` must live on pub.image_host (upload it there first).
    `theme` overrides the publication's theme for this one send."""
    lang = lang or article.language or "en"
    th = themes.get(theme or pub.theme, pub.accent)
    t = DEFAULT_TEXTS.get(lang, DEFAULT_TEXTS["en"])
    tags = ESP_TAGS[pub.esp]
    rubric = article.categories[0] if article.categories else ""
    subject = article.title + (f" – {rubric}" if rubric else "")
    p_style = f"margin:0 0 20px 0;font-family:{th.body_font};font-size:18px;line-height:29px;color:{th.text};"
    body = "".join(f'<p style="{p_style}">{esc(p, th)}</p>' for p in article.paragraphs[:paragraphs])

    links = [(t["unsubscribe"], tags["unsubscribe"]), (t["preferences"], tags["preferences"])]
    if pub.privacy_url:
        links.append((t["privacy"], pub.privacy_url))
    if pub.imprint_url:
        links.append((t["imprint"], pub.imprint_url))
    footer_links = "&nbsp;&nbsp;&nbsp;".join(
        f'<a href="{u}" style="color:{th.muted};text-decoration:underline;">{n}</a>' for n, u in links)

    values = {
        "LANG": lang, "TITLE_TAG": html.escape(subject, quote=False),
        "PREHEADER": html.escape(article.lead[:110], quote=False),
        "CANVAS": th.canvas, "PAPER": th.paper, "TEXT": th.text, "MUTED": th.muted, "RULE": th.rule,
        "BAND": th.band, "BAND_TEXT": th.band_text, "BAND_MUTED": th.band_muted,
        "ACCENT": th.accent, "ACCENT_TEXT": th.accent_text, "HEAD_FONT": th.head_font, "BODY_FONT": th.body_font,
        "RADIUS": str(th.radius),
        "HOME_URL": pub.home_url, "BRAND": html.escape(pub.name, quote=False),
        "NOTE": _note(pub, lang, th), "HERO": _hero(article, image_url),
        "KICKER": html.escape(t["kicker_in"].format(rubric) if rubric else t["kicker"], quote=False),
        "HEADLINE": esc(article.title, th), "LEAD": esc(article.lead, th), "ARTICLE_URL": article.url,
        "BUTTON": t["button"], "BODY": body, "READ_ON": t["read_on"],
        "FOOTER_TEXT": t["footer"], "FOOTER_LINKS": footer_links,
    }
    template = files("newsroom_kit").joinpath("templates/newsletter.html").read_text(encoding="utf-8")
    out = re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: values.get(m.group(1), m.group(0)), template)

    text = "\n\n".join([pub.name.upper(), article.title.upper(), article.lead,
                        *article.paragraphs[:paragraphs], f"{t['read_on']}: {article.url}",
                        "--", t["footer"], f"{t['unsubscribe']}: {tags['unsubscribe']}"]) + "\n"
    return Mail(subject=subject, html=out, text=text, problems=check(out, article.url, pub))


def check(mail_html: str, article_url: str, pub: Publication) -> list[str]:
    tags = ESP_TAGS[pub.esp]
    problems = []
    if re.search(r"\{\{[A-Z_]+\}\}", mail_html):
        problems.append("unreplaced {{PLACEHOLDER}}")
    for tag in re.findall(r"\[([A-Z]{4,})\]", mail_html):
        if tag not in tags["known"]:
            problems.append(f"unknown merge tag [{tag}] would show up as literal text")
    if tags["unsubscribe"] not in mail_html:
        problems.append("unsubscribe link missing")
    if re.search(r'href="(#?)"', mail_html):
        problems.append("empty link")
    if "googleapis" in mail_html or "gstatic" in mail_html:
        problems.append("Google Fonts loaded (privacy)")
    hosts = set(re.findall(r'src="https?://([^/"]+)', mail_html)) - {pub.image_host}
    if hosts:
        problems.append("image from third-party host: " + ", ".join(sorted(hosts)))
    if not pub.owns(article_url):
        problems.append(f"article URL is not on {pub.domain}")
    if "!" in re.sub(r"<!--.*?-->|<!DOCTYPE[^>]*>|<!\[[^\]]*\]>", "", re.search(r"<title>(.*?)</title>", mail_html, re.S).group(1)):
        problems.append("exclamation mark in subject (spam filters)")
    return problems
