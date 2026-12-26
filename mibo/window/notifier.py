"""The system's own notification on macOS and Linux, where the app has no notification-area icon to show one from."""
from __future__ import annotations

import shutil
import subprocess
import sys
import threading
from collections.abc import Callable

from mibo.window import desktopentry

# The thread of the last notification told.
_telling: threading.Thread | None = None
# The words come as arguments, never inside the script.
_SCRIPT = ("on run argv", "display notification (item 2 of argv) with title (item 1 of argv)", "end run")


def command(title: str, text: str) -> list[str]:
    """The program and its arguments that show `text` under `title`; [] where there is none. No word of `text` can be
    read as an option: osascript takes none after its first argument, notify-send none after "--"."""
    if sys.platform == "darwin":
        return ["osascript", *(part for line in _SCRIPT for part in ("-e", line)), title, text]
    if sys.platform.startswith("linux") and shutil.which("notify-send"):
        return ["notify-send", f"--app-name={desktopentry.NAME}", f"--icon={desktopentry.ICON}", "--", title, text]
    return []


def ask_to_read(title: str, text: str) -> None:
    """`text` in a dialog on macOS, until the person closes it."""
    script = ("on run argv", "display dialog (item 2 of argv) with title (item 1 of argv) buttons {\"OK\"} "
              "default button 1 with icon caution", "end run")
    subprocess.run(["osascript", *(part for line in script for part in ("-e", line)), title, text],
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def hand_over(send: Callable[[], object]) -> None:
    """Runs `send`, which shows one, on a thread of its own; not a daemon, so one told as the app closes is still shown."""
    global _telling
    _telling = threading.Thread(target=send, name="mibo-notice")
    _telling.start()


def tell(title: str, text: str) -> None:
    argv = command(title, text)
    if argv:
        hand_over(lambda: subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL))


def handed_over(within: float) -> None:
    """Waits for the last notification told, where the process ends without waiting for its threads."""
    if _telling is not None:
        _telling.join(within)
