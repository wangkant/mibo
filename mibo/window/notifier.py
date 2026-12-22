"""The system's own notification on macOS and Linux, where the app has no notification-area icon to show one from."""
from __future__ import annotations

import shutil
import subprocess
import sys
import threading

# The words come as arguments, never inside the script.
_SCRIPT = ("on run argv", "display notification (item 2 of argv) with title (item 1 of argv)", "end run")


def command(title: str, text: str) -> list[str]:
    """The program and its arguments that show `text` under `title`; [] where there is none. No word of `text` can be
    read as an option: osascript takes none after its first argument, notify-send none after "--"."""
    if sys.platform == "darwin":
        return ["osascript", *(part for line in _SCRIPT for part in ("-e", line)), title, text]
    if sys.platform.startswith("linux") and shutil.which("notify-send"):
        return ["notify-send", f"--app-name={title}", "--", title, text]
    return []


def tell(title: str, text: str) -> None:
    """Shown by a thread of its own; not a daemon, so one told as the app closes is still shown."""
    argv = command(title, text)
    if argv:
        threading.Thread(target=subprocess.run, args=(argv,), name="mibo-notice", kwargs={
            "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}).start()
