"""Settings' and the tray's “Show the desktop pet” (app.json "pet_shown"): the figure on the desktop, off until they turn it on.

Off, the figure is not drawn, takes no clicks and says nothing (petoff.js); its window keeps its place, where the
figure stands again once it is turned on. The tray icon stays, to turn it on. The pet's menu's “Hide the pet” turns it
off too."""
from __future__ import annotations

import json
import threading

from mibo.store import appfiles
from mibo.window import petchat


def shown(owner) -> bool:
    # Off until they turn it on: the app is its window first, the figure on the desktop a choice.
    return appfiles.app_settings(owner.storage.parent).get("pet_shown") is True


def turn(owner, on: bool) -> None:
    """Kept, and done now."""
    appfiles.save_app_settings(owner.storage.parent, pet_shown=bool(on))
    threading.Thread(target=apply, args=(owner, bool(on)), name="mibo-petoff", daemon=True).start()


def apply(owner, on: bool) -> None:
    owner._pet_off = not on
    if on:
        petchat.warm(owner)
    else:
        petchat.of(owner).away(fade=False)
    owner._pet.evaluate_js(f"window.petOff && petOff({json.dumps(not on)})")
