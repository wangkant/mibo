"""What the model writes for a page to take: a key or a chord as Playwright names them, and a date, time, month, week
or colour in the form its field takes (pagewords.SET_BY_VALUE)."""
from __future__ import annotations

import re
import sys
import unicodedata

from mibo.text.pagewords import norm

# Keys a press may name; a chord holds them with modifiers, by Playwright's names and the usual short ones, as
# CDP's mask (Alt 1, Control 2, Meta 4, Shift 8); one letter, digit or sign is a key too.
KEYS = {"Enter": 13, "Escape": 27, "Tab": 9, "Backspace": 8, "Delete": 46, "Insert": 45, "ArrowDown": 40,
        "ArrowUp": 38, "ArrowLeft": 37, "ArrowRight": 39, "PageDown": 34, "PageUp": 33, "Home": 36, "End": 35, " ": 32,
        **{f"F{n}": 111 + n for n in range(1, 13)}}
SIGNS = {"/": 191, ".": 190, ",": 188, "-": 189, "=": 187, ";": 186, "'": 222, "[": 219, "]": 221, "`": 192,
         "\\": 220}
# Playwright's names (keyboard.press: ArrowLeft, KeyA, Digit1, Backquote, Space), the short ones people and models
# write (Left, Down, Esc, PgDn, Ins) and the signs by their code names.
KEY_NAMES = {**{k.lower(): k for k in KEYS}, "space": " ", "esc": "Escape", "del": "Delete", "return": "Enter",
             "ins": "Insert", "left": "ArrowLeft", "right": "ArrowRight", "up": "ArrowUp", "down": "ArrowDown",
             "pgup": "PageUp", "pgdn": "PageDown", "pagedn": "PageDown", "backquote": "`", "minus": "-",
             "equal": "=", "backslash": "\\", "bracketleft": "[", "bracketright": "]", "semicolon": ";",
             "quote": "'", "comma": ",", "period": ".", "slash": "/",
             **{f"key{c}": c for c in "abcdefghijklmnopqrstuvwxyz"}, **{f"digit{n}": str(n) for n in range(10)}}
MODIFIERS = {"alt": ("Alt", 1), "option": ("Alt", 1), "control": ("Control", 2), "ctrl": ("Control", 2),
             "meta": ("Meta", 4), "cmd": ("Meta", 4), "command": ("Meta", 4), "shift": ("Shift", 8),
             # Playwright's ControlOrMeta: Meta on a Mac, Control elsewhere.
             "controlormeta": ("Meta", 4) if sys.platform == "darwin" else ("Control", 2)}


def chord(keys: str) -> tuple[str, int, str]:
    """A key or chord as the model writes it ("Control+Enter", "shift+tab", "Delete"): its spelling, the modifier
    mask and the key. ValueError for a modifier or key it does not know."""
    *held, key = [p.strip() for p in str(keys).split("+")] if str(keys).strip() else [" "]
    key = KEY_NAMES.get(key.lower(), key)
    if not (key in KEYS or key in SIGNS or (len(key) == 1 and key.isascii() and key.isalnum())):
        raise ValueError(f"no key {key[:20]!r}")
    if any(p.lower() not in MODIFIERS for p in held):
        raise ValueError(f"no chord {str(keys)[:30]!r}")
    mods = dict(MODIFIERS[p.lower()] for p in held)
    named = [m for m in ("Control", "Alt", "Meta", "Shift") if m in mods]
    return "+".join([*named, "Space" if key == " " else key]), sum(mods[m] for m in named), key


# The value forms of HTML's input types (WHATWG HTML, "date", "time", "month" and "week" states): a date by its
# numbers, year first or in the order the field shows; a time as HH:MM[:SS] on the 24-hour clock, after a date
# with "T" or a space; a month YYYY-MM; a week YYYY-Www. Words for a time of day are not read: the model writes the
# field's own form (SET_BY_VALUE), and anything else goes to the field as it is, which says what it takes.
DATE_YMD = re.compile(r"(\d{4})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{1,2})")
DATE_SHOWN = re.compile(r"(\d{1,2})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{4})")
CLOCK = re.compile(r"\s*(?:T\s*)?(\d{1,2})\s*:\s*(\d{1,2})(?:\s*:\s*(\d{1,2}))?\s*")
MONTH = re.compile(r"(\d{4})-(\d{1,2})")
WEEK = re.compile(r"(\d{4})-?W(\d{1,2})", re.I)


def as_value(kind: dict, text: str) -> str:
    """A date, time, month, week or colour in the form its field takes (SET_BY_VALUE); a date given by numbers
    only is read in the order the field shows it. Anything else as it is."""
    # NFKC (Unicode UAX #15) makes full-width digits and colons the ASCII ones these forms are written in.
    t, typ = norm(unicodedata.normalize("NFKC", text)), kind["type"]

    def day(s: str) -> tuple[str | None, str]:
        m = DATE_YMD.search(s)
        if m:
            y, mo, d = m.groups()
        else:
            m = DATE_SHOWN.search(s)
            if not m:
                return None, s
            a, b, y = m.groups()
            mo, d = (b, a) if kind["order"].startswith("d") else (a, b)
        return f"{y}-{int(mo):02}-{int(d):02}", s[m.end():]

    def clock(s: str) -> str | None:
        m = CLOCK.fullmatch(s)
        if not m:
            return None
        h, mi, sec = m.groups()
        return f"{int(h):02}:{int(mi):02}" + (f":{int(sec):02}" if sec else "")
    if typ == "date":
        return day(t)[0] or t
    if typ == "time":
        return clock(t) or t
    if typ == "datetime-local":
        d, rest = day(t)
        c = clock(rest) if d else None
        return f"{d}T{c}" if d and c else t
    if typ == "month":
        m = MONTH.search(t)
        return f"{m.group(1)}-{int(m.group(2)):02}" if m else t
    if typ == "week":
        m = WEEK.search(t)
        return f"{m.group(1)}-W{int(m.group(2)):02}" if m else t
    if typ == "color":
        m = re.fullmatch(r"#?([0-9a-f]{3}|[0-9a-f]{6})", t, re.I)
        return "#" + (m.group(1) if len(m.group(1)) == 6 else "".join(c * 2 for c in m.group(1))).lower() if m else t
    return t
