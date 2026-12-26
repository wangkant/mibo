"""The character's judgement of what the sources brought: after a round, one batched model call says of the
ranking's best unjudged things and a few at random whether each fits the owner, how much the character loves
it, its tags and a sentence on it, written to the library."""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from pathlib import Path
from typing import Any, NamedTuple

from mibo.feed import foryou, profile, recommend
from mibo.feed import reactions as feed
from mibo.feed.profile import knowing, manner_block
from mibo.model.answer import first_object
from mibo.store import situation
from mibo.store.appfiles import json_to_change, read_json
from mibo.store.library import TEXT_MAX, Item, Library
from mibo.store.storage import atomic_write_text
from mibo.system import quiet
from mibo.text.langs import NAMES
from mibo.text.textproc import UNTRUSTED_INPUT_RULES, fence_pages, strip_json_fences
from mibo.web.pagefacts import DESCRIPTION_MAX

logger = logging.getLogger("mibo.sources")

WHY_MAX = 200
TAGS_MAX, TAG_LEN = 5, 30
# What the character's sentence may and may not say; the label under it says what the ranking used.
WHY_RULE = ("The why is one sentence in your own voice about what you yourself see in it. Never say the owner "
             "opened, liked or asked for something like it, and never mention scores or rankings.")
ROW_FORM = ('{"n": <number>, "fits": true or false, "love": <0-3, how much you yourself love it>, '
        '"tags": ["<3-5 short English lowercase tags>"], "why": "<one sentence>"}')
# What fits no owner, in every judgement of a find: a page Google's Search
# Quality Rater Guidelines (General Guidelines, 11 September 2025) rate Lowest or Low. Its main content "copied,
# paraphrased, embedded, auto or AI generated, or reposted ... with little to no effort, little to no originality"
# (4.6.6) or "so little MC that it fails to achieve any purpose" (4.6.1); "deliberately obstructed or obscured due to
# Ads, SC, interstitial pages" (4.5.4) or Ads/SC that "significantly distract from or interrupt the use of the MC"
# (5.3); "Exaggerated or shocking titles" against the MC found on reaching the page (5.2). Size is no sign either
# way: "High and low quality content also exists on all types of websites, from small personal sites to large
# corporate sites" (3.2).
LOW_QUALITY = ("Whatever your owner likes, a page does not fit when its main text is copied, auto-generated or too "
               "thin to be worth reading, when ads or pop-ups get in the way of it, or when its title promises what "
               "the text does not give. A small or personal site with writing of its own is judged like any other.")

# JUDGE_TOP of the ranking's best unjudged things and JUDGE_RANDOM drawn at random, at most JUDGE_DAY calls a
# day and JUDGE_GAP_S apart, in waking hours.
JUDGE_TOP, JUDGE_RANDOM = 8, 8
JUDGE_MIN = 8
JUDGE_DAYS = 3
JUDGE_DAY = 4
JUDGE_GAP_S = 3 * 3600
JUDGE_EXCERPT = 160


class Choice(NamedTuple):
    """The character's judgement of one page: `love` is -1 when it did not say."""
    index: int
    why: str
    fits: bool
    love: int = -1
    tags: tuple = ()


# A word of a page's main text: Han and Hiragana one a character, as Unicode's word boundaries break between them
# (UAX #29, WB999; a Katakana run stays one word there, WB13, and here); other scripts by runs of letters and digits.
_ONE_EACH = "\u3040-\u309f\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
_WORD = re.compile(f"[{_ONE_EACH}]|[^\\W{_ONE_EACH}]+(?:['’][^\\W{_ONE_EACH}]+)*")


def main_text(item: Item) -> str:
    """How much main text the reader kept of a page it read, as a row's line ("main text: 180 words"), with "(its
    description)" after it where the reader, finding under 140 characters of the page's own, kept the page's
    description instead (reader.js); "" for a thing whose text was not read (a source's find carries its feed's
    summary as its description, a video page no text)."""
    flat = " ".join(item.text.split())
    if not flat:
        return ""
    count = len(_WORD.findall(flat))
    # facts_from cuts the text at TEXT_MAX and the description at DESCRIPTION_MAX.
    more = "+" if len(item.text) >= TEXT_MAX else ""
    described = " ".join(item.description.split())
    own = bool(described) and (flat == described
                               or (len(described) >= DESCRIPTION_MAX and flat.startswith(described)))
    return f"main text: {count:,}{more} word{'' if count == 1 else 's'}" + (" (its description)" if own else "")


def page_rows(items: list[Item], excerpt: int, now: float) -> str:
    """Things as a prompt's numbered list, each with when it was published, how much main text was read of it
    (`main_text`) and `excerpt` characters of its words, fenced (`fence_pages`)."""
    rows = []
    for number, item in enumerate(items, 1):
        words = " ".join((item.description or item.text).split())[:excerpt]
        read = main_text(item)
        since = recommend.published(item, now)
        rows.append(f"{number}. [{item.kind}] {item.title}\nsite: {item.site}\nauthor: {item.author or '-'}\n"
                    + (f"published: {since}\n" if since else "")
                    + (f"{read}\n" if read else "") + words)
    return fence_pages("\n\n".join(rows))


def _whole(value: Any) -> int | None:
    """A whole number as models write one: 2, 2.0 or "2"; None for anything else (a bool included)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str) and re.fullmatch(r"\s*-?\d+\s*", value):
        return int(value)
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value if isinstance(value, int) else None


def parse_choice(answer: Any, count: int, limit: int) -> list[Choice] | None:
    """The valid rows of the model's answer, at most `limit`, each page once; a row that is not
    in the asked form is left out. None when the answer is not the asked JSON at all."""
    value = first_object(strip_json_fences(str(answer or "")))
    rows = (value.get("items", value.get("keep")) if isinstance(value, dict) else None)
    if not isinstance(rows, list):
        return None
    chosen, seen = [], set()
    for row in rows:
        if not isinstance(row, dict) or len(chosen) >= limit:
            continue
        number, why, fits, love = _whole(row.get("n")), row.get("why"), row.get("fits"), _whole(row.get("love", -1))
        if (number is None or not 1 <= number <= count or number in seen or not isinstance(why, str)
                or not isinstance(fits, bool) or love not in (-1, 0, 1, 2, 3)):
            continue
        why = " ".join(why.split())
        if not why:
            continue
        # A long sentence is cut, not thrown away with the page.
        why = why[:WHY_MAX]
        tags = row.get("tags") if isinstance(row.get("tags"), list) else []
        tags = list(dict.fromkeys(t for t in (" ".join(str(x).split()).lower()[:TAG_LEN] for x in tags
                                               if isinstance(x, str)) if t))[:TAGS_MAX]
        seen.add(number)
        chosen.append(Choice(number - 1, why, fits, int(love), tuple(tags)))
    return chosen


def _calls(runtime: Path) -> dict:
    return read_json(Path(runtime) / profile.CALLS_FILE)


def _judged(calls: dict) -> dict:
    """When the last judgement was asked for, and how many were asked for today."""
    was = calls.get("judge") or {}
    return was if isinstance(was, dict) else {}


def _today(was: dict, day: str) -> int:
    return int(was.get("today") or 0) if was.get("day") == day else 0


def _day(now: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(now))


def _claim(runtime: Path, now: float, spent: int = 1) -> None:
    """The judgement's time and its count for the day, kept before the call so two never run in one gap; a call
    that brought no answer gives its count back (`spent` -1) and keeps the time, so the next try waits the gap."""
    saved = json_to_change(Path(runtime) / profile.CALLS_FILE)
    day = _day(now)
    saved["judge"] = {"at": now, "day": day, "today": max(0, _today(_judged(saved), day) + spent)}
    atomic_write_text(Path(runtime) / profile.CALLS_FILE, json.dumps(saved, ensure_ascii=False))


def candidates(runtime: Path, now: float, rng: random.Random) -> list[Item]:
    """What to judge: JUDGE_TOP of the ranking's best unseen, unjudged things of the last JUDGE_DAYS,
    JUDGE_RANDOM of the rest at random, in one shuffle; [] when fewer than JUDGE_MIN wait."""
    waiting = [item for shaped, item in feed.ranked(Library(runtime), feed.events(runtime), now, feed.load_topics(runtime))
               if not shaped["seen"] and not item.judged
               and item.seen_at >= now - JUDGE_DAYS * 86400]
    if len(waiting) < JUDGE_MIN:
        return []
    rest = waiting[JUDGE_TOP:]
    picked = waiting[:JUDGE_TOP] + rng.sample(rest, min(JUDGE_RANDOM, len(rest)))
    rng.shuffle(picked)
    return picked


def judge_prompt(runtime: Path, home: Path, values: dict, picked: list[Item], now: float) -> tuple[str, str]:
    name, persona, lang = profile.character(home, values)
    system = (
        f"You are {name}.\n{persona[:1500]}\n\n"
        "Below are things the places you read for your owner brought in. For each one, say whether it fits "
        "your owner, judged by what you know about them, how much you yourself love it (0-3), 3-5 tags, and "
        f"one sentence in {NAMES.get(lang, lang)}, in your own voice, on what you make of it. " + LOW_QUALITY + " "
        + WHY_RULE
        + ' Answer with JSON only, one row per thing: {"items": [' + ROW_FORM + "]}.\n\n" + manner_block(runtime)
        + UNTRUSTED_INPUT_RULES)
    return system, knowing(runtime, now) + "\n\nThe things:\n" + page_rows(picked, JUDGE_EXCERPT, now)


async def judge(runtime: Path, home: Path | None = None, now: float | None = None,
                rng: random.Random | None = None) -> int:
    """After a round: the profile's own rewrite when due, then one batched judgement of what the
    sources brought when enough waits, written to the library. How many things were judged.
    `home` is the folder whose settings name the model, runtime's parent unless given."""
    runtime = Path(runtime)
    home = runtime.parent if home is None else Path(home)
    # Before the clock is read: a long game would leave `now` hours old.
    await quiet.wait()
    now = time.time() if now is None else now
    values = profile.values_of(home)
    if not profile.configured(values):
        return 0
    await profile.refresh(runtime, home, now)
    # The judgement ranks what is kept for the person: while they keep none it is not asked for, and costs nothing.
    if not foryou.on(runtime / "desktop"):
        return 0
    was = _judged(_calls(runtime))
    if (_today(was, _day(now)) >= JUDGE_DAY or now - float(was.get("at") or 0) < JUDGE_GAP_S
            or situation.value(runtime, "metered")):
        return 0
    # Ranking the library and reading files is slow work: off the app's loop, which serves the page.
    picked = await asyncio.to_thread(candidates, runtime, now, rng or random.Random())
    if not picked:
        return 0
    _claim(runtime, now)
    system, user = await asyncio.to_thread(judge_prompt, runtime, home, values, picked, now)
    try:
        answer = await profile.ask(runtime, home, values, "judge", system, user, max_tokens=2000, now=now)
    except Exception as exc:
        logger.warning("sources: the judgement did not come back (%s)", type(exc).__name__)
        _claim(runtime, now, -1)
        return 0
    if not str(answer or "").strip():
        # No answer at all: nothing was judged, so nothing is marked as asked about.
        _claim(runtime, now, -1)
        return 0
    done = await asyncio.to_thread(_write_judgement, Library(runtime), picked,
                                   parse_choice(answer, len(picked), len(picked)) or [])
    logger.info("sources: judged %d of %d things the sources brought", done, len(picked))
    return done


def _write_judgement(library: Library, picked: list[Item], choices: list[Choice]) -> int:
    """Each answered row into the library; a thing asked about with no usable row is marked asked, so the
    next judgement does not ask again. How many were answered."""
    answered = {choice.index: choice for choice in choices if choice.love >= 0}
    for n, item in enumerate(picked):
        choice = answered.get(n)
        if choice:
            library.change(item.id, love=choice.love, tags=list(choice.tags), judged=True,
                           why=choice.why, fits=choice.fits)
        else:
            library.change(item.id, judged=True)
    return len(answered)
