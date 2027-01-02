"""The local page in a window of its own instead of a browser tab, drawn by pywebview (WebView2 on Windows); without
it, or when no window opens, `mibo start` falls back to the browser.
"""
from __future__ import annotations

import contextlib
import hmac
import importlib.util
import json
import secrets
import signal
import socket
import sys
import threading
import webbrowser
from collections.abc import Callable, Iterator
from pathlib import Path
from urllib.parse import urlsplit

from mibo.text import i18n
from mibo.window import cocoa, native, notifier, petmenu, qtwindow, summon, winforms
from mibo.window.fullscreen import FullScreen
from mibo.window.native import KEEP_ORDER
from mibo.window.pagezoom import KeptSize, PageZoom
from mibo.window.pet import PetWindow
from mibo.window.petmoves import PetMoves
from mibo.window.quitting import QuittingWindow

TITLE = "Mibo"
ICON = Path(__file__).parents[1] / "static" / "app"
SIZE = (1200, 820)
MIN_SIZE = (400, 560)
# How long the window has to appear before it counts as not opening.
SHOWN_WITHIN = 30
# How long the page has to ask for its title bar before the window takes its own back.
PAGE_WITHIN = 25
# The thread that readies the window once it is up.
OPENING = "mibo-opening"
# What the page's own title bar may ask of a frameless window.
ACTIONS = ("minimize", "maximize", "restore", "close")
# [own choice] How often, in ms, and how many times a Linux desktop still coming up is asked again for its tray.
TRAY_EVERY_MS, TRAY_TRIES = 2000, 15
# The titles pywebview gives the system's file dialogs, by the catalogs' menubar words.
DIALOGS = {"global.saveFile": "saveFile", "linux.openFile": "openFile", "linux.openFiles": "openFiles",
           "linux.openFolder": "openFolder"}


def available() -> bool:
    try:
        return importlib.util.find_spec("webview") is not None
    except (ImportError, ValueError):
        return False


def _toolkit() -> str | None:
    """Which toolkit draws the window; None lets pywebview choose."""
    if sys.platform == "win32":
        return "edgechromium"
    # Where the app extra installed Qt, it is Qt: the tray and the rest of qtwindow.py come with it, and pywebview
    # would try GTK first.
    with contextlib.suppress(ImportError, ValueError):
        if sys.platform.startswith("linux") and importlib.util.find_spec("qtpy") is not None:
            return "qt"
    return None


def icon() -> Path:
    """The app's picture for this system; the Mac's keeps the margin the Dock's others have."""
    return ICON.with_name({"win32": "app.ico", "darwin": "app-mac.png"}.get(sys.platform, "app.png"))


def alert(text: str) -> None:
    """A sentence for someone who started mibo with no terminal."""
    if sys.platform == "win32":
        import ctypes  # noqa: PLC0415 platform
        ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x30)
    elif sys.platform == "darwin":
        notifier.ask_to_read(TITLE, text)


@contextlib.contextmanager
def _interrupt(stop: Callable[[], None]) -> Iterator[None]:
    """Ctrl+C calls `stop` at once. The main thread sits in the window's own
    loop, where a Python signal handler would wait for it to come back."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    reader, writer = socket.socketpair()
    writer.setblocking(False)

    def wait() -> None:
        with contextlib.suppress(OSError):
            if reader.recv(1):
                stop()

    handler = signal.signal(signal.SIGINT, lambda *_: None)
    wakeup = signal.set_wakeup_fd(writer.fileno(), warn_on_full_buffer=False)
    threading.Thread(target=wait, name="mibo-interrupt", daemon=True).start()
    try:
        yield
    finally:
        signal.set_wakeup_fd(wakeup)
        signal.signal(signal.SIGINT, handler)
        writer.close()
        reader.close()


class AppWindow(PetWindow, PetMoves, FullScreen, QuittingWindow):
    """One window on `url`; while `background` says so, closing puts it away: behind a notification-area icon on Windows
    and in a Linux tray, in the Dock on macOS. With `pet` (Windows) it stays hidden until the pet is double-clicked;
    hidden or minimized, its page rests (_settle)."""

    def __init__(self, url: str, *, storage: Path, background: Callable[[], bool] = lambda: False,
                 words: Callable[[], dict] = dict, start_hidden: bool = False,
                 pet: bool = False, figure: Callable[[], str] = lambda: "",
                 figures: Callable[[], list[tuple[str, str, Path | None]]] = list,
                 choose: Callable[[str], object] = lambda key: None,
                 address: Callable[[str], str] = lambda ident: "", parting: Callable[[], str] = lambda: "",
                 still: Callable[[], str] = lambda: "", quitting: Callable[[], None] = lambda: None):
        self.url = url
        self.storage = storage
        self.background = background
        self.words = words
        self.start_hidden = start_hidden
        self.pet = pet and sys.platform == "win32"
        self.figure = figure
        self.figures = figures
        self.choose = choose
        # The address of a find.
        self.address = address
        # What closing ends that the person is told of where the app cannot stay behind an icon; "" for nothing.
        self.parting = parting
        # What is said when closing leaves the app running behind its icon; "" once it was.
        self.still = still
        self.quitting = quitting
        self._full = None
        #: The keys that bring the small chat up over any program (summon.Summon), None where the system has no such keys.
        self.summon = summon.Summon(self) if summon.supported() else None
        self._init_pet()
        # Device px per CSS px of the monitor the app window is on (native.watch_scale), and its handler,
        # which .NET holds no reference to.
        self._main_scale = 1.0
        self._scale_watch = None
        # Where the pet asked the window's page to go, until the page takes it.
        self._goto = ""
        # Menu handlers stay referenced here, or .NET would lose them.
        self._open_click = lambda sender, event: self.show()
        self._told_click = lambda sender, event: self._told_open(self._told)
        # Where the page goes when the notification last shown is pressed: the chat it was said in, "" for none.
        self._told = ""
        self._quit_click = lambda sender, event: self.quit()
        self.opened = False
        # Set once the window is up and its pet stands, or no window came (`bring`).
        self._settled = threading.Event()
        # Why no window opened, for the log.
        self.error = ""
        self.hidden = False
        self._window = None
        self._leaving = False
        self._tray = None
        # The app is in the Dock whether its window shows or not (macOS); Qt draws the window (Linux).
        self._dock = self._qt = False
        # The app's own notifications on a Mac (cocoa.Notices), where it is an app of its own.
        self._notices = None
        # The language the menus outside the page were last named in.
        self._worded = ""
        # A window started for the background is created minimized.
        self._minimized = start_hidden
        #: The window has no title bar of its own: the page draws the bar and its buttons.
        self.frameless = False
        self.maximized = False
        #: Whether it is the window in front: its page draws the bar for it. The two watches of that stay referenced
        #: here, or .NET would lose them.
        self.front = True
        self._front_watch = ()
        # The page's own size, which hears its view; .NET holds no reference.
        self._zoom = None
        # The frameless window's message handler and how to undo it; .NET holds no reference.
        self._frame = None
        self._frame_seen = threading.Event()
        self._page_up = threading.Event()
        # The window is out of sight (hidden or minimized), and its page rests for it (_settle): little memory,
        # suspended, and what it is told meanwhile held in order until it wakes.
        self._out = False
        self._rested = False
        self._owed: list[str] = []
        self._owing = threading.Lock()
        # Only the page inside this window knows it: a browser tab on the same
        # address neither draws the window's bar nor presses its buttons.
        self.frame_key = secrets.token_urlsafe(16)
        # The small chat's own (petchat.py): its page's presses count as the person's (panels/page.py), and the
        # window's bar does not take it. So the pill's at the top of the screen (pill.py).
        self.compact_key = secrets.token_urlsafe(16)
        self.pill_key = secrets.token_urlsafe(16)

    @property
    def pill(self):
        """The pill at the top of the screen (pill.Pill), on Windows."""
        from mibo.window import pill  # noqa: PLC0415 platform
        return pill.of(self)

    @property
    def can_hide(self) -> bool:
        """Closing can leave mibo running behind an icon."""
        return self._tray is not None or self._dock

    def show(self) -> bool:
        """Bring the window back in front; False when there is none. With the
        pet, the window comes up where the pet was and the pet peeks over it."""
        if not self.opened or self._leaving:
            return False
        if self._pet is not None:
            if self._attached:
                self._on_ui(self._window.native.Activate)
            else:
                threading.Thread(target=self._go_in, name="mibo-pet", daemon=True).start()
            return True
        try:
            self._away(False)
            # Only out of the taskbar: restoring a maximized window would shrink it.
            if self._minimized:
                self._window.restore()
            self._window.show()
            if self._qt:
                self._on_ui(lambda: qtwindow.front(self._window.native))
            # Wayland never says that a window came back from minimized.
            self.hidden = self._minimized = False
        except Exception:
            return False
        return True

    def bring(self) -> bool:
        """`show` for another start of the app (/api/show): one that comes while this one is still opening is waited
        for, and brings up a window that was started for the background."""
        self.start_hidden = False
        self._settled.wait(SHOWN_WITHIN)
        return self.show()

    def hide(self) -> bool:
        """Leave the window for the notification area or the Dock; False when it cannot."""
        if not self.can_hide or not self.opened or self._leaving:
            return False
        try:
            self._away(True)
            if self._dock:
                self._on_ui(lambda: cocoa.put_away(self._window.native))
            else:
                self._window.hide()
            self.hidden = True
        except Exception:
            return False
        return True

    def _tell_still(self) -> None:
        """From the notification-area icon, once: the window the person closed is gone and the app is not. On a Mac every
        app stays so."""
        if self._tray is not None and (words := self.still()):
            self._on_ui(lambda: self._say(words))

    def open_at(self, target: str) -> bool:
        """Show the window with its page asked to go to `target` ("feed/<id>", "feed" or "chat")."""
        self._goto = str(target or "")
        shown = self.show()
        # A find from the pet's card opens in the person's browser too, over the chat that carries it.
        if self._goto.startswith("feed/") and (found := self.address(self._goto[5:])):
            self.open_link(found)
        # A window already in front learns it from this, one coming up from showing.
        self._frame_changed()
        return shown

    # What the pages are told as it happens, so they need not keep asking (pet.js, app.js).

    def _tell(self, view, script: str) -> None:
        """Run `script` in a window's page, on a thread of its own: whoever
        tells it, the page's server among them, never waits for the page.
        As it is, not through pywebview's evaluate_js, whose eval the page's
        own policy refuses in WebKit and Qt.
        The app window's page at rest runs no script: it hears it when it wakes,
        each script once, where it was told last (each sets a state or asks the
        page to look again, so the last time is the one that counts)."""
        if view is self._window:
            with self._owing:
                if self._rested:
                    if script in self._owed:
                        self._owed.remove(script)
                    self._owed.append(script)
                    return
        threading.Thread(target=lambda: view.run_js(script), name="mibo-tell", daemon=True).start()

    # The app window's page at rest while the window is out of sight.

    def _resting(self) -> bool:
        """Whether its page should rest now: the window is out of sight and the page came up (it drew its chat or was
        in sight, and pywebview's own script is in it), so it is there at once when it wakes. A page that rests sooner
        never finishes pywebview's script, and everything it is told waits out pywebview's twenty seconds and is lost.
        Only WebView2's pages rest (winforms.rest)."""
        return (sys.platform == "win32" and self._out and self._page_up.is_set()
                and self._window.events.loaded.is_set())

    def _page_loaded(self) -> None:
        """pywebview's script is in the page: one that came up out of sight may rest now.
        pywebview calls this on a thread of its own just before the event reads as set."""
        self._window.events.loaded.wait(SHOWN_WITHIN)
        self._match()

    def _hear_drops(self) -> None:
        """Each page loaded hears what is dropped on it from Explorer through pywebview, whose drop handler alone is
        given the full paths WebView2 knows (pywebviewFullPath, webview/util.py); the page cannot read them."""
        self._window.dom.document.events.drop += self._dropped

    def _dropped(self, event: dict) -> None:
        """The paths of what was dropped, told to the page as [name, path] pairs (chat.js "pa-dropped"), which points
        at what it cannot attach: a folder, or a file too large or of a kind it does not read."""
        found = [[file.get("name", ""), file["pywebviewFullPath"]] for file in event.get("dataTransfer", {}).get("files", [])
                 if file.get("pywebviewFullPath")]
        if found:
            told = f'new CustomEvent("pa-dropped", {{detail: {json.dumps(found)}}})'
            self._tell(self._window, f"document.dispatchEvent({told})")

    def _away(self, out: bool) -> None:
        """The window went out of sight (to the notification area, hidden behind the pet, minimized) or is
        coming back: before it shows, its page wakes (_settle)."""
        with self._owing:
            self._out = out
        if not out:
            # In sight it comes up whatever it opens on: Settings draws no chat (page_drawn).
            self._page_up.set()
        self._match()

    def _match(self) -> None:
        """The page made to rest or wake on the window's thread, when it is not as `_resting` says."""
        with self._owing:
            due = self._resting() != self._rested
        if due:
            self._on_ui(self._settle)

    def _settle(self) -> None:
        """On the window's thread: the page rests (winforms.rest), so it knows it is hidden (document.hidden),
        stops asking and is suspended; or it wakes and hears in order what it was told meanwhile."""
        with self._owing:
            rest = self._resting()
            if rest == self._rested:
                return
            self._rested = rest
            owed, self._owed = ([], self._owed) if rest else (self._owed, [])
        view = self._window.native.browser.webview
        (winforms.rest if rest else winforms.wake)(view)
        if owed:
            threading.Thread(target=lambda: [self._window.run_js(script) for script in owed], name="mibo-tell",
                             daemon=True).start()

    def _frame_changed(self) -> None:
        if self.opened:
            self._tell(self._window, "window.paFrame && paFrame()")

    def chats_changed(self) -> None:
        """A chat changed (a reply, a remark, something shared or delivered):
        the app window's page looks now, unless it is hidden."""
        if self.opened and not self.hidden:
            self._tell(self._window, "window.paChats && paChats()")
        # The pet's compact chat too, while it is out (petchat.py).
        for small in (self._compact, self._pill):
            if small is not None and small.out and small.window is not None:
                self._tell(small.window, "window.paChats && paChats()")

    def notify(self, text: str, front: bool = False, title: str = "", to: str = "", away: bool = False) -> None:
        """A scheduled task's message (panels/schedule.py), a card waiting on the person (safety/cardwait.py) or a reply
        that finished (app/chatroutes.py), as a system notification when the app window is not in front; with `front`
        (a reminder), and on macOS and Linux always, whether it is in front or not, but with `away` (a reply) only while
        the app is not. `title`: the task's, after the app's name; `to`: where a press on it goes."""
        if not self.opened or self._leaving:
            return
        said, head = " ".join(text.split())[:200], f"{TITLE} · {title}" if title else TITLE
        if self._tray is None:
            # macOS shows the app's notifications over the app too (cocoa.Notices), and AppKit says what is in front only
            # on its own thread; GTK cannot tell what is in front.
            if self._dock and away:
                self._on_ui(lambda: cocoa.active() or self._say(said, head, to))
            elif not (away and self.attended()):
                self._say(said, head, to)
            return

        def tell() -> None:
            if self._qt:
                if away and self._window.native.isActiveWindow():
                    return
            else:
                from System.Windows.Forms import Form  # noqa: PLC0415 platform
                seen = [] if self.hidden else [self._window.native]
                if to == "chat" and self._compact is not None and self._compact.out:
                    # The small chat shows the main conversation.
                    seen.append(self._compact.window.native)
                # What the run on the pill asks stands there, in front of them.
                at_pill = self._pill is not None and self._pill.run is not None and to in ("chat", f"chat/{self._pill.chat}")
                if not front and (at_pill or Form.ActiveForm in seen):
                    return
            self._say(said, head, to)

        self._on_ui(tell)

    def expect_notices(self) -> None:
        """The first task or reminder is set: macOS puts its question about notifications now, while the person is here, not
        at the reminder's time."""
        if self._notices is not None:
            self._notices.ask()

    def pick_folder(self) -> str:
        """The system's folder dialog over the app window (Settings › Privacy & security): the folder picked, or ""."""
        import webview  # noqa: PLC0415 heavy
        picked = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        return picked[0] if picked else ""

    def pick_save(self, name: str) -> str:
        """The system's Save As dialog over the app window, `name` in it (a file the chat made, its “Save as”): the
        place chosen, or "" when cancelled. Windows asks there before a file is replaced."""
        import webview  # noqa: PLC0415 heavy
        picked = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name)
        # On macOS pywebview gives the path itself, elsewhere a tuple of one.
        return (picked if isinstance(picked, str) else picked[0]) if picked else ""

    def take_goto(self) -> str:
        """Where the page was asked to go, once."""
        target, self._goto = self._goto, ""
        return target

    def open_link(self, address: str) -> None:
        """A link that leaves the app opens in the person's default browser."""
        threading.Thread(target=webbrowser.open, args=(address,), name="mibo-link", daemon=True).start()

    def attended(self) -> bool:
        """The person is at the app: its window shows, neither hidden nor minimized, or the small chat or the pill does."""
        small = any(one is not None and one.out for one in (self._compact, self._pill))
        return self.opened and (small or not (self.hidden or self._minimized))

    def _watch_front(self) -> None:
        """On the window's thread: its page hears when the window comes to the front and when another does."""
        def told(front: bool) -> Callable[..., None]:
            def note(sender, event) -> None:
                self.front = front
                self._frame_changed()
            return note

        form = self._window.native
        self._front_watch = (told(True), told(False))
        form.Activated += self._front_watch[0]
        form.Deactivate += self._front_watch[1]

    def _watch_main_scale(self) -> None:
        """On the window's thread: from monitor to monitor it keeps its size in CSS px."""
        form = self._window.native
        self._main_scale = form._scale
        self._scale_watch = native.watch_scale(form.Handle.ToInt64(), self._main_rescaled)

    def _watch_zoom(self) -> None:
        self._zoom = PageZoom(self._window.native.browser.webview, self.storage.parent)

    def _main_rescaled(self, scale: float, suggested: tuple[int, int, int, int]) -> None:
        """Where Windows suggests, no smaller than MIN_SIZE CSS px there."""
        import ctypes  # noqa: PLC0415 platform
        from ctypes import wintypes  # noqa: PLC0415 platform

        from System.Drawing import Size  # noqa: PLC0415 platform

        form, old = self._window.native, self._main_scale
        self._main_scale = scale
        user32 = ctypes.WinDLL("user32")
        user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, wintypes.UINT]
        least = Size(int(MIN_SIZE[0] * scale), int(MIN_SIZE[1] * scale))
        # The smaller minimum first, so the old one never holds the new size back.
        if scale < old:
            form.MinimumSize = least
        left, top, right, bottom = suggested
        user32.SetWindowPos(form.Handle.ToInt64(), None, left, top, right - left, bottom - top, KEEP_ORDER)
        if scale >= old:
            form.MinimumSize = least

    def close(self) -> None:
        self._leaving = True
        # Every window goes, the hidden small ones too: pywebview ends its loop only when none is left.
        small = [one.window for one in (self._compact, self._pill) if one is not None]
        for window in (*small, self._pet, self._window):
            if window is not None:
                with contextlib.suppress(Exception):
                    window.destroy()

    def _on_ui(self, action: Callable[[], object]) -> None:
        if self._dock:
            cocoa.on_thread(action)
        elif self._qt:
            qtwindow.on_thread(self._window.native, action)
        else:
            winforms.on_thread(self._window.native, action)

    def _make_tray(self) -> None:
        """The app's icon in the notification area, there for as long as the app runs, with the window open,
        the pet out or neither, and its menu (petmenu.tray). Its handlers stay referenced here, or .NET would lose them."""
        from System.Drawing import Icon  # noqa: PLC0415 platform
        from System.Windows.Forms import Cursor, MouseButtons, NotifyIcon, ToolTipIcon  # noqa: PLC0415 platform

        from mibo.system import win32  # noqa: PLC0415 platform

        self._tray_info = ToolTipIcon.Info

        def menu():
            at = Cursor.Position
            _box, scale = native.monitor(win32.user32, (at.X, at.Y, at.X + 1, at.Y + 1))
            return petmenu.tray(self, scale)

        def pressed(sender, event) -> None:
            # Made anew before Windows shows it: the theme, the language, the pet and the monitor may be others since.
            if event.Button == MouseButtons.Right:
                sender.ContextMenuStrip.Dispose()
                sender.ContextMenuStrip = menu()
        self._tray_press = pressed

        def make() -> None:
            tray = NotifyIcon()
            tray.Icon = Icon(str(icon()))
            tray.Text = TITLE
            tray.ContextMenuStrip = menu()
            tray.MouseDown += self._tray_press
            tray.DoubleClick += self._open_click
            # A press on a notification opens the chat it is about.
            tray.BalloonTipClicked += self._told_click
            tray.Visible = True
            self._tray = tray

        self._on_ui(make)

    def _closing(self):
        if self._leaving:
            return None
        if (self._tray or self._pet) is not None and not self.background():
            # The pet and the small chat go too, or their windows would keep the app running.
            self.quit()
            return False
        if self._pet is not None:
            # The pet is still there: the window only goes away until asked for again.
            threading.Thread(target=self._stay_with_pet, name="mibo-pet", daemon=True).start()
            return False
        if self.can_hide and self.background():
            self.hide()
            self._tell_still()
            return False
        self._part()
        return None

    def _part(self) -> None:
        """The app is ending: what ends with it is said where it has no icon to have said it."""
        self._leaving = True
        if self._tray is None and (words := self.parting()):
            self._say(words)

    def _say(self, words: str, head: str = TITLE, to: str = "") -> None:
        """A notification of the system's, from the app's icon where it has one, then on the window's thread. A press on it
        goes to `to` (`_told_open`), but where neither the icon nor the app's own name shows it (notifier.py)."""
        if self._tray is not None:
            self._told = to
            if self._qt:
                self._tray.say(head, words)
            else:
                self._tray.ShowBalloonTip(8000, head, words, self._tray_info)
        elif self._notices is not None:
            self._notices.tell(head, words, to)
        else:
            notifier.tell(head, words)

    def _told_open(self, to: str) -> bool:
        """A notification was pressed: the window with its page at `to`, or as it was."""
        return self.open_at(to) if to else self.show()

    def _stay_with_pet(self) -> None:
        """The window gone behind the pet, after its head has sunk behind the edge."""
        self._go_out("hide")
        self._tell_still()

    def _sized(self, minimized: bool, maximized: bool | None = None) -> Callable[[], None]:
        def note() -> None:
            self._minimized = minimized
            # In the taskbar its page rests too; out of it, shown again, it wakes.
            self._away(minimized)
            if maximized is not None:
                self.maximized = maximized
                # Its page draws the bar for it (app.js).
                self._frame_changed()
        return note

    def control(self, action: str) -> bool:
        """What the page's own title bar asks for: one of ACTIONS. False when
        there is no window to do it to."""
        if not self.opened or self._leaving or action not in ACTIONS:
            return False
        try:
            if action == "minimize" and self._attached:
                # The pet's head goes down behind the edge first.
                threading.Thread(target=self._go_out, args=("minimize",), name="mibo-pet",
                                 daemon=True).start()
            elif action == "minimize":
                self._window.minimize()
            elif action == "maximize":
                self._window.maximize()
            elif action == "restore":
                self._window.restore()
            else:
                # As the system's close button: it may hide the window or ask first,
                # so the page is not kept waiting for the answer.
                threading.Thread(target=self._window.destroy, name="mibo-close", daemon=True).start()
        except Exception:
            return False
        return True

    # The title bar the page draws on Windows.

    def _before_show(self) -> None:
        if self._qt:
            qtwindow.speak(i18n.lang())
            qtwindow.fit_screen(self._window.native)
            qtwindow.pdf_viewer(self._window.native)
            return
        with contextlib.suppress(Exception):
            self._frame = native.strip_title_bar(self._window)
            self.frameless = self._frame is not None
        native.fit_screen(self._window)
        # PROBE ONLY
        from System.Threading import ThreadExceptionEventHandler  # noqa
        from System.Windows.Forms import Application  # noqa
        import traceback as _tb  # noqa
        self._probe_handler = ThreadExceptionEventHandler(lambda s, e: print("PROBE THREAD EXCEPTION", e.Exception.ToString(), "".join(_tb.format_stack()), flush=True))
        Application.ThreadException += self._probe_handler

    @property
    def page_url(self) -> str:
        """The address this window loads: `url` and the key its page shows for the bar."""
        return f"{self.url}{'&' if '#' in self.url else '#'}frame={self.frame_key}"

    def is_own_page(self, key: str) -> bool:
        return hmac.compare_digest(str(key or ""), self.frame_key)

    def frame_seen(self) -> None:
        """The page asked how the window stands, so it draws the bar and the buttons. A page that loaded again may have
        another language, and the menus outside it with it."""
        self._frame_seen.set()
        if self.opened and (self._dock or self._qt):
            self._on_ui(self._word)

    def page_drawn(self) -> None:
        """The page drew the chat it opens on. One out of sight rests from now (_match); never on the caller's
        thread, the page's server."""
        self._page_up.set()
        if self._out:
            threading.Thread(target=self._match, name="mibo-rest", daemon=True).start()

    def _framed_again(self) -> None:
        """The window gets its own title bar back."""
        if self.frameless:
            self.frameless = False
            with contextlib.suppress(Exception):
                self._frame[1]()

    def _unless_seen(self) -> None:
        # A page that never came up draws no buttons: nobody is left with a
        # window that cannot be closed.
        if not self._frame_seen.wait(PAGE_WITHIN) and not self._leaving:
            self._framed_again()

    # Opening.

    def run(self) -> bool:
        """Show the window and block until it closes. False when none opened."""
        try:
            import webview  # noqa: PLC0415 patched
        except Exception as error:
            self.error = repr(error)
            return False
        windows = sys.platform == "win32"
        if windows:
            native.own_process()
        # A file:// page could read any file beside it, ~/mibo/settings.json among them.
        webview.settings["ALLOW_FILE_URLS"] = False
        dialogs = i18n.words("menubar", i18n.lang())
        try:
            if sys.platform == "darwin":
                cocoa.text_menus()
                cocoa.answers(self.show, self._part)
                self._dock = True
            elif _toolkit() == "qt":
                qtwindow.before_start()
                self._qt = True
            self._create(webview, windows)
            # pywebview's own thread for this would keep the program running after a quit while a page still loads.
            opening = threading.Thread(target=self._ready, args=(webview, windows), name=OPENING, daemon=True)
            with _interrupt(self.close):
                # Private: nothing the page stores outlives the window.
                webview.start(opening.start, gui=_toolkit(), private_mode=True, storage_path=str(self.storage),
                              icon=str(icon()), localization={ours: dialogs[word] for ours, word in DIALOGS.items()})
        except Exception as error:
            self.error = repr(error)
            return False
        finally:
            self._settled.set()
            if not self.opened:
                # No window after all: the browser that takes over draws no window bar.
                self.frameless = False
            if self._tray is not None:
                with contextlib.suppress(Exception):
                    if self._qt:
                        self._tray.drop()
                    else:
                        self._tray.Visible = False
                        self._tray.Dispose()
        return self.opened

    def _create(self, webview, windows: bool) -> None:
        """The app window, and the pet's beside it, made before the toolkit starts."""
        # Started for the background, no window flashes up: made hidden where it can wait so, else minimized.
        self.hidden = self.start_hidden and (self._dock or self._qt)
        self._minimized = self.start_hidden and not self.hidden
        # WebView2 takes its menu setting from the next load on, so Windows
        # starts on an empty page and `_ready` loads the real one after it.
        self._window = webview.create_window(
            TITLE, None if windows else self.page_url, width=SIZE[0], height=SIZE[1],
            min_size=MIN_SIZE, text_select=True, zoomable=True, minimized=self._minimized, hidden=self.pet or self.hidden)
        if self.pet:
            self._make_pet(webview, TITLE)
        events = self._window.events
        events.closing += self._closing
        events.minimized += self._sized(True)
        events.restored += self._sized(False, False)
        events.maximized += self._sized(False, True)
        if windows or self._qt:
            events.before_show += self._before_show
        if windows:
            events.loaded += self._page_loaded
            events.loaded += self._hear_drops

    def _ready(self, webview, windows: bool) -> None:
        """On a thread of its own once the toolkit runs: the window counts as opened, or is closed."""
        if not self._window.events.shown.wait(SHOWN_WITHIN):
            self.error = "the window did not appear"
            self.close()
            return
        if self._leaving:
            # Asked to close before there was a window to close.
            self.close()
            return
        # Without WebView2, Windows offers an engine too old for the page.
        if windows and webview.renderer != "edgechromium":
            self.error = "the WebView2 runtime is missing"
            self.close()
            return
        address = urlsplit(self.url)
        origin = f"{address.scheme}://{address.netloc}"
        if windows:
            self._dress(origin)
        elif self._dock:
            self._dress_mac()
        elif self._qt:
            self._dress_linux()
        self.opened = True
        if self._pet is not None:
            self._start_pet(origin, SHOWN_WITHIN)
        elif self.start_hidden:
            self.hide()
        if self.summon is not None:
            # Without the keys the app is whole.
            with contextlib.suppress(Exception):
                self.summon.start()
        self._settled.set()

    # On macOS and Linux the system draws the title bar; what surrounds the page is the system's own.

    def _dress_mac(self) -> None:
        """The menu bar, the page's size, the app's notifications, and the app awake with its window put away."""
        self._notices = cocoa.notices(self._told_open)
        self._zoom = KeptSize(self.storage.parent, lambda size: cocoa.size(self._window, size))
        for part in (cocoa.stay_awake, self._word, self._zoom.again):
            self._on_ui(part)

    def _dress_linux(self) -> None:
        """The tray, the page's right-click menu and size keys; waits for them."""
        native, dressed = self._window.native, threading.Event()

        def dress() -> None:
            try:
                self._find_tray(TRAY_TRIES)
                qtwindow.text_menu(native, lambda: i18n.words("menubar", i18n.lang()))
                self._zoom = KeptSize(self.storage.parent, native.webview.setZoomFactor)
                qtwindow.size_keys(native, self._zoom)
            finally:
                dressed.set()

        self._on_ui(dress)
        dressed.wait(SHOWN_WITHIN)

    def _find_tray(self, tries: int) -> None:
        """On Qt's thread: the tray, which at sign-in may come up after the app. Where the desktop has none, a window that
        waits for it waits minimized."""
        self._tray = qtwindow.tray(icon(), TITLE, self.show, lambda: self._told_open(self._told))
        if self._tray is not None:
            self._word()
        elif tries:
            qtwindow.later(TRAY_EVERY_MS, lambda: self._find_tray(tries - 1))
        elif self.hidden:
            self.hidden, self._minimized = False, True
            self._window.native.showMinimized()

    def _word(self) -> None:
        """On the window's thread: the menu bar or the tray's menu in the app's language as it is now."""
        lang = i18n.lang()
        if lang == self._worded or not self.can_hide:
            return
        self._worded = lang
        if self._dock:
            cocoa.menu_bar(i18n.words("menubar", lang), {
                "settings": lambda: self.open_at("setup"), "actualSize": lambda: self._zoom.step(0),
                "zoomIn": lambda: self._zoom.step(1), "zoomOut": lambda: self._zoom.step(-1)})
        else:
            words = i18n.words("tray", lang)
            self._tray.offer([(words["open"], self.show), (words["settings"], lambda: self.open_at("settings")),
                              (words["quit"], self.quit)])

    def _dress(self, origin: str) -> None:
        """On Windows, before the window counts as opened: its menus, tray and watches, and its real page."""
        regions = False
        with contextlib.suppress(Exception):
            if self._window.events.loaded.wait(SHOWN_WITHIN):
                regions = winforms.text_menus(self._window)
                winforms.unheard(self._window)
        if not regions:
            # The page could not be the bar the window is moved by.
            self._framed_again()
        with contextlib.suppress(Exception):
            self._make_tray()
        # A player in the page (a chat's card, the feed) goes full screen.
        with contextlib.suppress(Exception):
            self._on_ui(self._watch_full_screen)
        with contextlib.suppress(Exception):
            self._on_ui(self._watch_main_scale)
        with contextlib.suppress(Exception):
            self._on_ui(self._watch_front)
        with contextlib.suppress(Exception):
            self._on_ui(self._watch_zoom)
        with contextlib.suppress(Exception):
            self._on_ui(self._let_session_end)
        winforms.own_pages(self._window, origin, self.open_link)
        self._window.load_url(self.page_url)
        if self.frameless:
            threading.Thread(target=self._unless_seen, name="mibo-frame", daemon=True).start()
