"""Key names as a model writes them (system/keynames.py, after dsh's ResolveKey): without case, with the common aliases,
F1 to F24, the keypad and any single character, in one spelling the gates judge; the system's shortcuts and the Windows
key are never sent."""
from __future__ import annotations

import pytest

from mibo.see import ask
from mibo.system import keynames


@pytest.mark.parametrize(("written", "name"), [
    ("enter", "Enter"), ("RETURN", "Enter"), ("Esc", "Escape"), ("escape", "Escape"), ("del", "Delete"),
    ("ForwardDelete", "Delete"), ("Ins", "Insert"), ("pgup", "PageUp"), ("Page Down", "PageDown"), ("down", "ArrowDown"),
    ("arrow_up", "ArrowUp"), ("Left", "ArrowLeft"), ("space", "Space"), (" ", "Space"), ("f1", "F1"), ("F12", "F12"),
    ("F24", "F24"), ("kp_1", "Numpad1"), ("numpad9", "Numpad9"), ("Keypad_Add", "NumpadAdd"), ("kp_plus", "NumpadAdd"),
    ("kp_minus", "NumpadSubtract"), ("kp_period", "NumpadDecimal"), ("kp_divide", "NumpadDivide"), ("kp_enter", "Enter"),
    ("a", "A"), ("=", "="), ("ä", "ä"), ("plus", "+"),
    ("control+shift+s", "Ctrl+Shift+S"), ("Shift+Ctrl+Enter", "Ctrl+Shift+Enter"), ("Meta+a", "Ctrl+A"),
    ("Ctrl++", "Ctrl++"), ("ctrl+plus", "Ctrl++"), ("Ctrl+=", "Ctrl+="), ("Ctrl+-", "Ctrl+-"), ("alt+f", "Alt+F"),
    ("Ctrl+Ctrl+A", "Ctrl+A"),
])
def test_a_key_is_read_without_case_by_its_common_names(written, name):
    assert keynames.name(written) == name
    assert keynames.name(name) == name


@pytest.mark.parametrize(("written", "said"), [
    ("Win+R", "[refused]"), ("cmd+q", "[refused]"), ("Windows", "[refused]"), ("Alt+Tab", "[refused]"),
    ("alt+esc", "[refused]"), ("Ctrl+Shift+Esc", "[refused]"), ("ctrl+alt+del", "[refused]"), ("Alt+F4", "[refused]"),
    ("PrintScreen", "[refused]"), ("fn+f1", "[refused]"), ("A+B", "[refused]"), ("", "[failed] no key given"),
    ("Ctrl", "[failed]"), ("F25", "[failed] no key"), ("Hyper", "[failed] no key"), ("\t", "[failed] no key"),
])
def test_the_systems_shortcuts_the_windows_key_and_unknown_names_are_never_sent(written, said):
    with pytest.raises(keynames.Unknown) as e:
        keynames.name(written)
    assert str(e.value).startswith(said), str(e.value)


def test_every_key_has_its_virtual_key_and_a_character_none():
    names = keynames.table()["keys"]
    assert all(isinstance(keynames.vk(name), int) for name in names)
    assert keynames.vk("F24") == 0x87 and keynames.vk("Numpad1") == 0x61 and keynames.vk("=") is None
    assert {keynames.vk(n) for n in ("Delete", "ArrowDown", "NumpadDivide", "Apps")} <= keynames.extended()
    assert keynames.vk("Enter") not in keynames.extended()


def test_an_answer_by_sight_may_name_a_key_as_models_write_it():
    def key(written):
        return ask._fields({"key": written}, "key")["key"]
    assert (key("enter"), key("ctrl+shift+tab"), key("kp_enter"), key("Ctrl+=")) == ("Enter", "Ctrl+Shift+Tab", "Enter", "Ctrl+=")
    for written in ("Alt+Tab", "Win+D", "Hyper", 3):
        with pytest.raises(ValueError):
            key(written)
