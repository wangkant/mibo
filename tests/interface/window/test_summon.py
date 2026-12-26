"""The keys that bring the pill up over any program, on a Mac the small chat (window/summon.py), with stand-ins for the
system's hot key and a Mac's panel: which keys may be chosen, whose they are, and what is said when they are another
program's. Where the pill comes up and where the focus goes is tests/interface/window/test_pill.py's."""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from mibo.store import appfiles
from mibo.window import app as window
from mibo.window import macchat, native, petchat, summon

ON_WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Windows' own windows")


@pytest.mark.parametrize("text, keys", [
    ("Ctrl+Alt+Space", (("Ctrl", "Alt"), "Space")), ("Shift+Ctrl+M", (("Ctrl", "Shift"), "M")),
    ("Alt+Space", (("Alt",), "Space")), ("Ctrl+F9", (("Ctrl",), "F9")), ("Ctrl+Alt+Shift+7", (("Ctrl", "Alt", "Shift"), "7"))])
def test_keys_that_may_bring_the_chat_up(text, keys) -> None:
    assert summon.parse(text) == keys


@pytest.mark.parametrize("text", ["", "Space", "Shift+Space", "Ctrl+C", "Alt+F", "F9", "Ctrl+Alt", "Ctrl+Ctrl+M", "Win+Alt+M",
                                  "Ctrl+F12", "Ctrl+Alt+É", "ctrl+alt+m"])
def test_keys_every_program_needs_for_itself_are_not_taken(text) -> None:
    with pytest.raises(ValueError, match="summon_invalid"):
        summon.parse(text)


def test_a_mac_has_command_too_and_says_its_own_words(monkeypatch) -> None:
    monkeypatch.setattr(summon, "SYSTEM", macchat)
    assert summon.parse("Cmd+Shift+M") == (("Shift", "Cmd"), "M") and summon.parse("Cmd+F5") == (("Cmd",), "F5")
    for text in ("Cmd+C", "Shift+Space", "Cmd+F12"):
        with pytest.raises(ValueError, match="summon_invalid_mac"):
            summon.parse(text)


class Hot:
    """The system's side: `others` are the keys another program has."""

    def __init__(self, others: dict) -> None:
        self.others, self.held = others, None

    def take(self, held, key) -> str:
        why = self.others.get((held, key), "")
        self.held = self.held if why else (held, key)
        return why

    def drop(self) -> None:
        self.held = None


SPACE, MKEY = (("Ctrl", "Alt"), "Space"), (("Ctrl", "Alt"), "M")


@pytest.fixture
def keys(tmp_path, monkeypatch):
    others: dict = {}
    made = Hot(others)
    monkeypatch.setattr(summon, "SYSTEM", SimpleNamespace(HotKey=lambda window, pressed: made, HELD=native.HELD,
                                                          KEYS=native.KEYS, INVALID=native.INVALID))
    monkeypatch.setattr(summon, "MACOS", False)
    monkeypatch.setattr(summon, "DEFAULT", "Ctrl+Alt+Space")
    owner = SimpleNamespace(storage=tmp_path / "webview", _on_ui=lambda action: action(), _compact=None, _window=None,
                            _pet=object())
    return SimpleNamespace(summon=summon.Summon(owner), others=others, hot=made, desktop=tmp_path)


def test_the_keys_are_the_apps_from_its_start_until_turned_off_and_stay_off(keys) -> None:
    keys.summon.start()
    assert keys.hot.held == SPACE and keys.summon.state() == {"on": True, "keys": "Ctrl+Alt+Space", "why": ""}
    keys.summon.turn(False)
    assert keys.summon.state()["on"] is False and keys.hot.held is None and keys.summon.held == ""
    again = summon.Summon(keys.summon._owner)
    again.start()
    assert keys.hot.held is None


def test_keys_another_program_has_stay_its_own_and_are_taken_once_it_lets_go(keys) -> None:
    keys.others[SPACE] = "taken"
    keys.summon.start()
    assert keys.summon.state() == {"on": True, "keys": "Ctrl+Alt+Space", "why": "taken"} and keys.summon.held == ""
    keys.others.clear()
    assert keys.summon.state()["why"] == "" and keys.hot.held == SPACE


@pytest.mark.parametrize("why", ["taken", "types"])
def test_other_keys_that_cannot_be_had_leave_the_ones_before(keys, why) -> None:
    keys.summon.start()
    keys.others[MKEY] = why
    with pytest.raises(ValueError, match=f"summon_{why}"):
        keys.summon.change("Ctrl+Alt+M")
    assert keys.hot.held == SPACE and keys.summon.state()["keys"] == "Ctrl+Alt+Space"


def test_other_keys_are_kept_and_turned_on_with_the_choice(keys) -> None:
    keys.summon.start()
    keys.summon.turn(False)
    keys.summon.change("Alt+Ctrl+M")
    assert keys.hot.held == MKEY and keys.summon.state() == {"on": True, "keys": "Ctrl+Alt+M", "why": ""}
    assert appfiles.app_settings(keys.desktop)["summon_keys"] == "Ctrl+Alt+M"


def test_keys_this_system_does_not_have_in_a_home_from_another_are_those_to_begin_with(keys) -> None:
    appfiles.save_app_settings(keys.desktop, summon_keys="Shift+Cmd+M")
    keys.summon.start()
    assert keys.summon.state() == {"on": True, "keys": "Ctrl+Alt+Space", "why": ""} and keys.hot.held == SPACE


@pytest.mark.parametrize("on", [True, False])
def test_with_no_pet_the_small_chat_is_made_ready_only_for_the_keys(keys, monkeypatch, on) -> None:
    made = []
    monkeypatch.setattr(petchat, "warm", made.append)
    keys.summon._owner._pet = None
    keys.summon.turn(on)
    keys.summon.start()
    assert bool(made) is on


# ---- The hot key itself, over stand-ins for Windows' calls.

def _windows(monkeypatch, **calls) -> native.HotKey:
    fake = SimpleNamespace(user32=SimpleNamespace(**{
        "GetKeyboardLayoutList": lambda count, found: 1, "MapVirtualKeyExW": lambda *a: 57, "ToUnicodeEx": lambda *a: 0,
        "RegisterHotKey": lambda *a: 1, "GetWindowThreadProcessId": lambda *a: 5, "GetKeyboardLayout": lambda thread: 9,
        "GetAsyncKeyState": lambda key: 0, "VkKeyScanExW": lambda sign, layout: -1, **calls}), foreground=lambda: 70)
    monkeypatch.setitem(sys.modules, "mibo.system.win32", fake)
    import mibo.system
    monkeypatch.setattr(mibo.system, "win32", fake, raising=False)
    monkeypatch.setattr(native, "_subclass", lambda hwnd, ident, heard: heard)
    window = SimpleNamespace(native=SimpleNamespace(Handle=SimpleNamespace(ToInt64=lambda: 7)))
    return native.HotKey(window, lambda front: pressed.append(front))


pressed: list[int] = []


def test_a_hot_key_is_asked_for_once_a_press_and_says_when_another_program_has_it(monkeypatch) -> None:
    asked = []
    hot = _windows(monkeypatch, RegisterHotKey=lambda *a: asked.append(a) or len(asked) == 1)
    assert hot.take(("Ctrl", "Alt"), "Space") == "" and hot.take(("Ctrl", "Alt"), "Space") == "taken"
    # MOD_CONTROL, MOD_ALT and MOD_NOREPEAT.
    assert asked[0] == (7, native._KEYS_ID, 0x4003, 0x20)


@pytest.mark.parametrize("held, wrote, count, why", [
    (("Ctrl", "Alt"), "_", 1, "types"), (("Ctrl", "Alt"), "\u00a0", 1, "types"), (("Ctrl", "Alt"), "", -1, "types"),
    # Most keyboards write a space with Ctrl and the space bar too, and programs take those keys all the same.
    (("Ctrl", "Alt"), " ", 1, "types"), (("Ctrl",), " ", 1, ""), (("Ctrl", "Alt"), "\x0d", 1, "")])
def test_keys_that_write_a_character_on_their_keyboard_are_not_taken(monkeypatch, held, wrote, count, why) -> None:
    def written(key, scan, down, out, size, flags, layout) -> int:
        assert (down[0x11], down[0x12], down[0x10]) == (0x80, 0x80 if "Alt" in held else 0, 0) and flags == 4
        out.value = wrote
        return count

    assert _windows(monkeypatch, ToUnicodeEx=written).take(held, "Space") == why


@pytest.mark.parametrize("altgr, right_down, heard", [(True, True, False), (True, False, True), (False, True, True)])
def test_altgr_held_on_from_the_character_before_brings_nothing_up(monkeypatch, altgr, right_down, heard) -> None:
    pressed.clear()
    hot = _windows(monkeypatch, GetAsyncKeyState=lambda key: -0x8000 if right_down else 0,
                   VkKeyScanExW=lambda sign, layout: 0x0600 | 81 if altgr and sign == "@" else -1)
    hot._watch(native._WM_HOTKEY, native._KEYS_ID, 0)
    hot._watch(native._WM_HOTKEY, native._KEYS_ID + 1, 0)
    assert pressed == ([70] if heard else [])


def test_the_app_window_has_keys_only_where_the_system_gives_some(tmp_path, monkeypatch) -> None:
    for supported in (True, False):
        monkeypatch.setattr(summon, "supported", lambda supported=supported: supported)
        assert bool(window.AppWindow("http://127.0.0.1:1/", storage=tmp_path / "webview").summon) is supported


# ---- On a Mac, over stand-ins for Carbon and the panel.

@pytest.mark.parametrize("held, key, theirs, status, why", [
    (("Ctrl", "Shift"), "Space", [], 0, ""), (("Alt", "Shift"), "Space", [], 0, "types"), (("Alt", "Shift"), "M", [], 0, "types"),
    (("Alt",), "F5", [], 0, ""), (("Ctrl", "Shift"), "Space", [], -9878, "taken"),
    (("Cmd",), "Space", [(49, 0x100, True)], 0, "taken"), (("Cmd",), "Space", [(49, 0x100, False)], 0, ""),
    # macOS names the kind of a function's key among the keys held with it.
    (("Ctrl",), "F2", [(120, 0x21000, True)], 0, "taken")])
def test_on_a_mac_the_keys_macos_or_another_program_has_stay_theirs(monkeypatch, held, key, theirs, status, why) -> None:
    carbon = SimpleNamespace(GetApplicationEventTarget=lambda: 1, InstallEventHandler=lambda *a: 0,
                             RegisterEventHotKey=lambda *a: status)
    monkeypatch.setattr(macchat, "_carbon", lambda: carbon)
    monkeypatch.setattr(macchat, "_code", lambda name: macchat._CODES.get(name, 46))
    monkeypatch.setattr(macchat, "systems", lambda: [
        {"kHISymbolicHotKeyCode": code, "kHISymbolicHotKeyModifiers": flags, "kHISymbolicHotKeyEnabled": on}
        for code, flags, on in theirs])
    assert macchat.HotKey(None, lambda front: None).take(held, key) == why


def test_on_a_mac_the_keys_bring_the_panel_up_and_put_it_away_unless_its_file_picker_waits(monkeypatch, tmp_path) -> None:
    log: list = []
    monkeypatch.setattr(macchat, "wait", lambda action: action())
    monkeypatch.setattr(macchat.Panel, "_place", lambda panel: log.append("place"))
    chat = macchat.Panel(window.AppWindow("http://127.0.0.1:1/#token=t", storage=tmp_path))
    assert chat.address.startswith("http://127.0.0.1:1/compact#token=t&press=") and chat.origin == "http://127.0.0.1:1/"
    chat.panel = SimpleNamespace(orderOut_=lambda sender: log.append("out"))
    chat.window = SimpleNamespace(evaluate_js=log.append)
    chat.press(0)
    assert log == ["place", "window.paCompact && paCompact.shown(true)"] and chat.out
    chat.asking = True
    chat.press(0)
    assert chat.out
    chat.asking = False
    # The picker brought the app itself to the front: the program before it is put there again.
    chat.before = SimpleNamespace(activateWithOptions_=log.append)
    chat.press(0)
    assert log[-2:] == ["out", 0] and not chat.out and chat.before is None
