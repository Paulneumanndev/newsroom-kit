"""Publication settings, loaded from a TOML file (see examples/newsroom.toml)."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# Merge tags of common email services. The builder refuses to produce a mail without
# the unsubscribe tag, and flags any [TAG]/*|TAG|* the chosen service does not know.
ESP_TAGS = {
    "phplist": {"unsubscribe": "[UNSUBSCRIBEURL]", "preferences": "[PREFERENCESURL]", "known": {"UNSUBSCRIBEURL", "PREFERENCESURL", "USERID"}},
    "mailchimp": {"unsubscribe": "*|UNSUB|*", "preferences": "*|UPDATE_PROFILE|*", "known": {"UNSUB", "UPDATE_PROFILE", "ARCHIVE"}},
    "listmonk": {"unsubscribe": "{{ UnsubscribeURL }}", "preferences": "{{ ManageURL }}", "known": set()},
}

DEFAULT_TEXTS = {
    "en": {"kicker": "New article", "kicker_in": "New in {}", "button": "Read the article", "read_on": "Continue reading",
           "footer": "You receive this email because you subscribed to our newsletter.",
           "unsubscribe": "Unsubscribe", "preferences": "Preferences", "privacy": "Privacy", "imprint": "Imprint"},
    "de": {"kicker": "Neuer Beitrag", "kicker_in": "Neu in {}", "button": "Beitrag lesen", "read_on": "Weiterlesen",
           "footer": "Du bekommst diese Mail, weil du unseren Newsletter abonniert hast.",
           "unsubscribe": "Abmelden", "preferences": "Einstellungen", "privacy": "Datenschutz", "imprint": "Impressum"},
}


@dataclass
class Publication:
    name: str = "Example Review"
    domain: str = "example.org"
    home_url: str = "https://example.org/"
    theme: str = "paper"          # email theme, see newsroom_kit/themes.py
    accent: str | None = None     # optional brand colour that replaces the theme's accent
    esp: str = "phplist"
    image_host: str = "example.org"  # the only host mail images may come from
    privacy_url: str = ""
    imprint_url: str = ""
    note: dict[str, str] = field(default_factory=dict)  # optional reader note at the top, per language
    disclosure: dict[str, str] = field(default_factory=lambda: {
        "en": "Disclosure: I'm one of the editors.",
        "de": "Offenlegung: Ich gehöre zur Redaktion.",
    })

    @classmethod
    def load(cls, path: str | Path | None) -> "Publication":
        if not path:
            return cls()
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        pub = cls(**data.get("publication", {}))
        if pub.esp not in ESP_TAGS:
            raise ValueError(f"esp must be one of {sorted(ESP_TAGS)}")
        return pub

    def owns(self, url: str) -> bool:
        from urllib.parse import urlparse
        host = urlparse(url).netloc.lower()
        return host == self.domain or host.endswith("." + self.domain)
