"""Key names as a model writes them, read the way dsh's ResolveKey reads them (data/keys.json): without case, with the
common aliases, F1 to F24, the keypad and any single character. One canonical spelling comes out, which the gates judge
and the Windows layer turns into virtual keys; the shortcuts that act on the system rather than the program are refused."""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path


class Unknown(ValueError):
    """A key this layer will not press; its text goes back to the loop as is."""


@functools.cache
def table() -> dict:
    return json.loads((Path(__file__).resolve().parents[1] / "data" / "keys.json").read_text(encoding="utf-8"))


@functools.cache
def _names() -> dict[str, str]:
    """Every accepted spelling, folded, to its canonical name."""
    t = table()
    return {spelling: name for group in ("modifiers", "keys") for name, key in t[group].items()
            for spelling in (_fold(name), *key["aliases"])}


def _fold(part: str) -> str:
    return re.sub(r"[\s_-]", "", part.lower())


def _one(part: str) -> str:
    if part == " ":
        return "Space"
    part = part.strip()
    if len(part) == 1:
        if part < " ":
            raise Unknown(f"[failed] no key {part!r}")
        return part.upper() if part.isascii() and part.isalpha() else part
    t, folded = table(), _fold(part)
    if folded in t["character_names"]:
        return t["character_names"][folded]
    if folded in t["windows_key"]:
        raise Unknown(f"[refused] {part!r}: only Ctrl, Shift and Alt go with a key (never the Windows key)")
    if folded == "fn":
        # dsh's wording.
        raise Unknown("[refused] Fn is typically handled by keyboard firmware rather than exposed as a distinct key in the "
                      "Windows input layer")
    prefix = next((p for p in t["keypad_prefixes"] if folded.startswith(p) and len(folded) > len(p)), "")
    if prefix and folded[len(prefix):] == "enter":
        return t["keypad_enter"]
    name = _names().get(folded) or (_names().get("numpad" + folded[len(prefix):]) if prefix else None)
    if name is None:
        raise Unknown(f"[failed] no key {part!r}; keys: {', '.join(n for n in t['keys'] if not n[-1].isdigit())}, "
                      "F1 to F24, Numpad0 to Numpad9, and any single character, with Ctrl, Shift and Alt; text goes in by type")
    return name


def parse(keys: str) -> list[str]:
    """The canonical names of "ctrl+shift+s": the modifiers in one order, then the key."""
    keys = str(keys)
    if not keys.strip() and keys != " ":
        raise Unknown("[failed] no key given")
    *held, last = (_one(p) for p in re.split(r"\+(?=.)", keys))
    modifiers = list(table()["modifiers"])
    if last in modifiers:
        raise Unknown(f"[failed] {keys!r} names no key besides Ctrl, Shift and Alt")
    if any(m not in modifiers for m in held):
        raise Unknown(f"[refused] {keys!r}: only Ctrl, Shift and Alt go with a key (never the Windows key)")
    held = sorted(set(held), key=modifiers.index)
    if any(set(combo[:-1]) <= set(held) and last == combo[-1] for combo in table()["system"]):
        raise Unknown(f"[refused] {keys!r} acts on the system or switches or closes programs; it is never sent")
    return [*held, last]


def name(keys: str) -> str:
    """The canonical spelling: "Ctrl+Shift+S", "Enter", "Ctrl++"."""
    return "+".join(parse(keys))


def vk(name_: str) -> int | None:
    """The virtual key of a canonical name, None for a character (its key depends on the keyboard layout)."""
    t = table()
    key = t["modifiers"].get(name_) or t["keys"].get(name_)
    return int(key["vk"], 16) if key else None


def extended() -> set[int]:
    return {int(key["vk"], 16) for key in table()["keys"].values() if key.get("extended")}
