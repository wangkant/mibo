"""The app's own files in the home: the page's address (welcome.json) and what the person chose about the app
itself (app.json); with the page's folder and the names its requests go by."""
from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from pathlib import Path

from mibo.home import PACKAGE_DIR
from mibo.store.storage import atomic_write_text, keep_whole, last_whole, read_text_known, read_text_waiting

ASSETS = PACKAGE_DIR / "static" / "welcome"
TOKEN_HEADER = "x-mibo-setup-token"
# The one-time code a browser is started with in place of the token (app/running.py open_page): where the running app
# gives one, and the header the page spends it in.
CODE_ROUTE = "/api/page/code"
CODE_HEADER = "x-mibo-code"
# The files that hold what keeps the app back: the mode, the month's limit, and what the person switched off. One that is
# damaged reads as it last did whole, never as if they had chosen nothing.
LASTING = frozenset({"acting.json", "app.json", "remarks.json", "signin_general.json", "signins.json", "spend.json"})
# Characters; the shipped personas are under 800, imported cards often run past 4,000,
# and the engine itself sets no limit. Every reply sends the whole persona.
PERSONA_LIMIT = 16_000


def page_info(home: Path) -> Path:
    """The file the running page writes its address and token link to."""
    return Path(home) / "runtime" / "desktop" / "welcome.json"


def parsed(text: str) -> dict | None:
    """The object `text` is as JSON; None when it is none."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _object(read: Callable[[Path, str], str], path: Path) -> dict:
    try:
        text = read(path, "utf-8-sig")
    except FileNotFoundError:
        return {}
    except ValueError:
        text = ""
    data = parsed(text)
    if Path(path).name in LASTING:
        if data is None:
            return parsed(last_whole(path)) or {}
        keep_whole(path, text)
    return data or {}


# What was found damaged in a folder of the home and what stands in its place, (locale key under panels.damaged, the
# name the damaged one is kept by), until the chat has said it (panels/schedule.py).
_damaged: dict[str, list[tuple[str, str]]] = {}


def was_damaged(folder: Path, what: str, kept: str) -> None:
    _damaged.setdefault(os.path.abspath(folder), []).append((what, kept))


def told_damaged(folder: Path) -> list[tuple[str, str]]:
    """What was found damaged in `folder` since this was last asked."""
    return _damaged.pop(os.path.abspath(folder), [])


def json_to_change(path: Path) -> dict:
    """The object a JSON file holds, for a change to it: one another program holds is waited for, then raises (storage.
    read_text_waiting), and is never written over as if it were empty."""
    return _object(read_text_waiting, path)


def json_known(path: Path) -> dict:
    """The object a JSON file holds, for what a protection rests on: while another program holds it, as last read or
    written here, and PermissionError when it was never read (storage.read_text_known)."""
    return _object(read_text_known, path)


def read_json(path: Path) -> dict:
    """`json_known`; {} for a file that cannot be read either."""
    try:
        return json_known(path)
    except OSError:
        return {}


def app_settings(desktop: Path) -> dict:
    """What the person chose about the app itself, not about the character."""
    return read_json(desktop / "app.json")


def settings_to_change(desktop: Path) -> dict:
    """`app_settings` for a change to them."""
    return json_to_change(desktop / "app.json")


# Settings, the pet and the page save from threads of their own; without it one could undo the other's.
_saving = threading.Lock()


def save_app_settings(desktop: Path, **changes) -> dict:
    with _saving:
        values = {**settings_to_change(desktop), **changes}
        atomic_write_text(desktop / "app.json", json.dumps(values))
    return values
