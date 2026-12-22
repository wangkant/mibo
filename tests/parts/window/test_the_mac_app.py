"""What the macOS app does for itself: its right-click menu for text, what it still writes when the system ends it, the
programs a terminal would find, and its words when it was not opened from a terminal. PyObjC, osascript and the system's
files are stood in for; osacompile reads the dialog's script on a Mac, where it shows nothing."""
from __future__ import annotations

import os
import stat
import subprocess
import sys
import types

import pytest

from mibo.app import running
from mibo.text import langs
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
