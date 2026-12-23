"""Settings' and the tray's “Show the desktop pet” (app.json "pet_shown"): the figure on the desktop, off until they turn it on.

Off, the figure is not drawn and takes no clicks (petoff.js), and its window waits at the bottom right of
the screen: a find asked for from the tray still comes, as its card alone in that corner, and the character's
lines go to the chat only. The tray icon stays, to turn it on again. The pet's menu's “Hide the pet” turns it off too."""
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
    from System.Windows.Forms import Screen  # noqa: PLC0415 platform

    from mibo.window.pet import PET_MARGIN  # noqa: PLC0415 cycle

    owner._pet_off = not on
    if not on:
        petchat.of(owner).away(fade=False)
    owner._pet.evaluate_js(f"window.petOff && petOff({json.dumps(not on)})")
    form = owner._pet.native

    def move() -> None:
        if owner._attached:
            return
        # The page puts away what is out (petoff.js); its window is the figure's again before it is measured here.
        owner._fit_card(0, 0, 0)
        area, scale = Screen.FromHandle(form.Handle).WorkingArea, owner._pet_scale
        left, top = area.Right - form.Width, area.Bottom - form.Height
        before = getattr(owner, "_before_off", None)
        if on:
            # Back where it stood when it was turned off; turned off from the start, at the corner.
            left, top = before or (area.Right - form.Width - round(PET_MARGIN * scale), top)
            owner._before_off = None
        elif before is None:
            owner._before_off = (form.Left, form.Top)
        form.SetBounds(left, top, form.Width, form.Height)
        owner._ground = (form.Left, form.Bottom)

    owner._on_pet(move)
