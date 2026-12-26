"""The keys that bring the pill up over any program and put it away again (pill.py; on a Mac the small chat, macchat.py),
shown, changed and turned off in Settings › General (app.json "summon" and "summon_keys"). On unless turned off, and the app's only while the system
gives them to it: another program's keys stay that program's, and Settings says so."""
from __future__ import annotations

import sys
import threading

from mibo.store import appfiles
from mibo.window import macchat, native, petchat

MACOS = sys.platform == "darwin"
# The system's side: which keys may be held (HELD, in the order they are written) and pressed (KEYS), and its hot key.
SYSTEM = macchat if MACOS else native
# The keys to begin with [own choice]. Alt+Space is the window's menu on Windows and other assistants' key on both; on a
# Mac, Control+Option+Space changes the input source.
DEFAULT = "Ctrl+Shift+Space" if MACOS else "Ctrl+Alt+Space"


def parse(text: str) -> tuple[tuple[str, ...], str]:
    """The keys held and the key pressed in "Ctrl+Alt+M". ValueError for keys a program needs for itself: a letter or a
    digit takes two held with it, as Ctrl+C is Copy everywhere, and any other key one, Shift alone not counting."""
    *names, key = text.split("+")
    held = tuple(name for name in SYSTEM.HELD if name in names)
    if key not in SYSTEM.KEYS or len(held) != len(names) or held in ((), ("Shift",)) or (len(key) == 1 and len(held) == 1):
        raise ValueError(SYSTEM.INVALID)
    return held, key


def supported() -> bool:
    """On Linux a desktop gives such keys through its own portal, to a program with an entry of its own there."""
    return MACOS or sys.platform == "win32"


class Summon:
    """The app window's: `held` is the keys the system gave it, "" for none, and `why` why not."""

    def __init__(self, owner) -> None:
        self._owner = owner
        self._desktop = owner.storage.parent
        self._ui = macchat.wait if MACOS else owner._on_ui
        self._hot = None
        self._lock = threading.Lock()
        self.held = self.why = ""

    def start(self) -> None:
        """Once the window and the pet's stand."""
        self._ui(self._listen)
        self.state()
        if self.held and self._owner._pet is None:
            petchat.warm(self._owner)

    def _listen(self) -> None:
        self._hot = SYSTEM.HotKey(self._owner._window, self._pressed)

    def _pressed(self, front: int) -> None:
        opened = petchat.of(self._owner) if MACOS else self._owner.pill
        threading.Thread(target=opened.press, args=(front,), name="mibo-summon", daemon=True).start()

    def _chosen(self) -> tuple[bool, str]:
        kept = appfiles.app_settings(self._desktop)
        keys = str(kept.get("summon_keys") or DEFAULT)
        try:
            parse(keys)
        except ValueError:
            # A Mac's, in a backup restored on Windows.
            keys = DEFAULT
        return kept.get("summon") is not False, keys

    def _take(self, keys: str) -> str:
        """`keys` instead of those held now; why not, "" when they are its own."""
        wanted, said = parse(keys), []

        def take() -> None:
            if self.held:
                self._hot.drop()
            said.append(self._hot.take(*wanted))

        self._ui(take)
        self.held = "" if said[0] else keys
        return said[0]

    def _settle(self) -> None:
        """The keys as the settings have them."""
        on, keys = self._chosen()
        if on:
            if self.held != keys:
                self.why = self._take(keys)
        elif self.held:
            self._ui(self._hot.drop)
            self.held = ""

    def state(self) -> dict:
        """Asked for as Settings opens: keys another program has let go since are taken now."""
        with self._lock:
            self._settle()
            on, keys = self._chosen()
            return {"on": on, "keys": keys, "why": self.why if on and not self.held else ""}

    def turn(self, on: bool) -> None:
        appfiles.save_app_settings(self._desktop, summon=on)

    def change(self, keys: str) -> None:
        """Other keys, turned on with them; ValueError when they cannot be, the ones before kept."""
        held, key = parse(keys)
        keys = "+".join((*held, key))
        with self._lock:
            before = self.held
            if why := self._take(keys):
                if before:
                    self._take(before)
                raise ValueError(f"summon_{why}")
            appfiles.save_app_settings(self._desktop, summon=True, summon_keys=keys)
