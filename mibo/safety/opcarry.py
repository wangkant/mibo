"""How the reviewer reads the fields an act sends (`listed`): what a value holds encoded, a machine's own aside, what may say
whom or where it goes to, and of a long one its start and its end. For the desk's hands, the connectors and an address the
model wrote."""
from __future__ import annotations

import base64
import re
import time
from urllib.parse import unquote, unquote_plus, urlsplit

# A base64 run in a body long enough to be typed text, decoded and looked in too.
BASE64 = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")
# What says where something goes: an address or a link; and the addresses and links themselves.
WHERE_TO = re.compile(r"@|://|\bwww\.")
MAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
ADDRESSED = re.compile(rf"{MAIL.pattern}|(?:\b\w+://|\bwww\.)[^\s\"'<>]+")
# What may name somebody or a place, for `names_in`: letters or a long number, in few words [own choice]; a time names nobody.
NAME_CHARS, NAME_WORDS, NAME_CJK = 60, 4, 12
NAMED = re.compile(r"[^\W\d_]|\d{5}")
WHEN = re.compile(r"\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:?\d\d)?)?")
CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
# What stands between the names of a list, and round an address after its name.
LISTS = re.compile(r"[,;\uff0c\uff1b\u3001\r\n]+")
ROUND = re.compile(r"[()\[\]<>\uff08\uff09]+")
# A machine's own value in a form: an id or a hash in hexadecimal, a UUID.
MACHINES = re.compile(r"(?=\S*\d)(?=\S*[a-f])(?:[0-9a-f]{16,}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})", re.I)
# What no text holds: a control character, or what stands in for bytes that are no UTF-8.
NOT_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffd]")
# A machine's mark: one long run with a digit in it, as a token or a page's packed state is [own choice of length: past
# a UUID's and an IBAN's, short of the shortest anti-forgery tokens of the web frameworks].
OPAQUE = re.compile(r"(?=\D*\d)[A-Za-z0-9+/=_.~%-]{40,}")
# Characters of one field, those of them kept for its end, and of all of an act's fields together, the reviewer is shown
# [own choice].
FIELD_MOST, FIELD_END, LISTED_MOST = 800, 200, 8000


def decoded(value: str) -> str:
    """The text a value holds in base64 (a whole mail, as mail services take one; a data: address) or percent-encoded, or ""."""
    if "://" not in value and re.search(r"%[0-9a-f]{2}", value, re.I):
        return unquote(value)
    run = re.sub(r"\s+|^data:[^,]{0,100};base64,", "", value)
    if len(run) < 16 or not BASE64.fullmatch(run):
        return ""
    try:
        text = base64.b64decode(run.replace("-", "+").replace("_", "/") + "=" * (-len(run) % 4)).decode("utf-8")
    except ValueError:
        return ""
    return "" if NOT_TEXT.search(text) else text


def opaque(value: str) -> bool:
    """A machine's mark (OPAQUE), which says nothing to anybody and names nowhere to go."""
    return bool(OPAQUE.fullmatch(value)) and not decoded(value)


def machines(value: str) -> bool:
    """A value of the page's or the program's own that says nothing to a person: `opaque`, an id or a hash, or the time now."""
    if opaque(value) or MACHINES.fullmatch(value):
        return True
    return bool(re.fullmatch(r"\d{10}(?:\d{3})?", value)) and abs(int(value[:10]) - time.time()) < 86_400


def each(values) -> list[str]:
    """`values` with the names of a list each apart, whatever their length: what a yes to a message covers, and whom the second
    look is told of; a time and a machine's own aside."""
    parts = (" ".join(part.split()) for value in values for part in LISTS.split(str(value)))
    return list(dict.fromkeys(part for part in parts if re.search(r"\w", part) and not WHEN.fullmatch(part) and not machines(part)))


def names_in(values) -> list[str]:
    """Those of `values` that by their length may say whom or where an act goes to: a name, an address, a channel, an id, or a
    list of such, each by itself."""
    def names(one: str) -> bool:
        return (len(one) <= NAME_CHARS and len(one.split()) <= NAME_WORDS and len(CJK.findall(one)) <= NAME_CJK
                and bool(NAMED.search(one)) and not WHEN.fullmatch(one) and not machines(one))
    out = []
    for value in values:
        parts = [part for part in (" ".join(one.split()) for one in LISTS.split(ROUND.sub(",", str(value)))) if part]
        out += parts if all(map(names, parts)) else []
    return list(dict.fromkeys(out))


def shown(value: str, most: int = FIELD_MOST, end: int = FIELD_END) -> str:
    """A value as the reviewer reads it: what it holds encoded (`decoded`), a machine's mark by its length alone, and one past `most`
    characters by its start and its end, with its length and every address and link between them."""
    if opaque(value):
        return f"({len(value)} characters of a machine's own)"
    text = decoded(value)
    value = f"(encoded) {text}" if text else value
    if len(value) <= most:
        return value
    tail = value[len(value) - end:] if end else ""
    between = list(dict.fromkeys(m.group() for m in ADDRESSED.finditer(value) if most - end < m.end() and m.start() < len(value) - end))
    return f"{value[:most - end]}… ({len(value)} characters" + (
        f"; between: {', '.join(between)[:1000]}, {len(between)} in all" if between else "") + f") …{tail}"


def listed(fields: list[tuple[str, str]]) -> tuple[list[str], str]:
    """The filled fields an act sends as the reviewer reads them, "name: value" (`shown`), those that say where something
    goes first and then the short ones, as a page's own bulk is long, up to LISTED_MOST characters; and what is said of those
    left out: how many, by their names."""
    rows = sorted(dict.fromkeys((" ".join(name.split()), value) for name, value in fields if value),
                  key=lambda row: (not WHERE_TO.search(" ".join(row)), len(row[1])))
    out, left, room = [], [], LISTED_MOST
    for name, value in rows:
        line = f"{shown(name, 80, 0)}: {shown(value)}" if name else shown(value)
        room -= len(line)
        if room >= 0:
            out.append(line)
        else:
            left.append(name)
    return out, f"{len(left)} more: {', '.join(left)[:600]}" if left else ""


def leaving(url: str) -> dict:
    """Going to another site as the reviewer reads it: the address, and its query and fragment as the text it
    carries (where an address or a number the person never gave would ride along)."""
    parts = urlsplit(url)
    return {"target": [url[:300]], "text": unquote_plus(" ".join(filter(None, [parts.query, parts.fragment])))}


