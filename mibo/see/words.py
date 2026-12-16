"""What the person reads about seeing by picture, in the app's ten languages (the locales' lines.see)."""
from __future__ import annotations

from mibo.text import i18n
from mibo.text.chatlangs import CODES

SWITCH = "lines.see.switch"  # Settings' "always" for pictures
ASK = "lines.see.ask"  # the card at the first picture of a task: this once, always, or no
LOOK = "lines.see.look"  # the same card when the model only looks: nothing is clicked
LEASE = "lines.see.lease"  # the card that lets the character work by sight in one window, for one task
KEY = "lines.see.key"  # a key that may send, pressed by sight, when the automatic review did not pass it
NO_PICTURES = "lines.see.noPictures"  # a window only a picture can work, for a model that takes no pictures


def say(table: str, lang: str, **fields) -> str:
    """The sentence `table` (one of the keys above) in `lang`, else its base language, else English."""
    # Filled here, not by i18n.t: KEY's slot {key} is also t()'s own first argument.
    return i18n.t(table, lang if lang in CODES else lang.split("-")[0]).format(**fields)


def spaced(lang: str, who: str) -> str:
    """A name in Latin letters stands apart from the Chinese round it."""
    return f" {who} " if lang.startswith("zh") and who.isascii() else who
