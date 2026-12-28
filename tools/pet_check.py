"""The desktop pet over the app window on a computer nobody is using: python tools/pet_check.py [--out DIR]

Windows only. It opens windows and changes the screen's scale, so it runs on a hosted runner, never on a desk in use.
`mibo start` opens on a scratch home with the desktop pet shown, the window comes up and the figure peeks over its top
edge. In each state a picture of the pet's window and the app window's edge is kept, with what the page draws there:

- open: the figure peeks from above its head to under its eyes;
- language: every window's page loads anew in another language (i18n.js), the pet's too;
- work: the pet put away while the character works on the screen, and back over the window when the work is over;
- work, loaded anew: the pet's page loads anew while it is put away, which leaves it away until the work is over;
- taskbar: the window to the taskbar, the figure on the ground, a page loaded anew there, and the window back;
- scale: the screen at 150 % and back at 100 %.

The exit status is the number of failed checks.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

user32 = ctypes.windll.user32
SW_MINIMIZE, SW_RESTORE = 6, 9
# What the pet's page draws: where it is, the figure's body in its window, and the room it leaves above the head in the
# strip (petlife.js PEEK_ROOM); CSS px.
WHERE = """(() => { const body = figureBox.querySelector('.figure')?.getBoundingClientRect();
  return { pose, peek: pet.classList.contains('peek'), away: pet.classList.contains('away'), hushed, room: PEEK_ROOM,
    top: body ? body.top : null, bottom: body ? body.bottom : null, high: innerHeight, ratio: devicePixelRatio }; })()"""
STILL = "document.getAnimations().every((motion) => motion.playState !== 'running')"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", help="a folder for the pictures and measurements (default: a new temporary one)")
    args = parser.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("it opens windows and changes the screen's scale: run it on a hosted runner")
    out = Path(args.out or tempfile.mkdtemp(prefix="mibo-pet-out-")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    from pen_check import SCREEN, resize_screen, scaled
    resize_screen(SCREEN)
    time.sleep(1)
    import scratchhome
    from window_driver import run

    from mibo.store.appfiles import save_app_settings
    home = Path(tempfile.mkdtemp(prefix="mibo-pet-")).resolve()
    os.environ.update(scratchhome.make(home))
    save_app_settings(home / "runtime" / "desktop", toured=True, pet_shown=True)
    seen: list[dict] = []

    def steps(d) -> None:
        from PIL import ImageGrab

        from mibo.window import winforms
        app = d.app

        def page(expression: str, seconds: float = 10):
            box: dict = {}
            worker = threading.Thread(target=lambda: box.update(value=app._pet.evaluate_js(expression)), daemon=True)
            worker.start()
            worker.join(seconds)
            return box.get("value", "<<no answer>>")

        def until(true, seconds: float = 20) -> bool:
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                if true():
                    return True
                time.sleep(0.2)
            return False

        def look(name: str, expect: str) -> None:
            shown = bool(user32.IsWindowVisible(app._pet_hwnd))
            if shown:
                until(lambda: page(STILL, 3) is True, 5)
            drawn = page(WHERE, 3) if shown else None
            box = wintypes.RECT()
            user32.GetWindowRect(app._pet_hwnd, ctypes.byref(box))
            wide, high = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
            ImageGrab.grab((max(0, box.left - 60), max(0, box.top - 60), min(wide, box.right + 60),
                            min(high, box.bottom + 200))).save(out / f"{name}.png")
            ImageGrab.grab().save(out / f"{name}-screen.png")
            strip = box.bottom - box.top
            state = {"name": name, "shown": shown, "attached": app._attached, "pose": app._pose, "hushed": app._hushed,
                     "window": [box.left, box.top, box.right, box.bottom], "head": app._head, "scale": app._pet_scale,
                     "page": drawn}
            seen.append(state)
            (out / "pet.json").write_text(json.dumps(seen, indent=1), encoding="utf-8")
            if expect == "away":
                d.check(f"{name}: the pet's window is out of sight", not shown, state)
                return
            ok = isinstance(drawn, dict) and shown and drawn["pose"] == app._pose == expect and drawn["peek"] == (expect == "peek")
            if ok and expect == "peek":
                # Its window is the strip from above the head to under the eyes, the head drawn at its top.
                ok = (app._attached and abs(strip - round(app._head * app._pet_scale)) <= 1
                      and 0 <= drawn["top"] <= drawn["room"] + 1)
            elif ok:
                ok = not app._attached and drawn["high"] - 30 <= drawn["bottom"] <= drawn["high"]
            d.check(f"{name}: the figure {'peeks over the window from above its head' if expect == 'peek' else 'stands whole on the ground'}",
                    ok, state)

        def reloaded(action) -> bool:
            """Every window's page loads anew, as in another language; True once the pet's has drawn its figure again."""
            page("window.__before = true")
            action()
            return until(lambda: page("window.__before === undefined && !!document.getElementById('figure').dataset.figure", 3) is True)

        def language() -> None:
            d.js("paI18n.told()")

        def put_away_and_back(name: str, meanwhile=None) -> None:
            if meanwhile:
                page("window.__before = true")
            app.pet_by()
            time.sleep(1)
            if meanwhile:
                meanwhile()
                time.sleep(3)
            look(name, "away")
            app.come_behind(0)
            app.pet_back()
            if meanwhile:
                # Asked while the page rests, it loads anew by the time it is back at the latest.
                d.check(f"{name}: the pet's page loaded anew", until(lambda: page(
                    "window.__before === undefined && !!document.getElementById('figure').dataset.figure", 3) is True))
            time.sleep(2)
            look(f"{name}-back", "peek")

        def reload_page() -> None:
            winforms.on_thread(app._pet.native, lambda: app._pet.native.browser.webview.CoreWebView2.Reload())

        until(lambda: app._attached, 20)
        time.sleep(2)
        look("open", "peek")
        d.check("language: the pet's page loaded anew", reloaded(language))
        time.sleep(2)
        look("language", "peek")
        put_away_and_back("work")
        put_away_and_back("work-reloaded", reload_page)
        user32.ShowWindow(app._main_hwnd, SW_MINIMIZE)
        time.sleep(2)
        look("taskbar", "standing")
        d.check("taskbar, language: the pet's page loaded anew", reloaded(language))
        time.sleep(2)
        look("taskbar-language", "standing")
        user32.ShowWindow(app._main_hwnd, SW_RESTORE)
        time.sleep(2)
        look("taskbar-back", "peek")
        scaled(150)
        time.sleep(3)
        look("scale-150", "peek")
        scaled(100)
        time.sleep(3)
        look("scale-100", "peek")

    return run(home, steps, out=out, on_screen=True)


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    # The threads of the pet's and the pill's windows do not all end with this.
    os._exit(code)
