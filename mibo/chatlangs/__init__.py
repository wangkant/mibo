"""The languages people may chat in, for the few things the agent says or
reads without the model: memory commands, their replies and the line
sent when a model call fails.

The prompts and the bundled data are English or Chinese whatever AGENT_LANG
says. A spec here only decides how a memory command in its language is read and
which language a fixed line answers in. Each language is one module of this
package; `detect` guesses which one a message is written in.
"""
from __future__ import annotations

import importlib
import re
from dataclasses import dataclass, field

#: Every chat language, in the order a memory command is tried: the two the
#: prompts are written in first.
CODES = ("en", "zh", "zh-TW", "ja", "ko", "es", "fr", "de", "pt-BR", "ru")

#: Keys every `Spec.replies` carries, and the placeholders in each.
REPLY_KEYS = ("remember_what", "not_instructions", "noted", "forget_what",
              "nothing_to_forget", "forgotten", "forget_kept", "empty", "recall_head", "secret", "paused",
              "health_off", "private", "full", "too_long")

# "Don't keep this" is read only as a whole clause of a message ([own choice]: no product documents how it reads one
# said inside a message), so "不要记账了" or "I don't remember that" stay conversation. Where a clause starts and ends;
# a verb-last language bounds its end alone.
CLAUSE_START = r"(?:^|(?<=[,.;:!?，。；：！？、\n]))\s*"
CLAUSE_END = r"\s*(?=[,.;:!?，。；：！？、~～…\n]|$)"

@dataclass(frozen=True)
class Spec:
    """One chat language. Regexes are sources, matched case-insensitively."""

    code: str
    # -- memory commands, read right after the persona's name -------------
    #: The keyword of each command. remember and forget take what follows
    #: as the note or the query; recall is the whole message.
    remember: str
    forget: str
    recall: str
    #: Allowed between the name and the command: a vocative particle
    #: ("노바야", "ノヴァちゃん").
    vocative: str = ""
    #: A note that is a standing order to the bot, or an attempt to cancel its
    #: rules, in this language. English and Chinese are in memgate.py.
    instruction: str = ""
    #: A note asking how replies are written (their language, form or length)
    #: in this language: kept only when the person writes it (memgate.validate's
    #: wish). English and Chinese are in memgate.py.
    output: str = ""
    #: What such a wish may be made of in this language, and nothing more
    #: (memgate): the words naming a language, a length or a form of reply,
    #: and the lead, modal and reply-verb words and the small words around
    #: them. English and Chinese are in memgate.py.
    reply_about: str = ""
    reply_words: str = ""
    #: A reply word (reply, answer): with a `reply_about` word anywhere, a note
    #: of the output family whatever its lead or order (memgate).
    reply_verb: str = ""
    #: How to talk to them besides how replies read: tone, how often, what to
    #: call them. A fold keeps a note as manner only when made of these, the
    #: `reply_about` and the `reply_words` (memgate.manner_only).
    manner_about: str = ""
    #: The same two commands with the keyword at the END, for languages that
    #: put the verb last: the note or query is everything before it.
    remember_last: str = ""
    forget_last: str = ""
    #: Lookaheads right after the keyword: reminiscing ("remember when we")
    #: and never mind ("forget it") stay conversation.
    not_a_note: str = ""
    not_a_delete: str = ""
    #: A note or query matching this is a question, not a command.
    question_end: str = r"[?？][\s?？!！.。~～]*$"
    #: Asking words: a forget containing one asks ("what if I forget").
    asking: str = ""
    #: Stripped from the start of a note ("that ", a particle).
    note_lead: str = ""
    #: Stripped from the start of a forget query ("about ").
    query_lead: str = ""
    #: Allowed after the recall phrase, before the closing punctuation.
    recall_tail: str = ""
    #: A forget naming one of these names no note: never mind.
    deictic: frozenset = frozenset()
    #: ...and one naming all of them is too broad to act on.
    everything: frozenset = frozenset()
    #: The saver talking about themself, so the note is about them.
    first_person: str = ""
    # -- the app's own chat with its one person (person.py) -------------------
    #: "Don't keep this", anywhere in a message: the turn keeps nothing.
    unsaid: str = ""
    #: "Forget what I just said": a forget that names nothing.
    forget_that: str = ""
    #: Fillers allowed before a command there ("算了，", "okay").
    lead_in: str = ""
    #: Headings of the "what do you remember" listing: about them, likes,
    #: dislikes, lately, plans, how to treat them.
    kinds: tuple = ()
    # -- what the agent says ---------------------------------------------------
    #: One tuple of variants per `REPLY_KEYS` entry.
    replies: dict = field(default_factory=dict)
    #: Sent when a model call fails on a direct question.
    failure_excuses: tuple = ()
    # -- telling Latin-script languages apart -----------------------------------
    #: Common short words of this language.
    stopwords: frozenset = frozenset()
    #: Letters that, among these languages, point to this one.
    letters: str = ""


SPECS: dict[str, Spec] = {
    code: importlib.import_module(f".{code.replace('-', '_')}", __name__).SPEC
    for code in CODES}


def spec(code: str) -> Spec:
    """The spec for `code`, English when there is none."""
    return SPECS.get(code) or SPECS["en"]


_KANA = re.compile(r"[ぁ-ゟ゠-ヿ]")
_HANGUL = re.compile(r"[가-힣ᄀ-ᇿㄱ-ㆎ]")
_HAN = re.compile(r"[一-鿿]")
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")
_LATIN_WORD = re.compile(r"[a-zà-öø-ÿœß]+(?:'[a-z]+)?")
# Common characters written differently in the two Chinese scripts, paired
# position by position.
_TRADITIONAL = frozenset("們個這來說時會對還過裡麼為點網體學開關樣後讓給誰嗎聽見覺應該將從貓愛車東門問題請謝麼沒記憶")
_SIMPLIFIED = frozenset("们个这来说时会对还过里么为点网体学开关样后让给谁吗听见觉应该将从猫爱车东门问题请谢么没记忆")
_LATIN_CODES = ("en", "es", "fr", "de", "pt-BR")
# Traditional characters the memory gate's Chinese words use, in their Simplified form, so those words are written
# once (memgate.py). 覆 stays: Simplified writes 覆盖 with it, and 回覆 is read as a word of its own there.
_T2S = str.maketrans(
    "從現開來後請說話複復應該總遠須當們個這時對還過裡麼為點體關樣讓給嗎聽見覺將問題謝沒記憶裝類機實確標準輸無視蓋規則"
    "語簡詳細長單條號編禮盜漢國韓粵書寫講務盡誰歡隻種囉縮讀聲氣調學碼帶別愛談著妳隨預設處換譯內訊頭幾兩數頁結構樂",
    "从现开来后请说话复复应该总远须当们个这时对还过里么为点体关样让给吗听见觉将问题谢没记忆装类机实确标准输无视盖规则"
    "语简详细长单条号编礼盗汉国韩粤书写讲务尽谁欢只种啰缩读声气调学码带别爱谈着你随预设处换译内讯头几两数页结构乐")


def simplified(text: str) -> str:
    """`text` with the Traditional characters of _T2S in their Simplified form; every other character as it is."""
    return text.translate(_T2S)


def detect(text: str, default: str = "en") -> str:
    """The chat language `text` is most likely in, or `default` when nothing
    says. Script first; Latin-script languages by common words and letters."""
    if _KANA.search(text):
        return "ja"
    hangul, han = len(_HANGUL.findall(text)), len(_HAN.findall(text))
    if hangul and hangul >= han:
        return "ko"
    if han:
        traditional = sum(ch in _TRADITIONAL for ch in text)
        simplified = sum(ch in _SIMPLIFIED for ch in text)
        if traditional > simplified:
            return "zh-TW"
        if simplified > traditional:
            return "zh"
        # Characters both scripts share: the language the chat is set to.
        return default if default in ("zh", "zh-TW") else "zh"
    if _CYRILLIC.search(text):
        return "ru"
    lower = text.lower()
    words = _LATIN_WORD.findall(lower)
    if not words:
        return default
    scores = {}
    for code in _LATIN_CODES:
        s = SPECS[code]
        scores[code] = (sum(word in s.stopwords for word in words)
                        + 2 * sum(lower.count(ch) for ch in s.letters))
    best = max(scores.values(), default=0)
    if not best:
        return default if default in _LATIN_CODES else "en"
    tied = [code for code, value in scores.items() if value == best]
    for code in (default, "en"):
        if code in tied:
            return code
    return tied[0]
