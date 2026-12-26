"""Whether to look by picture at all, and the person's switch for it.

A window goes to sight only when its structure gives almost nothing; then profile.reach decides: point, look and
tell, or hand back. Where pictures go stands on the page a service is connected on (static/welcome/setup/modelpick.js);
they go with no question unless the person turned the switch off."""
from __future__ import annotations

import json
from pathlib import Path

from mibo.see import words
from mibo.store.appfiles import json_to_change
from mibo.store.storage import atomic_write_text, read_text_known

FEW = 3
DRAWN = 0.5
SWITCH_FILE = "see.json"


def _read(folder: Path) -> dict | None:
    """see.json's object; {} when there is none, None when it cannot be read."""
    try:
        data = json.loads(read_text_known(Path(folder) / SWITCH_FILE))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _change(folder: Path, **changes) -> None:
    path = Path(folder) / SWITCH_FILE
    atomic_write_text(path, json.dumps({**json_to_change(path), **changes}))


class Switch:
    """Pictures of windows only a picture can work go to the model service with no question: on until the person
    turns it off in Settings, after which each task's first picture is asked about in the chat."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def on(self) -> bool:
        data = _read(self.folder)
        # A file from before the notice kept "always": "" for off; one that cannot be read is off.
        return data is not None and not data.get("off") and data.get("always") != ""

    def set(self, on: bool) -> None:
        _change(self.folder, off=not on, always=None)

    @staticmethod
    def sentence(lang: str, who: str, service: str) -> str:
        return words.say(words.SWITCH, lang, who=who, service=service)


def decide(*, named: int, drawn: float, eyes: str) -> tuple[str, str]:
    """("structure" | "sight" | "look" | "handback", why). `named` is how many controls with a name the structure
    shows, `drawn` the share of the window one nameless area covers (a canvas, a game, a remote screen), `eyes`
    what the person's model may do with a picture (profile.reach)."""
    if named >= FEW and drawn < DRAWN:
        return "structure", f"the structure names {named} controls"
    why = f"one nameless area covers {drawn:.0%} of it" if drawn >= DRAWN else f"the structure names only {named} controls"
    if eyes == "act":
        return "sight", why
    if eyes == "look":
        return "look", f"{why}; the model takes pictures but did not point in the self-test"
    return "handback", f"{why}, and the model takes no pictures"
