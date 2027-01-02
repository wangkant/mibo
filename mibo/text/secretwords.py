"""Card numbers, passwords, one-time codes and keys in any of the ten chat languages, masked where text is kept
(`secret`, `mask`) and refused in what the character sends (`said_secret`); Chinese ID numbers, the only identity
number read, are masked too. The words are data (data/dlp.json) shaped as Purview's sensitive information types
(learn.microsoft.com/en-us/purview/sit-sensitive-information-type-entity-definitions), a keyword beside a pattern and
a checksum, not a model's reading, so a fooled or absent model weakens nothing; all languages' rows are read together."""
from __future__ import annotations

import functools
import json
import re
import unicodedata
from typing import NamedTuple

from mibo.home import PACKAGE_DIR

DLP = PACKAGE_DIR / "data" / "dlp.json"
# Between a word and its value: an `is` word of any language, or a mark every language uses (the colon, the
# full-width colon U+FF1A, the em dash U+2014, and = where a value is assigned).
_SAYS = r":\uff1a\u2014"
_MARKS = "=" + _SAYS
# A value runs to white space or a mark that ends a clause: , ; ! ? and their full-width forms (U+FF0C, U+FF1B,
# U+FF01, U+FF1F), the ideographic full stop (U+3002) and comma (U+3001).
_VALUE = r"[^\s,;!?\uff0c\u3002\uff1b\uff01\uff1f\u3001]+"
# A value shaped like a key, after a key's word: 16 or more letters, digits, - and _, a letter and a digit among
# them. Talk about keys ("my API key is not working", "API key has 5000 left") has none.
_KEY = r"(?<![A-Za-z0-9_-])(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{16,}"
_ID18 = re.compile(r"(?<![0-9A-Za-z])\d{17}[0-9Xx](?![0-9A-Za-z])")
_CARD = re.compile(r"(?<![\d-])\d(?:[ -]?\d){12,18}(?![\d-])")
_ID_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
# A card number as cards print it: 13 to 19 digits in a row, in groups of four, or Amex's 4-6-5. No card network
# issues numbers starting 19 or 20, which is how dates and times begin ("2026-11-18 141500").
_CARD_SHOWN = re.compile(r"(?<![\d-])(?!19|20)(?:\d{13,19}|\d{4}(?:[ -]\d{4}){2,3}(?:[ -]\d{1,3})?"
                         r"|\d{4}[ -]\d{6}[ -]\d{5})(?![\d-])")
_QUOTE = "[\"']?"
_SAID_VALUE = "[^\\s\"',}]"


def _then(between: str) -> str:
    """From a word to its value: one of `between`, then any more that each stand before white space ("is: ...")."""
    return rf"\s*(?:{between})(?:\s*(?:{between})(?=\s))*\s*"


class _Words(NamedTuple):
    secret: re.Pattern
    secret_value: re.Pattern
    said: re.Pattern
    card_said: re.Pattern
    named: re.Pattern
    password: str


@functools.cache
def _words() -> _Words:
    """The patterns built from dlp.json, read on first use."""
    data = json.loads(DLP.read_text(encoding="utf-8"))

    def rows(*kinds: str, alone: bool = False) -> str:
        """Every language's patterns of `kinds` as one alternation; `alone` leaves out a word that also names
        something else (a row's `also`)."""
        return "|".join(row["pattern"] for rows in data["languages"].values() for row in rows
                        if row["kind"] in kinds and not (alone and "also" in row))

    # The word of a password, of a code (a one-time code, a card's code), and of either or a PIN.
    password_word = rows("password")
    code_word = rows("one-time-code", "card-verification-code")
    secret_word = f"{password_word}|{code_word}|{rows('pin')}"
    is_ = rows("is") + f"|[{_MARKS}]"
    then = _then(is_)
    then_said = _then(rows("is") + f"|[{_SAYS}]")
    key_word = rows("key")
    # The word with its value after it ("the password is…", "password: …", "verification code 482913"); the word
    # alone ("I always forget my password") is none.
    secret = re.compile(rf"(?:{secret_word})\s*(?:{is_})\s*\S|(?:{secret_word})\D{{0,6}}\d{{4,}}"
                        rf"|(?:{key_word})\D{{0,12}}?{_KEY}", re.IGNORECASE)
    # The value after a password's or a code's word, as `secret` finds it; what asks for the value (the file's
    # `asks`) is not one.
    secret_value = re.compile(rf"((?:{secret_word}){then})(?!{rows('asks')})({_VALUE})"
                              rf"|((?:{secret_word})\D{{0,6}}?)(\d{{4,}})|((?:{key_word})\D{{0,12}}?)({_KEY})",
                              re.IGNORECASE)
    # The same in text going out [own choices]. A quote may stand around the word and the value, as JSON writes a
    # field. After an `is` word or mark a password's value holds a digit or an ASCII letter, so a sentence about a
    # password written with neither is not one; a code's holds a digit (RFC 4226: a one-time code is decimal
    # digits), so "the code is on its way" is not one; a PIN's is four to twelve digits (ISO 9564-1) and is said,
    # not assigned with "=", so a flag, a map's pin or a pair of an address named pin is none (reviewfloor.SECRET_NAMES
    # reads a field of that name). With no such word or mark, a password's word takes four digits or more within
    # six characters, not looked for past a mark, a delimiter of an address (RFC 3986: / ? & # ;) or the quote that
    # closes a field's name, where they are another part's; a code's word takes three digits or more within eight;
    # a key's word a value shaped like a key. The file's `kept` rows are read first.
    said = re.compile("|".join([
        *(row["pattern"] for row in data["kept"]["rows"]),
        rf"(?:{password_word}){_QUOTE}{then}{_QUOTE}(?={_SAID_VALUE}*[0-9A-Za-z]){_SAID_VALUE}+",
        rf"(?:{code_word}){_QUOTE}{then}{_QUOTE}(?={_SAID_VALUE}*\d){_SAID_VALUE}+",
        rf"(?:{rows('pin')}){_QUOTE}{then_said}{_QUOTE}\d{{4,12}}(?!\d)",
        rf"(?:{password_word})[^\d/?&#;\"{_MARKS}]{{0,6}}{_QUOTE}\d{{4,}}",
        rf"(?:{code_word})\D{{0,8}}\d{{3,}}",
        rf"(?:{key_word})[^\d/?&#;]{{0,12}}?{_KEY}",
    ]), re.IGNORECASE)
    # A card's word and the digits after it, written as a card number is: a bare run of digits (an id, a
    # timestamp) passes Luhn one time in ten, so in text going out it is a card number only after such a word.
    card_said = re.compile(rf"(?:{rows('card-number')})\D{{0,12}}?(\d[\d -]{{11,22}}\d)(?!\d)", re.IGNORECASE)
    # The words that name a secret alone: what a tool is named or described for, and a password's among them.
    named = re.compile(rows("password", "one-time-code", "key", "credential", alone=True), re.IGNORECASE)
    return _Words(secret, secret_value, said, card_said, named, rows("password", alone=True))


def said_pattern() -> re.Pattern:
    """What `said_secret` finds after a word, as one pattern (reviewfloor.SECRET_TEXT holds it)."""
    return _words().said


def password_pattern() -> str:
    """A password's word in any of the ten languages, as a pattern (a command's credentials rule)."""
    return _words().password


# What a secret grows in at the end of a text still being written, read backwards: digits in a row or in groups, as a
# card number is printed, or a run of letters, digits, - and _ (their full-width forms too), as a code and a key are;
# with every Latin and Cyrillic letter, so that words come whole.
_GROWING = (re.compile(r"[\d \-\u3000\uff0d]*\d"),
            re.compile(r"[A-Za-z0-9_\-\u00c0-\u024f\u0400-\u04ff\uff0d\uff10-\uff19\uff21-\uff3a\uff41-\uff5a]+"))


def without_growing(text: str) -> str:
    """`text`, still being written, without an end that may yet become a card or an ID number, a code or a key, which
    `mask` knows only once it is whole."""
    back = text[::-1]
    return text[:len(text) - max(found.end() if (found := one.match(back)) else 0 for one in _GROWING)]


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def _id_checks(number: str) -> bool:
    """A Chinese ID number's check digit is right."""
    return "10X98765432"[sum(int(c) * w for c, w in zip(number, _ID_WEIGHTS)) % 11] == number[-1].upper()


def _forms(text: str) -> set[str]:
    """`text` as written and as NFKC reads it (full-width letters and digits, half-width kana)."""
    text = str(text or "")
    return {text, unicodedata.normalize("NFKC", text)}


def secret(text: str) -> bool:
    """A Chinese ID number (its check digit right), a card number (Luhn), a password or a one-time code:
    never kept, whoever writes it."""
    text = unicodedata.normalize("NFKC", str(text or ""))
    if _words().secret.search(text):
        return True
    if any(_id_checks(m.group()) for m in _ID18.finditer(text)):
        return True
    return any(_luhn(re.sub(r"\D", "", m.group())) for m in _CARD.finditer(text))


def said_secret(text: str) -> bool:
    """A password, a PIN, a code or a key after its word, or a card number (13 to 19 digits, Luhn) after a card's
    word, in text going out: refused there (reviewfloor.carries_secret). An identity number is not read here: handing one
    over is asked about (web/gate.hands_over), not refused."""
    def card(run: str) -> bool:
        digits = re.sub(r"\D", "", run)
        return 13 <= len(digits) <= 19 and _luhn(digits)

    words = _words()
    return any(words.said.search(form) or any(map(card, words.card_said.findall(form))) for form in _forms(text))


def names_secret(text: str) -> bool:
    """Whether `text` holds a word for a password, a one-time code, a key or sign-in details, in any of the ten
    languages: a tool named or described with one reads or changes an account's security (mcp_floor)."""
    return any(_words().named.search(form) for form in _forms(text))


def _masked(text: str, found: dict[str, str]) -> str:
    """`text` with each secret hidden; `found` gets {the secret as written: what it became}."""
    def hidden(raw: str, shown: str) -> str:
        found[raw] = shown
        return shown

    def digits(m: re.Match) -> str:
        d = re.sub(r"\D", "", m.group())
        return hidden(m.group(), f"{d[:2]}****{d[-2:]}")

    text = _ID18.sub(lambda m: digits(m) if _id_checks(m.group()) else m.group(), text)
    text = _CARD_SHOWN.sub(lambda m: digits(m) if _luhn(re.sub(r"\D", "", m.group())) else m.group(), text)
    # Every value, wherever its word starts: one that is itself a word ("pwd: password is ...") does not cover the
    # value after it, so a word added to the file never uncovers what an earlier word hid.
    spans, at = [], 0
    while value := _words().secret_value.search(text, at):
        spans.append(value.span(value.lastindex))
        at = value.start() + 1
    whole: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if whole and start < whole[-1][1]:
            whole[-1] = (whole[-1][0], max(end, whole[-1][1]))
        else:
            whole.append((start, end))
    out, last = [], 0
    for start, end in whole:
        raw = text[start:end]
        out += [text[last:start], raw if raw == "****" else hidden(raw, "****")]
        last = end
    return "".join(out) + text[last:]


def secret_values(text: str) -> dict[str, str]:
    """{each secret in `text` as written: what `mask` shows for it}, so other lines that repeat it without its word
    hide it too. Values shorter than 4 characters are left out: they would hide ordinary words."""
    found: dict[str, str] = {}
    for form in _forms(text):
        _masked(form, found)
    return {raw: shown for raw, shown in found.items() if len(raw) >= 4}


def mask(text: str, values: dict[str, str] | None = None) -> tuple[str, bool]:
    """`text` with what `secret` finds hidden, and whether anything was: an ID or card number keeps its first 2 and
    last 2 digits around ****; a password or code after its word becomes ****; `values` (secret_values of the
    turn's other lines) are hidden wherever they stand. Other text is unchanged."""
    text = str(text or "")
    masked = text
    for raw, shown in (values or {}).items():
        masked = masked.replace(raw, shown)
    if secret(masked):
        hidden = _masked(masked, {})
        if hidden == masked:
            # Full-width digits or letters, as secret() reads them.
            plain = unicodedata.normalize("NFKC", masked)
            hidden = _masked(plain, {})
            hidden = hidden if hidden != plain else masked
        masked = hidden
    return masked, masked != text


TOKENS = PACKAGE_DIR / "data" / "secret_tokens.json"


@functools.cache
def _tokens() -> tuple[str, dict, list[tuple[re.Pattern, str]]]:
    data = json.loads(TOKENS.read_text(encoding="utf-8"))
    return data["redacted"], data["whole"], [(re.compile(row["pattern"]), row["replace"]) for row in data["rows"]]


def redaction() -> str:
    """What stands where a secret was (data/secret_tokens.json)."""
    return _tokens()[0]


def _whole(text: str, whole: dict) -> bool:
    """Whether `text` holds a header, cookie or sign-in argument, as Codex's redact_command_history reads a command."""
    lower = text.lower()
    args = lower.split()
    return any(word in lower for word in whole["contains"]) \
        or any(arg.strip("'\"") in whole["args"] for arg in args) \
        or ("curl" in lower and any(arg in whole["curl_args"] or arg.startswith(tuple(whole["curl_starts"]))
                                    for arg in args))


def redacted(text: str, values: dict[str, str] | None = None) -> str:
    """`text` as the app keeps notes of its own work: each secret `mask` finds, wherever it is repeated, `values`
    (secret_values of the turn's other lines) and each key or token shaped as Codex's sanitizer finds one
    (data/secret_tokens.json), put as [REDACTED_SECRET]; a text with a header, cookie or sign-in argument goes whole."""
    mark, whole, rows = _tokens()
    text = unicodedata.normalize("NFKC", str(text or ""))
    for raw in sorted({**(values or {}), **secret_values(text)}, key=len, reverse=True):
        text = text.replace(raw, mark)
    if _whole(text, whole):
        return mark
    for pattern, replace in rows:
        text = pattern.sub(replace, text)
    # A short value after its word is hidden where it stands; `_masked` leaves a "****" as it is.
    return _masked(text.replace(mark, "****"), {}).replace("****", mark)
