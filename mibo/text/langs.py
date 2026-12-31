"""The languages mibo knows: their codes, their names, and which of the
prompts' two languages each reads (`content`). The interface's own words, the
default name among them, are in i18n.py's catalogs.
"""
from __future__ import annotations

import contextlib
import locale
import logging
import os
import stat
import sys
from collections.abc import Iterator, Mapping

from mibo.text import i18n
from mibo.text.chatlangs import CODES

logger = logging.getLogger("agent")

# GetFileType's kinds, NtQueryInformationFile's FilePipeLocalInformation and its FILE_PIPE_CONNECTED_STATE (WDK).
FILE_TYPE_CHAR, FILE_TYPE_PIPE = 2, 3
PIPE_LOCAL_INFORMATION, PIPE_CONNECTED = 24, 3

#: Each language in its own words, in the page's menu order (/locale.js hands the page this table).
NAMES = {"zh": "简体中文", "en": "English", "zh-TW": "繁體中文", "ja": "日本語",
         "ko": "한국어", "es": "Español", "fr": "Français", "de": "Deutsch",
         "pt-BR": "Português (Brasil)", "ru": "Русский"}


# The encoding a text file from before Unicode is usually in, by its language: Windows' ANSI code page of each
# (learn.microsoft.com, "Code Page Identifiers"), with GB 18030, which holds all of 936, for simplified Chinese.
WESTERN = "cp1252"
OLDER_ENCODINGS = {"zh": "gb18030", "zh-TW": "cp950", "ja": "cp932", "ko": "cp949", "ru": "cp1251"}


class _DefaultNames(Mapping):
    # Read from the catalogs on first use, so importing this module opens no file.
    def __getitem__(self, code: str) -> str:
        if code not in CODES:
            raise KeyError(code)
        return i18n.t("names.default", code)

    def __iter__(self) -> Iterator[str]:
        return iter(CODES)

    def __len__(self) -> int:
        return len(CODES)


#: What the character is called until someone names it, as each language's catalog gives it.
DEFAULT_NAMES = _DefaultNames()

_ALIASES = {"cn": "zh", "chinese": "zh", "中文": "zh", "english": "en",
            "japanese": "ja", "korean": "ko", "spanish": "es", "french": "fr",
            "german": "de", "portuguese": "pt-BR", "pt": "pt-BR", "russian": "ru"}
_LOWER = {code.lower(): code for code in CODES}
_TRADITIONAL = {"tw", "hk", "mo", "hant"}


def normalize(value: object) -> str:
    """The code for a spelling of a language (zh-CN, zh_TW, pt, Japanese), or ''."""
    raw = str(value or "").strip().lower().replace("_", "-")
    if raw in _ALIASES:
        return _ALIASES[raw]
    primary, *rest = raw.split("-")
    if primary == "zh" and _TRADITIONAL & set(rest):
        return "zh-TW"
    return _LOWER.get(raw) or _ALIASES.get(primary) or _LOWER.get(primary, "")


_warned: set[str] = set()


def agent_lang(value: object) -> str:
    """AGENT_LANG as one of the language codes: "zh" for zh-CN and cn, "zh-TW"
    for zh_hk, "en" for en-US and blank. Anything else is kept (lowercased) with
    a warning, since it names data files and ledgers that may already exist."""
    raw = str(value or "").strip().lower().replace("_", "-")
    if not raw:
        return "en"
    lang = normalize(raw)
    if lang:
        return lang
    if raw not in _warned:
        _warned.add(raw)
        logger.warning("AGENT_LANG=%r is not one of %s", value, ", ".join(CODES))
    return raw


def content_lang(value: object) -> str:
    """The language of the prompts, bundled data and ledgers AGENT_LANG reads."""
    return content(agent_lang(value))


_TRADITIONAL_WORDS = ("traditional", "taiwan", "hong kong", "macao", "macau")
# The primary language in the low byte of a Windows LANGID, and the LANGIDs of
# traditional Chinese.
_WINDOWS_LANGS = {0x04: "zh", 0x11: "ja", 0x12: "ko", 0x0A: "es", 0x0C: "fr",
                  0x07: "de", 0x16: "pt-BR", 0x19: "ru"}
_WINDOWS_TRADITIONAL = (0x0404, 0x0C04, 0x1404)


def of_locale(tag: str) -> str:
    """A language code for a locale name such as zh_CN.UTF-8 or 'Chinese (Simplified)_China'."""
    tag = (tag or "").strip().lower().split(".")[0]
    if not tag or tag in ("c", "posix"):
        return ""
    if "chinese" in tag:
        return "zh-TW" if any(word in tag for word in _TRADITIONAL_WORDS) else "zh"
    return normalize(tag) or "en"


def detect() -> str:
    """The system's language, en when mibo does not have it."""
    for var in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        found = of_locale(os.environ.get(var, "").split(":")[0])
        if found:
            return found
    if os.name == "nt":
        import ctypes  # noqa: PLC0415 platform

        langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        if langid in _WINDOWS_TRADITIONAL:
            return "zh-TW"
        if langid & 0xFF in _WINDOWS_LANGS:
            return _WINDOWS_LANGS[langid & 0xFF]
    if sys.platform == "darwin":
        # An app opened from Finder is given no language in its environment. The first of theirs that mibo has, as macOS
        # takes it for its own part of the window.
        from mibo.store import situation  # noqa: PLC0415 start
        return next(filter(None, map(normalize, situation.apple_languages())), "en")
    return of_locale(locale.getlocale()[0] or "") or "en"


def content(lang: str) -> str:
    """The language of the prompts and bundled data `lang` reads; a code outside
    the ten keeps its own name, since it names files someone put there."""
    if lang in ("zh", "zh-TW"):
        return "zh"
    return "en" if lang in CODES else lang


def utf8_console() -> None:
    """Every language's output must not crash a pipe on a legacy code page."""
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError, ValueError):
            stream.reconfigure(encoding="utf-8", errors="replace")


def unheard() -> bool:
    """Nobody reads what this process prints: it has no output at all (pythonw, a program Explorer opens), on Windows its
    output is NUL or a pipe nobody reads any more, or it is the macOS app opened from Finder, the Dock or at sign-in,
    whose output is no terminal, pipe or file but a device that drops it."""
    if sys.stdout is None or sys.stderr is None:
        return True
    if sys.platform == "win32":
        return _dropped(sys.stdout) or _dropped(sys.stderr)
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return False
    try:
        kind = os.fstat(sys.stdout.fileno()).st_mode
    except (OSError, ValueError):
        return True
    return not (sys.stdout.isatty() or stat.S_ISFIFO(kind) or stat.S_ISREG(kind))


def _dropped(stream) -> bool:
    """On Windows, what `stream` writes reaches nobody: NUL, or a pipe whose reader has closed it, on which a write fails
    with EINVAL. A stream with no file of its own (a test's capture) is read in this process."""
    import ctypes  # noqa: PLC0415 platform
    import msvcrt  # noqa: PLC0415 platform
    from ctypes import wintypes  # noqa: PLC0415 platform
    try:
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(stream.fileno()))
    except (OSError, ValueError):
        return False
    kind = ctypes.windll.kernel32.GetFileType(handle)
    if kind == FILE_TYPE_CHAR:
        return not ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(wintypes.DWORD()))
    if kind != FILE_TYPE_PIPE:
        return False
    # FILE_PIPE_LOCAL_INFORMATION: ten ULONGs, NamedPipeState the ninth (WDK ntifs.h).
    info, status = (ctypes.c_ulong * 10)(), (ctypes.c_void_p * 2)()
    failed = ctypes.windll.ntdll.NtQueryInformationFile(handle, status, info, ctypes.sizeof(info), PIPE_LOCAL_INFORMATION)
    return not failed and info[8] != PIPE_CONNECTED


def interactive() -> bool:
    """A person at a terminal. On Windows NUL is a character device too, so
    `isatty` alone says yes to a script that gave no input."""
    stdin = sys.stdin
    if stdin is None or not stdin.isatty():
        return False
    if os.name != "nt":
        return True
    import ctypes  # noqa: PLC0415 platform
    import msvcrt  # noqa: PLC0415 platform
    try:
        handle = msvcrt.get_osfhandle(stdin.fileno())
    except (AttributeError, OSError, ValueError):
        return True  # no real handle to ask: a stand-in that says it is one
    return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(ctypes.c_uint32())))
