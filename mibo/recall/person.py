"""The one person the app's chat is with (runtime/person.json): facts with a slot each, plans, the gist, manners,
preferences waiting to recur, hashes of what they had forgotten, and a trash of what they rewrote. Nothing is
overwritten: a new value leaves the old fact as past with its `until` day. Days are the model's (`day`, `due`). The
fold is the one writer of facts and plans; a sent reply only marks the plans it asked about. No model call."""
from __future__ import annotations

import hashlib
import re
import shutil
import unicodedata
from calendar import isleap
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta, tzinfo
from itertools import pairwise
from pathlib import Path

from mibo.recall import memstore
from mibo.recall.chatlog import REFS_MAX
from mibo.store.storage import num as _num
from mibo.text import i18n, ranking
from mibo.text.textproc import CJK, CJK_RUN, focus_tokens, one_line

FILE = "person.json"
#: 2: a fact with no day no longer lapses by time (`migrate`).
FORMAT = 2
#: What a fact can be about.
KINDS = ("who", "like", "dislike", "form", "life", "people", "health", "manner", "other")
#: The kinds of source a dislike may be of, as the reply model names one (memtool's `source_class`), kept on the fact as
#: a typed field beside its words, as LangMem's profile schemas keep typed fields: "This ensures type safety for stored
#: data" (langchain-ai.github.io/langmem/guides/manage_user_profile/). The first three are what the source catalogue
#: can tell (profile.IN_CLASS); "other" is any kind it cannot, kept and applied to no source.
SOURCE_CLASSES = ("news", "community", "platforms", "other")
#: The media a form fact may ask for, or a dislike be of (the fold's `media`).
MEDIA = ("video", "text")
#: The typed fields a fact may keep beside its words (`typed_fields`): a model's reading of those words, so they go
#: when the person writes other words over them (`Person.edit`).
TYPED = ("source_class", "short", "media", "fewer", "last_day")
#: The lines of one chat kept by number as what a health detail was read from (`Person.health_said`), the newest
#: ([own choice]: far more than a chat says of their health in foryou.MENTION_DAYS).
HEALTH_LINES_MAX = 1000
#: The most facts one “remember” keeps; every other fact about them is the fold's.
OPS_MAX = 3
#: An item is kept whole up to this many characters and refused with the reason past it, never cut ([own choice]:
#: memgate.validate's own bound); mem0 keeps each memory a "self-contained factual statement (15-80 words)"
#: (mem0/configs/prompts.py), and the fold is asked for 60 characters at most.
TEXT_MAX = 200
SLOT_MAX = 40
SUMMARY_MAX = 600
TOPICS_DAYS = 14
TOPICS_MAX = 40
#: Trash, past facts and a fold's told changes can be put back for this long: Claude's memory keeps removed lines
#: "for up to 30 days and may be restored" (support.claude.com, chat search and memory).
TRASH_DAYS = 30
#: An open plan this many days past its day is over.
DONE_AFTER_DAYS = 7
#: The hour from which a plan of today's is likely done, and asked after.
EVENING = 18
#: A fact of one dated day ("11-27 had a wisdom tooth out") is past this many days after it ([own choice]); a fact with no day stays
#: until a line of theirs changes or ends it: Graphiti's facts have validity windows set by new information
#: (github.com/getzep/graphiti), and ChatGPT moves what is less important "to the background" (Memory FAQ) rather
#: than calling it past.
DAY_FACT_DAYS = 3
#: Kinds that stay true until changed, dated or not: who someone in their life is outlasts the day it was
#: said with ("roommate Xiaoya…11-24 had a fight with her"), and a health detail said with its date ("11-18 diagnosed with diabetes") stays among the
#: lines every reply keeps to until their word or a quoted end changes it ([own choice], with design D8's health on by
#: default); what happened on a day and passes (a tooth pulled, a cold) is life.
LASTING_KINDS = ("who", "manner", "like", "dislike", "form", "people", "health")
#: Kinds that say what they want: what they like and do not, the form things come in, how to treat them.
PREFERENCE_KINDS = ("like", "dislike", "form", "manner")
#: Where a fact is the person's own words: Settings' add, rewrite and import, and "command", one kept by a “remember” the
#: app read itself before the memory tool took that over. A fold never rewrites or ends a preference of theirs.
OWN_SRCS = ("page", "edit", "import", "command")
#: Where a fact is a model's reading of their lines: the fold behind the chats, and the memory tool in a turn
#: (memtool.py). Neither rewrites a preference of theirs, and “Undo” takes back what either kept.
JUDGED_SRCS = ("fold", "turn")
#: The preference groups (“Preferences”: likes, form and manner; “Dislikes”), each kept to PREFERENCES_MAX
#: front facts so it stays readable and every reply prompt can carry its manner and form: past that, the fold's
#: least important and longest unsaid move to the background, never one of the person's own.
PREFERENCE_GROUPS = (("like", "form", "manner"), ("dislike",))
PREFERENCES_MAX = 20
#: A preference the fold saw once in passing waits as a hint, shown nowhere, until it comes up again in another
#: chat or SEEN_APART_S after it was first seen; a hint not seen again for SEEN_DAYS goes, and at most SEEN_MAX wait.
SEEN_APART_S = 8 * 3600
SEEN_DAYS = 60
SEEN_MAX = 40
#: Front facts, those in reach of every request ([own choice] number). Past it the fact that gives way first
#: (`Person._least`) moves to the background: ChatGPT manages saved memories by "keeping the most relevant details
#: prioritized and moving less important ones to the background" (help.openai.com, Memory FAQ, as archived
#: 2026-02-25).
FRONT_MAX = 1000
#: A fact that still holds, out of the standing block: read when the message names it, by the memory tool, and in
#: GET /api/person under its own key. Said again or changed by the tool, it is front.
BACKGROUND = "background"
#: Front and background facts together ([own choice]: about 2.5 MB of person.json at the longest items). Past it the
#: fact that gives way first leaves memory for the trash (FADED), and nothing new is ever refused or said to be full:
#: "ChatGPT can now automatically manage your saved memories—no more 'memory full.'" (OpenAI on X, October 2025, as
#: quoted at testingcatalog.com/openai-prepares-automatic-memory-management-for-chatgpt).
KEPT_MAX = 5000
#: Why a fact that left memory for room is in the trash: the least worth keeping on the forgetting curve (MemoryBank,
#: arXiv 2305.10250, `ranking.retention`). Put back by restore for TRASH_DAYS, gone by a forget, as any removal is.
FADED = "faded"
#: Facts that one day of a model's writes (JUDGED_SRCS) may push from the front to the background, and as many from
#: memory to the trash, one fold's op cap: past it a new fact that needs room gives way itself, so a long hostile
#: text pasted as their message cannot push what they really said out of reach or out of memory ("Limit the number
#: of memories that can be inserted in one shot": embracethered.com, 2024).
MOVED_A_DAY = 20
#: Kinds that give way last [own choice]: every request carries them for safety, and they are few.
STAY_KINDS = ("health", "who")
#: Why a fact the daily tidy made one with another is past: its words live on in the merged fact, so no reply reads
#: it as no longer true; GET /api/person lists it with the trash for TRASH_DAYS like any other, as Claude's tidy "merges
#: duplicates… Lines it removes are kept for up to 30 days and may be restored" (support.claude.com, 11817273).
MERGED = "merged"
#: Past facts kept for "where did they live before" and for restore.
PAST_MAX = 200
#: Past facts a reply prompt may carry, when its message names them.
PAST_SHOWN = 3
PLANS_MAX = 60
NEVER_MAX = 500
#: The plans recall shows: due from 3 days ago to 2 weeks ahead.
WINDOW_DAYS = (-3, 14)
PLANS_SHOWN = 5
TOPICS_SHOWN = 5
#: Kinds every reply prompt carries, in this order when the budget runs short:
#: how to treat them, what they cannot have or do not want, who they are.
#: The rest are ranked by the message and placed while the budget lasts.
ALWAYS_KINDS = ("manner", "health", "dislike", "form", "who")
#: A fact is grounded when this share of its pairs of CJK characters and its words occurs in what the person said.
GROUND_SHARE = 0.6
#: A fact holding this many pairs of CJK characters in a row that are not in what they said is not grounded.
NEW_RUN = 3
#: Two facts are much the same words when one carries this share of the other's: one read again from its line, or put
#: back where another stands.
SAME_FACT = 0.6
#: The same for a plan read again from its line ([own choice]: a plan is two or three words, one of them reworded).
SAME_PLAN = 0.5
#: New words that overlap a forgotten thing this much are refused.
TOMB_SHARE = 0.5

#: The slots of a who fact that names them, by the name each sets: their full name, what they want to be called.
NAME_SLOTS = {"name": "name", "name.full": "name", "name.real": "name", "call_me": "call_me",
              "name.call": "call_me", "name.call_me": "call_me", "nickname": "call_me", "name.nickname": "call_me"}
# Leading slot parts that say nothing: "family.brother" is "brother".
_SLOT_DROP = frozenset({"user", "person", "owner", "personal", "info", "me", "my", "her",
                        "his", "family", "self", "profile", "the_person", "them"})
_WORD = re.compile(r"[^\W_]{2,}|\d+", re.UNICODE)


def _without_days(text: str, *days: str) -> str:
    """A plan's words without its own days (YYYY-MM-DD) the model wrote into them for all the rule against it, in
    ISO 8601 form or as the fold writes a day ("12-03"): the plan keeps its days itself, and other numbers stay."""
    for day in filter(None, days):
        text = re.sub(rf"[（(]?(?<![\d-])(?:{day[:4]}-)?{day[5:10]}(?![\d-])[)）]?", "", text)
    return text


def health(kind: str) -> bool:
    """A health detail: what the model filed as health. No words are read."""
    return kind == "health"


#: The date field symbols a day is written with besides - / and . : CLDR's long date formats and yMMMd patterns of the
#: chat languages (unicode.org/reports/tr35/tr35-dates.html; cldr-dates-full 44.1.0, ca-gregorian: zh, zh-TW and ja
#: "y年M月d日", ko "y년 M월 d일" and "y년 MMM d일"). The separators are those of their yMd patterns ("y/M/d", "y. M. d."),
#: which the other six use alone.
DATE_SYMBOLS = {"year": "年년", "month": "月월", "day": "日일"}


def undated(text: str, day) -> str:
    """`text` without the date of `day` (a date or YYYY-MM-DD) written in it, as the model writes a fact's or a plan's
    day into its words ("12-03 had a wisdom tooth out in the afternoon"): what is left is what their line must say (`grounded`)."""
    if not isinstance(day, date):
        try:
            day = date.fromisoformat(str(day or "")[:10])
        except ValueError:
            return str(text or "")
    y, m, d = (DATE_SYMBOLS[k] for k in ("year", "month", "day"))
    pat = (rf"(?<!\d)(?:{day.year}\s*[-/.{y}]\s*)?0?{day.month}\s*[-/.{m}]\s*0?{day.day}(?!\d)(?:\s*[{d}])?"
           rf"|(?<!\d){day.year}(?!\d)")
    return " ".join(re.sub(pat, " ", str(text or "")).split())


def slot_key(slot) -> str:
    """A slot as code compares it: lower case, dot-separated, without the
    leading parts that say nothing."""
    s = re.sub(r"[\s/:>\-]+", ".", str(slot or "").strip().lower())
    parts = [p for p in re.sub(r"[^\w.]+", "", s).split(".") if p]
    while len(parts) > 1 and parts[0] in _SLOT_DROP:
        parts.pop(0)
    return ".".join(parts)[:SLOT_MAX]


def _same_slot(a: str, b: str) -> bool:
    """One slot, or one inside the other ("brother" and "brother.grade")."""
    return bool(a and b) and (a == b or a.startswith(b + ".") or b.startswith(a + "."))


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(CJK.sub(" ", text)) if len(w) >= 3 or w.isdigit()}


def _units(text: str) -> set[str]:
    """What grounding compares: the pairs of CJK characters in a row, a lone one whole (Lucene's CJKBigramFilter, as
    textproc.focus_tokens takes them), and words. No character is left out as common."""
    text = str(text or "").lower()
    pairs = set()
    for run in CJK_RUN.findall(text):
        pairs.update([run] if len(run) == 1 else (a + b for a, b in pairwise(run)))
    return pairs | _words(text)


def _same_stem(a: str, b: str) -> bool:
    """Two forms of one word: a shared start of four letters or more, all but the last two of the shorter
    ("lives" and "live", "trabaja" and "trabajo", "работаю" and "работает")."""
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    return n >= max(4, min(len(a), len(b)) - 2)


def grounded(text: str, sources: str) -> bool:
    """Is `text` made of the words in `sources`: GROUND_SHARE of its pairs of CJK characters and its words, a word
    also in another form of it, and for CJK at least one pair of characters in a row and never NEW_RUN new ones in a
    row. A "not" put into a short line can reach the share; what the line means is the model's to keep (memtool, the
    fold)."""
    units = _units(text)
    if not units:
        return False
    hay = str(sources or "").lower()
    words = {w for w in _WORD.findall(CJK.sub(" ", hay)) if len(w) >= 4}

    def found(u: str) -> bool:
        return u in hay or (len(u) >= 5 and not u.isdigit() and not CJK.match(u)
                            and any(_same_stem(u, w) for w in words))
    if sum(1 for u in units if found(u)) / len(units) < GROUND_SHARE:
        return False
    run = [c for c in str(text).lower() if CJK.match(c)]
    pairs = {a + b for a, b in pairwise(run)}
    if pairs and not any(p in hay for p in pairs):
        return False
    # A clause added to their line (a salary after "I work in Beijing"): NEW_RUN pairs in a row none of which they
    # wrote, read on across punctuation. [own choice]
    new = "".join("n" if r[i:i + 2] not in hay else "." for r in CJK_RUN.findall(str(text).lower())
                  for i in range(len(r) - 1))
    return "n" * NEW_RUN not in new


_ELLIPSIS = re.compile(r"\.{3,}|…+")
# Where the first clause of a preference ends, and what is stripped round it: as _CLAUSE parts clauses, a colon not
# in a time or an address ("6:30", "https://"), and a dash between spaces or a Chinese one (——). [own choice]
_TOPIC_END = re.compile(r"[，,、；;：。（(]|:(?![\d/])|\s[-–—]\s|——")
_TOPIC_STRIP = " ，,。."
# What parts a fact's words into clauses: a preference with one clause names the thing and no more.
_CLAUSE = re.compile(r"[，,、；;:：]")


def _plain(text: str) -> str:
    """Words only: NFKC, case folded, punctuation and spacing made one space."""
    return " ".join(re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", str(text or "")).casefold()).split())


def holds(line: str, quote: str) -> bool:
    """`quote` is in `line` word for word, case, punctuation and spacing aside; a "..." in it may leave words out
    between its pieces, which come in order. A quote with no word holds nothing."""
    pieces = [p for p in map(_plain, _ELLIPSIS.split(str(quote or ""))) if p]
    if not pieces or not _units(" ".join(pieces)):
        return False
    hay, at = _plain(line), 0
    for piece in pieces:
        while True:
            i = hay.find(piece, at)
            if i < 0:
                return False
            at = i + 1
            # A piece starts and ends on a word's edge, unless it is CJK, which has no spaces.
            if ((i == 0 or hay[i - 1] == " " or CJK.match(piece[0]))
                    and (i + len(piece) == len(hay) or hay[i + len(piece)] == " " or CJK.match(piece[-1]))):
                at = i + len(piece)
                break
    return True


# Where a file's place or a web address starts in a fact's words: a drive, a network share, the home folder, a
# scheme, "www."; and what ends the run of characters it is written in.
_PLACE = re.compile(r"[a-z]:[\\/]|\\\\\w|~[\\/]|[a-z][a-z0-9+.-]*://|\bwww\.", re.IGNORECASE)
_PLACE_END = re.compile(r"[\s\"'<>|，。；！？、）】」”’]")


def strays(text: str, sources: Iterable[str]) -> bool:
    """Whether `text` names a file's place or an address further than any of `sources` holds it word for word: a
    fact points only where they said, or where the app itself wrote. GROUND_SHARE lets two words in five be the
    model's own, which is room enough for a whole path nobody gave; so a place is checked by itself, whole. Words
    that run on after it with no space ("…weekly-report-format.md in the format of") are not part of it while they hold no \\ / . or :."""
    low = text.casefold()
    hay = [s.casefold() for s in sources if s]
    for m in _PLACE.finditer(low):
        stop = m.end()
        while True:
            # A name with a space in it goes on while what follows the space is still a path.
            end = _PLACE_END.search(low, stop)
            stop = end.start() if end else len(low)
            after = _PLACE_END.search(low, stop + 1)
            word = low[stop + 1: after.start() if after else len(low)]
            if not (end and low[stop] == " " and re.search(r"[\\/]", word)):
                break
            stop += 1 + len(word)
        run = low[m.start():stop]
        n = len(run)
        while n > len(m.group()) and not any(run[:n] in h for h in hay):
            n -= 1
        if n <= len(m.group()) < len(run) or (n == len(run) and not any(run in h for h in hay)) \
                or re.search(r"[\\/.:]", run[n:]):
            return True
    return False


def said_part(text: str, ok: Callable[[str], bool]) -> str:
    """`text` when `ok`; else its clauses that are ("lives in Xuhui, works at a coffee shop" from "moved to Xuhui": lives in Xuhui), "" for none."""
    if not text or ok(text):
        return text
    return ("，" if CJK.search(text) else ", ").join(p for p in re.split(r"\s*[，,；;]\s*", text) if p and ok(p))


# What parts the pieces of a text that repeats a reply: punctuation, a line's end, and a space beside CJK text, which
# has none between its words.
_PIECE = re.compile(rf"[，,、；;:：。\n]+|(?<={CJK.pattern})\s+|\s+(?={CJK.pattern})")


def repeats(text: str, own: str, ok: Callable[[str], bool]) -> bool:
    """Whether every piece of `text` is in `own` word for word (`holds`) or passes `ok`: a fact made of the
    character's own reply repeats it, where GROUND_SHARE would let two words in five be new. A piece with no word
    says nothing to check."""
    pieces = [p for p in _PIECE.split(text) if _units(p)]
    return bool(pieces) and all(holds(own, p) or ok(p) for p in pieces)


def _every_unit(text: str) -> set[str]:
    """Every CJK character and every word of `text`, none left out as too common."""
    text = str(text or "").lower()
    return set(CJK.findall(text)) | set(re.findall(r"[^\W_]+", CJK.sub(" ", text)))


def _tokens(text: str) -> set[str]:
    return focus_tokens(str(text or ""), "zh")


def _share(a: str, b: str) -> float:
    """The part of `a`'s tokens that `b` carries."""
    ta = _tokens(a)
    return len(ta & _tokens(b)) / len(ta) if ta else 0.0


def _reworded(kept: dict, text: str, conv: str, refs: Iterable[int], line: str) -> bool:
    """Whether `text`, read from their `line` (the chat `conv`'s lines `refs`), says again what `kept` says of that
    line in other words. Two that each hold a word of the line the other leaves out are two things ("math exam and
    physics exam on the 5th"), whatever else they share."""
    if not line or kept.get("conv") != conv or not {r for r in refs if r} & set(kept.get("refs") or ()):
        return False
    said, old, new = _tokens(line), _tokens(kept["text"]), _tokens(text)
    return not ((old - new) & said and (new - old) & said)


def _day(t: float, tz) -> date:
    return datetime.fromtimestamp(t, tz).date()


def _next_year(due: date, today: date, leap: bool) -> date:
    """The next time from `today` on that the yearly day `due` comes round; `leap`: it is a 29 February."""
    while due < today:
        year = due.year + 1
        due = date(year, 2, 29 if isleap(year) else 28) if leap else due.replace(year=year)
    return due


def own(f: dict) -> bool:
    """A preference the person wrote themselves."""
    return f.get("kind") in PREFERENCE_KINDS and f.get("src") in OWN_SRCS


def times(f: dict) -> int:
    """How many times a fact was said: MemoryBank's memory strength S, "initialize[d] with 1 upon its first mention"
    and increased by 1 at each recall (arXiv 2305.10250). A fact from before the count is 1."""
    return int(f.get("times") or 1)


def worth(f: dict, now: float) -> float:
    """How much a held fact is worth keeping (ranking.retention): its importance, and how long since it was last said
    against how many times it was."""
    return ranking.retention(f.get("imp"), f.get("at"), now, times(f))


def akin(a: str, b: str) -> bool:
    """Whether facts of the kinds `a` and `b` may become one fact: one kind, or two of one preference group that
    are both shown as data. A manner is followed by every reply, so it is akin only to a manner: joined with a
    like, the like's words would be followed too."""
    return a == b or ("manner" not in (a, b) and any(a in g and b in g for g in PREFERENCE_GROUPS))


def _uncrowded(f: dict) -> dict:
    if f.get("status") != "past" or f.get("why") != "crowded":
        return f
    return {**{k: v for k, v in f.items() if k not in ("until", "why")}, "status": BACKGROUND,
            "moved": _num(f.get("until"))}


def _back(f: dict) -> None:
    """A past fact true again, as it was."""
    f["status"] = "active"
    f.pop("until", None)
    f.pop("why", None)


def _names_kept(raw: dict) -> dict:
    """The names of a who fact ({"name" or "call_me": the name alone}) as its row keeps them."""
    names = raw.get("names") if isinstance(raw.get("names"), dict) else {}
    return {key: str(names[key]) for key in ("name", "call_me") if names.get(key)}


def _holds_place(active: dict, past: dict) -> bool:
    """Whether an active fact stands where a past one was: in its slot, or for one with no slot in much the same
    words (as put_fact replaces one)."""
    slot = slot_key(past.get("slot"))
    if slot:
        return _same_slot(slot_key(active.get("slot")), slot)
    return _share(past["text"], active["text"]) >= SAME_FACT


def _lapses(f: dict, tz) -> float:
    """When an active fact stops being true by itself: a like said for now after its last day, a dated day's
    DAY_FACT_DAYS on; 0 for a fact with no day or a lasting one."""
    if f.get("last_day"):
        d = date.fromisoformat(f["last_day"]) + timedelta(days=1)
    elif f.get("kind") in LASTING_KINDS or not f.get("day"):
        return 0.0
    else:
        d = date.fromisoformat(f["day"]) + timedelta(days=DAY_FACT_DAYS + 1)
    return datetime(d.year, d.month, d.day, tzinfo=tz).timestamp()


def format_copy(path: Path, old: int) -> Path:
    """Where person.json of format `old` is kept once before a change of format (`Person.migrate`)."""
    return Path(path).with_name(f"{Path(path).name}.format{old}.bak")


def refresh_copies(path: Path, lose: Callable[[Person], object] | None) -> None:
    """After a forget, or their own change of the talk's summary or topics, no copy of person.json keeps the words
    that went. The daily copy becomes the file as it is now; a copy from before a change of format keeps its own
    content, for going back from a faulty change, less what `lose` takes from it, the same part the change took from
    the file (a forget's items and words, a topic, the summary); after forgetting everything (`lose` None) it goes. One
    kept aside as damaged, whose words cannot be told apart, goes with any."""
    memstore.refresh_backup(path)
    for aside in memstore.damaged(path):
        aside.unlink()
    for kept in Path(path).parent.glob(f"{Path(path).name}.format*.bak"):
        if lose is None:
            kept.unlink()
            continue
        before = Person(kept)
        lose(before)
        memstore.save_json(kept, before.data)


class Person:
    """runtime/person.json, loaded on first use. Its daily copy takes the place of a damaged one (memstore.load_json), and
    what was said since is read again, as how far the folds have read is in it."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._data: dict | None = None

    @property
    def data(self) -> dict:
        if self._data is None:
            self.load()
        return self._data

    def load(self) -> dict:
        raw = memstore.load_json(self.path, lambda d: isinstance(d, dict)) or {}
        name = raw.get("name") if isinstance(raw.get("name"), dict) else {}
        talk = raw.get("talk") if isinstance(raw.get("talk"), dict) else {}
        fold = raw.get("fold") if isinstance(raw.get("fold"), dict) else {}
        use = raw.get("use") if isinstance(raw.get("use"), dict) else {}

        def rows(key: str) -> list[dict]:
            value = raw.get(key)
            return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []

        self._data = {
            # A file from before is read as it is and changed once by `migrate`.
            "format": (_num(raw.get("format"), int) or 1) if raw else FORMAT,
            "name": {"name": str(name.get("name") or ""), "call_me": str(name.get("call_me") or "")},
            # A fact from before keeps no count of the replies that shared its words: that guess is gone.
            # One moved out of a full preference group before there was a background was filed as no longer true
            # ("crowded"): it holds, so it is read as a background fact.
            "facts": [{k: v for k, v in _uncrowded(r).items() if k not in ("uses", "used")} for r in rows("facts")
                      if isinstance(r.get("text"), str)],
            "plans": [r for r in rows("plans") if isinstance(r.get("text"), str)],
            "talk": {"summary": str(talk.get("summary") or "")[:SUMMARY_MAX],
                     "at": _num(talk.get("at")),
                     "topics": [t for t in talk.get("topics") or [] if isinstance(t, dict)]},
            "never": [r for r in rows("never") if isinstance(r.get("h"), list)],
            "trash": rows("trash"),
            # What each fold (and the change of format) changed, by ids, for “Undo” on its “Memory updated” line (`told`).
            "updates": [r for r in rows("updates") if isinstance(r.get("rows"), list)],
            "fold": fold,
            # memory/memory-on, -chats, -health: whether what is kept is used and added to, whether past chats are
            # read (ChatGPT's two switches, "Reference saved memories" and "Reference chat history": help.openai.com,
            # Memory FAQ), and whether health details are kept. A file from before the second switch takes it from the first, so
            # memory they had turned off reads no past chat either.
            "use": {"on": use.get("on") is not False, "chats": use.get("chats", use.get("on")) is not False,
                    "health": use.get("health") is not False},
            "followed_day": str(raw.get("followed_day") or ""),
            "migrated": bool(raw.get("migrated")),
            "bak_day": str(raw.get("bak_day") or ""),
        }
        # A name kept before facts carried theirs is the fact's that says it.
        for key, name in self._data["name"].items():
            if name and (row := next((f for f in self._naming(key) if holds(f["text"], name)), None)) is not None:
                row.setdefault("names", {}).setdefault(key, name)
        return self._data

    def save(self) -> None:
        """Written whole; the first write of a local day keeps the file as it
        was in `person.json.bak`."""
        today = date.today().isoformat()
        if self.data["bak_day"] != today and self.path.is_file():
            shutil.copy2(self.path, self.path.with_name(self.path.name + ".bak"))
            self.data["bak_day"] = today
        memstore.save_json(self.path, self.data)

    # ---- reading ---------------------------------------------------------------

    def facts(self, active: bool = True) -> list[dict]:
        return [f for f in self.data["facts"] if not active or f.get("status", "active") == "active"]

    def background(self) -> list[dict]:
        return [f for f in self.data["facts"] if f.get("status") == BACKGROUND]

    def held(self) -> list[dict]:
        """Every fact that holds now: the front ones and the background ones."""
        return [f for f in self.data["facts"] if f.get("status", "active") in ("active", BACKGROUND)]

    @staticmethod
    def _least(pool: Iterable[dict], keep: Iterable[dict], now: float) -> dict:
        """Of `pool`, none of `keep`, the fact that gives way first: a kind that stays (STAY_KINDS) last, a front fact
        after a background one, one of the person's own entries after a model's, and among those the least worth
        keeping (`worth`) [own choice: the order of the tiers]."""
        keep = list(keep)
        return min((f for f in pool if all(f is not k for k in keep)),
                   key=lambda f: (f.get("kind") in STAY_KINDS, f.get("status", "active") == "active",
                                  f.get("src") in OWN_SRCS, worth(f, now)))

    def _moved_today(self, now: float) -> int:
        return sum(1 for f in self.background() if 0 <= now - _num(f.get("moved")) < 86400)

    def _faded_today(self, now: float) -> int:
        return sum(1 for t in self.data["trash"] if t.get("why") == FADED and 0 <= now - _num(t.get("at")) < 86400)

    def _settle(self, now: float, *, keep: Iterable[dict] = (), going: Iterable[dict] = (), new: dict | None = None,
                by_model: bool = False) -> None:
        """The front at FRONT_MAX facts and memory at KEPT_MAX at most, never full: past either the fact that gives
        way first (`_least`) moves to the background, or leaves memory for the trash (FADED), where restore puts it
        back for TRASH_DAYS. Never one of `keep` (put back or said just now) or `new` (kept just now), and `going`
        (about to be past) is not counted. A `new` fact a model kept (`by_model`) after the day's writes made
        MOVED_A_DAY give way at that bound gives way itself instead, so the older ones stay."""
        keep = [*keep, *([new] if new is not None else [])]
        going = list(going)

        def counted(rows: list[dict]) -> list[dict]:
            return [f for f in rows if all(f is not g for g in going)]
        while len(counted(self.facts())) > FRONT_MAX:
            flood = by_model and new is not None and new.get("status") == "active" \
                and self._moved_today(now) >= MOVED_A_DAY
            (new if flood else self._least(counted(self.facts()), keep, now)).update(status=BACKGROUND, moved=now)
        while len(counted(self.held())) > KEPT_MAX:
            flood = by_model and new is not None and any(f is new for f in self.held()) \
                and self._faded_today(now) >= MOVED_A_DAY
            out = new if flood else self._least(counted(self.held()), keep, now)
            self._trash("fact", out, FADED, now)
            self.data["facts"] = [f for f in self.data["facts"] if f is not out]

    def to_front(self, row: dict, now: float) -> None:
        """A background fact in reach of every request again: they said it again, or the tool changed it; what gives
        way for it does (`_settle`)."""
        if row.get("status") == BACKGROUND:
            row["status"] = "active"
            row.pop("moved", None)
            self._settle(now, keep=[row])
            # Its preference group keeps its bound: the one least said gives way for it.
            self._cap(now)

    def _said_again(self, row: dict, now: float) -> None:
        """A held fact said again at `now`: front, and held longer, as MemoryBank's memory strength "increase[s] S by
        1 and reset[s] t to 0" when a memory is recalled (arXiv 2305.10250); a line said no later than it was last
        said (one the memory tool kept in the turn, read again by the fold) is no new mention."""
        if now > _num(row.get("at")):
            row.update(at=now, times=times(row) + 1)
        self.to_front(row, now)

    def hints(self) -> list[dict]:
        """The preferences seen once, waiting to come up again."""
        return [f for f in self.data["facts"] if f.get("status") == "seen"]

    def plans(self, *status: str) -> list[dict]:
        return [p for p in self.data["plans"] if not status or p.get("status", "open") in status]

    def get(self, item_id: str) -> dict | None:
        return next((r for r in self.data["facts"] + self.data["plans"]
                     if r.get("id") == item_id), None)

    def name(self) -> str:
        """What to call them: the name they asked for, else their name."""
        name = self.data["name"]
        return name.get("call_me") or name.get("name") or ""

    @property
    def on(self) -> bool:
        """Memory is used and kept (memory/memory-on); off, what is kept stays and nothing is read or
        added."""
        return self.data["use"]["on"]

    @property
    def chats(self) -> bool:
        """A reply may read past chats (memory/memory-chats); off, the record stays and only the fold reads
        it, while memory is on."""
        return self.data["use"]["chats"]

    def keeps(self, kind: str) -> bool:
        """Whether a new fact or plan of `kind` (the model's) may be kept: memory is on, and a health detail only while
        they keep those."""
        return self.on and (self.data["use"]["health"] or kind != "health")

    def readable(self, rows: list[dict]) -> list[dict]:
        """`rows`, facts or plans, without the health details while they keep none: those stay in the store and out of
        every reply."""
        return rows if self.data["use"]["health"] else [r for r in rows if not health(r.get("kind", ""))]

    def health_said(self, lines: Iterable[tuple[str, int]]) -> None:
        """The lines (chat, number) a model read a health detail from, kept by number alone whatever becomes of the
        detail (refused, ended, forgotten with the chats left as they are), so none is told back to them
        (`tellable`)."""
        marked = self.data["fold"].setdefault("health", {})
        for conv, seq in lines:
            # A line of the memory page has no number: nothing to mark.
            if conv and seq > 0 and seq not in (seqs := marked.setdefault(conv, [])):
                seqs.append(seq)
                del seqs[:-HEALTH_LINES_MAX]

    def tellable(self) -> Callable[[str, int, float, str], bool]:
        """Whether a line of theirs may be told back as why a find is kept: only one a fold read while health details were
        kept, never a health or plan source or a forgotten one; none while memory or health details are off."""
        fold = self.data["fold"]
        if not (self.on and self.data["use"]["health"]):
            return lambda conv, seq, at, text: False
        upto, passed, marked = (fold.get(key) or {} for key in ("upto", "passed", "health"))
        kept = [r for r in self.facts(active=False) + self.plans() if health(r.get("kind", ""))]
        cited = {(r.get("conv"), seq) for r in kept for seq in r.get("refs") or ()}
        details = [tokens for r in kept if len(tokens := _tokens(r["text"])) >= 2]

        def again(text: str) -> bool:
            said = _tokens(text) if details else set()
            return any(len(tokens & said) / len(tokens) >= SAME_FACT for tokens in details)

        def may(conv: str, seq: int, at: float, text: str) -> bool:
            return (int(passed.get(conv) or 0) < seq <= int(upto.get(conv) or 0) and (conv, seq) not in cited
                    and seq not in (marked.get(conv) or ()) and not again(text) and not self.tombed(text, at))
        return may

    def signature(self) -> str:
        """Changes whenever an active fact does."""
        text = "\n".join(sorted(f"{f.get('kind')}:{f['text']}" for f in self.facts()))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    def _ids(self) -> set[str]:
        return {str(r.get("id")) for r in self.data["facts"] + self.data["plans"] + self.data["trash"]}

    # ---- writing ---------------------------------------------------------------

    def _trash(self, kind: str, item: dict, why: str, now: float) -> None:
        self.data["trash"].append({"id": memstore.new_id("t", self._ids()), "kind": kind,
                                   "item": dict(item), "why": why, "at": now})

    def _naming(self, key: str) -> list[dict]:
        """The facts true now that may say their full name, or what they want to be called (`key`), the newest first."""
        rows = [f for f in self.held() if key in _names_kept(f) or NAME_SLOTS.get(slot_key(f.get("slot"))) == key]
        return sorted(rows, key=lambda f: _num(f.get("at")))[::-1]

    def _name_again(self, *rows: dict) -> None:
        """Their name as the facts true now say it, after `rows` came, went or changed: a name goes with its fact, and
        the one before it is back with its own."""
        for key in {k for f in rows for k in (*_names_kept(f), NAME_SLOTS.get(slot_key(f.get("slot")))) if k}:
            self.data["name"][key] = next((n[key] for f in self._naming(key) if key in (n := _names_kept(f))), "")

    def put_fact(self, kind: str, slot: str, text: str, now: float, *, src: str = "fold", conv: str = "",
                 refs: Iterable[int] = (), imp: int = 3, day: str = "", once: bool = False,
                 revises: dict | None = None, name: str = "", line: str = "",
                 fields: dict | None = None) -> tuple[dict, list[dict]]:
        """Keep one fact, ending the one in its slot (kept as past); returns (its row, the facts it ended). A preference
        seen `once` waits as a hint until it recurs; a fold never ends a preference the person wrote themselves. A who
        fact in one of NAME_SLOTS also names them, `name` alone as the model gave it."""
        kind = kind if kind in KINDS else "other"
        typed = typed_fields(kind, fields or {})
        slot, text = slot_key(slot), one_line(text)
        key = NAME_SLOTS.get(slot, "")
        called = self.data["name"].get(key, "")
        # New words with no name of their own keep the one they still say.
        name = one_line(name) or (called if called and holds(text, called) else "")
        names = {"names": {key: name}} if key and name else {}

        def said_again(row: dict) -> tuple[dict, list[dict]]:
            self._said_again(row, now)
            if names:
                row["names"] = {**_names_kept(row), **names["names"]}
                self._name_again(row)
            return row, []
        facts = [f for f in self.held() if f is not revises]
        # The same words, or fewer of them in the same slot ("second-year master student" beside "second-year master student at ECNU"): nothing new. Said again,
        # a background fact is front.
        same = next((f for f in self.held() if f["text"] == text or (f is not revises and slot and text in f["text"]
                     and _same_slot(slot_key(f.get("slot")), slot))), None)
        if same is not None:
            if slot and not same.get("slot"):
                same["slot"] = slot
            same.update(typed if same.get("kind") == kind else {})
            return said_again(same)
        # Its words already kept as the same kind in another slot ("orange cat" beside "Niangao, the orange cat kept at home"): nothing new,
        # every character and word of it there in any order, a Chinese negation or a "not" too. Words that change a kept fact are
        # the model's update, not an add.
        held = next((f for f in facts if f.get("kind") == kind and _every_unit(text) <= _every_unit(f["text"])
                     and not (slot and _same_slot(slot_key(f.get("slot")), slot))), None)
        if held is not None:
            held.update(typed)
            return said_again(held)
        hint = None
        if src in JUDGED_SRCS and kind in PREFERENCE_KINDS:
            hint = revises if revises is not None and revises.get("status") == "seen" else next(
                (f for f in self.hints() if f.get("kind") == kind
                 and ((slot and slot_key(f.get("slot")) == slot) or _share(text, f["text"]) >= SAME_FACT)), None)
            # Seen again in the chat it was first seen in, soon after: still one sighting.
            if once and (hint is None or (hint.get("conv") == conv and now - _num(hint.get("born")) < SEEN_APART_S)):
                return self._hint(hint, kind, slot, text, now, conv, refs), []
        if slot:
            # "cat" and "cat.health" are one thing only as their own words put back, in much the same ones, and never
            # for what happened on one day ("mother" and "mother.visit"): "cat.kiki" is another cat than the "cat"
            # before it. A reply's fact of another kind in the slot is the fold's to file again.
            # A bare preference ("music") in the slot or above it is sharpened by one with its qualifier.
            old = [f for f in self.held() if (f.get("kind") in (kind, "other") or f.get("src") == "turn") and (
                slot_key(f.get("slot")) == slot or (src == "edit" and _same_slot(slot_key(f.get("slot")), slot)
                and not (day or f.get("day")) and _share(f["text"], text) >= 0.3)
                or (kind in PREFERENCE_KINDS and f.get("kind") == kind and slot.startswith(slot_key(f.get("slot")) + ".")
                    and not _CLAUSE.search(f["text"])))]
        else:
            # A second cat in the words of the first is another fact: whether one is no longer true is the model's to
            # say (its update, `revises`). Only words put back, or read again from the line a fact stands on, take the
            # place of much the same ones.
            old = [f for f in self.held() if not f.get("slot") and f.get("kind") in (kind, "other")
                   and _tokens(f["text"]) and _share(f["text"], text) >= SAME_FACT
                   and (src == "edit" or (f.get("src") in JUDGED_SRCS and _reworded(f, text, conv, refs, line)))]
        old = [f for f in old if not (src in JUDGED_SRCS and own(f))]
        # The fact these words are a new version of leaves too (the fold ends it): it makes no room and gives none.
        leaves = [f for f in [revises] if f is not None and f.get("status", "active") in ("active", BACKGROUND)
                  and not any(f is o for o in old) and not (src in JUDGED_SRCS and own(f))]
        if hint is not None:
            self.data["facts"].remove(hint)
        for f in old:
            self.end_fact(f, now, "replaced")
        # What it takes the place of was said before, and a hint was seen once: the thing is said once more, as Mem0's
        # UPDATE keeps the memory it changes (arXiv 2504.19413) [own choice: the most said of them, not their sum].
        said_before = max([times(f) for f in [*old, *leaves]] + [1 if hint is not None else 0])
        row = {"id": memstore.new_id("f", self._ids()), "kind": kind, "slot": slot, "text": text,
               "at": now, "born": _num(hint.get("born")) if hint else now, "src": src, "imp": imp,
               "status": "active", "conv": conv, "refs": list(refs)[-REFS_MAX:], **({"day": day} if day else {}),
               **typed, **names, "times": said_before + 1}
        self.data["facts"].append(row)
        # Something new for the day's tidy to read (consolidate.py).
        self.data["fold"]["untidy"] = True
        self._settle(now, going=leaves, new=row, by_model=src in JUDGED_SRCS)
        self._cap(now)
        self._name_again(row, *old)
        return row, old

    def _hint(self, hint: dict | None, kind: str, slot: str, text: str, now: float, conv: str,
              refs: Iterable[int]) -> dict:
        """A preference seen once, kept as a hint (`hint`, in the newer words, when it was seen before)."""
        if hint is not None:
            hint.update(text=text, slot=slot or hint.get("slot", ""), at=now)
            return hint
        row = {"id": memstore.new_id("f", self._ids()), "kind": kind, "slot": slot, "text": text, "at": now,
               "born": now, "src": "fold", "imp": 3, "status": "seen", "conv": conv, "refs": list(refs)[-REFS_MAX:]}
        self.data["facts"].append(row)
        for gone in sorted(self.hints(), key=lambda f: _num(f.get("at")))[:-SEEN_MAX]:
            self.data["facts"].remove(gone)
        return row

    def end_fact(self, row: dict, now: float, why: str = "ended") -> None:
        """No longer true from `now`: kept as past, with why ("replaced" by a newer value, MERGED into one that
        says it too, else "ended")."""
        row.update(status="past", until=now, why=why)
        self._name_again(row)

    def merge(self, rows: list[dict], text: str, now: float) -> dict:
        """The tidy's merge: held facts about one thing become one fact of `text`, with the kind and slot of the one
        said last, said when that one was and kept since the first of them, front when one of them was; they are
        past (MERGED). Said as many times as they were together [own choice]: each time one was said, the merged
        fact was. Written as a fold's, so “Undo” takes it back. Its row."""
        last = max(rows, key=lambda f: _num(f.get("at")))
        front = any(f.get("status", "active") == "active" for f in rows)
        typed = _merged_fields(last.get("kind", "other"), rows)
        names = {k: v for f in sorted(rows, key=lambda f: _num(f.get("at"))) for k, v in _names_kept(f).items()}
        row = {"id": memstore.new_id("f", self._ids()), "kind": last.get("kind", "other"),
               "slot": last.get("slot", ""), "text": one_line(text), "at": _num(last.get("at")),
               "born": min(_num(f.get("born") or f.get("at")) for f in rows), "src": "fold",
               "imp": max(f.get("imp", 3) for f in rows), "conv": last.get("conv", ""),
               "refs": list(last.get("refs") or ()), "times": sum(map(times, rows)), **typed,
               **({"names": names} if names else {}),
               **({"status": "active"} if front else {"status": BACKGROUND,
                                                      "moved": max(_num(f.get("moved")) for f in rows)})}
        for f in rows:
            self.end_fact(f, now, MERGED)
        self.data["facts"].append(row)
        self._name_again(row)
        return row

    def _same_plan(self, text: str, due: str, but: dict | None = None) -> dict | None:
        """The open plan on the day `due`, not `but`, that says what `text` does: the same words, else one of the two
        holding every word of the other."""
        there = [p for p in self.plans("open", "asked") if p.get("due") == due and p is not but]
        units = _every_unit(text)
        return next((p for p in there if _plain(p["text"]) == _plain(text)), None) or next(
            (p for p in there if (held := _every_unit(p["text"])) and units and (units <= held or held <= units)), None)

    def put_plan(self, text: str, due: str, now: float, *, until: str = "", conv: str = "",
                 refs: Iterable[int] = (), yearly: bool = False, kind: str = "", src: str = "fold",
                 line: str = "") -> dict:
        """Keep a plan on the day `due` (YYYY-MM-DD, its first day, with `until` its last for a span), as the model
        counted it from their words; `yearly` when it comes round every year (a birthday), the model's too, as is
        `kind`, kept when it is "health" (`tellable`); `src` who kept it, as a fact's. One already open that says the
        same thing for the same day is that plan, in the fuller words; another day is another plan (`move_plan`)."""
        text = one_line(_without_days(text, due, until)) or one_line(text)
        typed = {"kind": kind} if health(kind) else {}
        refs = list(refs)
        same = self._same_plan(text, due)
        if same is None:
            # The line a turn kept it from, read again by the fold in words of its own.
            again = [(max(_share(p["text"], text), _share(text, p["text"])), p) for p in self.plans("open", "asked")
                     if p.get("due") == due and _reworded(p, text, conv, refs, line)]
            share, best = max(again, key=lambda a: a[0], default=(0.0, None))
            same = best if share >= SAME_PLAN else None
        if same is not None:
            self._fuller(same, text)
            same.update(typed)
            return same
        row = {"id": memstore.new_id("p", self._ids()), "text": text, "due": due,
               "due_kind": "range" if until else "exact", "until": until, "said": "", "said_at": now, **typed,
               "status": "open", "asked_at": 0.0, "yearly": yearly, "src": src,
               "conv": conv, "refs": refs[-REFS_MAX:], "born": now}
        self.data["plans"].append(row)
        self._cap(now)
        return row

    @staticmethod
    def _fuller(plan: dict, text: str) -> None:
        """`text` for the words of `plan` when it says more, never over the person's own."""
        if plan.get("src") != "edit" and len(text) > len(plan["text"]):
            plan["text"] = text

    def move_plan(self, row: dict, due: str, now: float, *, until: str = "", said_at: float = 0.0,
                  src: str = "fold") -> str:
        """A kept plan on another day, open again, moved by `src`; the plan as it was goes to the trash (the id of
        its row there). The same plan already kept on that day, not in their own words, is that one plan."""
        self._trash("plan", row, "replaced", now)
        was, took = self.data["trash"][-1]["id"], ""
        same = self._same_plan(row["text"], due, but=row)
        if same is not None and same.get("src") != "edit":
            self._trash("plan", same, "replaced", now)
            self.data["plans"].remove(same)
            took = self.data["trash"][-1]["id"]
            self._fuller(row, same["text"])
            row.update({"kind": same["kind"]} if health(same.get("kind", "")) else {})
        row.update(due=due, due_kind="range" if until else "exact", until=until, said="", said_at=said_at or now,
                   status="open", asked_at=0.0, src=src, took=took)
        return was

    def mark_asked(self, row: dict, now: float) -> None:
        row["status"], row["asked_at"] = "asked", now

    def _cap(self, now: float) -> None:
        for group in PREFERENCE_GROUPS:
            rows = [f for f in self.facts() if f.get("kind") in group]
            folded = [f for f in rows if not own(f)]
            # Past a day's moves (MOVED_A_DAY) the newest goes itself, so the older ones stay in reach.
            order = (sorted(folded, key=lambda f: -_num(f.get("born"))) if self._moved_today(now) >= MOVED_A_DAY
                     else sorted(folded, key=lambda f: worth(f, now)))
            for f in order[:max(0, len(rows) - PREFERENCES_MAX)]:
                # It still holds: out of reach of every request, not "no longer true".
                f.update(status=BACKGROUND, moved=now)
        past = sorted((f for f in self.data["facts"] if f.get("status") == "past"), key=lambda f: _num(f.get("until")))
        for f in past[:max(0, len(past) - PAST_MAX)]:
            self.data["facts"].remove(f)
        plans = self.data["plans"]
        if len(plans) > PLANS_MAX:
            gone = sorted((p for p in plans if p.get("status") in ("done", "cancelled")),
                          key=lambda p: str(p.get("due")))[:len(plans) - PLANS_MAX]
            self.data["plans"] = [p for p in plans if p not in gone]

    # ---- forgetting ------------------------------------------------------------

    def tomb(self, text: str, now: float) -> None:
        """Keep hashes of `text`'s words, never the words."""
        hashes = memstore.token_hashes(text)
        if hashes:
            self.data["never"].append({"h": hashes, "at": now})
            del self.data["never"][:-NEVER_MAX]

    def tombed(self, text: str, said_at: float) -> bool:
        """Do `text`'s words, said at `said_at`, overlap by TOMB_SHARE or more a thing forgotten since? A forget blocks
        only what was said before it, so the same thing said again later is kept ([own choice]: no product blocks
        learning a thing again)."""
        mine = set(memstore.token_hashes(text))
        if not mine:
            return False
        return any(len(mine & set(row["h"])) / len(mine) >= TOMB_SHARE
                   for row in self.data["never"] if _num(row.get("at")) >= said_at)

    def beside(self, words: list[str], texts: list[str], ident: str = "") -> list[str]:
        """The kept items near a forget of `words` and `texts` that it does not name: a second cat beside the one
        named. `ident` names one item alone; without it an item is named by holding `words` as written, else by carrying
        the most of `texts`. What another took the place of is no item beside it but its older words, and a hint,
        shown nowhere, is none either: both go by their words."""
        rows = [r for r in self.data["facts"] + self.data["plans"]
                if r.get("status") != "seen" and r.get("why") not in ("replaced", MERGED)]
        near = {r["text"]: max((_share(t, r["text"]) for t in texts), default=0.0) for r in rows}
        if ident:
            left = set(near) - {r["text"] for r in rows if r.get("id") == ident}
        else:
            named = forget_hit(words)
            left = {r["text"] for r in rows if not (named(r["text"]) or named(str(r.get("said") or "")))}
            if left == set(near):
                most = max(near.values(), default=0.0)
                left = {text for text in left if near[text] < max(most, SAME_FACT)}
        return sorted(text for text in left if near[text])

    def forget(self, hit: Callable[[str], bool], now: float, ids: Iterable[str] = ()) -> list[dict]:
        """Remove every fact, plan, trash row and topic `hit` names, and the
        summary sentences it names; nothing goes to the trash, and the words
        are kept only as hashes. `ids`: items that go whatever their words:
        one named by its id, and in a copy of the file what went from the file.
        Returns what went."""
        data = self.data
        ids = set(ids)
        gone = [r for r in data["facts"] + data["plans"]
                if r.get("id") in ids or hit(r["text"]) or hit(str(r.get("said") or ""))]
        data["facts"] = [r for r in data["facts"] if r not in gone]
        data["plans"] = [r for r in data["plans"] if r not in gone]
        data["trash"] = [r for r in data["trash"] if (r.get("item") or {}).get("id") not in ids
                         and not hit(str((r.get("item") or {}).get("text") or ""))]
        topics = data["talk"]["topics"]
        data["talk"]["topics"] = [t for t in topics if not hit(str(t.get("words") or ""))]
        summary = data["talk"]["summary"]
        if summary and hit(summary):
            parts = re.split(r"(?<=[。！？；.!?;\n])\s*", summary)
            data["talk"]["summary"] = "".join(p for p in parts if not hit(p))
        # A told profile line keeps its words for “Undo”; forgotten, its row stays without them so the rows keep their
        # numbers.
        for update in data["updates"]:
            update["rows"] = [{k: v for k, v in r.items() if k != "text"} | {"undone": True}
                              if hit(str(r.get("text") or "")) else r for r in update["rows"]]
        for row in gone:
            self.tomb(row["text"], now)
        named = [r["text"] for r in gone if r.get("kind") in ("who", "manner")]

        def went(name: str) -> bool:
            return bool(name) and (hit(name) or any(name in text for text in named))
        # A forgotten name leaves the facts that say it in other words too.
        for row in [*data["facts"], *(t["item"] for t in data["trash"] if isinstance(t.get("item"), dict))]:
            if names := _names_kept(row):
                row["names"] = {k: n for k, n in names.items() if not went(n)}
        self._name_again(*(r for r in gone if "due" not in r))
        for key, name in data["name"].items():
            if went(name):
                data["name"][key] = ""
        return gone

    def kept_beside(self) -> bool:
        """Whether anything `forget_all` clears is kept beside the facts and plans: a name, the talk's summary and
        topics, what was put aside."""
        data = self.data
        return bool(data["trash"] or data["updates"] or any(data["name"].values()) or data["talk"]["summary"]
                    or data["talk"]["topics"])

    def forget_all(self, now: float) -> int:
        """Everything about them goes; the tombstones stay."""
        data = self.data
        n = len(data["facts"]) + len(data["plans"])
        for row in data["facts"] + data["plans"]:
            self.tomb(row["text"], now)
        data.update(facts=[], plans=[], trash=[], updates=[], name={"name": "", "call_me": ""},
                    talk={"summary": "", "at": 0.0, "topics": []})
        return n

    def restore(self, tid: str, now: float) -> tuple[dict, list[dict]] | None:
        """Put a past fact, a fact that faded for room (FADED), or a fact or plan from before a rewrite, back: words
        rewritten in place come back in place, the words they replace going to the trash; otherwise what holds its
        slot now becomes past in its place, and what gives way for it does. It keeps when it was first said and how
        many times it was. (the row, the facts whose words it took the place of)."""
        past = next((f for f in self.data["facts"] if f.get("id") == tid and f.get("status") == "past"), None)
        if past is not None:
            # The same words back: what the model read them as comes back with them (`fields`).
            put, old = self.put_fact(past.get("kind", "other"), past.get("slot", ""), past["text"], now,
                                     src="edit", conv=past.get("conv", ""), refs=past.get("refs") or (), fields=past)
            # put_fact's own room-making may have let it go already (PAST_MAX).
            self.data["facts"] = [f for f in self.data["facts"] if f is not past]
            put.update(born=_num(past.get("born")) or put["born"], times=max(times(put), times(past)))
            self._named_again(put, past)
            return put, old
        row = next((t for t in self.data["trash"] if t.get("id") == tid), None)
        if row is None:
            return None
        item, gone = dict(row["item"]), []
        now_row = self.get(str(item.get("id")))
        if now_row is not None and now_row.get("status", "active") in ("active", BACKGROUND, "open", "asked"):
            # Rewritten since: one item, with the words before back in place.
            gone = [] if "due" in now_row else [dict(now_row)]
            self._trash(row["kind"], now_row, "edited", now)
            now_row.clear()
            now_row.update(item)
            # The person's own words now, a plan's too (no fold's “Undo” takes them).
            now_row.update(src="edit", **({} if "due" in item else {"at": now}))
            self._name_again(now_row, *gone)
            item = now_row
        elif row["kind"] == "plan":
            self.data["plans"].append(item)
        else:
            item, gone = self.put_fact(item.get("kind", "other"), item.get("slot", ""), item["text"], now,
                                       src="edit", conv=item.get("conv", ""), refs=item.get("refs") or (),
                                       fields=row["item"])
            item.update(born=_num(row["item"].get("born")) or item["born"], times=max(times(item), times(row["item"])))
            self._named_again(item, row["item"])
        self.data["trash"].remove(row)
        return item, gone

    def _named_again(self, put: dict, before: dict) -> None:
        """The names of the fact `before` with its words put back as `put`."""
        if names := _names_kept(before):
            put["names"] = {**_names_kept(put), **names}
            self._name_again(put)

    # ---- what a fold changed, told with “Undo” ----------------------------------------

    def told(self, rows: list[dict], now: float) -> str:
        """Keep what one fold changed (rows of {"op": add | change | end | back, "id", ...}, ids only, so a forget
        leaves nothing here; an "unsay" row, a profile line no fact held, keeps its "kind" and "text", which a forget
        takes, and the typed fields the line had) for its “Memory updated” line's “Undo”, which `undo` checks against it;
        its id."""
        uid = memstore.new_id("u", (u.get("id") for u in self.data["updates"]))
        self.data["updates"].append({"id": uid, "at": now, "rows": rows})
        return uid

    def undo(self, uid: str, n: int, now: float) -> tuple[list[dict], list[dict]] | None:
        """“Undo” on row `n` of the “Memory updated” line `uid`, reversing only what that fold did; returns (facts gone or
        past, facts true again), or None when the line, row or item is gone or changed since."""
        update = next((u for u in self.data["updates"] if u.get("id") == uid), None)
        rows = update["rows"] if update is not None else []
        row = rows[n] if 0 <= n < len(rows) and not rows[n].get("undone") else None
        if row is not None and row.get("op") == "unsay":
            # With what the line asked for (profile.keep_in_step), so the profile is told the same again.
            put, old = self.put_fact(str(row.get("kind")), "", row["text"], now, src="edit", fields=row)
            row["undone"] = True
            return old, [put]
        item = self.get(str(row.get("id"))) if row is not None else None
        if item is None:
            return None
        op, done = row.get("op"), None
        if "due" in item:
            done = ([], []) if self._undo_plan(row, item, now) else None
        elif (op in ("add", "change") and item.get("status", "active") in ("active", BACKGROUND)
              and item.get("src") in JUDGED_SRCS):
            was = [f for f in self.data["facts"] if f.get("id") in (row.get("was") or []) and f.get("status") == "past"]
            self.data["facts"].remove(item)
            for f in was:
                _back(f)
                f["back"] = now
            self._settle(now, keep=was)
            if item.get("src") == "turn":
                # The fold has not read the line it stood on yet: its words leave a forget's hashes, so the fold does
                # not keep them again from what was said before now.
                self.tomb(item["text"], now)
            done = [item], was
        elif op == "end" and item.get("status") == "past":
            _back(item)
            # No line said before now ends it again (consolidate._FoldAnswer.fact_op).
            item["back"] = now
            self._settle(now, keep=[item])
            done = [], [item]
        elif op == "back" and item.get("status", "active") in ("active", BACKGROUND):
            item.update(status="past", until=_num(row.get("until")), why=str(row.get("why") or "ended"))
            done = [item], []
        if done is not None:
            row["undone"] = True
            self._name_again(*done[0], *done[1])
        return done

    def _undo_plan(self, row: dict, plan: dict, now: float) -> bool:
        """“Undo” of a fold's plan row: an added plan goes, a moved one gets its day back from the trash, a done or
        cancelled one is open (or asked) again. Whether it was: never once the person rewrote or restored it, or its
        day moved since, so their words and a later move are not undone with it. What a turn did, its line still unread
        by the fold, is not done again from what was said before now (as `undo` has it for a fact)."""
        op = row.get("op")
        if plan.get("src") == "edit" or ("due" in row and plan.get("due") != row["due"]):
            return False
        before = next((t for t in self.data["trash"] if t.get("id") == row.get("was")), None)
        text, turns = plan["text"], plan.get("src") == "turn"
        if op == "add" and plan.get("status") in ("open", "asked"):
            self.data["plans"].remove(plan)
        elif op == "change" and before is not None:
            self.data["trash"].remove(before)
            # The plan already kept on that day, which the move made one with this.
            took = next((t for t in self.data["trash"] if t.get("id") == plan.get("took")), None)
            if took is not None:
                self.data["trash"].remove(took)
                self.data["plans"].append(took["item"])
            plan.clear()
            plan.update(before["item"], back=now)
        elif op == "end" and plan.get("status") in ("done", "cancelled"):
            plan.update(status=row.get("from") or "open", back=now)
            return True
        else:
            return False
        if turns:
            self.tomb(text, now)
        return True

    def migrate(self, now: float) -> list[dict]:
        """A file of an earlier FORMAT, changed once, its daily copy taken first: the facts the 30-day rule for
        `life` alone made past are true again (no day, why "ended", `until` 30 days after `at` within a second, and
        nothing active in their place) [own choice]. The rows for the “Memory updated” line ([] for none); nothing else
        changes."""
        if self.data["format"] >= FORMAT:
            return []
        if self.path.is_file():
            shutil.copy2(self.path, self.path.with_name(self.path.name + ".bak"))
            self.data["bak_day"] = date.today().isoformat()
            # A lasting copy too, under a name the daily copy never writes: the move changes their real file once.
            kept = format_copy(self.path, self.data["format"])
            if not kept.exists():
                shutil.copy2(self.path, kept)
        rows = []
        # Newest first: of two lapsed in one slot, the later is what was true last.
        for f in sorted((f for f in self.data["facts"] if f.get("status") == "past"), key=lambda f: -_num(f.get("at"))):
            if (f.get("kind") == "life" and not f.get("day") and f.get("why") == "ended"
                    and abs(_num(f.get("until")) - _num(f.get("at")) - 30 * 86400) <= 1
                    and not any(_holds_place(a, f) for a in self.facts())):
                rows.append({"op": "back", "id": f["id"], "until": _num(f.get("until")), "why": "ended"})
                _back(f)
        self.data["format"] = FORMAT
        return rows

    def edit(self, item_id: str, text: str, now: float, kind: str = "", day: str = "") -> tuple[dict, dict] | None:
        """The person's own rewrite of one fact or plan, in place: its slot stays, a fact takes `kind` when given
        (what the new words say it is) and the one day the new words name (`day`), or none, so it passes as they say,
        and the words before go to the trash. Other words keep none of the typed fields a model read the old ones as
        (TYPED): nothing typed is told of them until a model reads them. (the row, the row as it was)."""
        row = self.get(item_id)
        text = one_line(text)
        if row is None or not text:
            return None
        before = dict(row)
        self._trash("plan" if "due" in row else "fact", row, "edited", now)
        row.update(text=text, at=now, src="edit", **({"kind": kind} if kind and "due" not in row else {}))
        self.data["fold"]["untidy"] = True
        if "due" not in row:
            row.pop("day", None)
            row.update({"day": day} if day else {})
            for key in TYPED if text != before["text"] else ():
                row.pop(key, None)
            if names := _names_kept(row):
                row["names"] = {k: n for k, n in names.items() if holds(text, n)}
            self._name_again(row)
        return row, before

    # ---- the daily tidy, code only -----------------------------------------------

    def tidy(self, now: float, tz: tzinfo | None = None) -> bool:
        """Plans long past are done, birthdays come round again, a fact of a day long gone is past, old topics,
        trash, told changes and hints not seen again go. Whether anything changed."""
        today = _day(now, tz)
        changed = False
        for f in self.held():
            lapses = _lapses(f, tz)
            if 0 < lapses <= now:
                self.end_fact(f, lapses)
                changed = True
        for plan in self.plans("open", "asked"):
            try:
                end = date.fromisoformat(plan.get("until") or plan["due"])
            except (KeyError, ValueError):
                continue
            if (today - end).days <= DONE_AFTER_DAYS:
                continue
            changed = True
            if plan.get("yearly"):
                # A 29 February is kept on 28 February of the years that have none, and is the 29th again after them.
                leap = plan.get("leap") or plan["due"].endswith("-02-29")
                due = _next_year(date.fromisoformat(plan["due"]), today, leap)
                plan.update(due=due.isoformat(), until="", status="open", asked_at=0.0, **({"leap": True} if leap else {}))
            else:
                plan["status"] = "done"
        hints = [f for f in self.hints() if now - _num(f.get("at")) >= SEEN_DAYS * 86400]
        for f in hints:
            self.data["facts"].remove(f)
        changed = changed or bool(hints)
        cutoff = (today - timedelta(days=TOPICS_DAYS)).isoformat()
        topics = self.data["talk"]["topics"]
        kept = [t for t in topics if str(t.get("day") or "") >= cutoff][-TOPICS_MAX:]
        trash = [t for t in self.data["trash"] if now - _num(t.get("at")) < TRASH_DAYS * 86400]
        updates = [u for u in self.data["updates"] if now - _num(u.get("at")) < TRASH_DAYS * 86400]
        changed = (changed or len(kept) != len(topics) or len(trash) != len(self.data["trash"])
                   or len(updates) != len(self.data["updates"]))
        self.data["talk"]["topics"], self.data["trash"], self.data["updates"] = kept, trash, updates
        return changed


# ---- the turn's operations -----------------------------------------------------

def apply_turn(store: Person, reply: str, at: float, tz: tzinfo | None) -> list[dict]:
    """The open plans a sent reply asked about: over by then (`over`), shared two words with, in a reply that asks
    something; wishing luck in the morning asks nothing. What the person says of themselves is the fold's. Never saves."""
    asked = []
    if not _ASKS.search(reply):
        return asked
    said = _tokens(reply)
    for plan in store.plans("open"):
        if over(plan, datetime.fromtimestamp(at, tz)) and len(_tokens(plan["text"]) & said) >= 2:
            store.mark_asked(plan, at)
            asked.append(plan)
    return asked


# A question mark, or the か a polite question in Japanese ends with in place of one.
_ASKS = re.compile(r"[?？]|か(?=[。」\s]|$)")


def over(plan: dict, now: datetime) -> bool:
    """Whether a plan's last day has gone by at the local time `now`, or is today and it is evening."""
    try:
        end = date.fromisoformat(plan.get("until") or plan["due"])
    except (KeyError, ValueError):
        return False
    return end < now.date() or (end == now.date() and now.hour >= EVENING)


def topic_of(text: str) -> str:
    """A like's or a dislike's thing: its first clause, as the fold and the memory tool write a preference, the thing
    first ("badminton, two hours every weekend" is badminton). No verb is read off: which words are the thing is the
    model's."""
    text = str(text or "").strip()
    return _TOPIC_END.split(text.strip(_TOPIC_STRIP))[0].strip() or text


def typed_fields(kind: str, op: dict) -> dict:
    """The typed fields a fact of `kind` keeps beside its words, as the model gave them in `op` and no words are read
    for: the kind of source a dislike is of (`source_class`); the length and the medium a form fact asks for, or a
    dislike is of (`short`, `media`); a manner that asks for fewer messages (`fewer`); the last day of a like said
    for now (`last_day`, a YYYY-MM-DD the caller checked: the fold's `until`, where a fact's own `until` is when it
    ended)."""
    out: dict = {}
    if kind == "dislike" and op.get("source_class") in SOURCE_CLASSES:
        out["source_class"] = op["source_class"]
    if kind in ("form", "dislike"):
        if isinstance(op.get("short"), bool):
            out["short"] = op["short"]
        if op.get("media") in MEDIA:
            out["media"] = op["media"]
    if kind == "manner" and op.get("fewer") is True:
        out["fewer"] = True
    if kind == "like" and op.get("last_day"):
        out["last_day"] = op["last_day"]
    return out


def _merged_fields(kind: str, rows: list[dict]) -> dict:
    """The typed fields of the fact that `rows` become (`Person.merge`): its words still say each of them, so what a
    model read each as stands, the last said over the rest. What a like or a dislike is about turns on its fields
    (a wish for now, a kind of source, a length), so those stand only when every one of that kind reads the same."""
    each = [typed_fields(kind, f) for f in sorted(rows, key=lambda f: _num(f.get("at"))) if f.get("kind") == kind]
    if kind in ("like", "dislike"):
        return each[0] if each and all(e == each[0] for e in each) else {}
    return {k: v for e in each for k, v in e.items()}


def form_of(row: dict) -> tuple[bool | None, str | None]:
    """(short, media) a form fact asks for, from its typed fields: short or long things, videos or text."""
    short, media = row.get("short"), row.get("media")
    return short if isinstance(short, bool) else None, media if media in MEDIA else None


def about_of(row: dict) -> str:
    """What a dislike is about, for the profile, from its typed fields: a kind of source, a length, a medium, else
    the topic its words name."""
    short, media = form_of(row)
    return ("source" if row.get("source_class") in SOURCE_CLASSES else "length" if short is not None
            else "kind" if media else "topic")


#: How near each other in a chat line the words of a forgotten fact stand ([own choice]: a fact is TEXT_MAX characters
#: at most, and said in as many again), so a long answer that holds them here and there is not about it.
NEAR_CHARS = 2 * TEXT_MAX
# Where a chat line breaks into sentences for a forget.
_SENTENCES = re.compile(r"(?<=[。！？；\n])|(?<=[.!?;] )|(?<=[!?;])(?=\S)")


def _gone(line: str, hit: Callable[[str], bool]) -> tuple[list[str], set[int]]:
    """(`line` in sentences, the numbers of those a forget takes): each that names the thing, else every run of
    sentences within NEAR_CHARS that names it only together, else all of them."""
    if not hit(line):
        return [line], set()
    pieces = _SENTENCES.split(line)
    taken = {n for n, piece in enumerate(pieces) if hit(piece)}
    near = [] if taken else [(start, end) for start, end in _runs(pieces) if hit("".join(pieces[start:end]))]
    return pieces, taken or {n for start, end in near or [(0, len(pieces))] for n in range(start, end)}


def hit_sentences(line: str, hit: Callable[[str], bool]) -> int:
    """How many sentences of `line` a forget takes (`scrub`); one when they name the thing only together."""
    pieces, taken = _gone(line, hit)
    return sum(1 for n in taken if hit(pieces[n])) or int(bool(taken))


def scrub(line: str, hit: Callable[[str], bool], code: str) -> str:
    """`line` with each sentence a forget takes (`_gone`) put as the forgotten mark, one mark for a run of them."""
    mark = i18n.t("memory.forgottenMark", code)
    out, held = [], False
    pieces, taken = _gone(line, hit)
    for n, piece in enumerate(pieces):
        if n in taken:
            if not held:
                out.append(mark + (" " if piece.endswith(" ") else ""))
            held = True
        else:
            out.append(piece)
            held = held and not piece.strip()
    return "".join(out).strip()


# ---- forgetting everywhere: what a line must lose ------------------------------

def _runs(pieces: list[str]) -> list[tuple[int, int]]:
    """Every longest run of adjacent `pieces` within NEAR_CHARS, one piece at least, as (start, end)."""
    runs, end, size = [], 0, 0
    for start, piece in enumerate(pieces):
        while end < len(pieces) and (end == start or size + len(pieces[end]) <= NEAR_CHARS):
            size += len(pieces[end])
            end += 1
        runs.append((start, end))
        if end == len(pieces):
            break
        size -= len(piece)
    return runs


def _written(words: Iterable[str]) -> list[re.Pattern]:
    """Each of `words` as written: two or more characters in CJK, a whole word of three or more letters otherwise."""
    words = [w.strip() for w in words if w and w.strip()]
    return [re.compile(re.escape(w)) if CJK.search(w) else re.compile(rf"(?<!\w){re.escape(w)}(?!\w)", re.IGNORECASE)
            for w in words if len(w) >= (2 if CJK.search(w) else 3)]


def forget_hit(words: Iterable[str], texts: Iterable[str] = (), beside: Iterable[str] = ()) -> Callable[[str], bool]:
    """Whether a chat line holds forgotten words: one of `words` as written (_written), or most of one of `texts` (a
    forgotten fact said again) in a sentence or within NEAR_CHARS. Never a line that says as much of an item kept
    `beside` it (Person.beside) which says more: a line about the second cat, or about tea ceremonies where a liking
    for tea is forgotten."""
    pats, beside = _written(words), list(beside)
    fuller = _written(t for t in beside if any(p.search(t) for p in pats))
    said = [tokens for t in texts if len(tokens := _tokens(t)) >= 2]
    others = [tokens for t in beside if (tokens := _tokens(t))]

    def written(line: str) -> bool:
        return any(p.search(line) for p in pats) and not any(p.search(line) for p in fuller)

    def carried(line: str) -> bool:
        held = _tokens(line)
        most, what = max(((len(t & held) / len(t), t) for t in said), key=lambda s: s[0], default=(0.0, set()))
        return most >= SAME_FACT and not any(
            (share := len(t & held) / len(t)) > most or (share == most and t > what) for t in others)

    def hit(line: str) -> bool:
        line = str(line or "")
        if written(line):
            return True
        # Most lines hold too few of the words anywhere in them: no sentence of theirs is read.
        low = line.lower()
        if not (any(p.search(line) for p in pats)
                or any(sum(t in low for t in tokens) >= SAME_FACT * len(tokens) for tokens in said)):
            return False
        pieces = _SENTENCES.split(line)
        return any(written(p) or carried(p) for p in pieces) or any(
            carried("".join(pieces[start:end])) for start, end in _runs(pieces))
    return hit
