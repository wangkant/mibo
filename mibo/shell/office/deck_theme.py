"""A deck's three themes, chosen by a first line "theme: slate", "theme: warm" or "theme: plain", and the colour each
part of a slide is drawn in, by the theme's own slots so PowerPoint's Design > Variants > Colors recolours it.

slate is the deck's first palette. warm and plain start from four colours the owner approved (background, ink,
accent, soft); their other slots are derived from those four as noted. Every pair of text and what it sits on
(PAIRS) meets WCAG 2.1 AA in every theme: 4.5:1, or 3:1 for large text (18 pt, or 14 pt bold), measured with the
theme's tints worked out as PowerPoint does (luminance modulated in HSL).
"""
from __future__ import annotations

import colorsys
from dataclasses import dataclass

DEFAULT = "slate"


@dataclass(frozen=True)
class Theme:
    name: str
    slots: dict
    # The cover and section slides: dark (the background is tx2 and their text is light) or light (bg1, dark text).
    dark: bool
    # The colour a step's number is written in on the primary (accent1) circle and on the highlighted last one
    # (accent2): of bg1 and tx2, the one that passes.
    on_primary: str = "bg1"
    on_highlight: str = "bg1"
    # The block of colour on the right of the cover, and its ring with the ring's opacity ("bg1/40": bg1 at 40%).
    panel: str = "accent1"
    ring: str = "bg1/40"

    @property
    def cover_bg(self) -> str:
        return "tx2" if self.dark else "bg1"

    @property
    def cover_title(self) -> str:
        return "bg1" if self.dark else "tx2"

    @property
    def cover_sub(self) -> str:
        return "accent4" if self.dark else MUTED


# Muted text (sub-points, captions, card notes, slide numbers): the ink at 75% (lumMod 75%, lumOff 25%); the deck's
# first palette set slide numbers at 60%, which measures 3.9:1 on white and was raised to this.
MUTED = "tx1/75"

THEMES = {
    "slate": Theme("slate", {
        "dk1": "1F2A30",      # body text
        "lt1": "FFFFFF",
        "dk2": "17323D",      # titles, the cover and section background, the table header, the emphasised card
        "lt2": "EEF2F3",      # cards, banded table rows, the quote slide
        "accent1": "2B7A78",  # bullets, step circles, the first series, the cover's panel
        "accent2": "D9893A",  # the one warm accent: the last step, section numbers, the dot beside the slide number
        "accent3": "5E7380",
        "accent4": "9DBFBC",  # subtitles on the dark slides
        "accent5": "B4583F",
        "accent6": "7A8C99",
        "hlink": "2B7A78",
        "folHlink": "5E7380",
    }, dark=True,
        # White on the amber measures 2.8:1; the slate ink on it 4.9:1.
        on_highlight="tx2"),
    "warm": Theme("warm", {
        "dk1": "3B2A1E",      # the approved ink
        "lt1": "FBF6EE",      # the approved background
        "dk2": "3B2A1E",
        "lt2": "F5E7D5",      # the background with a quarter of the soft colour mixed in
        "accent1": "765C44",  # the ink 35% of the way to the soft colour: 5.8:1 on the background, so it may be text
        "accent2": "C4572E",  # the approved accent
        "accent3": "91867C",  # the ink 45% of the way to the background
        "accent4": "E3B98A",  # the approved soft colour: the cover's panel
        "accent5": "D4885C",  # halfway from the accent to the soft colour
        "accent6": "B9A48F",
        # The accent at 90% luminance: the accent itself is 4.1:1 on the background, short of 4.5:1 for a link.
        "hlink": "B04E29",
        "folHlink": "765C44",
    }, dark=False, panel="accent4", ring="accent2/35"),
    "plain": Theme("plain", {
        # The approved ink and accent are Tailwind CSS's gray-900 and blue-600; the rest are from the same palette.
        "dk1": "111827",
        "lt1": "FFFFFF",
        "dk2": "111827",
        "lt2": "EFF4FF",      # the approved soft colour
        "accent1": "475569",  # slate-600, so the one blue stays the accent
        "accent2": "2563EB",
        "accent3": "94A3B8",  # slate-400
        "accent4": "EFF4FF",  # the cover's panel
        "accent5": "93C5FD",  # blue-300
        "accent6": "CBD5E1",  # slate-300
        "hlink": "2563EB",
        "folHlink": "1E40AF",  # blue-800
    }, dark=False, panel="accent4", ring="accent2/35"),
}

# Each text colour on what it sits on, whether it is large there, and where: the deck draws text in these pairs only.
PAIRS = (
    ("tx1", "bg1", False, "body text, table cells, chart labels"),
    ("tx2", "bg1", True, "titles"),
    (MUTED, "bg1", False, "sub-points, captions, axis labels, the slide number"),
    ("hlink", "bg1", False, "links"),
    ("accent1", "bg1", False, "a step's small line"),
    ("tx1", "bg2", False, "card text, banded rows"),
    ("tx2", "bg2", True, "card headings and numbers, a quote"),
    (MUTED, "bg2", False, "a card's note, a quote's source"),
    ("accent1", "bg2", True, "the quotation mark"),
    ("bg1", "tx2", False, "the emphasised card, the table header"),
    ("on_primary", "accent1", True, "a step's number"),
    ("on_highlight", "accent2", True, "the last step's number"),
    ("cover_title", "cover_bg", True, "the cover's and a section's title"),
    ("cover_sub", "cover_bg", False, "the cover's subtitle"),
    ("accent2", "cover_bg", True, "a section's number"),
)

_ALIASES = {"tx1": "dk1", "bg1": "lt1", "tx2": "dk2", "bg2": "lt2"}


def theme_named(name: str) -> Theme:
    return THEMES.get(name, THEMES[DEFAULT])


def resolve(theme: Theme, spec: str) -> str:
    """A spec with the theme's own choices for a role ("on_primary", "cover_bg") put in."""
    return {"on_primary": theme.on_primary, "on_highlight": theme.on_highlight, "cover_bg": theme.cover_bg,
            "cover_title": theme.cover_title, "cover_sub": theme.cover_sub}.get(spec, spec)


def rgb(theme: Theme, spec: str) -> tuple[float, float, float]:
    """The colour a spec names ("tx1", "accent2", "tx1/75" for tx1 at 75% luminance), 0..1 each."""
    name, _, keep = resolve(theme, spec).partition("/")
    value = theme.slots[_ALIASES.get(name, name)]
    r, g, b = (int(value[i:i + 2], 16) / 255 for i in (0, 2, 4))
    if keep:
        # PowerPoint's lumMod and lumOff act on the HSL luminance.
        h, lum, s = colorsys.rgb_to_hls(r, g, b)
        r, g, b = colorsys.hls_to_rgb(h, min(1.0, lum * int(keep) / 100 + 1 - int(keep) / 100), s)
    return r, g, b


def contrast(theme: Theme, text: str, ground: str) -> float:
    """WCAG 2.1's contrast ratio of two colours."""
    def luminance(c: tuple) -> float:
        lin = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    a, b = sorted((luminance(rgb(theme, text)), luminance(rgb(theme, ground))), reverse=True)
    return (a + 0.05) / (b + 0.05)
