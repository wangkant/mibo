"""The app's own files in the home: the page's address (welcome.json) and what the person chose about the app
itself (app.json); with the page's folder and the names its requests and figures go by."""
from __future__ import annotations

import json
import threading
from pathlib import Path

from mibo.home import PACKAGE_DIR
from mibo.store.storage import atomic_write_text, read_text_waiting

ASSETS = PACKAGE_DIR / "static" / "welcome"
# The figures the pet can be, <key>.svg under the page's figures folder; the first is the
# default, and a character of one's own is it too unless it was given a 3D model of its own (panels/vrm.py).
PET_FIGURES = ("mibo", "chatgpt", "deepseek", "claude")
TOKEN_HEADER = "x-mibo-setup-token"
# The one-time code a browser is started with in place of the token (app/running.py open_page): where the running app
# gives one, and the header the page spends it in.
CODE_ROUTE = "/api/page/code"
CODE_HEADER = "x-mibo-code"
# Characters; the shipped personas are under 800, imported cards often run past 4,000,
# and the engine itself sets no limit. Every reply sends the whole persona.
PERSONA_LIMIT = 16_000


def page_info(home: Path) -> Path:
    """The file the running page writes its address and token link to."""
    return Path(home) / "runtime" / "desktop" / "welcome.json"


def _parsed(text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def read_json(path: Path) -> dict:
    try:
        return _parsed(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def app_settings(desktop: Path) -> dict:
    """What the person chose about the app itself, not about the character."""
    return read_json(desktop / "app.json")


def settings_to_change(desktop: Path) -> dict:
    """`app_settings` for a change to them: a file another program holds is waited for, then raises (storage.
    read_text_waiting)."""
    try:
        return _parsed(read_text_waiting(desktop / "app.json", "utf-8-sig"))
    except FileNotFoundError:
        return {}


# Settings, the pet and the page save from threads of their own; without it one could undo the other's.
_saving = threading.Lock()


def save_app_settings(desktop: Path, **changes) -> dict:
    with _saving:
        values = {**settings_to_change(desktop), **changes}
        atomic_write_text(desktop / "app.json", json.dumps(values))
    return values
