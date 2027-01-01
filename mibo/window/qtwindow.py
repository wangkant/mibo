"""pywebview's Qt window on Linux as the desktop's own: its name and icon, a size the screen has room for, the tray icon
the app stays behind, the page's right-click menu and size keys, its PDF viewer, and Qt's own words in the app's language."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from mibo.window import desktopentry
from mibo.window.native import fitted

# [own choice] Room for the title bar the window manager adds outside the size asked for, in px.
TITLE_BAR = 40
# How long the tray's notification stays, in ms, as on Windows.
SHOWN_MS = 8000
# The page's right-click menu: what is for text, by the catalogs' menubar words and Qt's names for the page's actions.
TEXT = (("undo", "Undo"), ("redo", "Redo"), None, ("cut", "Cut"), ("copy", "Copy"), ("paste", "Paste"), None,
        ("selectAll", "SelectAll"))


def before_start() -> None:
    """Before pywebview makes the application: Wayland and X11 take the window's icon and name from the desktop entry
    named here, and Python's own without it."""
    from qtpy.QtCore import QCoreApplication  # noqa: PLC0415 platform
    from qtpy.QtGui import QGuiApplication  # noqa: PLC0415 platform
    QCoreApplication.setApplicationName(desktopentry.NAME)
    QGuiApplication.setDesktopFileName(desktopentry.ID)


def speak(lang: str) -> None:
    """On Qt's thread: Qt's own dialogs and buttons in `lang`."""
    from qtpy.QtCore import QLibraryInfo, QLocale, QTranslator  # noqa: PLC0415 platform
    from qtpy.QtWidgets import QApplication  # noqa: PLC0415 platform
    app = QApplication.instance()
    words = QTranslator(app)
    if words.load(QLocale(lang), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(words)


def on_thread(native, action: Callable[[], object]) -> None:
    """Runs `action` on Qt's thread, through the signal pywebview makes its own windows by, without waiting for it."""
    native.create_window_trigger.emit(action)


def later(ms: int, action: Callable[[], object]) -> None:
    """On Qt's thread: `action` there in `ms`."""
    from qtpy.QtCore import QTimer  # noqa: PLC0415 platform
    QTimer.singleShot(ms, action)


def fit_screen(native) -> None:
    """On Qt's thread, before it shows: the window whole on its screen, its title bar with it."""
    from qtpy.QtWidgets import QApplication  # noqa: PLC0415 platform
    area = QApplication.primaryScreen().availableGeometry()
    left, top, wide, high = fitted((native.width(), native.height() + TITLE_BAR),
                                   (area.x(), area.y(), area.width(), area.height()))
    native.resize(wide, high - TITLE_BAR)
    native.move(left, top)


def pdf_viewer(native) -> None:
    """On Qt's thread: Chromium's PDF viewer for a PDF in the page's frames (madefiles.js), which Qt WebEngine loads only
    with plugins on (Qt WebEngine Features, "PDF File Viewing"); Qt 6 has no other plugin."""
    from qtpy.QtWebEngineWidgets import QWebEngineSettings  # noqa: PLC0415 platform
    native.webview.page().settings().setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, True)


def front(native) -> None:
    """On Qt's thread: in front of the other windows, as showing one that shows does not bring it there."""
    native.raise_()
    native.activateWindow()


def text_menu(native, words: Callable[[], dict]) -> None:
    """On Qt's thread: the right-click menu pywebview turns off, where there is text to paste into or to copy, as an API
    key is often pasted that way."""
    from qtpy.QtCore import Qt  # noqa: PLC0415 platform
    from qtpy.QtWidgets import QMenu  # noqa: PLC0415 platform
    view = native.webview

    def ask(place) -> None:
        asked = view.lastContextMenuRequest()
        if not (asked.isContentEditable() or asked.selectedText()):
            return
        names, menu, page = words(), QMenu(view), view.page()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        for entry in TEXT:
            if entry is None:
                menu.addSeparator()
                continue
            action = page.action(getattr(page.WebAction, entry[1]))
            action.setText(names[entry[0]])
            menu.addAction(action)
        menu.popup(view.mapToGlobal(place))

    view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    view.customContextMenuRequested.connect(ask)


def size_keys(native, size) -> None:
    """On Qt's thread: Ctrl and +, − or 0 change the page's size, kept by `size` (pagezoom.KeptSize)."""
    from qtpy.QtGui import QKeySequence, QShortcut  # noqa: PLC0415 platform
    for way, keys in ((1, ("Ctrl++", "Ctrl+=")), (-1, ("Ctrl+-",)), (0, ("Ctrl+0",))):
        for key in keys:
            QShortcut(QKeySequence(key), native).activated.connect(lambda way=way: size.step(way))
    # A page that loads again starts at 100 %.
    native.webview.loadFinished.connect(lambda _ok: size.again())
    size.again()


class Tray:
    """The icon in the tray, there for as long as the app runs: it opens the window, says what is to be told, a press on
    which calls `pressed`, and holds the menu. Made and called on Qt's thread."""

    def __init__(self, icon: Path, title: str, opened: Callable[[], object], pressed: Callable[[], object]) -> None:
        from qtpy.QtGui import QIcon  # noqa: PLC0415 platform
        from qtpy.QtWidgets import QApplication, QMenu, QSystemTrayIcon  # noqa: PLC0415 platform
        self._picture, self._menu = QIcon(str(icon)), QMenu()
        self._icon = QSystemTrayIcon(self._picture, QApplication.instance())
        self._icon.setToolTip(title)
        self._icon.setContextMenu(self._menu)
        why = QSystemTrayIcon.ActivationReason
        self._icon.activated.connect(lambda how: opened() if how in (why.Trigger, why.DoubleClick) else None)
        self._icon.messageClicked.connect(pressed)
        self._icon.show()

    def offer(self, entries: list[tuple[str, Callable[[], object]]]) -> None:
        self._menu.clear()
        for label, does in entries:
            self._menu.addAction(label).triggered.connect(lambda _checked=False, does=does: does())

    def say(self, title: str, text: str) -> None:
        self._icon.showMessage(title, text, self._picture, SHOWN_MS)

    def drop(self) -> None:
        self._icon.hide()


def tray(icon: Path, title: str, opened: Callable[[], object], pressed: Callable[[], object]) -> Tray | None:
    """On Qt's thread: the icon in the desktop's tray; None while it has none."""
    from qtpy.QtWidgets import QApplication, QSystemTrayIcon  # noqa: PLC0415 platform
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return None
    # The window put away is no longer the last one: the app ends when it is told to.
    QApplication.setQuitOnLastWindowClosed(False)
    return Tray(icon, title, opened, pressed)
