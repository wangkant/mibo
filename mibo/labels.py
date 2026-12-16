"""What finds are about and what the person's own words stand for, as the model reads them.

After each sources round, one batched call files the ranking's best unseen finds not labelled yet, and the
person's words it has not read (the topics they typed on the first run, the likes and the topics they said no to
in the chat, the walk words), into the subjects of subjects.py: zero-shot classification into a fixed taxonomy
with a JSON answer, as an LLM is used to tag content against the IAB Content Taxonomy. A find's subjects go to
the library (Item.subjects, main first), a word's to the profile beside the word itself
(profile.said_subjects), so a forget takes both. The ranking only reads what was written.

One call a round at most, LABEL_GAP_S apart, LABEL_MAX finds and WORDS_MAX words a call, only while finds are
kept for the person and the connection is not metered, as the character's judgement (sources/judge.py) is.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path

from mibo import foryou, profile, subjects
from mibo.model.answer import first_object
from mibo.store import situation
from mibo.store.library import BROWSED, Item, Library
from mibo.text.textproc import UNTRUSTED_INPUT_RULES, fence_pages, fence_user_data, strip_json_fences
from mibo.web import browsed

logger = logging.getLogger("mibo.labels")

# [own choice] the numbers: what one cheap call reads well, and a round's new finds in a few rounds.
LABEL_MAX, WORDS_MAX = 40, 20
# Finds are labelled while the ranking may still bring them: those of the last LABEL_DAYS (judge.JUDGE_DAYS).
LABEL_DAYS = 3
LABEL_GAP_S = 10 * 60
EXCERPT = 120

# What the call's system prompt opens with.
LEAD = "You file what a feed may show into subjects."
_SYSTEM = LEAD + (
    " The subjects, by key:\n{listing}\n\n"
    "For each numbered thing, give the keys of the 1 to 3 subjects it is truly about, the main one first; "
    "[] when none fits. For each numbered word, a person's own word for something they like or do not want, "
    "give the keys of the subjects it is about the same way. Use only the keys above. Answer with JSON only: "
    '{{"things": [{{"n": 1, "about": ["<key>"]}}], "words": [{{"n": 1, "about": ["<key>"]}}]}}.\n\n')


def _calls(runtime: Path) -> dict:
    try:
        saved = json.loads((Path(runtime) / profile.CALLS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def _claim(runtime: Path, now: float) -> None:
    """The call's time, kept before it is made, so two never run in one gap."""
    from mibo.store.storage import atomic_write_text
    saved = _calls(runtime)
    saved["label"] = {"at": now}
    Path(runtime).mkdir(parents=True, exist_ok=True)
    atomic_write_text(Path(runtime) / profile.CALLS_FILE, json.dumps(saved, ensure_ascii=False))


def things(runtime: Path, now: float) -> list[Item]:
    """What to label: the ranking's best unseen finds of the last LABEL_DAYS not labelled yet, then the pages the
    person read in the app's browser while that is shared with the character; LABEL_MAX at most."""
    from mibo.panels import feed
    since = now - LABEL_DAYS * 86400
    library = Library(runtime)
    found = [item for shaped, item in feed.ranked(library, feed.events(runtime), now, feed.load_topics(runtime),
                                                  picks=False, since=since)
             if not shaped["seen"] and not item.labelled]
    if browsed.shared(Path(runtime) / "desktop"):
        found += [item for item in library.items(since=since) if item.via == BROWSED and not item.labelled]
    return list({item.id: item for item in found}.values())[:LABEL_MAX]


def prompt(picked: list[Item], words: list[str]) -> tuple[str, str]:
    rows = [f"{n}. [{item.kind}] {item.title}\nsite: {item.site}\n"
            + " ".join((item.description or item.text).split())[:EXCERPT] for n, item in enumerate(picked, 1)]
    user = "The things:\n" + (fence_pages("\n\n".join(rows)) if rows else "(none)")
    user += "\n\nThe words:\n" + ("\n".join(f"{n}. {fence_user_data(w)}" for n, w in enumerate(words, 1))
                                 if words else "(none)")
    return _SYSTEM.format(listing=subjects.listing()) + UNTRUSTED_INPUT_RULES, user


def parse(answer, things_n: int, words_n: int) -> tuple[dict[int, list], dict[int, list]] | None:
    """{index: keys} of the things and of the words the answer files, each answered once; None when the answer
    is not the asked JSON."""
    value = first_object(strip_json_fences(str(answer or "")))
    if not isinstance(value, dict):
        return None

    def rows(field: str, count: int) -> dict[int, list]:
        found = {}
        for row in value.get(field) if isinstance(value.get(field), list) else ():
            n = row.get("n") if isinstance(row, dict) else None
            if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= count and n - 1 not in found:
                found[n - 1] = subjects.clean(row.get("about"))
        return found
    return rows("things", things_n), rows("words", words_n)


def write(runtime: Path, picked: list[Item], words: list[str], answer: tuple[dict, dict]) -> int:
    """The answer into the library and the profile. A thing or a word asked about with no row is filed under
    none, so the next call does not ask again. How many things were labelled."""
    library = Library(runtime)
    for n, item in enumerate(picked):
        library.change(item.id, subjects=answer[0].get(n, []), labelled=True)
    if words:
        profile.read_words(runtime, {word: answer[1].get(n, []) for n, word in enumerate(words)})
    return sum(1 for keys in answer[0].values() if keys)


async def label(runtime: Path, home: Path | None = None, now: float | None = None) -> int:
    """One call for what waits, when it is due; how many things were labelled. `home` is the folder whose
    settings name the model, runtime's parent unless given."""
    runtime = Path(runtime)
    home = runtime.parent if home is None else Path(home)
    now = time.time() if now is None else now
    values = profile.values_of(home)
    if (not profile.configured(values) or not foryou.on(runtime / "desktop")
            or situation.value(runtime, "metered")
            or now - float((_calls(runtime).get("label") or {}).get("at") or 0) < LABEL_GAP_S):
        return 0
    picked = await asyncio.to_thread(things, runtime, now)
    words = [w for w in profile.said_words(runtime) if w not in profile.said_subjects(runtime)][:WORDS_MAX]
    if not picked and not words:
        return 0
    _claim(runtime, now)
    system, user = prompt(picked, words)
    try:
        answer = await profile.ask(runtime, home, values, "label", system, user,
                                   max_tokens=24 * (len(picked) + len(words)) + 200, now=now)
    except Exception as exc:
        logger.warning("labels: the model did not answer (%s)", type(exc).__name__)
        return 0
    read = parse(answer, len(picked), len(words))
    if read is None:
        logger.warning("labels: the answer was not the asked JSON; what waits is asked again next round")
        return 0
    done = await asyncio.to_thread(write, runtime, picked, words, read)
    logger.info("labels: %d of %d things filed, %d words read", done, len(picked), len(words))
    return done
