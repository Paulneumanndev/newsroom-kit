import datetime as dt
import json
from pathlib import Path

from newsroom_kit import community, newsletter
from newsroom_kit.article import Article, paragraphs_from_html, translations_from_html
from newsroom_kit.config import Publication
from newsroom_kit.drafting import ungrounded

EX = Path(__file__).parent.parent / "examples"
PUB = Publication.load(EX / "newsroom.toml")
ART = Article.from_json((EX / "article.json").read_text(encoding="utf-8"))
CAT = community.load_catalog(EX / "communities.json")


def good_post(**kw):
    base = dict(community="privacy", kind="link", url=ART.url, title="Records show 212 new cameras",
                comment="Disclosure: I'm one of the editors.")
    base.update(kw)
    return community.Post(**base)


def test_newsletter_example_is_clean():
    mail = newsletter.build(ART, PUB, image_url="https://news.example.org/images/hero.jpg")
    assert mail.problems == []
    assert "[UNSUBSCRIBEURL]" in mail.html
    assert mail.subject == "City hall quietly doubled its camera network – Surveillance"


def test_newsletter_flags_foreign_image_and_foreign_article():
    other = Article(**{**ART.__dict__, "url": "https://elsewhere.com/x/"})
    mail = newsletter.build(other, PUB, image_url="https://cdn.tracker.com/hero.jpg")
    assert any("third-party host" in p for p in mail.problems)
    assert any("not on example.org" in p for p in mail.problems)


def test_newsletter_flags_unknown_merge_tag():
    text = newsletter.build(ART, PUB).html.replace("</body>", "[ARTICLEURL]</body>")
    assert any("ARTICLEURL" in p for p in newsletter.check(text, ART.url, PUB))


def test_html_escaping_in_title():
    a = Article(**{**ART.__dict__, "title": "<script>x</script>"})
    assert "<script>x" not in newsletter.build(a, PUB).html


def test_post_rules():
    errors, _ = community.check([good_post()], PUB, CAT, [], "en")
    assert errors == []
    bad = [good_post(title="WOW!"), good_post(community="unknown"), good_post(comment="please upvote")]
    errors, _ = community.check(bad, PUB, CAT, [], "en")
    joined = " ".join(errors)
    assert "exclamation" in joined and "not in catalog" in joined and "votes" in joined and "disclosure" in joined


def test_post_limits_and_duplicates():
    errors, _ = community.check([good_post()] * 4, PUB, CAT, [], "en")
    assert any("at most 3" in e for e in errors)
    assert any("identical titles" in e for e in errors)


def test_text_post_needs_link():
    errors, _ = community.check([good_post(kind="text", text="no link here. Disclosure: I'm one of the editors.")], PUB, CAT, [], "en")
    assert any("without the article link" in e for e in errors)


def test_cooldown_and_language_warnings():
    today = dt.date(2026, 12, 8)
    history = [(dt.date(2026, 12, 1), "privacy")]
    _, warnings = community.check([good_post()], PUB, CAT, history, "de", today=today)
    assert any("already used" in w for w in warnings)
    assert any("language" in w for w in warnings)


def test_submit_url_prefilled():
    url = community.submit_url(good_post())
    assert url.startswith("https://old.reddit.com/r/privacy/submit?") and "title=Records" in url


def test_grounding_check():
    ok = "A spokesperson said the cameras were covered by an existing framework agreement from 2021."
    assert ungrounded([ok], ART) == []
    assert ungrounded(["The mayor admitted wrongdoing."], ART) == ["The mayor admitted wrongdoing."]


def test_html_helpers():
    html = '<p>short</p><p>This paragraph is long enough to count as article text, clearly.<sup>1</sup></p>'
    assert paragraphs_from_html(html) == ["This paragraph is long enough to count as article text, clearly."]
    page = '<link rel="alternate" href="https://x.org/de/a/" hreflang="de"><link rel="alternate" href="https://x.org/a/" hreflang="x-default">'
    assert translations_from_html(page) == {"de": "https://x.org/de/a/"}


def test_draft_posts_rejects_ungrounded(monkeypatch):
    import types
    import anthropic
    from newsroom_kit import drafting

    payload = {"posts": [
        {"community": "privacy", "kind": "link", "title": "Records show 212 new cameras", "text": "",
         "comment": "Disclosure: I'm one of the editors.",
         "evidence": ["None of the contracts was discussed in a public council session"]},
        {"community": "journalism", "kind": "link", "title": "Mayor resigns", "text": "",
         "comment": "Disclosure: I'm one of the editors.", "evidence": ["The mayor resigned on Monday."]},
    ]}
    fake = types.SimpleNamespace(stop_reason="end_turn",
                                 content=[types.SimpleNamespace(type="text", text=json.dumps(payload))])

    class FakeClient:
        def __init__(self, *a, **k):
            self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=lambda **kw: fake))

    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    posts, rejected = drafting.draft_posts(ART, PUB, CAT)
    assert [p.community for p in posts] == ["privacy"]
    assert len(rejected) == 1 and "journalism" in rejected[0]


def test_every_theme_renders_clean_and_readable():
    from newsroom_kit import themes
    for slug, t in themes.THEMES.items():
        mail = newsletter.build(ART, PUB, image_url="https://news.example.org/images/hero.jpg", theme=slug)
        assert mail.problems == [], slug
        assert t.accent in mail.html and t.band in mail.html
        assert themes.contrast(t.text, t.paper) >= 4.5, slug
        assert themes.contrast(t.band_text, t.band) >= 4.5, slug
        assert themes.contrast(t.band_muted, t.band) >= 4.5, slug
        assert themes.contrast(t.accent_text, t.accent) >= 4.5, slug
        assert themes.contrast(t.muted, t.paper) >= 4.5, slug


def test_brand_accent_override_and_unknown_theme():
    import pytest
    from newsroom_kit import themes
    assert themes.get("paper", "#123456").accent == "#123456"
    with pytest.raises(ValueError):
        themes.get("nope")
