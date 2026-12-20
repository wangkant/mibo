"""What the character knows of its owner, as short text the owner can read and edit.

`<runtime>/profile.json` holds the owner text (likes, habits, situation), the
character's own "things my owner showed me" note, a lean per catalogue source
(-1..+1, applied to the draw by `situation.supply`) and a few search words the
sources rounds look for (`walk_words`, the stored file's name for them). The
character's core taste is its persona and is never rewritten here.

It starts from the picked topics, an optional free-text answer (which asks the
model at once) and the owner notes, and is rewritten by one model call about
once a week. A line the owner edits is pinned and kept verbatim; a "not this"
they write becomes a hard rule.

What the person says in the chat about their tastes acts at once, in code, with
their words kept: a dislike is a rule (`dislike`; of a kind of source, `dislike_sources`), a like a prior and a search
word (`like`), a wish for short or for one form a term on length and kind
(`form`), and how they want to be treated a pinned "manner" line (`manner`)
that the pick, the pet's remarks and the judge read. A like said
for now ("I want to see more F1 this week") is a wish that runs out after its last day. `forget`
takes any of it out again, and a change asks for a rewrite within the hour.
A card's chip keeps here a lean per feature of the taste model ("leans"), and
a start-over from an earlier version (`reset_at`) still holds; Settings › Privacy keeps the pace the remarks read. The
model calls here, in `sources.judge` and in `recommend` are counted in `<runtime>/character_calls.json`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Iterable
from datetime import date
from pathlib import Path

from mibo.config import setup_wizard as sw
from mibo.feed import life, subjects
from mibo.model import drafting
from mibo.model.llm import purpose
from mibo.recall import person
from mibo.recall.personview import OWNER_MAX, TEXT_EDIT_MAX
from mibo.store import situation
from mibo.store.library import Library
from mibo.store.storage import atomic_write_text
from mibo.text import langs
from mibo.text.textproc import CJK, UNTRUSTED_INPUT_RULES, fence_pages, fence_user_data, one_line, strip_json_fences

logger = logging.getLogger("mibo.profile")

FILE = "profile.json"
CALLS_FILE = "character_calls.json"
FIELDS = ("owner", "character_learned")
LEARNED_LINES = 3
LINE_MAX = 200
FREE_MAX = 1000
WORDS_MIN, WORDS_MAX, WORD_LEN = 3, 5, 40
PINNED_MAX = 30
RULES_MAX = 30
EDITS_MAX = 200
NOTES = 15
LIKED, DISLIKED, DISAGREED = 30, 20, 12
# A rewrite of its own: 25 reactions since the last, or a week with 5.
REWRITE_REACTIONS, WEEK_REACTIONS, WEEK_S = 25, 5, 7 * 86400
# A topic the owner said no to is all but never shown.
AVOID_TOPIC = (-3.0, 100.0)
# A topic they said they like counts as a picked one; a length or a kind they said they do not want, firmly.
LIKE_TOPIC = (1.5, 3.0)
FORM_AGAINST = (-1.5, 10.0)
LIKES_MAX, MANNER_MAX, SAID_LEN = 20, 8, 120
# A like this short becomes one of the search words (CJK carries about three times what Latin letters do).
SEARCH_LEN, SEARCH_LEN_LATIN = 10, 30
# What the person said in the chat asks for a rewrite at most this often.
SAID_GAP_S = 3600
# How often the character speaks on its own (remarks.py): "less" is what Settings › Privacy's switch and asking for
# fewer messages in the chat set; "more" is a value older versions kept, read as "normal".
PACES = ("less", "normal", "more")
# A lean on one of the taste model's features (taste.LEANS): more, less, or not counted at all.
LEANS = (1, -1, 0)


# ------------------------------------------------------------------ the file --

def _path(runtime: Path) -> Path:
    return Path(runtime) / FILE


def _state(runtime: Path) -> dict:
    try:
        saved = json.loads(_path(runtime).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    return saved if isinstance(saved, dict) else {}


def _save(runtime: Path, state: dict) -> None:
    Path(runtime).mkdir(parents=True, exist_ok=True)
    atomic_write_text(_path(runtime), json.dumps(state, ensure_ascii=False, indent=1))


def _seed(runtime: Path, state: dict) -> str:
    """The owner text before any rewrite: the picked topics and the free-text answer."""
    from mibo.feed import reactions as feed  # noqa: PLC0415 cycle
    topics = feed.load_topics(runtime)
    lines = (["Picked topics: " + ", ".join(topics)] if topics else []) + (
        [str(state["free_text"])] if state.get("free_text") else [])
    return "\n".join(lines)


def load(runtime: Path, seed: bool = True) -> dict:
    """{owner, character_learned, source_lean, walk_words, pinned, rules, likes, form, leans, pace, fewer,
    reset_at}; `likes` holds the wishes for now that have not run out (each with its `until`).
    Without `seed`, an owner text not written yet stays empty (the ranking's readers need only the rest)."""
    state = _state(runtime)
    lean = state.get("source_lean") if isinstance(state.get("source_lean"), dict) else {}
    now = life.clock()
    pace = state.get("pace") if state.get("pace") in PACES else "normal"
    return {"owner": str(state.get("owner") or "") or (_seed(runtime, state) if seed else ""),
            "character_learned": str(state.get("character_learned") or ""),
            "source_lean": {str(k): float(v) for k, v in lean.items() if isinstance(v, (int, float))},
            "walk_words": [str(w) for w in state.get("walk_words") or [] if isinstance(w, str)],
            "pinned": [p for p in state.get("pinned") or [] if isinstance(p, dict)],
            "rules": [r for r in state.get("rules") or [] if isinstance(r, dict)],
            "likes": [x for x in state.get("likes") or []
                      if isinstance(x, dict) and x.get("topic") and float(x.get("until") or now) >= now],
            "form": state.get("form") if isinstance(state.get("form"), dict) else {},
            "leans": state.get("leans") if isinstance(state.get("leans"), dict) else {},
            "pace": pace, "fewer": pace == "less",
            "reset_at": float(state.get("reset_at") or 0)}


def rewritten(runtime: Path) -> bool:
    return bool(_state(runtime).get("at"))


def avoided(runtime: Path) -> list[str]:
    """The topics the owner said no to (the taste model gives each the AVOID_TOPIC prior)."""
    return [str(r["topic"]) for r in load(runtime, False)["rules"] if r.get("kind") == "topic" and r.get("topic")]


def hidden_sources(runtime: Path) -> set[str]:
    """The catalogue sources the person said they do not want: by name, and each one a kind of source they said
    they do not want marks (`in_class`). The ranking gives each the hidden source's prior (taste.Priors)."""
    rules = load(runtime, False)["rules"]
    named = {r["key"] for r in rules if r.get("kind") == "hide_source"}
    return named.union(*(in_class(r.get("key")) for r in rules if r.get("kind") == "source_class"))


# A kind of source (person.SOURCE_CLASSES) by what the catalogue holds of each source (feed/sources/base.Source): its
# group, as the catalogue files it, and the platform it reads (web/platforms.py, "the mainstream platforms the app
# knows"). "other" names none: the catalogue has no size, reach or kind of publisher to tell a class by, so a dislike of
# small sites or of blogs is kept and acts on nothing ([own choice] the three; the groups tech, science and culture are
# subjects, which topics hold, and the group video is what a dislike of videos already acts on, `form`).
IN_CLASS = {"news": lambda s: s.group == "news", "community": lambda s: s.group == "community",
            "platforms": lambda s: bool(s.platform)}
CLASS_NAMES = {"news": "news outlets", "community": "forums and communities",
               "platforms": "the large platforms (Bilibili, YouTube, Zhihu and the like)"}


def in_class(name) -> set[str]:
    """The keys of the public catalogue sources the kind of source `name` marks; none for one it cannot tell. The
    person's own feeds are theirs and never in it."""
    test = IN_CLASS.get(name)
    if test is None:
        return set()
    from mibo.feed.sources import catalog  # noqa: PLC0415 cycle
    return {key for key, source in catalog.all_sources([]).items() if test(source)}


def class_applied(name: str) -> str:
    """What a kept dislike of the kind of source `name` does to the recommendations, as the reply model reads it."""
    count = len(in_class(name))
    if count:
        return (f" Recommendations: applied now. The {count} sources the app reads that are {CLASS_NAMES[name]} come "
                "far less; a find from anywhere else (a chat, a feed of their own) is not marked so and stays as it was.")
    # Their words are in `told`, which every judging and picking of a find reads first (`knowing`).
    return (" Recommendations: counted from now. Their words are read each time a find is judged or picked, so finds of "
            "that kind come less; one may still come, since the app's own list of sources has no such kind to mark. "
            "Tell them fewer, not none.")


# ------------------------------------------------- what the person said in chat --

ABOUT = ("topic", "source", "kind", "length")
#: The media a form wish names.
MEDIA = person.MEDIA


def _search_len(word: str) -> int:
    return SEARCH_LEN if CJK.search(word) else SEARCH_LEN_LATIN


def _said(runtime: Path, state: dict, now: float) -> None:
    """Keep a change the person made in the chat: the ranking refits on it at once, and the rewrite follows
    within SAID_GAP_S."""
    state["said_at"] = now
    _save(runtime, state)
    from mibo.feed import taste  # noqa: PLC0415 cycle
    taste.fit(runtime, soon=True)


def like(runtime: Path, what: str, now: float, *, words: str = "", until: float | None = None) -> None:
    """A topic the person said they like (`words`: what they said): a prior the ranking reads at once
    (LIKE_TOPIC) and, when short, a search word. A rule against the same topic goes: they changed
    their mind. Said for now ("I want to see more F1 this week"), it is a wish that runs out at `until` (the end of
    the last day the model gave for it), takes no search word and leaves a lasting like of the same topic as it is."""
    passing = until is not None
    topic = one_line(what)[:WORD_LEN]
    if not topic:
        return
    key = topic.casefold()
    state = _state(runtime)
    rows = [x for x in state.get("likes") or [] if isinstance(x, dict)]
    if passing and any(str(x.get("topic")).casefold() == key and not x.get("until") for x in rows):
        return
    likes = [x for x in rows if str(x.get("topic")).casefold() != key]
    said = {"topic": topic, "words": one_line(words)[:SAID_LEN], "at": now, **({"until": until} if passing else {})}
    state["likes"] = [*likes, said][-LIKES_MAX:]
    state["rules"] = [r for r in state.get("rules") or []
                      if not (r.get("kind") == "topic" and str(r.get("topic")).casefold() == key)]
    if not passing and len(topic) <= _search_len(topic):
        state["walk_words"] = ([topic] + [w for w in state.get("walk_words") or []
                                          if str(w).casefold() != key])[:WORDS_MAX]
    _said(runtime, state, now)


def dislike(runtime: Path, what: str, about: str, now: float, *, words: str = "", short: bool | None = None,
            media: str | None = None) -> None:
    """Something the person said they do not want, `about` one of ABOUT. A topic is a rule the ranking obeys
    at once (AVOID_TOPIC); a source hides the catalogue sources of that name, or is a rule on the name where
    none has it; a kind (`media`: the one they do not want) or a length (`short`: whether it is the short things
    they do not want) is a wish for the other (`form`). A like of the same topic goes, and so does any search word
    holding it."""
    what = one_line(what)[:WORD_LEN]
    if not what:
        return
    if about == "kind" and media in MEDIA:
        form(runtime, None, next(m for m in MEDIA if m != media), now, words=words or what)
        return
    if about == "length" and short is not None:
        # "Too long" wants short things; "too short", long ones.
        form(runtime, not short, None, now, words=words or what)
        return
    key = what.casefold()
    said = {"by": "chat", "words": one_line(words)[:SAID_LEN], "at": now}
    new = []
    if about == "source":
        new = [{"kind": "hide_source", "key": k, **said} for k, source in readable_sources(runtime).items()
               if key == k.casefold() or any(key in name.casefold() for name in source.name)]
    new = new or [{"kind": "topic", "topic": key, **said}]
    state = _state(runtime)
    named = {(r.get("kind"), r.get("key"), r.get("topic")) for r in new}
    state["rules"] = ([r for r in state.get("rules") or []
                       if (r.get("kind"), r.get("key"), r.get("topic")) not in named] + new)[-RULES_MAX:]
    state["likes"] = [x for x in state.get("likes") or [] if str(x.get("topic")).casefold() != key]
    # Nor a search word inside it: searching for "anime" brings the anime commentary they said no to.
    state["walk_words"] = [w for w in state.get("walk_words") or []
                           if key not in str(w).casefold() and str(w).casefold() not in key]
    _said(runtime, state, now)


def dislike_sources(runtime: Path, name: str, now: float, *, words: str = "") -> None:
    """A kind of source the person said they do not want (`name`, one of person.SOURCE_CLASSES), kept as a rule of
    its own with their words, apart from a named source and a topic: the ranking reads it at once on every source the
    kind marks (`hidden_sources`), and on none for one the catalogue cannot tell. A topic rule an earlier version
    made of the same words stays as it was."""
    rule = {"kind": "source_class", "key": name, "by": "chat", "words": one_line(words)[:SAID_LEN], "at": now}
    state = _state(runtime)
    # The same words under another kind before: the kind is replaced, not added to.
    state["rules"] = ([r for r in state.get("rules") or [] if not (
        r.get("kind") == "source_class" and r.get("words") == rule["words"])] + [rule])[-RULES_MAX:]
    _said(runtime, state, now)


def form(runtime: Path, short: bool | None, kind: str | None, now: float, *, words: str = "") -> None:
    """A wish about length (`short`: True for short things, False for long ones) and form (`kind`: one of
    MEDIA); None leaves that part as it was. The ranking's length and kind terms follow it at once (FORM_AGAINST
    on the other)."""
    state = _state(runtime)
    was = state.get("form") if isinstance(state.get("form"), dict) else {}
    state["form"] = {"short": was.get("short") if short is None else bool(short),
                     "kind": kind if kind in MEDIA else was.get("kind"),
                     "words": one_line(words)[:SAID_LEN] or str(was.get("words") or ""), "at": now}
    _said(runtime, state, now)


def manner(runtime: Path, text: str, now: float, *, fewer: bool = False) -> None:
    """How the person wants to be treated, in their words ("call me Ajie, not Fish Fillet", "do not message me all the time when I am busy"): a pinned
    line every prompt that speaks to them reads (`manner_lines`). One asking for fewer messages (`fewer`, the
    model's typed field) sets the pace to "less", as Settings would: the remarks come half as often
    (`load()["fewer"]`)."""
    line = one_line(text)[:LINE_MAX]
    if not line:
        return
    state = _state(runtime)
    pinned = [p for p in state.get("pinned") or [] if isinstance(p, dict)]
    rows = [p for p in pinned if p.get("field") == "manner" and p["text"] != line]
    others = [p for p in pinned if p.get("field") != "manner"]
    state["pinned"] = [*others, *[*rows, {"field": "manner", "text": line, "at": now}][-MANNER_MAX:]][-PINNED_MAX:]
    if fewer:
        state["pace"] = "less"
    _said(runtime, state, now)


def tell(runtime: Path, row: dict, now: float, *, until: float | None = None) -> None:
    """A preference fact of person.json (`row`) as the line it keeps here, read by its typed fields
    (person.typed_fields), never by its words; `until`: the moment a like said for now runs out."""
    kind, text = row.get("kind"), row["text"]
    short, media = person.form_of(row)
    if kind == "like":
        # A like said for now whose last day is over tells the profile nothing.
        if until is None or until > now:
            like(runtime, person.topic_of(text), now, words=text, until=until)
    elif kind == "dislike" and person.about_of(row) == "source":
        dislike_sources(runtime, row["source_class"], now, words=text)
    elif kind == "dislike":
        dislike(runtime, person.topic_of(text), person.about_of(row), now, words=text, short=short, media=media)
    elif kind == "form":
        if short is not None or media is not None:
            form(runtime, short, media, now, words=text)
    elif kind == "manner":
        manner(runtime, text, now, fewer=row.get("fewer") is True)


def unsay(runtime: Path, words: list[str]) -> None:
    """Take out what the person's words `words` put here (a like, a rule, the form wish, a manner line) once the
    fact they were kept as is past: a later word replaced it, or they took it back."""
    said = {one_line(w)[:SAID_LEN] for w in words}
    state = _state(runtime)

    def theirs(row, field: str) -> bool:
        return isinstance(row, dict) and one_line(row.get(field))[:SAID_LEN] in said
    gone = [row for row in state.get("likes") or [] if theirs(row, "words")] + [
        row for row in state.get("rules") or [] if theirs(row, "words")] + [
        row for row in state.get("pinned") or [] if theirs(row, "text") and row.get("field") == "manner"]
    form = theirs(state.get("form"), "words")
    if not (gone or form):
        return
    for key in ("likes", "rules", "pinned"):
        state[key] = [row for row in state.get(key) or [] if not any(row is g for g in gone)]
    if form:
        state.pop("form")
    _said(runtime, state, time.time())


def keep_in_step(runtime: Path, facts: list[dict]) -> list[dict]:
    """Take out each line the chat put here (a like, a rule, the form wish, a manner line) whose words are no fact's of
    its kind in `facts` (the active ones): copies a rewrite or a restore left before they untold the words they
    replaced. Lines set without words (a card's chip, an earlier Settings page) stay. What went, as {"kind", "text"}
    with what the line asked for as a fact's typed fields (person.typed_fields; a like for now with `until`, the
    moment it runs out), so a fact made of it tells the profile the same again."""
    held = {(f.get("kind"), one_line(f["text"])[:SAID_LEN]) for f in facts}
    state = _state(runtime)
    gone: list[dict] = []

    def typed(row: dict) -> dict:
        if row is state.get("form"):
            return {"short": row.get("short"), "media": row.get("kind")}
        return {**({"until": row["until"]} if row.get("until") else {}),
                **({"source_class": row.get("key")} if row.get("kind") == "source_class" else {})}

    def kept(row, key: str, kinds: tuple[str, ...]) -> bool:
        words = " ".join(str(row.get(key) or "").split()) if isinstance(row, dict) else ""
        if not words or any((k, one_line(words)[:SAID_LEN]) in held for k in kinds):
            return True
        gone.append({"kind": kinds[0], "text": words, **{k: v for k, v in typed(row).items() if v is not None}})
        return False
    state["likes"] = [x for x in state.get("likes") or [] if kept(x, "words", ("like",))]
    state["rules"] = [r for r in state.get("rules") or []
                      if not isinstance(r, dict) or r.get("by") != "chat" or kept(r, "words", ("dislike",))]
    state["pinned"] = [p for p in state.get("pinned") or []
                       if not isinstance(p, dict) or p.get("field") != "manner" or kept(p, "text", ("manner",))]
    # A dislike of a length or a kind of things is kept here as the form wish (`dislike`).
    if not kept(state.get("form"), "words", ("form", "dislike")):
        state.pop("form")
    if not gone:
        return []
    _said(runtime, state, time.time())
    return [dict(t) for t in dict.fromkeys(tuple(g.items()) for g in gone)]


def forget_notes(runtime: Path) -> None:
    """Forget everything: the character's notes about them, what it learned from what they showed it, their first-run
    answer, and the lines of those they pinned, all drawn from them."""
    state = _state(runtime)
    for field in ("owner", "character_learned", "free_text"):
        state.pop(field, None)
    state["pinned"] = [p for p in state.get("pinned") or [] if not (isinstance(p, dict) and p.get("field") in FIELDS)]
    _save(runtime, state)


def manner_lines(runtime: Path) -> list[str]:
    """How the person asked to be treated, oldest first."""
    return [str(p["text"]) for p in load(runtime, False)["pinned"] if p.get("field") == "manner"]


def manner_rule(runtime: Path) -> str:
    """The manner lines as a rule for a prompt that speaks to the person; "" when there are none."""
    lines = manner_lines(runtime)
    if not lines:
        return ""
    return ("How your person asked to be treated, in their own words (a later line wins over an earlier one). "
            "Follow it exactly: it comes before your persona's habits, such as what you call them.\n"
            + fence_user_data("\n".join(f"- {line}" for line in lines)))


def liked(runtime: Path) -> list[str]:
    """The topics the person said they like, newest first."""
    return [str(x["topic"]) for x in reversed(load(runtime, False)["likes"])]


def told(runtime: Path) -> list[str]:
    """What the person said in the chat about their tastes, as lines for a prompt."""
    known = load(runtime, False)
    names: dict = {}
    lines = [("Wants more of {} for the next few days" if x.get("until") else "Likes {}").format(x["topic"])
             + (f" (their words: {x['words']})" if x.get("words") else "") for x in reversed(known["likes"])]
    for rule in known["rules"]:
        if rule.get("kind") == "topic":
            lines.append(f"Does not want {rule['topic']}"
                         + (f" (their words: {rule['words']})" if rule.get("words") else ""))
        elif rule.get("kind") == "hide_source" and rule.get("by") == "chat":
            names = names or {k: s.name for k, s in readable_sources(runtime).items()}
            lines.append(f"Does not want things from {names.get(rule['key'], rule['key'])}")
        elif rule.get("kind") == "source_class":
            lines.append(f"Does not want things from {CLASS_NAMES.get(rule.get('key'), 'a kind of source')}"
                         + (f" (their words: {rule['words']})" if rule.get("words") else ""))
    shape = known["form"]
    wants = [w for w in ({True: "short things", False: "longer things"}.get(shape.get("short"), ""),
                         {"video": "videos", "text": "things to read"}.get(shape.get("kind"), "")) if w]
    if wants:
        lines.append("Wants " + " and ".join(wants)
                     + (f" (their words: {shape['words']})" if shape.get("words") else ""))
    return lines


def knowing(runtime: Path, now: float) -> str:
    """The profile's text about the owner, what they told the character in the chat about their tastes (at
    once, before any rewrite), what it came to like from them, and their situation today."""
    known = load(runtime)

    def block(title: str, text: str) -> str:
        return f"{title}:\n" + (fence_user_data(text) if text.strip() else "(nothing yet)")

    return "\n\n".join([block("Your notes about your owner", known["owner"]),
                        block("What they told you in the chat about their tastes (this comes first)",
                              "\n".join(f"- {line}" for line in told(runtime))),
                        block("Things your owner showed you that you came to like", known["character_learned"]),
                        "Their situation:\n" + (situation.notes(runtime, now) or "(unknown)")])


def manner_block(runtime: Path) -> str:
    """How the person asked to be treated, as a paragraph of a system prompt; "" when they said nothing."""
    rule = manner_rule(runtime)
    return rule + "\n\n" if rule else ""


def unwanted(runtime: Path, words: str) -> bool:
    """Whether `words` hold a topic the person said they do not want."""
    words = str(words or "").casefold()
    return any(topic.casefold() in words for topic in avoided(runtime))


def search_topics(runtime: Path) -> list[str]:
    """The search words the sources rounds look for: the topics the person said they like, short enough, then
    the rewrite's words; never one they said they do not want."""
    words = [w for w in liked(runtime) if len(w) <= _search_len(w)] + load(runtime, False)["walk_words"]
    return [w for w in dict.fromkeys(words) if not unwanted(runtime, w)]


def said_words(runtime: Path) -> list[str]:
    """The person's own words for what they like or do not want, as subjects.plain spells them: the topics they
    typed on the first run, the likes and the topics they said no to in the chat, the search words; none that is a
    subject's own name. What the model reads into subjects (labels.py)."""
    from mibo.feed import reactions as feed  # noqa: PLC0415 cycle
    known = load(runtime, False)
    words = [*feed.load_topics(runtime), *(x["topic"] for x in known["likes"]),
             *(r.get("topic") for r in known["rules"] if r.get("kind") == "topic"), *known["walk_words"]]
    return [w for w in dict.fromkeys(subjects.plain(w) for w in words) if w and not subjects.catalogued(w)]


def said_subjects(runtime: Path) -> dict[str, list[str]]:
    """{word: subject keys} the model read the person's words as (labels.py), for the words they still hold to."""
    saved = _state(runtime).get("said_subj")
    words = set(said_words(runtime))
    return {w: list(keys) for w, keys in saved.items() if w in words} if isinstance(saved, dict) else {}


def read_words(runtime: Path, found: dict[str, list[str]]) -> None:
    """Keep what the model read words as, beside the words: those no longer held to go with it."""
    state = _state(runtime)
    words = set(said_words(runtime))
    known = {**said_subjects(runtime), **found}
    state["said_subj"] = {w: subjects.clean(keys) for w, keys in known.items() if w in words}
    _save(runtime, state)


class _Matcher:
    """What a forget finds, read as a pattern's `search` (feed.forget_said, today.forget_lookups): one of the tokens,
    or most of a forgotten fact said again in other words, as a chat line is (person.forget_hit)."""

    def __init__(self, pattern: re.Pattern | None, texts: list[str]):
        self.pattern, self.texts = pattern, texts

    def search(self, text: str) -> bool:
        return bool(self.pattern and self.pattern.search(text)) or any(
            person._share(t, text) >= person.SAME_FACT for t in self.texts)


def _matcher(tokens: list[str], texts: Iterable[str] = ()) -> _Matcher | None:
    from mibo.feed import reactions as feed  # noqa: PLC0415 cycle
    words = {w for w in (" ".join(str(t or "").split()).casefold() for t in tokens) if len(w) >= 2}
    texts = [t.casefold() for t in texts if len(person._tokens(t)) >= 2]
    if not words and not texts:
        return None
    return _Matcher(re.compile("|".join(feed._word(w) for w in sorted(words, key=len, reverse=True)))
                    if words else None, texts)


_SENTENCE = re.compile(r"(?<=[。！？!?；;])|(?<=\.)\s+")


def forget(runtime: Path, tokens: list[str], texts: Iterable[str] = ()) -> list[str]:
    """Take out everything that holds one of `tokens` (the forgotten thing's content words; one character
    alone is too little to go by), or most of one of `texts` (a forgotten fact in other words, as a chat line
    that says it again goes): likes, rules, the form wish, pinned and manner lines, search words, the
    sentences of the owner text and of the free-text answer, the character's lines; and beyond this file,
    the person's words about finds in the feed and the search words a chat raised. What went, as it read,
    for the answer that names it."""
    from mibo.feed import reactions as feed  # noqa: PLC0415 cycle
    from mibo.feed import taste, today  # noqa: PLC0415 cycle
    match = _matcher(tokens, texts)
    if match is None:
        return []
    runtime = Path(runtime)
    state = _state(runtime)
    gone: list[str] = []

    def hit(*texts) -> bool:
        return any(match.search(str(t or "").casefold()) for t in texts)

    def kept(rows: list, *keys) -> list:
        out = []
        for row in rows:
            if isinstance(row, dict) and hit(*(row.get(k) for k in keys)):
                gone.append(str(next((row[k] for k in keys if row.get(k)), "")))
            else:
                out.append(row)
        return out

    def sentences(text: str) -> str:
        lines = []
        for line in str(text).splitlines():
            parts = [part.strip() for part in _SENTENCE.split(line) if part.strip()]
            gone.extend(part for part in parts if hit(part))
            lines.append(("" if CJK.search(line) else " ").join(part for part in parts if not hit(part)))
        return "\n".join(line for line in lines if line)

    state["likes"] = kept(state.get("likes") or [], "topic", "words")
    state["rules"] = kept(state.get("rules") or [], "topic", "key", "words")
    state["pinned"] = kept(state.get("pinned") or [], "text")
    if isinstance(state.get("form"), dict) and hit(state["form"].get("words")):
        gone.append(str(state.pop("form")["words"]))
    words = [str(w) for w in state.get("walk_words") or []]
    gone.extend(w for w in words if hit(w))
    state["walk_words"] = [w for w in words if not hit(w)]
    read = state.get("said_subj") if isinstance(state.get("said_subj"), dict) else {}
    gone.extend(w for w in read if hit(w))
    state["said_subj"] = {w: keys for w, keys in read.items() if not hit(w)}
    for field in ("owner", "character_learned", "free_text"):
        if state.get(field):
            state[field] = sentences(state[field])
    if gone:
        _save(runtime, state)
        taste.fit(runtime, soon=True)
    feed.forget_said(runtime, match)
    gone.extend(today.forget_lookups(runtime, match))
    return [g for g in dict.fromkeys(gone) if g]


# ------------------------------------------------------------------- the model --

def values_of(home: Path) -> dict:
    from mibo.store.settingsfile import values  # noqa: PLC0415 start

    return values(home)


def character(home: Path, values: dict) -> tuple[str, str, str]:
    """(name, persona text, language) the way the page's own persona view reads them."""
    lang = langs.normalize(values.get("AGENT_LANG")) or "en"
    name = values.get("PERSONA_NAME") or sw.DEFAULT_NAMES.get(lang, "Nova")
    card = Path(home) / "persona.txt"
    text = card.read_text(encoding="utf-8") if card.is_file() else sw.persona_text(
        sw.CHARACTERS[0].key, name=name, lang=lang, admin_name=values.get("ADMIN_NAME", ""),
        admin_relationship=values.get("ADMIN_RELATIONSHIP", ""))
    return name, text.strip(), lang


def configured(values: dict) -> bool:
    return all(values.get(k) for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"))


def count(runtime: Path, kind: str, prompt: int, answer: int, now: float) -> None:
    """One call of `kind` ("judge", "profile", "pick", "say", "label" or "keep") and its tokens, in this month's row."""
    path = Path(runtime) / CALLS_FILE
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    saved = saved if isinstance(saved, dict) else {}
    month = saved.setdefault("months", {}).setdefault(time.strftime("%Y-%m", time.localtime(now)), {})
    row = month.setdefault(kind, {"calls": 0, "input": 0, "output": 0})
    row["calls"] += 1
    row["input"] += int(prompt)
    row["output"] += int(answer)
    Path(runtime).mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(saved, ensure_ascii=False))


def calls(runtime: Path) -> dict:
    """{month: {kind: {calls, input, output}}}, newest month first."""
    try:
        months = json.loads((Path(runtime) / CALLS_FILE).read_text(encoding="utf-8")).get("months") or {}
    except (OSError, ValueError, AttributeError):
        months = {}
    return dict(sorted(months.items(), reverse=True))


async def ask(runtime: Path, home: Path, values: dict, kind: str, system: str, user: str, *,
              max_tokens: int, now: float) -> str:
    """One JSON call to the configured model, counted; tokens as reported, else characters / 4."""
    # The configured model, outside the service; its tally keeps the usage the last answer reported.
    client = drafting.page_client(Path(home), values, unnamed="other")
    with purpose("recommend" if kind in ("pick", "say") else "other"):
        answer = await client.ask(system, [{"role": "user", "content": user}], client.model,
                                  max_tokens=max_tokens, disable_thinking=True,
                                  temperature=0.4, json_object=True)
    usage = client.count.last
    count(runtime, kind, usage.get("prompt_tokens") or (len(system) + len(user)) // 4,
          usage.get("completion_tokens") or len(answer or "") // 4, now)
    return answer


# ------------------------------------------------------------- what it reads --

def _owner_notes(runtime: Path) -> list[str]:
    rows = life.owner_notes(life.Sources.from_files(Path(runtime)))
    rows.sort(key=life._note_time, reverse=True)
    return [" ".join(str(r.get("text")).split()) for r in rows][:NOTES]


def readable_sources(runtime: Path) -> dict:
    """The public catalogue sources the owner can read and reach, by key."""
    from mibo.feed.sources import catalog  # noqa: PLC0415 cycle
    readable = situation.readable(runtime)
    return {s.key: s for s in catalog.all_sources(catalog.load_choice(runtime)["own"]).values()
            if s.group != "own" and s.lang in readable and situation.gate(runtime, key=s.key)}


def _reactions(runtime: Path) -> list:
    from mibo.feed import reactions as feed  # noqa: PLC0415 cycle
    return [e for e in feed.events(runtime) if e[2] != "seen"]


def _history(runtime: Path) -> tuple[list[str], list[str], list[str]]:
    """Titles liked or opened, skipped or hidden (newest first), and where the character's judgement disagreed."""
    from mibo.feed import reactions as feed  # noqa: PLC0415 cycle
    # Nothing from before the person started their taste over.
    since = load(runtime, False)["reset_at"]
    events = feed.events(runtime, since)
    marks = feed._marks(events)[0]
    items = {item.id: item for item in Library(runtime).items()}
    liked, disliked, seen = [], [], {}
    for _at, ident, action, *_ in reversed(events):
        item = items.get(ident)
        if item is None or ident in seen or action == "seen":
            continue
        seen[ident] = True
        mark = marks[ident]
        if mark["like"] or mark["open"]:
            liked.append(item.title)
        elif mark["skip"]:
            disliked.append(item.title)
    disagreed = []
    for ident in seen:
        item, mark = items[ident], marks[ident]
        love = getattr(item, "love", -1)
        if love < 0:
            continue
        said_yes, did_yes = item.fits or love >= 2, mark["like"] or mark["open"]
        if said_yes != did_yes and (did_yes or mark["skip"]):
            disagreed.append(f"{item.title} - you said love {love}, fits {str(item.fits).lower()}; "
                             f"the owner {'opened or liked it' if did_yes else 'skipped it'}")
    return liked[:LIKED], disliked[:DISLIKED], disagreed[:DISAGREED]


def _signature(runtime: Path) -> str:
    return json.dumps([situation.value(runtime, "region"), sorted(situation.readable(runtime))])


# ---------------------------------------------------------------- the rewrite --

_INSTRUCTION = (
    "You are {name}. Your persona follows; it is your own taste and it is never rewritten.\n{persona}\n\n"
    "Below is what you know of your owner. Rewrite your notes about them as JSON only:\n"
    '{{"owner": "<at most about 200 tokens: stable likes and dislikes, format and attention habits, '
    'and situation lines such as job, studies, exams, current project, travel>", '
    '"character_learned": "<at most 3 lines: things my owner showed me that I came to like>", '
    '"source_lean": {{"<source key>": <-1 to 1>}}, '
    '"walk_words": ["<3 to 5 search words for their interests and hobbies>"], '
    '"avoid_sources": ["<source key>"], "avoid_topics": ["<short topic>"]}}\n'
    "- Write owner and character_learned in {language}. Keep every pinned line exactly as written.\n"
    "- source_lean: only keys from the source list, and only where their situation or taste says more "
    "(+) or less (-) of that source; leave the rest out.\n"
    "- walk_words: words a search box on a video site would take, in the language they read; never their "
    "work, studies, thesis or anything private, and never what they do not want.\n"
    "- avoid_sources and avoid_topics: only what the owner wrote or said themselves that they do not want; "
    "never inferred from what they skipped. Empty lists are fine.\n"
    "- What they told you in the chat is theirs to say: follow it over anything older.\n\n"
    + UNTRUSTED_INPUT_RULES)


def _prompt(runtime: Path, home: Path, values: dict, state: dict, now: float) -> tuple[str, str]:
    name, persona, lang = character(home, values)
    current = load(runtime)
    liked, disliked, disagreed = _history(runtime)
    sources = readable_sources(runtime)
    own_words = [p["text"] for p in current["pinned"]] + ([state["free_text"]] if state.get("free_text") else [])

    def block(title: str, lines: list[str], fence=fence_user_data) -> str:
        return f"{title}:\n" + (fence("\n".join(f"- {x}" for x in lines)) if lines else "(none)")

    user = "\n\n".join([
        block("Your notes about the owner now", current["owner"].splitlines()),
        block("Things your owner showed you that you came to like", current["character_learned"].splitlines()),
        block("Pinned lines (keep verbatim)", [f"[{p['field']}] {p['text']}" for p in current["pinned"]]),
        block("What the owner wrote themselves", own_words),
        block("What they told you in the chat about their tastes", told(runtime)),
        block("What you remember of the owner", _owner_notes(runtime)),
        # Titles are the pages' own words.
        block("Recently opened or liked", liked, fence_pages),
        block("Recently skipped or hidden", disliked, fence_pages),
        block("Where your judgement and the owner's reaction disagreed", disagreed, fence_pages),
        "Their situation:\n" + (situation.notes(runtime, now) or "(unknown)"),
        "Sources:\n" + "\n".join(f"{s.key}: {s.about}" for s in sources.values())])
    return _INSTRUCTION.format(name=name, persona=persona[:1500], language=langs.NAMES.get(lang, lang)), user


def _text(value, limit: int) -> str:
    return "\n".join(" ".join(line.split()) for line in str(value or "").splitlines() if line.strip())[:limit]


def _with_pinned(text: str, pinned: list[dict], field: str) -> str:
    """`text` with every pinned line of `field` in it, verbatim."""
    lines = text.splitlines()
    missing = [p["text"] for p in pinned if p["field"] == field and p["text"] not in lines]
    return "\n".join(missing + lines)


def apply(runtime: Path, answer: str, state: dict) -> dict:
    """The rewrite's answer into the saved state; unknown source keys and malformed fields are dropped."""
    value = json.loads(strip_json_fences(str(answer or "")))
    keys = set(readable_sources(runtime))
    pinned = load(runtime)["pinned"]
    owner = _with_pinned(_text(value.get("owner"), OWNER_MAX), pinned, "owner")
    learned = "\n".join(_with_pinned(_text(value.get("character_learned"), LEARNED_LINES * LINE_MAX),
                                     pinned, "character_learned").splitlines()[:LEARNED_LINES])
    lean = value.get("source_lean") if isinstance(value.get("source_lean"), dict) else {}
    words = [w for w in (" ".join(str(x).split())[:WORD_LEN] for x in value.get("walk_words") or []
                         if isinstance(x, str)) if w]
    rules = [{"kind": "hide_source", "key": k} for k in value.get("avoid_sources") or [] if k in keys]
    rules += [{"kind": "topic", "topic": t} for t in (" ".join(str(x).split())[:WORD_LEN].casefold()
                                                     for x in value.get("avoid_topics") or []
                                                     if isinstance(x, str)) if t]
    # Rules the owner set by hand or said in the chat stay; the rest follow from their own lines each time.
    own = [r for r in state.get("rules") or [] if r.get("by") in ("owner", "chat")]
    named = {(r.get("kind"), r.get("key"), r.get("topic")) for r in own}
    rules = own + [r for r in rules if (r.get("kind"), r.get("key"), r.get("topic")) not in named]
    # The topics they said they like lead the search words; nothing they said no to is one.
    avoid = [r["topic"] for r in rules if r.get("kind") == "topic"]
    said = [w for w in (str(x["topic"]) for x in reversed(state.get("likes") or []) if not x.get("until"))
            if len(w) <= _search_len(w)]
    words = [w for w in dict.fromkeys(said + words) if not any(t in w.casefold() or w.casefold() in t for t in avoid)]
    state.update(owner=owner or state.get("owner", ""), character_learned=learned,
                 source_lean={k: max(-1.0, min(1.0, float(v))) for k, v in lean.items()
                              if k in keys and isinstance(v, (int, float)) and not isinstance(v, bool)},
                 walk_words=words[:WORDS_MAX] if len(words) >= WORDS_MIN else state.get("walk_words", []),
                 rules=rules[:RULES_MAX])
    return state


async def rewrite(runtime: Path, home: Path | None = None, now: float | None = None) -> bool:
    """One rewrite call now; False when no model is set or the answer could not be used."""
    runtime = Path(runtime)
    home = runtime.parent if home is None else Path(home)
    now = time.time() if now is None else now
    values = values_of(home)
    if not configured(values):
        return False
    # Reading the feed, the library and the catalogue is slow work: off the app's loop.
    state = await asyncio.to_thread(_state, runtime)
    system, user = await asyncio.to_thread(_prompt, runtime, home, values, state, now)
    try:
        answer = await ask(runtime, home, values, "profile", system, user, max_tokens=1200, now=now)
        # Read again: what they said in the chat while the model was writing must not be lost.
        state = await asyncio.to_thread(lambda: apply(runtime, answer, _state(runtime)))
    except Exception as exc:
        logger.warning("profile: the rewrite did not come back usable (%s)", type(exc).__name__)
        return False
    await asyncio.to_thread(_finish, runtime, state, now)
    return True


def _finish(runtime: Path, state: dict, now: float) -> None:
    state.update(at=now, day=date.fromtimestamp(now).isoformat(), reactions=len(_reactions(runtime)),
                 signature=_signature(runtime))
    _save(runtime, state)


def due(runtime: Path, now: float) -> bool:
    """A rewrite of its own: within SAID_GAP_S of something the person said in the chat, without waiting for
    reactions; else at most once a day, after enough reactions or a changed situation."""
    state = _state(runtime)
    last = float(state.get("at") or 0)
    if float(state.get("said_at") or 0) > last and now - last >= SAID_GAP_S:
        return True
    if state.get("day") == date.fromtimestamp(now).isoformat():
        return False
    signature = _signature(runtime)
    if "signature" not in state:
        # The situation as first seen is where it starts, not a change; the first week counts from here.
        _save(runtime, {**state, "signature": signature, "since": now})
        return False
    new = len(_reactions(runtime)) - int(state.get("reactions") or 0)
    return (new >= REWRITE_REACTIONS or signature != state["signature"]
            or (new >= WEEK_REACTIONS and now - float(state.get("at") or state.get("since") or now) >= WEEK_S))


async def refresh(runtime: Path, home: Path | None = None, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    return await asyncio.to_thread(due, runtime, now) and await rewrite(runtime, home, now)


# ---------------------------------------------------------- the owner's edits --

def _lines(text: str) -> list[str]:
    return _text(text, 10_000).splitlines()


async def answer(runtime: Path, home: Path, text: str, now: float | None = None) -> bool:
    """The first run's free-text answer: kept, and one rewrite at once."""
    text = " ".join(str(text or "").split())
    if not text or len(text) > FREE_MAX:
        raise ValueError("profile_invalid")
    state = _state(runtime)
    _save(runtime, {**state, "free_text": text, "edits": [*(state.get("edits") or [])[-EDITS_MAX:],
                                                          {"at": time.time() if now is None else now,
                                                           "field": "free_text"}]})
    return await rewrite(runtime, home, now)


def _check(ok: bool) -> None:
    if not ok:
        raise ValueError("profile_invalid")


def _edit_texts(state: dict, current: dict, payload: dict) -> tuple[list[dict], bool]:
    """The owner text, the character's lines and the pinned list as edited: (the pinned lines, whether a text
    changed). A line added to a text is pinned; a pinned line removed from it is unpinned."""
    pinned, changed = current["pinned"], False
    for field in FIELDS:
        if field not in payload:
            continue
        _check(isinstance(payload[field], str) and len(payload[field]) <= TEXT_EDIT_MAX)
        lines = _lines(payload[field])
        if field == "character_learned":
            lines = lines[:LEARNED_LINES]
        added = [line[:LINE_MAX] for line in lines if line not in current[field].splitlines()]
        pinned = [p for p in pinned if p["field"] != field or p["text"] in lines] + [
            {"field": field, "text": line} for line in added]
        state[field] = "\n".join(lines)
        changed = changed or bool(added) or lines != current[field].splitlines()
    if "pinned" in payload:
        rows = payload["pinned"]
        _check(isinstance(rows, list) and all(isinstance(p, dict) and p.get("field") in (*FIELDS, "manner")
                                              and isinstance(p.get("text"), str) for p in rows))
        pinned = [{"field": p["field"], "text": p["text"][:LINE_MAX]} for p in rows]
    return pinned, changed


def _edit_tastes(runtime: Path, state: dict, current: dict, payload: dict, now: float) -> None:
    """The likes, the form wish, the source leans and the search words as the owner set them."""
    if "likes" in payload:
        likes = payload["likes"]
        _check(isinstance(likes, list) and all(isinstance(t, str) for t in likes))
        # A like already there keeps the words it was said in.
        before = {str(x["topic"]).casefold(): x for x in current["likes"]}
        state["likes"] = [before.get(t.casefold()) or {"topic": t, "words": "", "at": now}
                          for t in dict.fromkeys(one_line(x)[:WORD_LEN] for x in likes) if t][-LIKES_MAX:]
    if "form" in payload:
        shape = payload["form"]
        if shape is None:
            state.pop("form", None)
        else:
            _check(isinstance(shape, dict) and shape.get("short") in (True, False, None)
                   and shape.get("kind") in ("video", "text", None))
            state["form"] = {**current["form"], "short": shape.get("short"), "kind": shape.get("kind"), "at": now}
    if "source_lean" in payload:
        lean = payload["source_lean"]
        _check(isinstance(lean, dict) and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                              for v in lean.values()))
        keys = set(readable_sources(runtime))
        state["source_lean"] = {k: max(-1.0, min(1.0, float(v))) for k, v in lean.items() if k in keys}
    if "walk_words" in payload:
        words = payload["walk_words"]
        _check(isinstance(words, list) and all(isinstance(w, str) for w in words))
        state["walk_words"] = [w for w in (" ".join(x.split())[:WORD_LEN] for x in words) if w][:WORDS_MAX]


def _edit_rules(state: dict, current: dict, payload: dict) -> None:
    """The rules and the leans on the taste model's features as the owner set them."""
    if "rules" in payload:
        rules = payload["rules"]
        _check(isinstance(rules, list) and all(
            isinstance(r, dict) and ((r.get("kind") == "hide_source" and isinstance(r.get("key"), str))
                                     or (r.get("kind") == "topic" and isinstance(r.get("topic"), str))
                                     or (r.get("kind") == "source_class" and r.get("key") in person.SOURCE_CLASSES))
            for r in rules))
        # A rule already there keeps who made it, so removing one rule does not make the rewrite's rules the owner's.
        before = {(r.get("kind"), r.get("key"), r.get("topic")): r for r in current["rules"]}
        state["rules"] = [before.get((r.get("kind"), r.get("key"), r.get("topic")))
                          or {**{k: r[k] for k in ("kind", "key", "topic") if k in r}, "by": "owner"}
                          for r in rules][:RULES_MAX]
    if "leans" in payload:
        # {feature: 1 | -1 | 0 | None}: merged into the leans there are; None takes one out.
        leans = payload["leans"]
        _check(isinstance(leans, dict) and all(
            isinstance(k, str) and k.partition(":")[0] in ("topic", "like", "subj", "origin", "kind")
            and len(k) <= 120 and (v is None or (v in LEANS and not isinstance(v, bool))) for k, v in leans.items()))
        state["leans"] = {k: v for k, v in {**current["leans"], **leans}.items() if v is not None}


def _edit_pacing(state: dict, payload: dict) -> None:
    """The pace as Settings sets it."""
    if "pace" in payload:
        _check(payload["pace"] in PACES)
        state["pace"] = payload["pace"]


def edit(runtime: Path, payload: dict, now: float | None = None) -> bool:
    """The owner's own changes. A line they add to a text is pinned; a removed pinned line is unpinned.
    Returns whether a text changed, so the caller can ask for a rewrite that turns a "not this" into a rule."""
    now = time.time() if now is None else now
    state = _state(runtime)
    current = load(runtime)
    pinned, changed = _edit_texts(state, current, payload)
    _edit_tastes(runtime, state, current, payload, now)
    _edit_rules(state, current, payload)
    _edit_pacing(state, payload)
    state["pinned"] = pinned[-PINNED_MAX:]
    # Every edit is a sign that inference or the rewrite was wrong; kept to look back on.
    state["edits"] = (state.get("edits") or [])[-EDITS_MAX:] + [
        {"at": now, "field": f} for f in ("owner", "character_learned", "source_lean", "walk_words", "rules",
                                          "pinned", "likes", "form", "leans") if f in payload]
    _save(runtime, state)
    if {"rules", "likes", "form", "leans"} & set(payload):
        from mibo.feed import taste  # noqa: PLC0415 cycle
        taste.fit(runtime, soon=True)
    return changed
