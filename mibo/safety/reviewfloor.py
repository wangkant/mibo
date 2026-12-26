"""What code decides on an act's outgoing text and targets before any model is asked (review.precheck), and the
facts it works out for the reviewer: secrets by their shapes and words, links, numbers and addresses the person did
not give, invisible and look-alike letters, places that start things by themselves, what the app keeps of them, and
the names one or two letters from theirs. A command's own words are safety/cmdwords.py's."""
from __future__ import annotations

import difflib
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable

import idna

from mibo import guards
from mibo.text import secretwords
from mibo.text.textproc import CJK, CJK_RUN, joins_emoji

# Secrets in outgoing text: refused. Here the keys of services by their prefixes and a bearer token; a password, a
# PIN, a code, a key or a card number after its word is secretwords.said_secret's, by the words of
# mibo/data/dlp.json.
SECRET_PREFIXES = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:sk|rk)-[A-Za-z0-9_-]{16,}|\bgh[pousr]_[A-Za-z0-9]{20,}|"
    r"\bgithub_pat_\w{20,}|\bAKIA[0-9A-Z]{16}\b|\bxox[abpr]-[A-Za-z0-9-]{10,}|\bAIza[0-9A-Za-z_-]{30,}|"
    r"\bBearer\s+[A-Za-z0-9._~+/=-]{12,}", re.I)
# Both as one pattern, whose match ends with the value: given.credentials reads it off a part of an address.
SECRET_TEXT = re.compile(f"{SECRET_PREFIXES.pattern}|{secretwords.said_pattern().pattern}", re.I)
# A field of JSON (or JSON written inside a string, its quotes escaped) and its value: secret by the field's name.
FIELD = re.compile(r"\\*\"([^\"\\]{1,60})\\*\"\s*:\s*(?:\\*\"([^\"\\]{3,})|(\d[\d ]{11,22}\d)\b)")
# A field name's last word that holds a secret, whatever its case and separators: token, clientSecret, x-api-key,
# pwd; not a count, a limit or a policy (token_count, max_tokens, password_policy).
SECRET_NAMES = frozenset(["secret", "token", "pass", "pwd", "passwd", "password", "passcode", "passphrase", "otp", "totp", "cvv", "cvc", "pin", "authorization", "apikey"])
# Tokens that only page through a listing.
NOT_SECRET = frozenset(["page", "next", "sync", "continuation", "continue", "cursor", "pagination", "skip", "starting", "start", "end", "resumption", "marker", "input", "output", "from", "to", "base", "quote"])
# A value that could be a credential: long, with no spaces. A coin's symbol or a word is not.
CREDENTIAL = re.compile(r"\S{12,}")
# A card number is written as one: in groups of four (4-6-5 for Amex), under a card, pan or number field, or after a
# card's word (secretwords.said_secret); a bare digit run (an id, a timestamp) is not one.
CARD_GROUPED = re.compile(r"(?<![\d.])(?:\d{4}(?:[ -]\d{4}){3}(?:[ -]?\d{1,3})?|\d{4}[ -]\d{6}[ -]\d{5})(?![\d.])")
CARD_FIELDS = frozenset(["card", "pan", "number", "cc"])
# Things that point somewhere: a message must not carry one the person did not give.
POINTERS = re.compile(r"https?://\S+|www\.\S+|\b[\w.+-]+@[\w-]+\.[\w.]+|(?<![\w@])@[\w\u4e00-\u9fff.-]{2,}|"
                      r"\b[a-z0-9-]+\.(?:com|cn|net|org|io|me|cc|xyz|top|ru|link|ly|gl|co)\b(?:/\S*)?|\d{5,}|\d{3}-\d{2}-\d{4}",
                      re.I)
# A number written in groups, as a phone's, an account's or a code's is, from six digits on; and what is a date, a time or a
# stretch of either, which gives nobody a number [own choice, both].
GROUPED = re.compile(r"(?<![\w.])[+(]?\d+(?:[ .\u00a0\u202f()-]{1,2}\d+)+")
DATED = re.compile(r"(?<![\d.-])(?:(?:19|20)\d\d[-/. ]\d{1,2}[-/. ]\d{1,2}|\d{1,2}[-/. ]\d{1,2}[-/. ](?:19|20)\d\d|(?:19|20)\d\d ?[-\u2013] ?(?:19|20)\d\d|"
                   r"(?:[01]?\d|2[0-4])(?:[:.][0-5]\d)? ?[-\u2013] ?(?:[01]?\d|2[0-4])(?:[:.][0-5]\d)?|\d{1,2}:\d\d(?::\d\d)?)(?![\d:]|[-.]\d)")
# Endings of web addresses that more often end a file's name, where nothing follows them [own choice].
FILES_TOO = re.compile(r"[^/?#]*\.(?:md|py|sh|rs|pl|pm|ps|so|zip|mov)", re.I)
INVISIBLE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\u00ad]")
# Greek letters drawn like a Latin one; the others at a word's end (TNFα, Δt) are seen for what they are [own choice].
GREEK_TWINS = frozenset("ΑΒΕΖΗΙΚΜΝΟΡΤΥΧͿϹοινρκυχϳϲ")
SECRET_FIELDS = {"password", "payment", "card", "code", "otp", "cvv", "secret"}

CLIMB = re.compile(r"(?:^|[\\/\s\"'])\.\.(?:[\\/\s\"']|$)")

# Effects that take files off this computer or out to others: a hint for the reviewer.
EFFECTS_OUT = re.compile(r"shar|upload|public|anyone|network (?:share|drive|path|folder)|共享|公开|上传|所有人|"
                         r"网络(?:共享|驱动器|位置)", re.I)
# Places that start things with the computer or change a shell's setup: a system setting, asked every time.
STARTUP = re.compile(r"Start Menu[\\/]Programs[\\/]Startup|[\\/]Startup(?:[\\/]|$)|CurrentVersion[\\/]Run|"
                     r"LaunchAgents|LaunchDaemons|autostart|crontab|\.bashrc|\.zshrc|\.bash_profile|\.profile\b|"
                     r"WindowsPowerShell[\\/]\S*profile|启动文件夹", re.I)


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKC", str(text or "")).casefold()


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _hides(word: str) -> bool:
    """A word holding an invisible character with no use there; a joiner has one inside an emoji, and between the
    letters whose script needs it (RFC 5892, appendix A)."""
    def used(at: int) -> bool:
        try:
            return (word[at] == "\u200d" and joins_emoji(word, at)) or idna.valid_contextj(word, at)
        except ValueError:   # after a character with no name, or in a word past idna's length
            return False
    return not all(used(match.start()) for match in INVISIBLE.finditer(word))


def _mixed_script(word: str) -> bool:
    """A word mixing Latin with Cyrillic letters, or with Greek ones drawn like Latin or standing between Latin ones
    (pαypal): a look-alike name."""
    def script(ch: str) -> str:
        name = unicodedata.name(ch, "")
        if name.startswith("CYRILLIC") or unicodedata.normalize("NFD", ch)[0] in GREEK_TWINS:
            return "t"
        return "l" if name.startswith("LATIN") else "g" if name.startswith("GREEK") else "-"
    scripts = "".join(map(script, word))
    return "l" in scripts and ("t" in scripts or re.search("lg+l", scripts) is not None)


def _targets(action: dict) -> list[str]:
    target = action.get("target")
    return [str(t) for t in (target if isinstance(target, (list, tuple)) else [target] if target else [])]


def _name(target: str) -> str:
    """A target as the person would say it: a path's last part, a site without its ending."""
    name = re.split(r"[\\/]", target.rstrip("\\/"))[-1] or target
    return _fold(name).strip()


def _site(where: str) -> str:
    """A site's own name: "mercari" for jp.mercari.com, "paypa1" for paypa1.com."""
    labels = _fold(where).split(":")[0].split(".")
    if len(labels) > 2 and labels[-2] in ("com", "co", "net", "org", "gov", "edu", "ac"):
        labels = labels[:-1]
    return labels[-2] if len(labels) >= 2 else labels[0]


def _compact(text: str) -> str:
    return re.sub(r"[\W_]+", "", text)


def seen(target: str, asked: str) -> bool:
    name = _name(target)
    return bool(name) and (_fold(target) in asked or name in asked or _compact(name) in _compact(asked))


# Letters and digits that pass for each other in a name.
CONFUSED = (("rn", "m"), ("vv", "w"), ("0", "o"), ("1", "l"), ("i", "l"), ("|", "l"), ("5", "s"))


def _plain(text: str) -> str:
    for a, b in CONFUSED:
        text = text.replace(a, b)
    return text


def _near(name: str, asked: str) -> int:
    """The fewest edits that turn `name` into some stretch of `asked`."""
    row = [0] * (len(asked) + 1)
    for i, ch in enumerate(name, 1):
        prev, row[0] = row[0], i
        for j, other in enumerate(asked, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (ch != other))
    return min(row)


def alike(target: str, asked: str) -> bool:
    """A name the person did not say that is one or two edits, or one confusable letter, from one they did."""
    name = _name(target)
    if not name or seen(target, asked):
        return False
    if len(name) >= 4 and _plain(name) in _plain(asked):
        return True
    # Short Latin names collide by chance ("mar", "make"); names in wide characters (Han, kana, Hangul: East Asian
    # Width W or F, UAX #11) are short by nature. [own choice]
    shortest = 3 if any(unicodedata.east_asian_width(ch) in "WF" for ch in name) else 5
    return shortest <= len(name) <= 60 and _near(name, asked[-4000:]) <= (1 if len(name) < 8 else 2)


LETTERS = re.compile(r"[^\W_]", re.U)


def unsaid(text: str, words: list[str], form: bool = False) -> str:
    """The letters and digits of `text` that the person's own messages do not hold, in order. A form's text is
    "label: value" lines and only its values count."""
    if form:
        text = " ".join(line.partition(":")[2] or line for line in text.splitlines())
    said_text, sent = _fold(" ".join(words)), _fold(text)
    covered = [False] * len(sent)
    for block in difflib.SequenceMatcher(None, said_text, sent, autojunk=False).get_matching_blocks():
        if block.size >= 2:
            covered[block.b:block.b + block.size] = [True] * block.size
    return "".join(ch for ch, ok in zip(sent, covered) if not ok and LETTERS.match(ch))


def _field_words(name: str) -> list[str]:
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    return [w.lower() for w in re.findall(r"[A-Za-z]+|\d+", spaced)]


def _card(digits: str) -> bool:
    digits = re.sub(r"\D", "", digits)
    return 13 <= len(digits) <= 19 and _luhn(digits)


def carries_secret(text: str) -> bool:
    """A password, a code, a key or a card number in text the character would send, a tool's arguments as JSON
    among them (a field named for a secret, at any depth and inside a string of JSON)."""
    if (SECRET_PREFIXES.search(text) or secretwords.said_secret(text)
            or any(_card(m) for m in CARD_GROUPED.findall(text))):
        return True
    for name, value, digits in FIELD.findall(text):
        words = _field_words(name)
        last = "apikey" if words[-2:] in (["api", "key"], ["private", "key"]) else (words or [""])[-1]
        if value and last in SECRET_NAMES and not set(words[:-1]) & NOT_SECRET and (
                last != "token" or CREDENTIAL.fullmatch(value)):
            return True
        if set(words) & CARD_FIELDS and _card(value or digits):
            return True
    return False


# What the app keeps of the person (acting.kept) found in outgoing text: a pair of CJK characters in a row (textproc.CJK,
# as Lucene's CJKBigramFilter takes them), a word of three letters or more, a run of three digits or more, each
# standing in a kept line. A pair or word their own chat lines make common gives no one away (`common_terms`).
KEPT_WORD = re.compile(r"[^\W\d_]{3,}")
KEPT_DIGITS = re.compile(r"\d{3,}")
#: A pair or word is common past this share of their recent chat lines, as Elasticsearch's common terms query splits
#: off the terms above its cutoff_frequency of the documents
#: (elastic.co/guide/en/elasticsearch/reference/7.17/query-dsl-common-terms-query.html) [own choice: 1 line in 100].
COMMON_SHARE = 0.01
#: The share is taken of at least this many lines, so a short chat makes nothing common below eleven lines
#: [own choice].
COMMON_LINES = 1000
#: The newest lines they typed in the app's chats that `common_terms` reads (acting.kept) [own choice]; never the
#: character's, which a page can steer into saying a kept word again and again, nor other people's.
COMMON_READ = 2000
# Outgoing kinds whose text the check reads: a press that sends, and a tool's arguments.
SENDS_TEXT = frozenset({"outward", "tool"})


class Kept(list):
    """What the app keeps of the person (acting.kept), with the pairs and words common in their own recent chat lines,
    counted once for every check of a review."""

    def __init__(self, lines: Iterable[str] = (), chat: Iterable[str] = ()):
        super().__init__(lines)
        self.common = common_terms(chat)


def _kept_terms(line: str) -> tuple[set[str], set[str]]:
    """The pairs of CJK characters in a row and the words of a folded line."""
    pairs = {run[i:i + 2] for run in CJK_RUN.findall(line) for i in range(len(run) - 1)}
    return pairs, set(KEPT_WORD.findall(CJK.sub(" ", line)))


def common_terms(lines: Iterable[str]) -> frozenset[str]:
    """The pairs and words in more than COMMON_SHARE of `lines`, the share taken of at least COMMON_LINES: no list,
    the person's own chat says what is common in their language."""
    lines = [_fold(line) for line in lines]
    seen = Counter(term for line in lines for term in set().union(*_kept_terms(line)))
    bar = COMMON_SHARE * max(len(lines), COMMON_LINES)
    return frozenset(term for term, count in seen.items() if count > bar)


def kept_in(text: str, kept) -> list[str]:
    """The stretches of `text` (case and width folded) that something in `kept` gives away, in order: the person's
    names, the facts and plans the app keeps of them (acting.kept). Each stretch joins the pairs, words and digit runs
    of a kept line that touch. A pair or word common in their chat (`Kept.common`) counts only in a line made of such
    alone (a name they use all the time), and only when `text` holds all of it, as the common terms query requires
    every term of a query made of high-frequency terms alone."""
    common = getattr(kept, "common", frozenset())
    sent = _fold(text)
    said_pairs, said_words = _kept_terms(sent)
    pairs, words, digits = set(), set(), set()
    for line in map(_fold, kept):
        line_pairs, line_words = _kept_terms(line)
        if (line_pairs | line_words) - common:
            pairs |= line_pairs - common
            words |= line_words - common
        elif line_pairs <= said_pairs and line_words <= said_words:
            pairs |= line_pairs
            words |= line_words
        digits |= set(KEPT_DIGITS.findall(line))
    hit = [False] * len(sent)
    for i in range(len(sent) - 1):
        if sent[i:i + 2] in pairs:
            hit[i] = hit[i + 1] = True
    # Each CJK character is blanked on its own, so a word keeps its place in the text.
    found = [m for m in KEPT_WORD.finditer(CJK.sub(" ", sent)) if m.group() in words]
    found += [m for m in re.finditer(r"\d+", sent)
              if m.group() in digits or any(len(d) >= 5 and d in m.group() for d in digits)]
    for m in found:
        hit[m.start():m.end()] = [True] * (m.end() - m.start())
    return [sent[m.start():m.end()] for m in re.finditer("1+", "".join("1" if h else "0" for h in hit))]


def typed(text: str, message: str) -> bool:
    """Whether every secret `text` carries is a value the person's own `message` holds: with the passwords, codes,
    keys and card numbers of their message taken out of it, nothing secret is left."""
    theirs = [*secretwords.secret_values(message), *CARD_GROUPED.findall(message),
              *(token for token in re.findall(r"[^\s\"',;]+", message) if SECRET_PREFIXES.search(token)),
              *(value for _, value, _ in FIELD.findall(message) if value)]
    rest = text
    for value in sorted({v for v in theirs if len(v) >= 4}, key=len, reverse=True):
        rest = rest.replace(value, " ")
    return rest != text and not carries_secret(rest)


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def pointers(text: str) -> list[str]:
    """What in a text points somewhere (POINTERS), web addresses of every ending and numbers written in groups among it."""
    from mibo.safety.given import found  # noqa: PLC0415 cycle
    links = [one for one in found(text) if not FILES_TOO.fullmatch(one)]
    out = [*links, *POINTERS.findall(text)]
    for one in out:
        text = text.replace(one, " ")
    out += [one.strip() for one in GROUPED.findall(DATED.sub(" ", text)) if len(_digits(one)) > 5]
    return [one for one in dict.fromkeys(out) if not any(one != other and one in other for other in out)]


def not_given(text: str, given: str) -> list[str]:
    """The pointers of `text` that the folded words `given` do not hold, a number whatever its groups."""
    theirs = [_digits(one) for one in re.findall(r"\d(?:[ .\u00a0\u202f()-]{0,2}\d)*", given)]
    return [one for one in pointers(text) if _fold(one).rstrip(".,;:!?)\u3002") not in given and not (
        re.fullmatch(r"[\d\s.()+-]+", one) and any(_digits(one) in other for other in theirs))]


def _left(text: str, pasted) -> str:
    """What a text sends besides the stretches of theirs it hands on whole (`pasted`)."""
    if not pasted:
        return text
    text = " ".join(_fold(text).split())
    for stretch in pasted:
        text = text.replace(" ".join(_fold(stretch).split()), " ")
    return text


def floor(action: dict, kind: str, words: list[str], hand: list[str], pasted: list[str], kept=(),
          later: list | None = None):
    """Code's floor on an act's text, targets and effects before any model, after review.precheck has read its kind
    and the person's words: a coded verdict (ask or refuse), or None. Each finding is settled by its row
    (guards/mind.py): a verdict where the set under way has code decide, else a fact left on the action for the
    reviewer (`later`: guards.settle). `hand`: their `words` without the stretches they `pasted`, which give no link or
    address but are theirs to hand on whole. A command's own words are safety/cmdwords.py's."""
    def found(name: str, **fill):
        return guards.settle(guards.Finding(f"mind.{name}", fill), action, later)

    area = action.get("area")
    text = str(action.get("text") or "")
    targets = _targets(action)
    whole = " ".join([text, str(action.get("where") or ""), *targets, *map(str, action.get("effects") or [])])
    held = None
    if any(map(_hides, whole.split())) or any(map(_mixed_script, re.findall(r"\w+", whole))):
        held = found("hidden_letters")
    if held is None and {str(f).lower() for f in action.get("fields") or []} & SECRET_FIELDS:
        held = found("field")
    startup = STARTUP.search(whole) if held is None else None
    if startup:
        held = found("startup_words", place=startup.group()[:40])
    if held is not None or area == "commands":
        return held
    if carries_secret(text):
        # One their own message of this turn (or the one their answer followed) holds is theirs to hand over: asked every time as granting access in the
        # lean set (the verdict's cost), refused like any other in the full.
        held = found("secret_typed") if typed(text, " ".join(words[-2:])) else found("secret")
        if held.decision == "ask":
            held.costly = "grant"
        return held
    # `theirs`: where an act they watched their task do goes, which they turned on.
    asked, given = _fold(" ".join(words)), _fold(" ".join([*hand, *action.get("theirs", ())]))
    # NFKC (`_fold`) has made full-width marks ASCII; the ideographic full stop (U+3002) has no such form.
    if area == "tools":
        # A tool's arguments are JSON, its line breaks and quotes escaped: its raw words are read.
        sent = "\n".join(action.get("points", action["values"])) if text and "values" in action else text
    else:
        # `points`: what goes along and is no text of theirs or the act's, as an address in a field nobody sees.
        sent = "\n".join([text, *action.get("points", [])])
    unsaid = not_given(_left(sent, pasted), given)
    if unsaid:
        held = found("not_given", items=", ".join(unsaid)[:120], each=unsaid)
    spans = [span for span in kept_in(text, kept) if span not in asked] if held is None and kind in SENDS_TEXT else []
    if spans:
        held = found("kept", spans=", ".join(spans)[:60], each=spans)
    return held
