"""The one person the app's chat is with (runtime/person.json), read by every
chat on the page: short facts with a slot each, plans whose day code works out
from the words they were said in, the gist of the talk, how they want to be
treated, preferences seen once that wait to come up again, hashes of what they
asked to have forgotten, and a trash for what they rewrote themselves.

Nothing is overwritten: a new value in a slot leaves the old fact as past with
its `until` day, and day words are written as dates when a fact is kept
("今天下午拔了智齿" said on 27 Nov is "11-27下午拔了智齿"). The background fold
(consolidate.py) is the one writer of facts and plans; a sent reply only
marks the plans it asked about (`apply_turn`). No model call and no
Agent import."""
from __future__ import annotations

import hashlib
import re
import shutil
import unicodedata
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta, tzinfo
from itertools import pairwise
from pathlib import Path

from . import chatlangs, memstore, ranking, timewords
from .chatlog import REFS_MAX
from .storage import num as _num
from .textproc import _focus_tokens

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
#: The most facts one 记住 keeps; every other fact about them is the fold's.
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
#: A fact of one dated day ("11-27拔了智齿") is past this many days after it ([own choice]); a fact with no day stays
#: until a line of theirs changes or ends it: Graphiti's facts have validity windows set by new information
#: (github.com/getzep/graphiti), and ChatGPT moves what is less important "to the background" (Memory FAQ) rather
#: than calling it past.
DAY_FACT_DAYS = 3
#: Kinds that stay true until changed, dated or not: who someone in their life is outlasts the day it was
#: said with ("室友小雅…11-24跟她吵了一架"), and a health detail said with its date ("11-18确诊了糖尿病") stays among the
#: lines every reply keeps to until their word or a quoted end changes it ([own choice], with design D8's health on by
#: default); what happened on a day and passes (a tooth pulled, a cold) is life.
LASTING_KINDS = ("who", "manner", "like", "dislike", "form", "people", "health")
#: Kinds that say what they want: what they like and do not, the form things come in, how to treat them.
PREFERENCE_KINDS = ("like", "dislike", "form", "manner")
#: Where a fact is the person's own words: Settings' add, rewrite and import, and a 记住 in the chat. A fold never
#: rewrites or ends a preference of theirs.
OWN_SRCS = ("page", "edit", "import", "command")
#: Where a fact is a model's reading of their lines: the fold behind the chats, and the memory tool in a turn
#: (memtool.py). Neither rewrites a preference of theirs, and 撤销 takes back what either kept.
JUDGED_SRCS = ("fold", "turn")
#: The preference groups (偏好: likes, form and manner; 不喜欢), each kept to PREFERENCES_MAX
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
#: A fact is grounded when this share of its characters (CJK) or words
#: occurs in what the person said.
GROUND_SHARE = 0.6
#: A new fact without a slot replaces an old one whose words it carries.
SAME_FACT = 0.6
#: New words that overlap a forgotten thing this much are refused.
TOMB_SHARE = 0.5

# Leading slot parts that say nothing: "family.brother" is "brother".
_SLOT_DROP = frozenset({"user", "person", "owner", "personal", "info", "me", "my", "her",
                        "his", "family", "self", "profile", "the_person", "them"})
# Words that make a plan come round every year.
_YEARLY = re.compile(r"生日|生辰|birthday|誕生日|생일|cumpleaños|anniversaire|geburtstag"
                     r"|aniversário|день рождения", re.IGNORECASE)
# Characters that carry no content, left out of the grounding share.
_STOP_CHARS = frozenset("的了是在我你他她它们們和也就都还還很这這那个個吧呢啊吗嗎呀哦嗯着著过過要会會能说說对對把被给給让讓")
_CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")
_WORD = re.compile(r"[^\W_]{2,}|\d+", re.UNICODE)
# A date the model wrote into a plan's words: the plan keeps its own day.
_DATE_IN_TEXT = re.compile(r"[（(]?\s*(?:\d{4}[-/年.])?\d{1,2}[-/月.]\d{1,2}(?:日|号|號)?"
                           r"(?:\s*[（(]?(?:周|星期|週)[一二三四五六日天][)）]?)?\s*[)）]?")
# Verbs that open a like or a dislike, left off the topic the profile gets; "不喜欢看动漫解说" is 动漫解说.
_LIKE_LEAD = re.compile(r"^(?:最近|也|很|超|特别|特別|非常|挺|还|還|不太|不怎么|不怎麼)*(?:迷上了?|喜欢|喜歡|爱看|愛看|爱吃|愛吃|爱|愛"
                        r"|讨厌|討厭|不喜欢|不喜歡|不爱|不愛|不想看|不看|不吃|怕|受不了|烦|煩|看腻了?|看膩了?"
                        r"|想多?看(?:一?[点點些])?"
                        r"|(?:别|別|不要|不想)再?(?:给我|給我)?(?:推荐?|推薦|推|看|要)了?)(?:看|吃|听|聽|玩|读|讀)?"
                        r"|^(?:really |also )?(?:likes?|loves?|enjoys?|is into|hates?|dislikes?|can'?t stand"
                        r"|(?:don'?t|do not) (?:like|want|enjoy)"
                        r"|wants? (?:to (?:see|read|watch) )?more(?: of| about)?)\s+",
                        re.IGNORECASE)
# Words that make a "like" a dislike: "超讨厌香菜" filed as a like is not one.
_DISLIKE = re.compile(r"讨厌|討厭|不(?:太|怎么|怎麼)?喜(?:欢|歡)|不爱|不愛|不敢|受不了|\bhates?\b|\bdislikes?\b"
                      r"|can['’]?t stand|(?:don['’]?t|do not) (?:like|enjoy)",
                      re.IGNORECASE)
#: Words of not wanting a thing; a "dislike" without them ("反手高远球打不到底线") is no rule for the finds.
_REFUSE = re.compile(_DISLIKE.pattern + r"|腻|别|別|不想|不要|没意思|沒意思|不感兴趣|不感興趣|怕|烦|煩|跳过|跳過"
                     r"|\bavoid|\bno more\b|\bstop\b|\btired of\b|\bboring\b|\bdon['’]?t want\b", re.IGNORECASE)


def refuses(text: str) -> bool:
    return bool(_REFUSE.search(str(text or "")))


# Words of the body's health: an allergy, an illness, a treatment.
_HEALTH = re.compile(r"过敏|過敏|不耐受|生病|病了|疾病|症|药|藥|医院|醫院|医生|醫生|看病|手术|手術|抑郁|抑鬱|焦虑|焦慮|失眠"
                     r"|怀孕|懷孕|牙医|牙醫|智齿|智齒|发烧|發燒|感冒|治疗|治療|复诊|複診|体检|體檢"
                     r"|allerg|intoleran|\bill\b|illness|sick|disease|medicat|\bmeds?\b|hospital|doctor|surgery"
                     r"|diagnos|depress|anxiety|insomnia|pregnan|therapy|アレルギー|病院|薬|알레르기|병원|약을", re.IGNORECASE)


def health(kind: str, text: str) -> bool:
    """A health detail: filed as health, or words of an allergy, an illness or a treatment whatever it was filed under."""
    return kind == "health" or bool(_HEALTH.search(str(text or "")))


# A first person that opens a fact ("我住在闵行"), left off so the page reads it as a note about them.
_FIRST_LEAD = re.compile(r"^(?:我(?![们們])(?:的)?|(?:私|僕|俺|わたし|あたし)(?:は|が|の)|(?:저|나)는\s*|(?:제|내)\s+)")
# Another assistant's way of naming them ("用户喜欢爬山", "User's name is Lin").
_USER_LEAD = re.compile(r"^(?:该?用户(?:的)?|使用者|ユーザー(?:は|の)?|사용자(?:는|의)?\s*|(?:the )?user(?:'s)?\s+)",
                        re.IGNORECASE)


def neutral(text: str) -> str:
    """A fact as it is kept and listed: without the first person or another assistant's "user" that opens it
    ("我对芒果过敏" is "对芒果过敏", "User's name is Lin" is "Name is Lin")."""
    text = str(text or "").strip()
    bare = _USER_LEAD.sub("", _FIRST_LEAD.sub("", text, count=1), count=1).strip(" ，,:：")
    if not bare:
        return text
    return bare[0].upper() + bare[1:] if bare[0].isascii() else bare

#: What a forgotten line becomes in every chat's record, per chat language.
FORGOTTEN = {"en": "(forgotten)", "zh": "（已忘记）", "zh-TW": "（已忘記）", "ja": "（忘れた）",
             "ko": "(잊음)", "es": "(olvidado)", "fr": "(oublié)", "de": "(vergessen)",
             "pt-BR": "(esquecido)", "ru": "(забыто)"}


def _compiled(attr: str) -> list[tuple[str, re.Pattern]]:
    """Each chat language's patterns named `attr` (one source or a tuple of them), compiled."""
    sources = ((code, getattr(spec, attr)) for code, spec in chatlangs.SPECS.items())
    return [(code, re.compile(source, re.IGNORECASE)) for code, value in sources
            for source in (value if isinstance(value, tuple) else (value,)) if source]


_UNSAID_RE = _compiled("unsaid")
_FORGET_THAT_RE = _compiled("forget_that")


def unsaid(text: str) -> re.Match | None:
    """The words of a "don't keep this" anywhere in `text`, in any chat language."""
    for _code, pat in _UNSAID_RE:
        m = pat.search(str(text or ""))
        if m:
            return m
    return None


def forget_that(text: str) -> bool:
    """"Forget what I just said": a forget that names nothing."""
    return any(pat.search(str(text or "").strip()) for _code, pat in _FORGET_THAT_RE)


def dated(text: str, at: float, tz, langs: Iterable[str] = (), said: str | None = None,
          now: float = 0.0) -> tuple[str, str]:
    """`text` with each day word that names one past day written as that day, counted from `at`
    ("今天下午拔了智齿" is "11-27下午拔了智齿"), and the ISO day of the first; (text, "") when none does.
    Words for a longer span ("上周") stay as said. With `said`, a day word not in it was written by
    whoever reworded the line on the day `now` ("昨天" for a line's "今天" read the morning after) and
    counts from `now`."""
    first = ""

    def day_of(m: re.Match, lang: str) -> str:
        nonlocal first
        # "每天早上" is a habit, not a day.
        if re.search(r"(?:每|天天|every|each)\s*\S?$", m.string[max(0, m.start() - 4):m.start()], re.IGNORECASE):
            return m.group(0)
        base = at if said is None or m.group(0) in said else now
        span = timewords.resolve(m.group(0), base, tz, (lang,))
        start = datetime.fromtimestamp(span[0], tz) if span else None
        # One day: "today" and "yesterday"; "last night" runs past midnight and is its evening's day.
        if start is None or span[1] - span[0] > 86400:
            return m.group(0)
        first = first or start.date().isoformat()
        return start.strftime("%m-%d")
    for lang in dict.fromkeys([*langs, *timewords.TABLE]):
        for pat, _kind in timewords.TABLE[lang]:
            text = pat.sub(lambda m, lang=lang: day_of(m, lang), text)
    return " ".join(text.split()), first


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


def _units(text: str) -> set[str]:
    """What grounding compares: CJK characters that carry content, and words."""
    text = str(text or "").lower()
    chars = {c for c in _CJK.findall(text) if c not in _STOP_CHARS}
    words = {w for w in _WORD.findall(_CJK.sub(" ", text)) if len(w) >= 3 or w.isdigit()}
    return chars | words


def _same_stem(a: str, b: str) -> bool:
    """Two forms of one word: a shared start of four letters or more, all but the last two of the shorter
    ("lives" and "live", "trabaja" and "trabajo", "работаю" and "работает")."""
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    return n >= max(4, min(len(a), len(b)) - 2)


def grounded(text: str, sources: str) -> bool:
    """Is `text` made of the words in `sources`: GROUND_SHARE of its content characters and words, a word also in
    another form of it, and for CJK at least one pair of characters in a row."""
    units = _units(text)
    if not units:
        return False
    hay = str(sources or "").lower()
    words = {w for w in _WORD.findall(_CJK.sub(" ", hay)) if len(w) >= 4}

    def found(u: str) -> bool:
        return u in hay or (len(u) >= 5 and not u.isdigit() and not _CJK.match(u)
                            and any(_same_stem(u, w) for w in words))
    if sum(1 for u in units if found(u)) / len(units) < GROUND_SHARE:
        return False
    run = [c for c in str(text).lower() if _CJK.match(c)]
    pairs = {a + b for a, b in pairwise(run)}
    return not pairs or any(p in hay for p in pairs)


_ELLIPSIS = re.compile(r"\.{3,}|…+")
# What parts a fact's words into clauses: a preference with one clause names the thing and no more.
_CLAUSE = re.compile(r"[，,、；;:：]")


def _plain(text: str) -> str:
    """Words only: NFKC, case folded, punctuation and spacing made one space."""
    return " ".join(re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", str(text or "")).casefold()).split())


def holds(line: str, quote: str) -> bool:
    """`quote` is in `line` word for word, case, punctuation and spacing aside; a "..." in it may leave words out
    between its pieces, which come in order. A quote with no content word holds nothing."""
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
            if ((i == 0 or hay[i - 1] == " " or _CJK.match(piece[0]))
                    and (i + len(piece) == len(hay) or hay[i + len(piece)] == " " or _CJK.match(piece[-1]))):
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
    that run on after it with no space ("…周报格式.md里的格式写") are not part of it while they hold no \\ / . or :."""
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
    """`text` when `ok`; else its clauses that are ("住徐汇，咖啡店打工" from "搬到徐汇了": 住徐汇), "" for none."""
    if not text or ok(text):
        return text
    return ("，" if _CJK.search(text) else ", ").join(p for p in re.split(r"\s*[，,；;]\s*", text) if p and ok(p))


# What parts the pieces of a text that repeats a reply: punctuation, a line's end, and a space beside CJK text, which
# has none between its words.
_PIECE = re.compile(rf"[，,、；;:：。\n]+|(?<={_CJK.pattern})\s+|\s+(?={_CJK.pattern})")


def repeats(text: str, own: str, ok: Callable[[str], bool]) -> bool:
    """Whether every piece of `text` is in `own` word for word (`holds`) or passes `ok`: a fact made of the
    character's own reply repeats it, where GROUND_SHARE would let two words in five be new. A piece with no content
    word says nothing to check."""
    pieces = [p for p in _PIECE.split(text) if _units(p)]
    return bool(pieces) and all(holds(own, p) or ok(p) for p in pieces)


def _tokens(text: str) -> set[str]:
    return _focus_tokens(str(text or ""), "zh")


def _share(a: str, b: str) -> float:
    """The part of `a`'s tokens that `b` carries."""
    ta = _tokens(a)
    return len(ta & _tokens(b)) / len(ta) if ta else 0.0


def _clip(text) -> str:
    """One line with single spaces, whole: what is too long was refused before it got here (TEXT_MAX)."""
    return " ".join(str(text or "").split())


def _day(t: float, tz) -> date:
    return datetime.fromtimestamp(t, tz).date()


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


def _holds_place(active: dict, past: dict) -> bool:
    """Whether an active fact stands where a past one was: in its slot, or for one with no slot in much the same
    words (as put_fact replaces one)."""
    slot = slot_key(past.get("slot"))
    if slot:
        return _same_slot(slot_key(active.get("slot")), slot)
    return _share(past["text"], active["text"]) >= SAME_FACT


def _lapses(f: dict, tz) -> float:
    """When an active fact stops being true by itself: a dated day's DAY_FACT_DAYS on; 0 for a fact with no day or
    a lasting one."""
    if f.get("kind") in LASTING_KINDS or not f.get("day"):
        return 0.0
    d = date.fromisoformat(f["day"]) + timedelta(days=DAY_FACT_DAYS + 1)
    return datetime(d.year, d.month, d.day, tzinfo=tz).timestamp()


def format_copy(path: Path, old: int) -> Path:
    """Where person.json of format `old` is kept once before a change of format (`Person.migrate`)."""
    return Path(path).with_name(f"{Path(path).name}.format{old}.bak")


def refresh_copies(path: Path, lose: Callable[[Person], object] | None) -> None:
    """After a forget, or their own change of the talk's summary or topics, no copy of person.json keeps the words
    that went. The daily copy becomes the file as it is now; a copy from before a change of format keeps its own
    content, for going back from a faulty change, less what `lose` takes from it, the same part the change took from
    the file (a forget's items and words, a topic, the summary); after forgetting everything (`lose` None) it goes."""
    memstore.refresh_backup(path)
    for kept in Path(path).parent.glob(f"{Path(path).name}.format*.bak"):
        if lose is None:
            kept.unlink()
            continue
        before = Person(kept)
        lose(before)
        memstore.save_json(kept, before.data)


class Person:
    """runtime/person.json, loaded on first use. A damaged file raises
    memstore.MemoryFileDamaged, as memory.json does."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._data: dict | None = None

    @property
    def data(self) -> dict:
        if self._data is None:
            self.load()
        return self._data

    def load(self) -> dict:
        raw = memstore._read_strict(self.path, lambda d: isinstance(d, dict)) or {}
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
            # What each fold (and the change of format) changed, by ids, for 撤销 on its 记忆已更新 line (`told`).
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

    def manner(self) -> list[str]:
        return [f["text"] for f in self.facts() if f.get("kind") == "manner"]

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

    def keeps(self, kind: str, text: str) -> bool:
        """Whether a new fact may be kept: memory is on, and a health detail only while they keep those."""
        return self.on and (self.data["use"]["health"] or not health(kind, text))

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

    def _set_name(self, slot: str, text: str) -> None:
        """A name fact also names them: "name" or "call_me" with short words, from its first clause
        ("叫小晓，全名林晓": the first of the names); a later clause only when it says what to call them
        ("我叫林晓，叫我小晓就行" sets both)."""
        for i, clause in enumerate(re.split(r"[，,、;；。]", text.strip())):
            clause = clause.strip()
            # "叫我阿杰" is what to call them, whatever slot it came in.
            called = bool(_CALL_LEAD.search(clause))
            if i and not called:
                continue
            value = _NAME_LEAD.sub("", _CALL_LEAD.sub("", clause)).strip(" ，,。.")
            value = re.sub(r"^(?:叫|我是|名字是|名字叫|本名|全名|真名|i'm)\s*", "", value, flags=re.IGNORECASE)
            value = re.sub(r"(?:就行|就好|就可以|好了|吧|です|だよ|입니다|이에요|예요|と呼んで.*|(?:이)?라고 불러.*)$", "",
                           value).strip()
            # "别叫鱼片" names what not to call them.
            if not value or len(value) > 12 or timewords.has_negation(value):
                continue
            if called or slot in ("call_me", "name.call", "name.call_me", "nickname", "name.nickname"):
                self.data["name"]["call_me"] = value
            elif slot in ("name", "name.full", "name.real"):
                self.data["name"]["name"] = value

    def put_fact(self, kind: str, slot: str, text: str, now: float, *, src: str = "fold", conv: str = "",
                 refs: Iterable[int] = (), imp: int = 3, day: str = "", once: bool = False,
                 revises: dict | None = None, source_class: str = "") -> tuple[dict, list[dict]]:
        """Keep one fact: (its row, the facts it ended). A fact in a slot ends the active one of its kind
        there, or one inside it in much the same words; one without a slot ends an older one whose words
        it carries. An ended fact stays as past with its `until`. `day`: the one day the fact is of.
        `revises`: the kept fact these words are a new version of, which they are not held the same as.
        A fold's preference seen `once` waits as a hint until it comes up again (SEEN_APART_S); a hint said again
        is taken into the fact, and a fold never ends a preference the person wrote themselves. `source_class`
        (one of SOURCE_CLASSES): the kind of source a dislike is of, kept on the fact, one already held too."""
        kind = kind if kind in KINDS else "other"
        kind = "dislike" if kind == "like" and _DISLIKE.search(text) else kind
        typed = {"source_class": source_class} if source_class in SOURCE_CLASSES and kind == "dislike" else {}
        # Kept without the first person that opens it; the name is read from the words as said.
        said, slot, text = _clip(text), slot_key(slot), _clip(neutral(text))
        facts = [f for f in self.held() if f is not revises]
        # The same words, or fewer of them in the same slot ("研二" beside "华东师大研二"): nothing new. Said again,
        # a background fact is front.
        same = next((f for f in self.held() if f["text"] == text or (f is not revises and slot and text in f["text"]
                     and _same_slot(slot_key(f.get("slot")), slot))), None)
        if same is not None:
            self._said_again(same, now)
            if slot and not same.get("slot"):
                same["slot"] = slot
            same.update(typed if same.get("kind") == "dislike" else {})
            return same, []
        # Its words already kept as the same kind in another slot ("橘猫" beside "年糕，家里养的橘猫"): nothing new.
        held = next((f for f in facts if f.get("kind") == kind and _share(text, f["text"]) >= SAME_FACT
                     and not (slot and _same_slot(slot_key(f.get("slot")), slot))
                     and timewords.has_negation(text) == timewords.has_negation(f["text"])), None)
        if held is not None:
            self._said_again(held, now)
            held.update(typed)
            return held, []
        hint = None
        if src in JUDGED_SRCS and kind in PREFERENCE_KINDS:
            hint = revises if revises is not None and revises.get("status") == "seen" else next(
                (f for f in self.hints() if f.get("kind") == kind
                 and ((slot and slot_key(f.get("slot")) == slot) or _share(text, f["text"]) >= SAME_FACT)), None)
            # Seen again in the chat it was first seen in, soon after: still one sighting.
            if once and (hint is None or (hint.get("conv") == conv and now - _num(hint.get("born")) < SEEN_APART_S)):
                return self._hint(hint, kind, slot, text, now, conv, refs), []
        if slot:
            # "cat" and "cat.health" are one thing only in much the same words, and never for what happened
            # on one day ("mother" and "mother.visit"). A reply's fact of another kind in the slot is the
            # fold's to file again.
            # A bare preference ("音乐") in the slot or above it is sharpened by one with its qualifier.
            old = [f for f in self.held() if (f.get("kind") in (kind, "other") or f.get("src") == "turn") and (
                slot_key(f.get("slot")) == slot or (_same_slot(slot_key(f.get("slot")), slot)
                and not (day or f.get("day")) and _share(f["text"], text) >= 0.3)
                or (kind in PREFERENCE_KINDS and f.get("kind") == kind and slot.startswith(slot_key(f.get("slot")) + ".")
                    and not _CLAUSE.search(f["text"])))]
        else:
            old = [f for f in self.held() if not f.get("slot") and f.get("kind") in (kind, "other")
                   and _tokens(f["text"]) and _share(f["text"], text) >= SAME_FACT]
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
               **typed, "times": said_before + 1}
        self.data["facts"].append(row)
        # Something new for the day's tidy to read (consolidate.py).
        self.data["fold"]["untidy"] = True
        if kind in ("who", "manner"):
            self._set_name(slot, said)
        self._settle(now, going=leaves, new=row, by_model=src in JUDGED_SRCS)
        self._cap(now)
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

    def merge(self, rows: list[dict], text: str, now: float) -> dict:
        """The tidy's merge: held facts about one thing become one fact of `text`, with the kind and slot of the one
        said last, said when that one was and kept since the first of them, front when one of them was; they are
        past (MERGED). Said as many times as they were together [own choice]: each time one was said, the merged
        fact was. Written as a fold's, so 撤销 takes it back. Its row."""
        last = max(rows, key=lambda f: _num(f.get("at")))
        front = any(f.get("status", "active") == "active" for f in rows)
        row = {"id": memstore.new_id("f", self._ids()), "kind": last.get("kind", "other"),
               "slot": last.get("slot", ""), "text": _clip(text), "at": _num(last.get("at")),
               "born": min(_num(f.get("born") or f.get("at")) for f in rows), "src": "fold",
               "imp": max(f.get("imp", 3) for f in rows), "conv": last.get("conv", ""),
               "refs": list(last.get("refs") or ()), "times": sum(map(times, rows)),
               **({"status": "active"} if front else {"status": BACKGROUND,
                                                      "moved": max(_num(f.get("moved")) for f in rows)})}
        for f in rows:
            self.end_fact(f, now, MERGED)
        self.data["facts"].append(row)
        return row

    def put_plan(self, text: str, due: timewords.Due, now: float, *, conv: str = "",
                 refs: Iterable[int] = ()) -> dict:
        """Keep a dated plan; one already open that says the same thing gets
        the new day and words instead."""
        text = _clip(_DATE_IN_TEXT.sub("", text)) or _clip(text)
        bare = text.replace(due.words, "") if due.words else text
        # Said again on the same day: some words in common beyond the day's own.
        same = next((p for p in self.plans("open", "asked")
                     if _tokens(p["text"]) and (_share(p["text"], text) >= 0.5
                                                or _share(text, p["text"]) >= 0.5
                                                or (p.get("due") == due.due and _share(
                                                    bare, p["text"].replace(str(p.get("said") or "\0"), "")) > 0))),
                    None)
        fields = {"due": due.due, "due_kind": due.kind, "until": due.until, "said": due.words,
                  "said_at": now}
        if same is not None:
            if same.get("due") != due.due:
                self._trash("plan", same, "replaced", now)
                same.update(fields, status="open", asked_at=0.0)
            same["text"] = text if len(text) >= len(same["text"]) else same["text"]
            return same
        row = {"id": memstore.new_id("p", self._ids()), "text": text, **fields,
               "status": "open", "asked_at": 0.0, "yearly": bool(_YEARLY.search(text)),
               "conv": conv, "refs": list(refs)[-REFS_MAX:], "born": now}
        self.data["plans"].append(row)
        self._cap(now)
        return row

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

    def forget(self, hit: Callable[[str], bool], now: float, ids: Iterable[str] = ()) -> list[dict]:
        """Remove every fact, plan, trash row and topic `hit` names, and the
        summary sentences it names; nothing goes to the trash, and the words
        are kept only as hashes. `ids`: items that went from the file itself,
        taken from a copy of it in whatever words the copy holds them. Returns
        what went."""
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
        # A told profile line keeps its words for 撤销; forgotten, its row stays without them so the rows keep their
        # numbers.
        for update in data["updates"]:
            update["rows"] = [{k: v for k, v in r.items() if k != "text"} | {"undone": True}
                              if hit(str(r.get("text") or "")) else r for r in update["rows"]]
        for row in gone:
            self.tomb(row["text"], now)
            if row.get("kind") in ("who", "manner"):
                for key in ("name", "call_me"):
                    if data["name"][key] and data["name"][key] in row["text"]:
                        data["name"][key] = ""
        return gone

    def forget_topic(self, words: str) -> bool:
        """One topic of the talk out, and nothing else in the same words (a fact may say just that); whether it was
        there."""
        topics = self.data["talk"]["topics"]
        self.data["talk"]["topics"] = [t for t in topics if t.get("words") != words]
        return len(self.data["talk"]["topics"]) < len(topics)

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
            put, old = self.put_fact(past.get("kind", "other"), past.get("slot", ""), past["text"], now,
                                     src="edit", conv=past.get("conv", ""), refs=past.get("refs") or ())
            # put_fact's own room-making may have let it go already (PAST_MAX).
            self.data["facts"] = [f for f in self.data["facts"] if f is not past]
            put.update(born=_num(past.get("born")) or put["born"], times=max(times(put), times(past)))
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
            # The person's own words now, a plan's too (no fold's 撤销 takes them).
            now_row.update(src="edit", **({} if "due" in item else {"at": now}))
            item = now_row
        elif row["kind"] == "plan":
            self.data["plans"].append(item)
        else:
            item, gone = self.put_fact(item.get("kind", "other"), item.get("slot", ""), item["text"], now,
                                       src="edit", conv=item.get("conv", ""), refs=item.get("refs") or ())
            item.update(born=_num(row["item"].get("born")) or item["born"], times=max(times(item), times(row["item"])))
        self.data["trash"].remove(row)
        return item, gone

    # ---- what a fold changed, told with 撤销 ----------------------------------------

    def told(self, rows: list[dict], now: float) -> str:
        """Keep what one fold changed (rows of {"op": add | change | end | back, "id", ...}, ids only, so a forget
        leaves nothing here; an "unsay" row, a profile line no fact held, keeps its "kind" and "text", which a forget
        takes) for its 记忆已更新 line's 撤销, which `undo` checks against it; its id."""
        uid = memstore.new_id("u", (u.get("id") for u in self.data["updates"]))
        self.data["updates"].append({"id": uid, "at": now, "rows": rows})
        return uid

    def undo(self, uid: str, n: int, now: float) -> tuple[list[dict], list[dict]] | None:
        """撤销 on row `n` of the 记忆已更新 line `uid`: only what that fold did, while it still stands. An added fact
        goes; a change's new words go and what it replaced is true again; an ended fact is true again; a fact brought
        back is past again; a plan comes back as it was; a profile line taken out is kept as an item of theirs, which
        the profile is told anew. (the facts that went or became past, the facts true again); None when the line, the
        row or the item is gone or was changed since. What is true again never waits for room: what gives way for it
        does (`_settle`)."""
        update = next((u for u in self.data["updates"] if u.get("id") == uid), None)
        rows = update["rows"] if update is not None else []
        row = rows[n] if 0 <= n < len(rows) and not rows[n].get("undone") else None
        if row is not None and row.get("op") == "unsay":
            put, old = self.put_fact(str(row.get("kind")), "", row["text"], now, src="edit")
            row["undone"] = True
            return old, [put]
        item = self.get(str(row.get("id"))) if row is not None else None
        if item is None:
            return None
        op, done = row.get("op"), None
        if "due" in item:
            done = ([], []) if self._undo_plan(row, item) else None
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
        return done

    def _undo_plan(self, row: dict, plan: dict) -> bool:
        """撤销 of a fold's plan row: an added plan goes, a moved one gets its day back from the trash, a done or
        cancelled one is open (or asked) again. Whether it was: never once the person rewrote or restored it, or its
        day moved since, so their words and a later move are not undone with it."""
        op = row.get("op")
        if plan.get("src") == "edit" or ("due" in row and plan.get("due") != row["due"]):
            return False
        before = next((t for t in self.data["trash"] if t.get("id") == row.get("was")), None)
        if op == "add" and plan.get("status") in ("open", "asked"):
            self.data["plans"].remove(plan)
        elif op == "change" and before is not None:
            self.data["trash"].remove(before)
            plan.clear()
            plan.update(before["item"])
        elif op == "end" and plan.get("status") in ("done", "cancelled"):
            plan["status"] = row.get("from") or "open"
        else:
            return False
        return True

    def migrate(self, now: float) -> list[dict]:
        """A file of an earlier FORMAT, changed once, its daily copy taken first: the facts the 30-day rule for
        `life` alone made past are true again (no day, why "ended", `until` 30 days after `at` within a second, and
        nothing active in their place) [own choice]. The rows for the 记忆已更新 line ([] for none); nothing else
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
        and the words before go to the trash. (the row, the row as it was)."""
        row = self.get(item_id)
        text = _clip(text)
        if row is None or not text:
            return None
        before = dict(row)
        self._trash("plan" if "due" in row else "fact", row, "edited", now)
        row.update(text=text, at=now, src="edit", **({"kind": kind} if kind and "due" not in row else {}))
        self.data["fold"]["untidy"] = True
        if "due" not in row:
            row.pop("day", None)
            row.update({"day": day} if day else {})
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
                due = date.fromisoformat(plan["due"])
                while due < today:
                    due = due.replace(year=due.year + 1)
                plan.update(due=due.isoformat(), until="", status="open", asked_at=0.0)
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
    """The open plans a sent reply asked about: those due by today that the reply shares two words with.
    What the person says of themselves is the fold's. Never saves."""
    asked = []
    today = _day(at, tz).isoformat()
    said = _tokens(reply)
    for plan in store.plans("open"):
        if str(plan.get("due") or "9") <= today and len(_tokens(plan["text"]) & said) >= 2:
            store.mark_asked(plan, at)
            asked.append(plan)
    return asked


def topic_of(text: str) -> str:
    """A like's or a dislike's thing, without the verb: "喜欢羽毛球" is 羽毛球, "想多看猫的内容" is 猫."""
    # "我不喜欢看动漫解说": not the person either.
    bare = re.sub(r"^(?:我(?![们們])|i\s+(?=\w))", "", str(text or "").strip(), flags=re.IGNORECASE)
    # "动漫解说，看腻了": the thing, not why.
    topic = re.split(r"[，,；;。（(]", _LIKE_LEAD.sub("", bare).strip(" ，,。."))[0]
    topic = re.sub(r"(?<=[^\x00-\x7f])(?:的?(?:内容|內容|东西|東西)|了|啦)$|\s+(?:content|stuff|things)$", "", topic,
                   flags=re.IGNORECASE)
    return topic.strip() or str(text or "")


def form_of(text: str) -> tuple[bool | None, str | None]:
    """(short, kind) a form fact asks for: short or long things, videos or text."""
    low = str(text or "").lower()
    short = (True if re.search(r"短|几分钟|幾分鐘|别太长|別太長|short|brief|quick", low)
             else False if re.search(r"长视频|長視頻|长文|長文|long", low) else None)
    # "不爱看长文章" wants short things.
    short = True if short is False and timewords.has_negation(low) else short
    kind = ("video" if re.search(r"视频|視頻|video|片子", low)
            else "text" if re.search(r"文章|文字|帖子|article|text|read", low) else None)
    # "视频太长，短点的" is about length: the videos are what they watch, not a wish against text.
    return short, None if short is not None else kind


def about_of(slot: str, text: str) -> str:
    """What a dislike is about, for the profile: topic, source, kind or length.
    A kind only when the thing itself is one ("不看视频"), not a topic's videos."""
    low = f"{slot} {text}".lower()
    if re.search(r"length|长度|長度|太长|太長|长视频|長視頻|\bshort\b|\blong\b", low):
        return "length"
    if re.search(r"source|site|channel|来源|來源|网站|網站|up主|频道|頻道", low):
        return "source"
    if re.fullmatch(r"(?:看|读|讀)?(?:视频|視頻|文章|长文|長文|图文|圖文|videos?|articles?)", topic_of(text).lower()):
        return "kind"
    return "topic"


# Their name and what to call them, in the ten chat languages (`Person._set_name`, personsaid.py).
_NAME_LEAD = re.compile(r"^(?:我的名字(?:是|叫)|我名字(?:是|叫)|我全名(?:是|叫)|我叫|my name is|my name's|i'?m called"
                        r"|je m'appelle|mon nom est|ich hei(?:ß|ss)e|mein name ist|me llamo|mi nombre es"
                        r"|(?:eu )?me chamo|meu nome é|меня зовут|мо[её] имя|(?:私|僕|俺|わたし|あたし)?の?名前は"
                        r"|(?:제|내) 이름은)\s*", re.IGNORECASE)
_CALL_LEAD = re.compile(r"^(?:以后|以後|今后|今後)?(?:请|請)?(?:就)?(?:叫|喊|称呼|稱呼)(?:我|她|他|ta)(?:为|為)?\s*"
                        r"|^(?:please )?call me\s+|^appelle-moi\s+|^nenn mich\s+|^llámame\s+|^me chame de\s+"
                        r"|^зови меня\s+|と呼んで(?:ください|ね)?$|(?:이)?라고 불러(?:줘|주세요)?$", re.IGNORECASE)


# Where a chat line breaks into sentences for a forget.
_SENTENCES = re.compile(r"(?<=[。！？；\n])|(?<=[.!?;] )|(?<=[!?;])(?=\S)")


def hit_sentences(line: str, hit: Callable[[str], bool]) -> int:
    """How many sentences of `line` a forget takes (`scrub`): one when only all of it together names the thing."""
    n = sum(1 for piece in _SENTENCES.split(line) if piece.strip() and hit(piece))
    return n or int(bool(line.strip()) and hit(line))


def scrub(line: str, hit: Callable[[str], bool], code: str) -> str:
    """`line` with each sentence `hit` names put as the forgotten mark (one mark for a run of them); the
    whole line when only all of it together names the thing."""
    mark = FORGOTTEN.get(code, FORGOTTEN["en"])
    out, held = [], False
    for piece in _SENTENCES.split(line):
        if piece.strip() and hit(piece):
            if not held:
                out.append(mark + (" " if piece.endswith(" ") else ""))
            held = True
        else:
            out.append(piece)
            held = held and not piece.strip()
    text = "".join(out).strip()
    return mark if text == line.strip() else text


# ---- forgetting everywhere: what a line must lose ------------------------------

def forget_hit(words: Iterable[str], texts: Iterable[str] = ()) -> Callable[[str], bool]:
    """Whether a chat line holds forgotten words: one of `words` as written
    (two or more characters in CJK, a whole word of three or more letters
    otherwise), or most of one of `texts` (a forgotten fact said again)."""
    words = [w.strip() for w in words if w and w.strip()]
    pats = []
    for w in words:
        if _CJK.search(w):
            if len(w) >= 2:
                pats.append(re.compile(re.escape(w)))
        elif len(w) >= 3:
            pats.append(re.compile(rf"(?<!\w){re.escape(w)}(?!\w)", re.IGNORECASE))
    texts = [t for t in texts if len(_tokens(t)) >= 2]

    def hit(line: str) -> bool:
        line = str(line or "")
        if any(p.search(line) for p in pats):
            return True
        return any(_share(t, line) >= SAME_FACT for t in texts)
    return hit
