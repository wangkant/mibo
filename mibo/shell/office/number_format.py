"""A cell's value as Excel shows it through its number format (ECMA-376 part 1, 18.8.31), for the panel's view of a workbook
(preview_sheet.py).

A format with a code not read here (a Japanese era, figures written as Chinese characters) shows the value plainly instead:
a number as General does, a day as 2026-11-05. So does a day whose form is the computer's own, which the file does not say."""
from __future__ import annotations

import datetime
import functools
import re
from decimal import ROUND_HALF_UP, Context, Decimal
from fractions import Fraction

from openpyxl.styles.colors import COLOR_INDEX
from openpyxl.styles.numbers import is_date_format, is_timedelta_format
from openpyxl.utils.datetime import WINDOWS_EPOCH, from_excel

_TOKEN = re.compile(r"""
    "(?P<quoted>[^"]*)"? | \\(?P<escaped>.) | _(?P<room>.) | \*(?P<fill>.) |
    \[(?P<elapsed>h+|m+|s+)\] | \[(?P<bracket>[^\]]*)\] | (?P<general>General|G/通用格式) |
    (?P<half>AM/PM|A/P|上午/下午) | (?P<exponent>E[-+]) | (?P<date>y+|m+|d+|h+|s+|a{3,4}) | (?P<tenths>(?:(?<=s)|(?<=s\]))\.0+) |
    (?P<place>[0\#?]) | (?P<point>\.) | (?P<comma>,) | (?P<percent>%) | (?P<slash>/) | (?P<text>@) | (?P<end>;) |
    (?P<plain>.)""", re.IGNORECASE | re.VERBOSE | re.DOTALL)
_CONDITION = re.compile(r"(<=|>=|<>|<|>|=)\s*(-?\d+(?:\.\d+)?)")
_TESTS = {"<": Decimal.__lt__, "<=": Decimal.__le__, ">": Decimal.__gt__, ">=": Decimal.__ge__, "=": Decimal.__eq__,
          "<>": Decimal.__ne__}
_INKS = {"black": "#000000", "blue": "#0000ff", "cyan": "#00ffff", "green": "#00ff00", "magenta": "#ff00ff",
         "red": "#ff0000", "white": "#ffffff", "yellow": "#ffff00"}
# The locales that stand for the computer's own long day and time of day (Windows' LOCALE_USE_CP_ACP forms in Excel).
_SYSTEM = ("F800", "F400", "X-SYSDATE", "X-SYSTIME")
# A weekday, Monday first, as East Asian Excels write it (aaa, aaaa), by the language of the format's locale.
_EAST_DAYS = {0x04: ("一二三四五六日", "周{}", "星期{}"), 0x11: ("月火水木金土日", "{}", "{}曜日"),
              0x12: ("월화수목금토일", "{}", "{}요일")}
_ENGLISH = 0x09
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
           "December")
# Room for the largest number a cell holds, written out; Excel rounds a half away from zero.
_EXACT = Context(prec=400, rounding=ROUND_HALF_UP)


class _Unread(Exception):
    """A format with a code this module does not draw."""


class _Section:
    """One part of a format between its semicolons: its tokens as (kind, text), the condition it is for as (sign,
    number), its text colour, and its locale's language."""

    def __init__(self) -> None:
        self.tokens: list[tuple[str, str]] = []
        self.condition: tuple[str, Decimal] | None = None
        self.ink, self.language = "", 0

    def holds(self, *kinds: str) -> bool:
        return any(kind in kinds for kind, _ in self.tokens)

    def bracket(self, said: str) -> None:
        if said.startswith("$"):
            sign, _, locale = said[1:].partition("-")
            self.tokens += [("plain", sign)] if sign else []
            if locale.upper() in _SYSTEM:
                raise _Unread
            if re.fullmatch(r"[0-9A-Fa-f]{3,8}", locale):
                self.language = int(locale, 16) & 0xFF
        elif found := _CONDITION.fullmatch(said):
            self.condition = found[1], Decimal(found[2])
        elif said.lower() in _INKS:
            self.ink = _INKS[said.lower()]
        elif (found := re.fullmatch(r"color\s?(\d+)", said, re.IGNORECASE)) and 1 <= int(found[1]) <= 56:
            self.ink = "#" + COLOR_INDEX[int(found[1]) + 7][2:].lower()
        else:
            raise _Unread

    def takes(self, value: Decimal) -> bool:
        return self.condition is not None and _TESTS[self.condition[0]](value, self.condition[1])


@functools.lru_cache(maxsize=512)
def _sections(form: str) -> tuple[_Section, ...]:
    """The format's parts; _Unread when one holds a code not drawn here."""
    parts = [_Section()]
    for found in _TOKEN.finditer(form):
        kind, text = found.lastgroup, found[found.lastgroup]
        if kind == "end":
            parts.append(_Section())
        elif kind == "bracket":
            parts[-1].bracket(text)
        elif kind == "plain" and re.fullmatch(r"[A-Za-z]", text):
            raise _Unread
        else:
            parts[-1].tokens.append((kind, text))
    if len(parts) > 4 or any(part.holds("date", "elapsed") and part.holds("place", "exponent", "text") for part in parts):
        raise _Unread
    return tuple(parts)


def _for_number(parts: tuple[_Section, ...], value: Decimal) -> tuple[_Section, bool]:
    """The part a number is shown by, and whether a minus goes before it: a part for negative numbers alone says so
    itself."""
    if len(parts) > 1 and parts[-1].holds("text"):
        parts = parts[:-1]
    if len(parts) == 1:
        return parts[0], value < 0
    first, second = parts[0], parts[1]
    if first.condition or second.condition:
        part = (first if first.takes(value) else second if second.takes(value) or not (
            first.condition and second.condition) or len(parts) < 3 else parts[2])
        below = part.condition or (("<", Decimal(0)) if part is second and first.condition and
                                   first.condition[0] in (">", ">=") and not first.condition[1] else None)
        return part, value < 0 and not (below and below[0] in ("<", "<=") and below[1] <= 0)
    if value < 0:
        return second, False
    return (parts[2] if len(parts) > 2 and not value else first), False


def _general(value: Decimal) -> str:
    """A number as the format General shows it: at most eleven characters, or with an exponent."""
    size = abs(value)
    if size and not Decimal("0.0001") <= size < Decimal("99999999999.5"):
        digits, _, power = f"{float(value):.5E}".partition("E")
        return f"{digits.rstrip('0').rstrip('.')}E{power}"
    whole = len(str(int(size)))
    text = f"{value.quantize(Decimal(1).scaleb(-max(10 - whole, 0)), context=_EXACT):f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _whole(tokens: list[tuple[str, str]], digits: str, grouped: bool) -> str:
    """The figures before the decimal point put into their places from the right, the first place taking all that are
    left, and what is written between the places where it stands."""
    out: list[str] = []
    left, count = list(digits), 0
    first = next((n for n, (kind, _) in enumerate(tokens) if kind == "place"), -1)

    def put(figure: str) -> None:
        nonlocal count
        if grouped and count and count % 3 == 0:
            out.append(",")
        out.append(figure)
        count += 1

    for n in range(len(tokens) - 1, -1, -1):
        kind, text = tokens[n]
        if kind != "place":
            out.append(_written(kind, text)[::-1])
            continue
        if left or text == "0":
            put(left.pop() if left else "0")
        elif text == "?":
            out.append(" ")
        while n == first and left:
            put(left.pop())
    return "".join(out)[::-1]


def _tenths(tokens: list[tuple[str, str]], digits: str) -> str:
    """The figures after the decimal point put into their places."""
    out, places, kept = [], iter(digits), len(digits.rstrip("0"))
    at = 0
    for kind, text in tokens:
        if kind != "place":
            out.append(_written(kind, text))
            continue
        figure, at = next(places), at + 1
        out.append(figure if at <= kept else {"0": "0", "?": " "}.get(text, ""))
    return "".join(out)


def _written(kind: str, text: str) -> str:
    """What stands in a format beside its places, as it is shown."""
    return " " if kind == "room" or (kind == "fill" and text == " ") else "" if kind == "fill" else text


def _split(tokens: list, kind: str) -> tuple[list, list, bool]:
    at = next((n for n, token in enumerate(tokens) if token[0] == kind), -1)
    return (tokens[:], [], False) if at < 0 else (tokens[:at], tokens[at + 1:], True)


def _places(tokens: list) -> int:
    return sum(kind == "place" for kind, _ in tokens)


def _figures(tokens: list[tuple[str, str]], value: Decimal, power: int = 0) -> str:
    """A number of zero or more in its places: thousands, decimals, one comma after the last place for each thousand it
    is shown in, and what is written around and between."""
    before, after, point = _split(tokens, "point")
    grouped = False
    for part in (before, after):
        last = max((n for n, (kind, _) in enumerate(part) if kind == "place"), default=-1)
        first = next((n for n, (kind, _) in enumerate(part) if kind == "place"), len(part))
        for n in [n for n, (kind, _) in enumerate(part) if kind == "comma" and n > first][::-1]:
            grouped, power = (True, power) if n < last else (grouped, power - 3)
            del part[n]
    value = value.scaleb(power, context=_EXACT).quantize(Decimal(1).scaleb(-_places(after)), context=_EXACT)
    whole, _, tenths = f"{value:f}".partition(".")
    return _whole(before, whole.lstrip("0"), grouped) + ("." if point else "") + _tenths(after, tenths)


def _scientific(tokens: list[tuple[str, str]], value: Decimal) -> str:
    """0.00E+00, and ##0.0E+0 whose power goes in steps of its places before the point."""
    at = next(n for n, (kind, _) in enumerate(tokens) if kind == "exponent")
    before, sign, after = tokens[:at], tokens[at][1], tokens[at + 1:]
    whole, tenths, _ = _split(before, "point")
    step, power = max(_places(whole), 1), 0
    if value:
        power = value.adjusted() - value.adjusted() % step
        rounded = value.scaleb(-power, context=_EXACT).quantize(Decimal(1).scaleb(-_places(tenths)), context=_EXACT)
        if rounded >= Decimal(10) ** step:
            power += step
    mark = "-" if power < 0 else "+" if sign[1] == "+" else ""
    return f"{_figures(before, value, -power)}E{mark}{_whole(after, str(abs(power)) if power else '', False)}"


def _fraction(tokens: list[tuple[str, str]], value: Decimal) -> str:
    """1 3/4: the nearest fraction with as many figures below as the format has, or with the number it gives."""
    at = next(n for n, (kind, _) in enumerate(tokens) if kind == "slash")
    start, end = at, at + 1
    while start and tokens[start - 1][0] == "place":
        start -= 1
    while end < len(tokens) and (tokens[end][0] == "place" or tokens[end][1].isdigit()):
        end += 1
    under = "".join(text for _, text in tokens[at + 1:end])
    if start == at or not under:
        raise _Unread
    before = tokens[:start]
    mixed = _places(before) > 0
    whole = int(value) if mixed else 0
    rest = Fraction(value) - whole
    if re.match(r"[1-9]", under):
        below = int(re.sub(r"[#?]", "0", under))
        above = int((rest * below + Fraction(1, 2)) // 1)
    else:
        near = rest.limit_denominator(10 ** len(under) - 1)
        above, below = near.numerator, near.denominator
    if mixed and above == below:
        whole, above = whole + 1, 0
    figures = f"{above:>{at - start}}/{below:<{len(under)}}" if above or not mixed else " " * (at - start + 1 + len(under))
    if mixed and not above and not whole:
        return _whole(before, "0", False) + figures + _whole(tokens[end:], "", False)
    return _whole(before, str(whole) if whole else "", False) + figures + _whole(tokens[end:], "", False)


def _numeral(part: _Section, value: Decimal) -> str:
    tokens = part.tokens
    if part.holds("general"):
        return "".join(_general(value) if kind == "general" else _written(kind, text) for kind, text in tokens)
    if not part.holds("place"):
        # A part with words alone shows them; @ shows a number as General does.
        return "".join(_general(value) if kind == "text" else _written(kind, text) for kind, text in tokens)
    if part.holds("exponent"):
        return _scientific(tokens, value)
    if part.holds("slash"):
        return _fraction(tokens, value)
    return _figures(tokens, value, 2 * sum(kind == "percent" for kind, _ in tokens))


def _moment(part: _Section, moment: datetime.datetime, passed: datetime.timedelta) -> str:
    """A day or a time of day; `passed` is the time since the workbook's first day, for [h] and its like."""
    tokens = part.tokens
    tenths = max((len(text) - 1 for kind, text in tokens if kind == "tenths"), default=0)
    timed = [(kind, text[0].lower()) for kind, text in tokens if kind in ("date", "elapsed")]
    # Excel rounds to the last figure it shows of a second, to a whole one where it shows none, and cuts what is left of
    # one where it shows whole ones (0.1 ms is a number's own error).
    half = datetime.timedelta(microseconds=100 if any(letter == "s" for _, letter in timed) and not tenths else
                              500_000 // 10 ** tenths)
    moment, passed = moment + half, passed + half
    seconds = passed // datetime.timedelta(seconds=1)
    halved, out, n = part.holds("half"), [], -1
    names, short, long = _EAST_DAYS.get(part.language, ((), "", ""))
    if any(kind == "date" and len(text) > 2 and text[0].lower() in ("dma" if not names else "m") for kind, text in tokens) \
            and part.language not in (0, _ENGLISH):
        raise _Unread
    for kind, text in tokens:
        size, letter = len(text), text[0].lower()
        n += kind in ("date", "elapsed")
        if kind == "elapsed":
            out.append(f"{seconds // {'h': 3600, 'm': 60, 's': 1}[letter]:0{size}d}")
        elif kind == "half":
            out.append(text.split("/")[moment.hour >= 12])
        elif kind == "tenths":
            out.append("." + f"{moment.microsecond:06d}"[:tenths])
        elif kind != "date":
            out.append(_written(kind, text))
        elif letter == "m" and ((n and timed[n - 1][1] == "h") or timed[n + 1:n + 2] == [("date", "s")]):
            out.append(f"{moment.minute:0{min(size, 2)}d}")
        elif letter == "h":
            out.append(f"{(moment.hour % 12 or 12) if halved else moment.hour:0{min(size, 2)}d}")
        elif letter == "s":
            out.append(f"{moment.second:0{min(size, 2)}d}")
        elif letter == "y":
            out.append(f"{moment.year:04d}" if size > 2 else f"{moment.year % 100:02d}")
        elif letter in "ad" and size > 2:
            if letter == "a" and not names:
                raise _Unread
            day = moment.weekday()
            out.append((long if size > 3 else short).format(names[day]) if names else _DAYS[day][:None if size > 3 else 3])
        elif size > 2:
            out.append(_MONTHS[moment.month - 1][:{3: 3, 5: 1}.get(size)])
        else:
            out.append(f"{moment.month if letter == 'm' else moment.day:0{size}d}")
    return "".join(out)


def plain(moment: datetime.date | datetime.time | datetime.timedelta) -> str:
    """A day, a time or a length of time read the same way everywhere: 2026-11-22, 14:30, 26:15 (xlsx.lines)."""
    if isinstance(moment, datetime.timedelta):
        minutes, seconds = divmod(round(moment.total_seconds()), 60)
        return f"{minutes // 60}:{minutes % 60:02d}" + (f":{seconds:02d}" if seconds else "")
    if isinstance(moment, datetime.time) or (isinstance(moment, datetime.datetime) and moment.time() != datetime.time()):
        day = "" if isinstance(moment, datetime.time) else f"{moment:%Y-%m-%d} "
        return f"{day}{moment:%H:%M}" + (f":{moment:%S}" if moment.second else "")
    return f"{moment:%Y-%m-%d}"


def _day(value: float, form: str, epoch: datetime.datetime) -> str:
    """A day held as its number, read the same way everywhere; "" for a number that is none."""
    try:
        return plain(from_excel(value, epoch, timedelta=is_timedelta_format(form)))
    except (OverflowError, ValueError):
        return ""


def formatted(value, form: str | None = "General", epoch: datetime.datetime = WINDOWS_EPOCH) -> tuple[str, str]:
    """(the text, its colour as #rrggbb or "") of a cell's `value` in the number format `form`, None for a day in the
    computer's own form. `epoch` is the day the workbook counts from."""
    if value is None:
        return "", ""
    if isinstance(value, bool):
        return ("TRUE" if value else "FALSE"), ""
    timed = isinstance(value, (datetime.date, datetime.time, datetime.timedelta))
    number = None if timed or isinstance(value, str) else (
        Decimal(value) if isinstance(value, int) else Decimal(f"{value:.15g}"))
    try:
        if form is None:
            raise _Unread
        parts = _sections(form or "General")
        if isinstance(value, str):
            if not parts[-1].holds("text"):
                return ("" if len(parts) == 4 else value), ""
            return ("".join(value if kind == "text" else _written(kind, text) for kind, text in parts[-1].tokens).strip(),
                    parts[-1].ink)
        part, minus = (parts[0], False) if timed else _for_number(parts, number)
        if part.holds("date", "elapsed"):
            if not timed:
                value = from_excel(value, epoch, timedelta=part.holds("elapsed"))
            if isinstance(value, datetime.timedelta):
                return _moment(part, epoch + value, value).strip(), part.ink
            if not isinstance(value, datetime.datetime):
                value = datetime.datetime.combine(*((epoch, value) if isinstance(value, datetime.time) else (
                    value, datetime.time())))
            return _moment(part, value, value - epoch).strip(), part.ink
        if not timed:
            return (("-" if minus else "") + _numeral(part, abs(number)).lstrip()).rstrip(), part.ink
    except (_Unread, OverflowError, ValueError):
        pass
    if timed:
        return plain(value), ""
    if number is None:
        return value, ""
    return ((_day(value, form or "", epoch) if form is None or is_date_format(form) else "") or _general(number)), ""
