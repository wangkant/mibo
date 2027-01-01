"""Mibo on a Linux desktop: its entry in the applications menu and among what starts at sign-in (desktopentry.py,
autostart.py), read back as the specifications have a desktop read them, and what of Qt's window is the app's
(qtwindow.py), with Qt stood in for. Everything is written under a folder of the test's own."""
from __future__ import annotations

import configparser
import re
import sys
import types
from pathlib import Path

import pytest

from mibo import home as homes
from mibo.store import appfiles
from mibo.window import autostart, desktopentry, qtwindow, shortcut


@pytest.fixture
def home(tmp_path, monkeypatch):
    """The usual home of a Linux user whose applications and start-up entries are under `tmp_path`."""
    monkeypatch.setattr(shortcut, "WINDOWS", False)
    monkeypatch.setattr(autostart, "MACOS", False)
    monkeypatch.setattr(desktopentry, "LINUX", True)
    monkeypatch.setattr(autostart, "_windowed", lambda: True)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    usual = tmp_path / "my mibo $1 100%"
    monkeypatch.setattr(homes, "is_checkout", lambda *path: False)
    monkeypatch.setattr(homes, "default_home", lambda: usual)
    return usual


def _command(path: Path) -> list[str]:
    """Exec as a desktop reads it: the value's own escapes first, then the quoting, then the field codes."""
    read = configparser.RawConfigParser()
    read.optionxform = str
    read.read(path, encoding="utf-8")
    line = read["Desktop Entry"]["Exec"].replace("\\\\", "\\")
    return [re.sub(r"\\(.)", r"\1", part).replace("%%", "%") for part in re.findall(r'"((?:\\.|[^"\\])*)"', line)]


def test_start_at_sign_in_is_an_entry_that_opens_this_home_behind_its_icon(home):
    path = desktopentry.login()
    assert autostart.supported() and autostart.status(home) == "off"
    assert autostart.set_login(home, True) == "" and autostart.status(home) == "on"
    assert _command(path) == [sys.executable, "-m", "mibo", "start", "--home", str(home), "--background"]
    path.write_text("[Desktop Entry]\nExec=other\n", encoding="utf-8")
    assert autostart.status(home) == "other", "another copy's"
    assert autostart.set_login(home, False) == "" and not path.exists() and autostart.status(home) == "off"


@pytest.mark.parametrize("argument", ["plain", "a b", 'say "hi"', "$HOME `id`", "back\\slash", "100%", "50%u"])
def test_no_argument_is_read_as_anything_else(tmp_path, argument):
    path = tmp_path / "x.desktop"
    desktopentry.write(path, ["/usr/bin/python3", argument])
    assert _command(path) == ["/usr/bin/python3", argument]


def test_the_first_start_puts_mibo_in_the_applications_menu_and_a_deleted_entry_stays_away(home):
    entry = desktopentry.menu()
    autostart.first_run(home)
    assert _command(entry) == [sys.executable, "-m", "mibo", "start", "--home", str(home)]
    said = entry.read_text(encoding="utf-8")
    assert "Name=Mibo\n" in said and f"Icon={desktopentry.ICON}\n" in said and desktopentry.ICON.is_file()
    # What a Wayland and an X11 desktop find the window's name and icon by.
    assert entry.name == f"{desktopentry.ID}.desktop" and f"StartupWMClass={desktopentry.NAME}\n" in said
    assert desktopentry.login().is_file(), "and at sign-in, as on the other systems"
    # The environment moved: the entry follows the copy that runs.
    entry.write_text(said.replace(sys.executable, "/gone/python"), encoding="utf-8")
    autostart.first_run(home)
    assert entry.read_text(encoding="utf-8") == said
    entry.unlink()
    desktopentry.login().unlink()
    autostart.first_run(home)
    assert not entry.exists() and not desktopentry.login().exists()
    kept = appfiles.app_settings(home / "runtime" / "desktop")
    assert kept[autostart.LISTED] is True and kept[autostart.CHOSEN] is True


def test_with_no_window_of_its_own_nothing_starts_at_sign_in(home, monkeypatch):
    monkeypatch.setattr(autostart, "_windowed", lambda: False)
    assert autostart.supported() is False
    autostart.first_run(home)
    assert not desktopentry.menu().exists() and not desktopentry.login().exists()


def test_a_relative_folder_in_the_environment_is_not_used(home, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", "config")
    monkeypatch.setattr(desktopentry.Path, "home", lambda: home)
    assert desktopentry.login() == home / ".config" / "autostart" / f"{desktopentry.ID}.desktop"


# -- Qt's window --------------------------------------------------------------------

class Signal:
    def __init__(self) -> None:
        self.told: list = []

    def connect(self, handler) -> None:
        self.told.append(handler)

    def emit(self, *given) -> None:
        for handler in self.told:
            handler(*given)


class Shown:
    """The QMainWindow pywebview makes, as far as its place and size go."""

    def __init__(self, wide: int, high: int) -> None:
        self.box = [0, 0, wide, high]

    width, height = (lambda self: self.box[2]), (lambda self: self.box[3])

    def resize(self, wide: int, high: int) -> None:
        self.box[2:] = [wide, high]

    def move(self, left: int, top: int) -> None:
        self.box[:2] = [left, top]


@pytest.mark.parametrize(("area", "box"), [
    # The commonest laptop's screen under a top bar: the window's title bar and the page's lower edge both stay on it.
    ((0, 32, 1366, 736), [83, 32, 1200, 736 - qtwindow.TITLE_BAR]),
    ((0, 0, 1920, 1080), [360, 110, 1200, 820]), ((1920, 0, 1024, 600), [1920, 0, 1024, 600 - qtwindow.TITLE_BAR])])
def test_the_window_opens_whole_on_its_screen(monkeypatch, area, box):
    place = types.SimpleNamespace(**dict(zip(("x", "y", "width", "height"), (lambda one=one: one for one in area))))
    screen = types.SimpleNamespace(availableGeometry=lambda: place)
    monkeypatch.setitem(sys.modules, "qtpy", types.ModuleType("qtpy"))
    monkeypatch.setitem(sys.modules, "qtpy.QtWidgets", types.SimpleNamespace(
        QApplication=types.SimpleNamespace(primaryScreen=lambda: screen)))
    shown = Shown(1200, 820)
    qtwindow.fit_screen(shown)
    assert shown.box == box


def test_the_page_draws_a_pdf_with_chromiums_own_viewer(monkeypatch):
    # Qt WebEngine loads its PDF viewer only with plugins on, which pywebview leaves off.
    turned = {}
    settings = types.SimpleNamespace(setAttribute=lambda what, on: turned.update({what: on}))
    page = types.SimpleNamespace(settings=lambda: settings)
    named = types.SimpleNamespace(WebAttribute=types.SimpleNamespace(PluginsEnabled="plugins"))
    monkeypatch.setitem(sys.modules, "qtpy", types.ModuleType("qtpy"))
    monkeypatch.setitem(sys.modules, "qtpy.QtWebEngineWidgets", types.SimpleNamespace(QWebEngineSettings=named))
    qtwindow.pdf_viewer(types.SimpleNamespace(webview=types.SimpleNamespace(page=lambda: page)))
    assert turned == {"plugins": True}


@pytest.mark.parametrize(("editable", "selected", "offered"), [
    (True, "", True), (False, "a reply", True), (False, "", False)])
def test_a_right_click_offers_what_text_needs_in_the_apps_words(monkeypatch, editable, selected, offered):
    shown = []

    class Menu:
        def __init__(self, view) -> None:
            self.items: list[str] = []

        setAttribute = lambda self, what: None  # noqa: E731
        addSeparator = lambda self: self.items.append("-")  # noqa: E731
        addAction = lambda self, action: self.items.append(action.text)  # noqa: E731
        popup = lambda self, place: shown.append((self.items, place))  # noqa: E731

    class Action:
        def setText(self, text: str) -> None:
            self.text = text
    qt = types.SimpleNamespace(WidgetAttribute=types.SimpleNamespace(WA_DeleteOnClose=1),
                               ContextMenuPolicy=types.SimpleNamespace(CustomContextMenu="custom"))
    monkeypatch.setitem(sys.modules, "qtpy", types.ModuleType("qtpy"))
    monkeypatch.setitem(sys.modules, "qtpy.QtCore", types.SimpleNamespace(Qt=qt))
    monkeypatch.setitem(sys.modules, "qtpy.QtWidgets", types.SimpleNamespace(QMenu=Menu))
    page = types.SimpleNamespace(WebAction=types.SimpleNamespace(**{name: name for _word, name in filter(None, qtwindow.TEXT)}),
                                 action=lambda what: Action())
    asked = types.SimpleNamespace(isContentEditable=lambda: editable, selectedText=lambda: selected)
    view = types.SimpleNamespace(customContextMenuRequested=Signal(), setContextMenuPolicy=lambda policy: None, page=lambda: page,
                                 lastContextMenuRequest=lambda: asked, mapToGlobal=lambda place: ("on screen", place))
    qtwindow.text_menu(types.SimpleNamespace(webview=view), lambda: {word: word.upper() for word, _name in filter(None, qtwindow.TEXT)})
    view.customContextMenuRequested.emit((3, 4))
    assert shown == ([(["UNDO", "REDO", "-", "CUT", "COPY", "PASTE", "-", "SELECTALL"], ("on screen", (3, 4)))] if offered else [])


def test_ctrl_and_plus_minus_or_0_change_the_size_and_a_page_that_loads_again_keeps_it(monkeypatch):
    pressed, steps = {}, []

    class Shortcut:
        def __init__(self, keys: str, owner) -> None:
            pressed[keys] = self.activated = Signal()
    monkeypatch.setitem(sys.modules, "qtpy", types.ModuleType("qtpy"))
    monkeypatch.setitem(sys.modules, "qtpy.QtGui", types.SimpleNamespace(QKeySequence=str, QShortcut=Shortcut))
    shown = types.SimpleNamespace(webview=types.SimpleNamespace(loadFinished=Signal()))
    size = types.SimpleNamespace(step=steps.append, again=lambda: steps.append("again"))
    qtwindow.size_keys(shown, size)
    for keys in ("Ctrl++", "Ctrl+=", "Ctrl+-", "Ctrl+0"):
        pressed[keys].emit()
    shown.webview.loadFinished.emit(True)
    assert steps == ["again", 1, 1, -1, 0, "again"]


def test_what_is_put_off_is_left_to_qts_own_timer(monkeypatch):
    asked = []
    monkeypatch.setitem(sys.modules, "qtpy", types.ModuleType("qtpy"))
    monkeypatch.setitem(sys.modules, "qtpy.QtCore", types.SimpleNamespace(
        QTimer=types.SimpleNamespace(singleShot=lambda ms, action: asked.append((ms, action)))))
    qtwindow.later(2000, print)
    assert asked == [(2000, print)]


def test_the_window_goes_by_the_entrys_name(monkeypatch):
    named = []
    monkeypatch.setitem(sys.modules, "qtpy", types.ModuleType("qtpy"))
    monkeypatch.setitem(sys.modules, "qtpy.QtCore", types.SimpleNamespace(
        QCoreApplication=types.SimpleNamespace(setApplicationName=named.append)))
    monkeypatch.setitem(sys.modules, "qtpy.QtGui", types.SimpleNamespace(
        QGuiApplication=types.SimpleNamespace(setDesktopFileName=named.append)))
    qtwindow.before_start()
    assert named == [desktopentry.NAME, desktopentry.ID] and re.fullmatch(r"[\w.]+", desktopentry.ID)
