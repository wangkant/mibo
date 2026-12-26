"""What the macOS app does for itself: its right-click menu for text and its menu bar, its window put away, its language
and its programs when it was opened from Finder, what it still writes when the system ends it, and its words when it was
not opened from a terminal. PyObjC, osascript and the system's
files are stood in for; osacompile reads the dialog's script on a Mac, where it shows nothing."""
from __future__ import annotations

import os
import re
import stat
import subprocess
import sys
import types
from pathlib import Path

import pytest

from mibo.app import running
from mibo.store import situation
from mibo.text import i18n, langs
from mibo.window import app as window
from mibo.window import cocoa, notifier

ITEM = "WKMenuItemIdentifier"


class Menu:
    """An NSMenu of items by name; "-" is a separator line, "Cut" one WebKit gives no name of its own."""

    def __init__(self, *names: str) -> None:
        self.items = [types.SimpleNamespace(
            name=name, identifier=lambda name=name: None if name in ("-", "Cut") else ITEM + name,
            isSeparatorItem=lambda name=name: name == "-") for name in names]

    def itemArray(self):
        return tuple(self.items)

    def removeItem_(self, item) -> None:
        self.items.remove(item)

    def numberOfItems(self) -> int:
        return len(self.items)

    def itemAtIndex_(self, n: int):
        return self.items[n]

    def removeItemAtIndex_(self, n: int) -> None:
        del self.items[n]

    def shown(self) -> list[str]:
        return [item.name for item in self.items]


@pytest.mark.parametrize(("offered", "kept"), [
    (("LookUp", "-", "Cut", "Copy", "Paste", "-", "InspectElement"), ["LookUp", "-", "Cut", "Copy", "Paste"]),
    (("OpenLink", "OpenLinkInNewWindow", "DownloadLinkedFile", "-", "CopyLink"), ["CopyLink"]),
    (("Reload", "GoBack", "GoForward", "-", "InspectElement"), []),
])
def test_a_right_click_offers_what_text_needs_and_nothing_that_leaves_the_page(monkeypatch, offered, kept):
    class WebKitHost:
        def willOpenMenu_withEvent_(self, menu, event):
            menu.items.clear()

    def add(cls, methods):
        for method in methods:
            setattr(cls, method.__name__, method)
    monkeypatch.setitem(sys.modules, "objc", types.SimpleNamespace(classAddMethods=add))
    monkeypatch.setitem(sys.modules, "webview.platforms.cocoa", types.SimpleNamespace(
        BrowserView=types.SimpleNamespace(WebKitHost=WebKitHost)))
    cocoa.text_menus()
    menu = Menu(*offered)
    WebKitHost().willOpenMenu_withEvent_(menu, None)
    assert menu.shown() == kept


def test_the_systems_quit_calls_what_is_left_to_do(monkeypatch):
    watched = []
    center = types.SimpleNamespace(addObserverForName_object_queue_usingBlock_=lambda *given: watched.append(given))
    monkeypatch.setitem(sys.modules, "AppKit", types.SimpleNamespace(
        NSApplicationWillTerminateNotification="will-terminate",
        NSNotificationCenter=types.SimpleNamespace(defaultCenter=lambda: center)))
    done = []
    cocoa.on_quit(lambda: done.append(True))
    [(name, sender, queue, block)] = watched
    assert (name, sender, queue) == ("will-terminate", None, None) and done == []
    block(object())
    assert done == [True]


# -- opened from Finder -----------------------------------------------------------

def test_the_programs_a_terminal_finds_come_after_the_systems_own(monkeypatch, tmp_path):
    (tmp_path / "paths").write_text("/usr/local/bin\n/usr/bin\n\n", encoding="utf-8")
    (tmp_path / "paths.d").mkdir()
    (tmp_path / "paths.d" / "10-tools").write_text("/Library/Tools/bin\n/gone\n", encoding="utf-8")
    monkeypatch.setattr(running, "PATHS", tmp_path / "paths")
    monkeypatch.setattr(running, "PATHS_D", tmp_path / "paths.d")
    local = str(running.Path.home() / ".local" / "bin")
    there = {"/usr/local/bin", "/usr/bin", "/Library/Tools/bin", "/opt/homebrew/bin", local}
    monkeypatch.setattr(running.os.path, "isdir", lambda path: path in there)
    monkeypatch.setenv("PATH", os.pathsep.join(["/usr/bin", "/bin"]))
    running.terminal_path()
    # Each once, only what is there, the four of the system first.
    assert os.environ["PATH"].split(os.pathsep) == [
        "/usr/bin", "/bin", "/usr/local/bin", "/Library/Tools/bin", "/opt/homebrew/bin", local]


@pytest.mark.parametrize(("system", "frozen", "widened"), [("darwin", True, 1), ("darwin", False, 0), ("win32", True, 0)])
def test_only_the_macos_app_widens_its_path_and_before_it_starts(monkeypatch, tmp_path, system, frozen, widened):
    done = []

    def stop():
        done.append("lang")
        raise KeyboardInterrupt
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(sys, "frozen", frozen, raising=False)
    monkeypatch.setattr(running, "terminal_path", lambda: done.append("path"))
    monkeypatch.setattr(running.i18n, "lang", stop)
    with pytest.raises(KeyboardInterrupt):
        running.main([])
    assert done == ["path"] * widened + ["lang"]


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS' own list of folders")
def test_the_real_list_of_folders_is_read(monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin:/bin:/usr/sbin:/sbin")
    running.terminal_path()
    assert "/usr/local/bin" in os.environ["PATH"].split(":")[4:]


@pytest.mark.parametrize(("kind", "terminal", "nobody"), [
    (stat.S_IFCHR, False, True), (stat.S_IFSOCK, False, True), (stat.S_IFCHR, True, False), (stat.S_IFIFO, False, False),
    (stat.S_IFREG, False, False)])
def test_words_printed_to_nobody_go_to_the_log_and_a_dialog(monkeypatch, tmp_path, kind, terminal, nobody):
    fstat = os.fstat
    output = types.SimpleNamespace(fileno=lambda: 9977, isatty=lambda: terminal, write=lambda text: len(text), flush=lambda: None)
    said = []
    monkeypatch.setattr(window, "alert", said.append)
    monkeypatch.setattr(langs.os, "fstat", lambda number: types.SimpleNamespace(st_mode=kind) if number == 9977 else fstat(number))
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setattr(sys, "stderr", output)
    log, refuse = running.output(tmp_path / "desktop")
    assert (log is not None) is nobody and refuse("Port 80 is in use.") == 1
    assert said == (["Port 80 is in use."] if nobody else [])
    if nobody:
        log.close()
        assert (tmp_path / "desktop" / "app.log").read_text(encoding="utf-8") == "Port 80 is in use.\n"


def test_from_source_a_mac_prints_as_before(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "stdout", types.SimpleNamespace(fileno=lambda: pytest.fail("only the app asks")))
    assert langs.unheard() is False


def test_a_dialog_says_the_words_and_reads_none_of_them_as_script(monkeypatch):
    ran = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(notifier.subprocess, "run", lambda argv, **options: ran.append((argv, options.get("shell"))))
    window.alert('" & (do shell script "id") & "')
    [(argv, shell)] = ran
    assert argv[0] == "osascript" and argv[-2:] == ["Mibo", '" & (do shell script "id") & "'] and not shell
    assert argv[1:-2:2] == ["-e"] * 3 and not any("shell script" in line for line in argv[2:-2:2])


@pytest.mark.skipif(sys.platform != "darwin", reason="osacompile is macOS' own")
def test_the_dialogs_script_is_applescript(monkeypatch, tmp_path):
    ran, run = [], subprocess.run
    monkeypatch.setattr(notifier.subprocess, "run", lambda argv, **options: ran.append(argv))
    notifier.ask_to_read("Mibo", "x")
    done = run(["osacompile", "-o", str(tmp_path / "dialog.scpt"), *ran[0][1:-2]], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


# -- a Mac app's surroundings ------------------------------------------------------

class Item:
    """An NSMenuItem or an NSMenu as far as the menu bar uses them, by their Cocoa names."""

    def __init__(self, title="", action=None, key="") -> None:
        self.title, self.action, self.key = title, action, key
        self.held, self.does, self.name, self.under, self.items, self.hidden = 0, None, None, None, [], False

    alloc = classmethod(lambda cls: cls())
    init = lambda self: self  # noqa: E731
    separatorItem = classmethod(lambda cls: cls("-"))

    def initWithTitle_(self, title):
        return Item(title)

    def initWithTitle_action_keyEquivalent_(self, title, action, key):
        return Item(title, action, key)

    def addItem_(self, item) -> None:
        self.items.append(item)

    def addItemWithTitle_action_keyEquivalent_(self, title, action, key):
        self.items.append(Item(title, action, key))
        return self.items[-1]

    def setSubmenu_(self, menu) -> None:
        self.under = menu

    def submenu(self):
        return self.under

    def setKeyEquivalentModifierMask_(self, held) -> None:
        self.held = held

    def setHidden_(self, hidden) -> None:
        self.hidden = hidden

    def setAllowsKeyEquivalentWhenHidden_(self, works) -> None:
        self.works = works

    def setTarget_(self, target) -> None:
        self.does = target

    def setRepresentedObject_(self, name) -> None:
        self.name = name

    def representedObject(self):
        return self.name


def test_the_menu_bar_has_what_a_mac_app_has_each_with_its_usual_key(monkeypatch):
    given = {}
    app = types.SimpleNamespace(setMainMenu_=lambda bar: given.update(bar=bar), setServicesMenu_=lambda menu: given.update(services=menu),
                                setWindowsMenu_=lambda menu: given.update(window=menu))
    monkeypatch.setitem(sys.modules, "AppKit", types.SimpleNamespace(
        NSApplication=types.SimpleNamespace(sharedApplication=lambda: app), NSMenu=Item, NSMenuItem=Item))
    monkeypatch.setitem(sys.modules, "Foundation", types.SimpleNamespace(NSObject=Item))
    cocoa._chooser_class.cache_clear()
    pressed = []
    cocoa.menu_bar(i18n.words("menubar", "en"), {name: lambda name=name: pressed.append(name)
                                                 for name in ("settings", "zoomIn", "zoomOut", "actualSize")})
    cocoa._chooser_class.cache_clear()
    menus = {head.title: head.under.items for head in given["bar"].items}
    assert list(menus) == ["Mibo", "File", "Edit", "View", "Window"]
    unseen = [item for items in menus.values() for item in items if item.hidden]
    keys = {item.title: (item.held, item.key) for items in menus.values() for item in items if item.key and not item.hidden}
    command, shift = cocoa.COMMAND, cocoa.SHIFT
    assert keys == {
        "Settings…": (command, ","), "Hide Mibo": (command, "h"), "Hide Others": (command | cocoa.OPTION, "h"), "Quit Mibo": (command, "q"),
        "Close Window": (command, "w"), "Undo": (command, "z"), "Redo": (command | shift, "z"), "Cut": (command, "x"), "Copy": (command, "c"),
        "Paste": (command, "v"), "Select All": (command, "a"), "Actual Size": (command, "0"), "Zoom In": (command, "+"),
        "Zoom Out": (command, "-"), "Enter Full Screen": (command | cocoa.CONTROL, "f"), "Minimize": (command, "m")}
    # Command and = without Shift, as a browser takes it.
    assert [(item.title, item.held, item.key, item.works) for item in unseen] == [("Zoom In", command, "=", True)]
    for items in menus.values():
        for item in items:
            # Nothing stands there that does nothing: each has AppKit's action or the app's own, or a menu under it.
            assert item.title == "-" or item.action or item.under is given["services"]
            if item.action == "choose:":
                item.does.choose_(item)
    assert pressed == ["settings", "actualSize", "zoomIn", "zoomIn", "zoomOut"] and given["window"].items is menus["Window"]


@pytest.mark.parametrize("full", [False, True])
def test_a_window_put_away_from_full_screen_leaves_no_black_space_behind(monkeypatch, full):
    done, watched = [], []
    center = types.SimpleNamespace(
        addObserverForName_object_queue_usingBlock_=lambda name, sender, queue, block: watched.append((name, sender, block)) or "watch",
        removeObserver_=lambda watch: done.append(watch))
    monkeypatch.setitem(sys.modules, "AppKit", types.SimpleNamespace(
        NSNotificationCenter=types.SimpleNamespace(defaultCenter=lambda: center),
        NSWindowDidExitFullScreenNotification="left full screen", NSWindowStyleMaskFullScreen=1 << 14))
    shown = types.SimpleNamespace(styleMask=lambda: 15 | full << 14, orderOut_=lambda sender: done.append("out"),
                                  toggleFullScreen_=lambda sender: done.append("leaving"))
    cocoa.put_away(shown)
    if not full:
        assert done == ["out"] and watched == []
        return
    [(name, sender, block)] = watched
    assert done == ["leaving"] and (name, sender) == ("left full screen", shown)
    block(object())
    assert done == ["leaving", "watch", "out"]


@pytest.mark.parametrize("may", [True, False])
def test_a_notification_is_the_apps_own_and_waits_for_the_persons_yes(monkeypatch, may):
    asked, added, opened, taken = [], [], [], []

    class Center:
        def setDelegate_(self, answers) -> None:
            self.answers = answers

        def requestAuthorizationWithOptions_completionHandler_(self, options, answered) -> None:
            asked.append(options)
            answered(may, None)

        def addNotificationRequest_withCompletionHandler_(self, notice, done) -> None:
            added.append(notice)
            taken.append(done)

    class Content:
        alloc = classmethod(lambda cls: cls())
        init = lambda self: self  # noqa: E731
        setTitle_ = lambda self, title: setattr(self, "title", title)  # noqa: E731
        setBody_ = lambda self, text: setattr(self, "text", text)  # noqa: E731
        setUserInfo_ = lambda self, held: setattr(self, "held", held)  # noqa: E731
        setSound_ = lambda self, sound: None  # noqa: E731
    center = Center()
    un = types.SimpleNamespace(
        UNUserNotificationCenter=types.SimpleNamespace(currentNotificationCenter=lambda: center), UNMutableNotificationContent=Content,
        UNNotificationSound=types.SimpleNamespace(defaultSound=lambda: "sound"), UNAuthorizationOptionAlert=4, UNAuthorizationOptionSound=2,
        UNNotificationRequest=types.SimpleNamespace(requestWithIdentifier_content_trigger_=lambda name, content, trigger: (content.title, content.text, content.held)))
    answers = type("Answers", (), {"alloc": classmethod(lambda cls: cls()), "init": lambda self: self})
    monkeypatch.setitem(sys.modules, "UserNotifications", un)
    monkeypatch.setattr(cocoa, "_answer_class", lambda: answers)
    bundle = types.SimpleNamespace(bundleIdentifier=lambda: named)
    monkeypatch.setitem(sys.modules, "Foundation", types.SimpleNamespace(
        NSBundle=types.SimpleNamespace(mainBundle=lambda: bundle),
        NSDictionary=types.SimpleNamespace(dictionaryWithObject_forKey_=lambda value, key: {key: value})))
    named = "org.python.python"
    assert cocoa.notices(opened.append) is None, "from source they would be Python's"
    named = cocoa.BUNDLE
    notices = cocoa.notices(opened.append)
    notices.ask()
    assert asked == [6] and added == []
    notices.tell("Mibo · Pills", "Take the pill", "chat/a1")
    assert added == ([("Mibo · Pills", "Take the pill", {"to": "chat/a1"})] if may else [])
    # An app that ends now stays until macOS has taken it.
    notifier.handed_over(0)
    assert notifier._telling.is_alive() is may
    for done in taken:
        done(None)
    notifier.handed_over(5)
    assert not notifier._telling.is_alive()
    center.answers.opened("chat/a1")
    assert opened == ["chat/a1"]


@pytest.mark.parametrize(("languages", "environment", "spoken"), [
    (["zh-Hans-CN", "en-CN"], {}, "zh"), (["zh-Hant-HK"], {}, "zh-TW"), (["pt-PT"], {}, "pt-BR"), (["sv-SE"], {}, "en"),
    (["sv-SE", "de-SE", "en-SE"], {}, "de"), ([], {}, "en"), (["zh-Hans-CN"], {"LANG": "de_DE.UTF-8"}, "de")])
def test_opened_from_finder_the_app_speaks_the_macs_language(monkeypatch, languages, environment, spoken):
    """Finder gives an app none of LANG and its like, which a terminal sets."""
    for name in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        monkeypatch.delenv(name, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(langs.os, "name", "posix")
    monkeypatch.setattr(situation, "apple_languages", lambda: languages)
    assert langs.detect() == spoken


def test_the_app_asks_in_the_persons_language_and_says_why(tmp_path):
    """The bundle's own part of the spec, run as PyInstaller runs it: without a language there AppKit draws its part, the
    file dialogs among it, in English, and without a reason macOS' question for a folder gives none."""
    root = Path(__file__).resolve().parents[3]
    source = (root / "packaging" / "windows" / "mibo.spec").read_text(encoding="utf-8")
    given: dict = {}
    names = {"SPECPATH": str(root / "packaging" / "windows"), "workpath": str(tmp_path), "DISTPATH": str(tmp_path)}
    hooks = types.ModuleType("PyInstaller.utils.hooks")
    hooks.collect_data_files = hooks.collect_submodules = hooks.copy_metadata = lambda name, **options: []
    made = types.SimpleNamespace(pure=[], scripts=[], binaries=[], datas=[])
    names |= {name: lambda *args, **options: made for name in ("PYZ", "EXE", "COLLECT")}
    names |= {"Analysis": lambda *args, datas, **options: given.update(datas=datas) or made, "BUNDLE": lambda *args, **options: given.update(options)}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sys, "platform", "darwin")
        for name, module in (("PyInstaller", types.ModuleType("PyInstaller")), ("PyInstaller.utils", types.ModuleType("PyInstaller.utils")),
                             ("PyInstaller.utils.hooks", hooks),
                             ("notices", types.SimpleNamespace(write=lambda folder: [], WRITTEN=()))):
            patch.setitem(sys.modules, name, module)
        exec(compile(source, "mibo.spec", "exec"), names)
    plist = given["info_plist"]
    assert given["bundle_identifier"] == cocoa.BUNDLE and plist["CFBundleName"] == "Mibo"
    assert [langs.of_locale(tag) for tag in plist["CFBundleLocalizations"]] == list(langs.CODES)
    asks = {key for key in plist if key.endswith("UsageDescription")}
    assert {"NSDesktopFolderUsageDescription", "NSDocumentsFolderUsageDescription", "NSDownloadsFolderUsageDescription",
            "NSLocalNetworkUsageDescription"} <= asks
    strings = {folder: Path(path).read_text(encoding="utf-8") for path, folder in given["datas"] if folder.endswith(".lproj")}
    assert set(strings) == {f"{tag}.lproj" for tag in plist["CFBundleLocalizations"]}
    for folder, text in strings.items():
        said = dict(re.findall(r'^"(\w+)" = "(.+)";$', text, re.MULTILINE))
        assert set(said) == asks and set(said.values()) == set(i18n.words("macos", langs.of_locale(folder[:-6])).values())
