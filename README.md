# newsroom-kit

[![PyPI](https://img.shields.io/pypi/v/newsroom-kit)](https://pypi.org/project/newsroom-kit/) [![tests](https://github.com/Paulneumanndev/newsroom-kit/actions/workflows/tests.yml/badge.svg)](https://github.com/Paulneumanndev/newsroom-kit/actions/workflows/tests.yml) ![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

**[Live demo](https://newsroom-kit.vercel.app)** (AI drafting off in the public demo)

Distribute a published article to a newsletter and to online communities, with the editorial guardrails a small newsroom needs and big tools leave out.

Built from the day-to-day workflow of a small bilingual online magazine that runs its own newsletter, social channels and server. Every rule in here exists because something went wrong once.

```
article URL ──► fetch ──► newsletter (HTML + text, checked)
                     └──► community drafts (human-reviewed, never auto-posted)
                               └── optional: Claude drafts, grounding-verified
```

## What it does

**`newsroom fetch`** reads a published article into clean JSON. WordPress sites go through the public REST API (title, excerpt, body, categories); other sites fall back to Open Graph tags and `<article>` paragraphs. Finds language versions via `hreflang`.

**`newsroom newsletter`** renders a table-based mail that holds up in Outlook, Gmail and Apple Mail, plus a plain-text part and the subject line. It refuses to pass if:

- a merge tag is unknown to your email service (it would show up as literal `[TEXT]` in readers' inboxes)
- the unsubscribe link is missing
- an image comes from a third-party host, or Google Fonts are loaded (GDPR: no tracking without consent)
- a link is empty, or a button points off your own domain
- the subject contains an exclamation mark

Supports phpList, Mailchimp and listmonk merge tags.

Five email themes, all checked for WCAG AA contrast: `paper` (default), `broadsheet`, `signal`, `dusk`, `letter`. Set one per publication in the TOML file, override it per send with `--theme`, or keep a theme and swap in your brand colour with `accent`.

**`newsroom posts`** checks community post drafts and renders a review page with a pre-filled submit button per community. It never posts. Hard rules:

- at most 3 communities per article, each from a catalog a human maintains
- a different title for every community, no all caps, no exclamation marks
- affiliation disclosure in every post
- no asking for votes or shares
- warnings for unchecked community rules, language mismatch, high-risk communities, and reuse of a community within 14 days (`newsroom posted` keeps the log)

**`newsroom posts --ai`** lets Claude draft the posts. The model has to return, for every draft, the sentences from the article that support it, and the tool verifies each one actually occurs in the article. Drafts with quotes that cannot be found are rejected, not quietly repaired. The same rules above still apply to everything the model writes.

## Quick start

```bash
pip install -e ".[ai]"          # or without [ai] for the non-AI parts
newsroom fetch https://example.org/2026/some-article/ -o article.json
newsroom --config examples/newsroom.toml newsletter article.json -o out/ --image-url https://news.example.org/images/hero.jpg
newsroom --config examples/newsroom.toml posts article.json --catalog examples/communities.json --drafts examples/posts.json -o out/
```

For `--ai`: `ant auth login` (or set `ANTHROPIC_API_KEY`).

Configure your publication in a TOML file (name, domain, colors, email service, image host, disclosure text per language). See [`examples/newsroom.toml`](examples/newsroom.toml).

## Web demo

`public/index.html` + `app.py` (a WSGI app, see `newsroom_kit/web.py`): paste a URL, see the newsletter preview, the pre-send checks and (optionally) grounded community drafts.

```bash
python -m newsroom_kit.web                       # http://localhost:8787, AI drafting off
DEMO_AI_ENABLED=1 python -m newsroom_kit.web     # with AI drafting (needs credentials)
```

Deploy: import the repo in Vercel, set `ANTHROPIC_API_KEY` and `DEMO_AI_ENABLED=1`. Before going public, set a monthly spend limit for the key's workspace in the Claude Console: the per-IP and daily limits in `web.py` live in memory per instance and are only a first line of defence.

Because the demo fetches URLs typed by strangers, it only reaches public hosts: localhost, private networks and cloud metadata addresses are refused, including after redirects (SSRF protection), and pages over 3 MB are dropped.

## Related

- [misquote](https://github.com/Paulneumanndev/misquote): checks quotations against their sources.
- [numcheck](https://github.com/Paulneumanndev/numcheck): checks figures against their sources.

## Design choices

- **Humans publish.** The tool prepares and checks; sending and posting stay manual. Platforms ban automated self-promotion, and readers notice it.
- **Checks over conventions.** A rule that lives only in someone's head gets broken on a busy day. Here it fails the build.
- **Grounding over trust.** AI output is only useful if every claim traces back to the source. The check is cheap and deterministic.
- **Standard library first.** Only `certifi` is required; the Claude SDK is optional.

## Tests

```bash
pip install -e ".[dev]" && pytest
```

## License

MIT
