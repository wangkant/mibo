"""The character's own short lines about what its person is doing.

`Pace` follows the samples `activity.sense` gives and says when a line is due:
an activity that held HOLD_S (with no more than IDLE_MAX_S of it idle) earns
one, a stretch that held LONG_S one more, and coming back after BACK_S away a
welcome-back line; never sooner than GAP_S after the last, at most DAY_MAX a
day, never in or just after a meeting, in a full-screen window, or the first
WARMUP_S. When the person asked for fewer messages (profile.py) the gap is
FEWER times as long and the day holds half as many. `write` asks the person's
model for the line in the character's voice, told only the kind of activity
and how long, and how the person asked to be treated. The line is always the
model's: without a model, or when the call fails, no line is said.

The switch and the programs never looked at are kept in <runtime>/remarks.json
with the day's count; no program name or title is.
"""
from __future__ import annotations

import json
import re
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from . import drafting, langs
from . import setup_wizard as sw
from .llm import _call_purpose, purpose
from .storage import atomic_write_text
from .usage import UsageBook

FILE = "remarks.json"
# Seconds.
EVERY_S = 20
HOLD_S = 8 * 60
IDLE_MAX_S = 3 * 60
LONG_S = 90 * 60
BACK_S = 30 * 60
GAP_S = 40 * 60
WARMUP_S = 120
DAY_MAX = 8
# Asked for fewer messages: the gap this many times as long, the day's lines divided by it.
FEWER = 2
# No input for this long: the sample counts as idle; this long, the stretch is over.
IDLE_S = 60
AWAY_S = 10 * 60
# Another activity must hold this long to start a new stretch, so a glance at a chat does not.
SWITCH_S = 60
# A welcome back waits this long at most for its turn.
BACK_WITHIN_S = 5 * 60
# No line this soon after a meeting was in front, so a glance at notes mid-call stays quiet.
MEETING_CALM_S = 5 * 60
# No samples for this long (quiet mode, the computer asleep): what came before is over.
GAP_RESET_S = 5 * 60
# Characters a line may run to.
LINE_MAX = 120
IGNORE_MAX, IGNORE_LEN = 50, 64

# What the model is told the person is doing, one phrase for each kind activity.classify gives.
DOING = {"writing": "writing", "coding": "writing code", "reading": "reading (a PDF or a book)",
         "studying": "studying (slides or flashcards)", "video": "watching a video",
         "music": "listening to music", "gaming": "playing a game", "chatting": "chatting with people",
         "meeting": "in a meeting", "designing": "designing or drawing", "spreadsheet": "working on a spreadsheet",
         "browsing": "browsing the web", "none": "nothing in particular"}


class Pace:
    """When a line is due, from one sample every EVERY_S; `now` is passed in, so a test can run its clock."""

    def __init__(self, started: float):
        self.started = started
        self.activity: str | None = None
        self.since = started
        self.said: set[str] = set()
        self.other: str | None = None
        self.other_since = started
        self.fullscreen = False
        # (at, seconds of it idle) for the ticks in the last HOLD_S that were idle.
        self.idle: deque = deque()
        self.last: float | None = None
        self.away = 0.0
        self.back_at: float | None = None
        self.back_away = 0.0
        # What the latest sample showed, and when a meeting was last in front.
        self.current: str | None = None
        self.met_at = float("-inf")

    def _begin(self, activity: str, at: float) -> None:
        self.activity, self.since, self.said, self.other = activity, at, set(), None

    def see(self, now: float, activity: str, idle_s: float, fullscreen: bool) -> None:
        tick = min(now - self.last, 2 * EVERY_S) if self.last is not None else 0.0
        if self.last is not None and now - self.last > GAP_RESET_S:
            # A gap in the samples is no time spent at anything: start over, with no welcome back.
            self._begin(activity, now)
            self.idle.clear()
            self.away, tick = 0.0, 0.0
        self.last = now
        self.fullscreen = fullscreen
        self.current = activity
        if activity == "meeting":
            self.met_at = now
        # A video is watched, and a call listened to, without touching anything.
        idle = 0.0 if activity in ("video", "meeting") else idle_s
        if idle >= IDLE_S:
            self.away = max(self.away, idle)
            self.idle.append((now, tick))
        else:
            if self.away >= BACK_S:
                self.back_at, self.back_away = now, self.away
            self.away = 0.0
        while self.idle and self.idle[0][0] < now - HOLD_S:
            self.idle.popleft()
        if self.back_at is not None and now - self.back_at > BACK_WITHIN_S:
            self.back_at = None
        if idle >= AWAY_S:
            # Away from the computer: the stretch is over.
            if self.activity != "none":
                self._begin("none", now)
        elif self.activity is None:
            self._begin(activity, now)
        elif activity == self.activity:
            self.other = None
        elif activity != self.other:
            self.other, self.other_since = activity, now
        elif now - self.other_since >= SWITCH_S:
            self._begin(activity, self.other_since)

    def due(self, now: float, last_at: float, today: int, fewer: bool = False) -> dict | None:
        """{"kind": start|long|back, "activity", "minutes"} when a line is due now, else None; `fewer` when
        the person asked for fewer messages."""
        slow = FEWER if fewer else 1
        if (now - self.started < WARMUP_S or self.fullscreen or self.activity in (None, "meeting")
                or now - self.met_at < MEETING_CALM_S or now - last_at < GAP_S * slow or today >= DAY_MAX // slow):
            return None
        if self.back_at is not None:
            return {"kind": "back", "activity": self.activity, "minutes": int(self.back_away // 60)}
        if self.activity == "none":
            return None
        idle = sum(tick for at, tick in self.idle if at >= self.since)
        if idle > IDLE_MAX_S:
            return None
        held = now - self.since
        if held >= LONG_S and "long" not in self.said and self.activity != "music":
            return {"kind": "long", "activity": self.activity, "minutes": int(held // 60)}
        if held >= HOLD_S and not self.said:
            return {"kind": "start", "activity": self.activity, "minutes": int(held // 60)}
        return None

    def done(self, kind: str) -> None:
        if kind == "back":
            self.back_at = None
        else:
            self.said.update({"start", kind})


# ---- the switch, and the day's count

def load(runtime: Path) -> dict:
    try:
        saved = json.loads((Path(runtime) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    saved = saved if isinstance(saved, dict) else {}
    return {"on": saved.get("on", True) is not False, "ignore": clean_ignore(saved.get("ignore")),
            "at": float(saved.get("at") or 0), "day": str(saved.get("day") or ""),
            "count": int(saved.get("count") or 0)}


def clean_ignore(names) -> list[str]:
    """Program names as the person typed them, trimmed, without duplicates."""
    kept: list[str] = []
    for name in names if isinstance(names, list) else []:
        name = " ".join(str(name).split())[:IGNORE_LEN]
        if name and name.casefold() not in {k.casefold() for k in kept}:
            kept.append(name)
    return kept[:IGNORE_MAX]


def save(runtime: Path, **changes) -> dict:
    state = {**load(runtime), **changes}
    Path(runtime).mkdir(parents=True, exist_ok=True)
    atomic_write_text(Path(runtime) / FILE, json.dumps(state, ensure_ascii=False))
    return state


def today(state: dict, now: float) -> int:
    return state["count"] if state["day"] == datetime.fromtimestamp(now).date().isoformat() else 0


# ---- the line

def _part_of_day(hour: int) -> str:
    return ("late night" if hour < 5 else "early morning" if hour < 8 else "morning" if hour < 12
            else "afternoon" if hour < 18 else "evening" if hour < 22 else "night")


def prompt(name: str, persona: str, lang: str, due: dict, now: float, manner: str = "") -> tuple[str, str]:
    """`manner`: how the person asked to be treated (profile.manner_rule), "" when they said nothing."""
    local = datetime.fromtimestamp(now)
    if due["kind"] == "back":
        what = (f"They were away from the computer for about {due['minutes']} minutes and just came back. "
                "Welcome them back.")
    else:
        what = f"They have been {DOING[due['activity']]} for about {due['minutes']} minutes."
    advice = ("They have kept at it a long time: you may gently suggest a short break, such as resting their "
              "eyes or stretching." if due["kind"] == "long" else "No advice and no suggestions.")
    # No sample line: models copy one nearly word for word (Anthropic's prompting guide: Claude pays close attention
    # to examples), and a stand-in run gave the same coding line three times out of three with one, none without.
    system = f"""You are {name}. This is your persona:
<<<
{persona}
>>>
You live on your person's computer desktop as a small figure beside them. Now and then you notice what they are doing and say one short line of your own to them, as a friend sitting nearby would. Make it yours and of this moment, such as a small thought or what you are doing beside them; not a stock line, a hope for how their work turns out, or a word about the hour.

- Write in {drafting.LANGUAGE_NAMES.get(lang, "English")}, in your own voice as the persona describes it.
- One short sentence, at most {LINE_MAX // 3 if lang in ("zh", "zh-TW", "ja", "ko") else LINE_MAX // 2} characters. Warm and light, never preachy. {advice}
- Never say or hint how you know what they are doing: nothing about windows, screens, apps, titles or watching them.
- No quotation marks, emoji, actions in asterisks or name tags. Write only the line."""
    if manner:
        system += "\n\n" + manner
    user = f"{what} It is {_part_of_day(local.hour)} ({local:%H:%M}) on a {local:%A}."
    return system, user


def _clean(text: str, name: str) -> str:
    line = next((line.strip() for line in str(text or "").splitlines() if line.strip()), "")
    line = re.sub(rf"^\s*{re.escape(name)}\s*[:：]\s*", "", line) if name else line
    line = line.strip(" \"'“”‘’「」『』«»")
    return line if len(line) <= LINE_MAX else ""


def character(home: Path, values: dict) -> tuple[str, str, str]:
    """(name, persona text, language), as the page's persona view reads them."""
    lang = langs.normalize(values.get("AGENT_LANG")) or "en"
    name = values.get("PERSONA_NAME") or sw.DEFAULT_NAMES.get(lang, "Nova")
    card = Path(home) / "persona.txt"
    text = card.read_text(encoding="utf-8") if card.is_file() else sw.persona_text(
        sw.CHARACTERS[0].key, name=name, lang=lang, admin_name=values.get("ADMIN_NAME", ""),
        admin_relationship=values.get("ADMIN_RELATIONSHIP", ""))
    return name, text.strip(), lang


class _Model(drafting._Client):
    """The person's model outside the service, its tokens tallied under the call's purpose."""

    def _count_usage(self, model: str, body: dict) -> None:
        try:
            book = UsageBook(self._usage_path)
            book.add(model, body.get("usage") if isinstance(body, dict) else None, time.time(), _call_purpose.get())
            book.flush(time.time())
        except Exception:
            pass


async def write(home: Path, values: dict, due: dict, now: float, manner: str = "") -> str:
    """The line from the person's model; "" without a model or on any error, and then nothing is said. `manner`
    as `prompt` takes it."""
    name, persona, lang = character(home, values)
    if not all(values.get(k) for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")):
        return ""
    client = _Model(values, drafting.usage_path(Path(home), values))
    client.llm_timeout_s = 30.0
    system, user = prompt(name, persona, lang, due, now, manner)
    try:
        with purpose("proactive"):
            text = await client._call_llm(system, [{"role": "user", "content": user}], client.model,
                                          max_tokens=200, disable_thinking=True,
                                          temperature=0.9)
    except Exception:
        text = ""
    return _clean(text, name)

