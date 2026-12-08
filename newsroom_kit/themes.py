"""Email themes. Email clients ignore web fonts and most CSS, so a theme is a small set of
inline values: colours plus email-safe font stacks. Pick one per publication or per send.

Every colour pair below keeps body text at WCAG AA contrast or better (see tests).
"""
from __future__ import annotations

from dataclasses import dataclass, replace

SANS = "'Helvetica Neue',Helvetica,Arial,sans-serif"
SERIF = "Georgia,'Times New Roman',Times,serif"
HUMANIST = "'Segoe UI','Trebuchet MS',Verdana,sans-serif"
MONO = "Menlo,Consolas,'Courier New',monospace"


@dataclass(frozen=True)
class Theme:
    slug: str
    label: str
    description: str
    canvas: str        # around the card
    paper: str         # card background
    text: str
    muted: str
    rule: str
    band: str          # masthead + headline block
    band_text: str
    band_muted: str
    accent: str        # buttons, links
    accent_text: str   # text on accent
    head_font: str
    body_font: str
    radius: int = 0    # button radius in px


THEMES: dict[str, Theme] = {t.slug: t for t in [
    Theme("paper", "Paper", "White page, black type, one teal action. Reads like a notice.",
          canvas="#eef0ef", paper="#ffffff", text="#1f1f1f", muted="#5f6461", rule="#dde1df",
          band="#ffffff", band_text="#141414", band_muted="#4d524f", accent="#0f6e6a", accent_text="#ffffff",
          head_font=SANS, body_font=SANS, radius=8),
    Theme("broadsheet", "Broadsheet", "Warm newsprint, serif headlines, forest green. For long reads.",
          canvas="#ece6d8", paper="#fbf8f1", text="#2a2620", muted="#6a6255", rule="#e1d9c7",
          band="#fbf8f1", band_text="#1d1a15", band_muted="#5c5549", accent="#2f5d3a", accent_text="#fbf8f1",
          head_font=SERIF, body_font=SERIF, radius=0),
    Theme("signal", "Signal", "Cobalt masthead, heavy sans. For breaking news and alerts.",
          canvas="#e8ecf5", paper="#ffffff", text="#16181d", muted="#545b69", rule="#dfe3ec",
          band="#1f3fae", band_text="#ffffff", band_muted="#d6def7", accent="#1f3fae", accent_text="#ffffff",
          head_font=SANS, body_font=SANS, radius=4),
    Theme("dusk", "Dusk", "Slate night band, amber action. For culture and weekend issues.",
          canvas="#e6e7ea", paper="#ffffff", text="#1c1e24", muted="#585d69", rule="#e0e2e7",
          band="#25293a", band_text="#f4f1ea", band_muted="#c4c7d3", accent="#a85a00", accent_text="#ffffff",
          head_font=HUMANIST, body_font=SERIF, radius=999),
    Theme("letter", "Letter", "No masthead colour at all. Looks like a personal email from the editor.",
          canvas="#ffffff", paper="#ffffff", text="#222222", muted="#666666", rule="#e5e5e5",
          band="#ffffff", band_text="#111111", band_muted="#555555", accent="#222222", accent_text="#ffffff",
          head_font=SERIF, body_font=SERIF, radius=0),
]}

DEFAULT = "paper"


def get(slug: str | None, accent: str | None = None) -> Theme:
    theme = THEMES.get(slug or DEFAULT)
    if theme is None:
        raise ValueError(f"Unknown theme '{slug}'. Available: {', '.join(THEMES)}")
    return replace(theme, accent=accent) if accent else theme


def _luminance(hex_colour: str) -> float:
    def channel(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    h = hex_colour.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)
