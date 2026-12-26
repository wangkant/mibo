"""The interface's words in the person's language: `locales/<code>.json` in i18next's JSON layout (plurals as
`key_one`, `key_other`..., `key_zero` for none, `{name}` for a value), the same files the page reads. A missing word
falls back to English, then to its key."""
from __future__ import annotations

import functools
import json
import os
import re
import sys

from mibo.home import PACKAGE_DIR, find_home
from mibo.text.chatlangs import CODES

LOCALES = PACKAGE_DIR / "locales"
_SLOT = re.compile(r"\{(\w+)\}")
# Windows' Lixeira is feminine and the Mac's Lixo masculine: the article before it goes with it.
_MASCULINE = {"a": "o", "A": "O", "à": "ao", "na": "no", "da": "do"}
_O_LIXO = re.compile(r"\b(a|A|à|na|da)( Lixo\b)")


# The system whose name for the Recycle Bin the words use: Windows', as the catalogs are written, until the app
# starts (`speak_here`).
_system = "win32"


def speak_here() -> None:
    """From here on the interface calls the Recycle Bin what this system calls it (each catalog's steps.bin)."""
    global _system
    _system = sys.platform if sys.platform in ("win32", "darwin") else "linux"


def bin_name(lang: str = "en") -> str:
    """The Recycle Bin by the name the interface uses for it."""
    return t(f"steps.bin.{_system}", lang)


def read_catalog(lang: str) -> dict:
    """`lang`'s catalog as its file holds it now, with this system's name for the Recycle Bin; `catalog` keeps the
    first read."""
    path = LOCALES / f"{lang}.json"
    if lang not in CODES or not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    tree = json.loads(text)
    named = tree["steps"]["bin"] if _system != "win32" else {}
    if not named or named[_system] == named["win32"]:
        return tree
    text = re.sub(re.escape(named["win32"]), named[_system], text, flags=re.IGNORECASE)
    return json.loads(_O_LIXO.sub(lambda m: _MASCULINE[m[1]] + m[2], text) if lang == "pt-BR" else text)


@functools.cache
def _kept(lang: str, system: str) -> dict:
    return read_catalog(lang)


def catalog(lang: str) -> dict:
    return _kept(lang, _system)


def plural(lang: str, count: float) -> str:
    """The CLDR cardinal form of `count` in `lang`, as Intl.PluralRules gives it on the page."""
    whole = float(count).is_integer()
    n = int(count) if whole else 0
    if lang in ("zh", "zh-TW", "ja", "ko"):
        return "other"
    if lang == "ru":
        if not whole:
            return "other"
        if n % 10 == 1 and n % 100 != 11:
            return "one"
        if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
            return "few"
        return "many"
    if lang in ("fr", "pt-BR"):
        if int(abs(count)) in (0, 1):
            return "one"
    elif whole and n == 1:
        return "one"
    if lang in ("es", "fr", "pt-BR") and whole and n and n % 1_000_000 == 0:
        return "many"
    return "other"


def _find(tree, key: str):
    for part in key.split("."):
        tree = tree.get(part) if isinstance(tree, dict) else None
    return tree


def _pick(lang: str, key: str, count) -> object:
    tree = catalog(lang)
    if isinstance(count, (int, float)) and not isinstance(count, bool):
        for form in (["zero"] if count == 0 else []) + [plural(lang, count), "other"]:
            found = _find(tree, f"{key}_{form}")
            if isinstance(found, str):
                return found
    return _find(tree, key)


def t(key: str, lang: str, **values) -> str:
    """`key` ("namespace.key") in `lang` with its slots filled; `count` picks the plural form."""
    found = _pick(lang, key, values.get("count"))
    if not isinstance(found, str):
        found = _pick("en", key, values.get("count"))
    if not isinstance(found, str):
        return key
    return filled(found, **values)


def filled(text: str, /, **values) -> str:
    """`text` with its {slots} filled as `t` fills them; a slot with no value stays as it is."""
    return _SLOT.sub(lambda m: str(values[m[1]]) if m[1] in values else m[0], text)


def words(ns: str, lang: str) -> dict:
    """A namespace's words as one tree, the language's over English's."""
    def overlay(base, over):
        if isinstance(base, dict) and isinstance(over, dict):
            return {key: overlay(base.get(key), over[key]) if key in base else over[key] for key in over} | {
                key: value for key, value in base.items() if key not in over}
        return base if over is None else over
    return overlay(catalog("en").get(ns, {}), catalog(lang).get(ns))


def lang(values: dict | None = None) -> str:
    """The interface's language: UI_LANG, else the character's (AGENT_LANG), else the system's. `values` are the
    home's settings; without them this process's environment over the home's settings, as a start reads them."""
    from mibo.store import settingsfile  # noqa: PLC0415 start
    from mibo.text.langs import detect, normalize  # noqa: PLC0415 cycle

    if values is None:
        values = {**settingsfile.values(find_home(), keys=False), **os.environ}
    return normalize(values.get("UI_LANG")) or normalize(values.get("AGENT_LANG")) or detect()


def step_lang(home) -> str:
    """The language of the app's own words for a step on the page (its waiting row, the line above the reply and its
    steps): the interface's, as /locale.js reads it. What the model reads of a step is English."""
    from mibo.store import settingsfile  # noqa: PLC0415 start
    return lang({**os.environ, **settingsfile.values(home, keys=False)})
