"""The feed's routes: the 推荐记录 list, the finds kept for the person, the pet's card, the first run's topics,
platforms and sample finds, the person's reactions and their undo, and the situation table's view (feed.py holds
the events and the ranking)."""
from __future__ import annotations

import asyncio
from datetime import datetime

from fastapi import Request

from .. import activity, foryou, langs, life, profile, situation
from .. import taste as model
from . import feed

ERRORS: frozenset[str] = frozenset({"feed_action", "feed_cursor", "feed_topics", "feed_platforms", "feed_no_source",
                                    "situation_invalid", "feed_format"})
PLAY_MAX_S = 24 * 3600
# How long the first run's round of sample finds waits for a sources round still out (onboard.js says so while
# it waits).
FIRST_WAIT_S = 30
# An earlier find's title in a reason, at most this many characters.
REASON_TITLE = 32


class Feed:
    def __init__(self, workspace):
        self.ws = workspace

    def _events(self) -> list:
        return feed.events(self.ws._runtime())

    def page(self, limit: int, before: str, kept: bool) -> dict:
        """One page of `feed.shown` (`kept`: of the liked) for the app's 推荐记录, each thing as the main chat draws
        it, at the time it was shown or liked: with the chip and the topic it had in the chat or on the pet's
        card, else with those it would have now, its place for the list's reactions, and the sentence of why it
        was shown (`reason`): what its showing kept (recommend.facts), or for one shown before that was kept,
        the same read from its showing's event, the ranking's terms in the shown table, the character's line in
        the chat and the person's history until then."""
        from .. import recommend
        runtime, events = self.ws._runtime(), self._events()
        library = self.ws._library()
        got = feed.shown(library, events, kept, limit, before)
        chat = {m["card"]["id"]: m for m in self.ws._main.shared()}
        leans = profile.load(runtime, False)["leans"]
        name, _, lang = profile.character(self.ws.home, self.ws.config())
        why = recommend.Why(runtime, feed.load_topics(runtime), events, life.clock(), lang)
        # Each thing's showing: its first "seen", else its first event (a page opened in the app's browser).
        showing: dict[str, list] = {}
        for event in events:
            if event[1] not in showing or (event[2] == "seen" and showing[event[1]][2] != "seen"):
                showing[event[1]] = event
        tops = {ident: row.get("top") or [] for ident, row in model.first_shown(
            runtime, [item.id for _, _, item in got["rows"]]).items()}

        def title_of(ident: str) -> str:
            found = library.get(ident)
            title = " ".join(found.title.split()) if found else ""
            return title if len(title) <= REASON_TITLE else title[:REASON_TITLE - 1] + "…"

        cards = []
        for at, rank, item in got["rows"]:
            card = life.said(item).get("card")
            if card is None:
                continue
            shaped = feed.shape(item, {})
            message = chat.get(item.id, {})
            had = message.get("card") or feed.on_card.get(item.id) or {}
            now = why.of(shaped, item)
            topic = had.get("topic") or now["topic"]
            chip = had.get("why") or now["why"]
            if chip and chip.get("key"):
                chip = {**chip, "lean": leans.get(chip["key"])}
            event = showing.get(item.id)
            extra = event[5] if event and len(event) > 5 else {}
            said = extra.get("why")
            if said is None:
                snap = extra.get("f") or {}
                # The chat's line, unless it is only the title the message falls back to.
                line = message.get("text") or ""
                line = "" if item.title.startswith(line.rstrip("…")) else line
                said = recommend.facts(item, snap, extra.get("p", ""), extra.get("s", ""),
                                       recommend.term_of(tops.get(item.id, []), bool(snap.get("guess"))), line,
                                       model.history(events, event[0] - 0.001) if event else {})
            card.update(why=chip, topic=topic, rank=rank, slot=had.get("slot", ""), surface="list",
                        reason=why.told(said, item, shaped, name, title_of),
                        at=datetime.fromtimestamp(at).astimezone().isoformat(timespec="seconds"))
            cards.append(card)
        return {"items": cards, "next": got["next"]}

    def kept(self) -> dict:
        """The finds kept for the person (foryou), oldest kept first, each as the main chat draws it: with the
        sentence that says the fact about them it was kept on (`reason`: the character's own once written and
        checked, else the catalog's), the chip that names that fact, and `more` while the character's
        sentence can still be asked for (POST /api/foryou/lines). None while keeping is off (`on`)."""
        if not foryou.on(self.ws._desktop):
            return {"items": [], "next": "", "on": False}
        cards = []
        for row, told, line, more, topic in self._waiting():
            card = life.said(row["item"]).get("card")
            if card is None:
                continue
            card.update(why=told["why"], topic=topic, rank=len(cards), slot="", surface="kept",
                        reason=line or told["reason"], more=more,
                        at=datetime.fromtimestamp(row["kept_at"]).astimezone().isoformat(timespec="seconds"))
            cards.append(card)
        return {"items": cards, "next": "", "on": True}

    def _waiting(self) -> list[tuple]:
        """The finds kept for the person that wait, oldest kept first, each (its row, what the catalog says of
        the fact it was kept on, the character's own sentence or None, whether that can still be asked for, its
        topic)."""
        from .. import recommend
        runtime, values = self.ws._runtime(), self.ws.config()
        name, _, lang = profile.character(self.ws.home, values)
        why = recommend.Why(runtime, feed.load_topics(runtime), self._events(), life.clock(), lang)
        writes = profile.configured(values)
        found = []
        for row in foryou.waiting(runtime, why.now, lang, why.record)[0]:
            told = why.kept(row["fact"], row["anchor"], row["shaped"], row["item"], name)
            line = self.ws.teller.line(row["item"].id, row["fact"]["ref"])
            found.append((row, told, line, writes and line is None and row["fact"]["k"] in recommend.SAY_KINDS,
                          why.of(row["shaped"], row["item"])["topic"]))
        return found

    async def kept_next(self) -> dict:
        """The first find kept for the person, for the pet's card (a press on its mark, or a find asked for):
        under the sentence that says the fact about them it was kept on, the character's own where one is
        written. A press is a look: the sentences still to be written are asked for meanwhile
        (recommend.Teller), for the finds after this one. Its showing on the card takes it off the list (react)."""
        from .. import recommend
        waiting = await asyncio.to_thread(self._waiting) if foryou.on(self.ws._desktop) else []
        if not waiting:
            return {"item": None}
        row, told, line, _, topic = waiting[0]
        card = dict(row["shaped"], line=line or told["reason"], more=False, why=told["why"], topic=topic, rank=0,
                    slot="", surface="kept")
        await recommend.Chooser._cover({"runtime": self.ws._runtime()}, card, row["item"])
        feed.on_card[card["id"]] = card
        if any(more for _, _, _, more, _ in waiting[1:]):
            self._telling = asyncio.create_task(self.ws.teller.lines())
        return {"item": card}

    async def next(self, now: bool = False) -> dict:
        """The find for the card when the person asked for one (`now`: the pet's menu, the card's "Another"): one
        kept for them first, else the ranking's first at once (`recommend`), its sentence after it (`line`).
        Nothing is brought unasked."""
        if not now:
            return {"item": None}
        kept = await self.kept_next()
        if kept["item"]:
            return kept
        chosen = await self.ws.chooser.take()
        if chosen is None:
            return {"item": None}
        feed.on_card[chosen[0]["id"]] = chosen[0]
        return {"item": chosen[0]}

    def numbers(self) -> dict:
        runtime = self.ws._runtime()
        return {**model.numbers(runtime), "calls": profile.calls(runtime)}

    def situation(self) -> dict:
        return situation.view(self.ws._runtime())

    def set_situation(self, payload: dict) -> dict:
        name = payload.get("name")
        if not isinstance(name, str):
            raise ValueError("situation_invalid")
        situation.set_value(self.ws._runtime(), name, payload.get("value"))
        return self.situation()

    def first(self) -> dict:
        runtime = self.ws._runtime()
        return {"items": feed.first_round(self.ws._library(), self._events(), life.clock(), feed.load_topics(runtime),
                                          feed.load_platforms(runtime))}

    def interests(self, lang: str) -> dict:
        """The topics and platforms chosen, those offered in `lang` (platformsOffered: feed.offered_platforms), and
        whether the person agreed that a chosen platform read only signed in is read (feed.agreed)."""
        runtime = self.ws._runtime()
        lang = langs.normalize(lang) or langs.normalize(self.ws.config().get("AGENT_LANG")) or "en"
        return {"topics": feed.load_topics(runtime), "suggested": feed.suggested(lang),
                "platforms": feed.load_platforms(runtime), "platformsOffered": feed.offered_platforms(runtime, lang),
                "agreed": feed.agreed(runtime)}

    def choose(self, payload: dict) -> dict:
        """The topics, and the platforms when the page sent them (none sent leaves those chosen before); "agree":
        true is the person's yes on the page's notice, kept once."""
        runtime = self.ws._runtime()
        topics = feed.clean_topics(payload.get("topics"))
        chosen = feed.clean_platforms(payload["platforms"]) if "platforms" in payload else None
        agree = payload.get("agree") is True
        if agree:
            feed.agree(runtime)
        feed.keep_topics(runtime, topics)
        if chosen is not None or agree:
            feed.keep_platforms(runtime, feed.load_platforms(runtime) if chosen is None else chosen)
        return self.interests(payload.get("lang") or "")

    async def react(self, payload: dict) -> dict:
        action = payload.get("action")
        if action not in feed.ACTIONS:
            raise ValueError("feed_action")
        item = self.ws._item(payload)
        if action == "hide_source" and not item.source:
            raise ValueError("feed_no_source")
        surface, rank, slot = payload.get("surface") or "", payload.get("rank"), payload.get("slot") or ""
        # Seconds: played, read in the app's browser, or how long the card was out.
        seconds = payload.get({"read": "read_s", "end": "shown_s"}.get(action, "play_s")) or 0
        end = payload.get("end") if action == "end" else ""
        # "Not interested" with what it was about: a skip that says so, which counts as more than a plain one.
        # About its topic, `key` is the feature that then leans to less (topic:, like: or subj:).
        said = payload.get("said")
        if said is not None:
            if action != "skip" or not isinstance(said, dict) or said.get("about") not in feed.SAID_ABOUT:
                raise ValueError("feed_action")
            key = said.get("key") if said["about"] == "topic" else None
            if said["about"] == "topic" and not (isinstance(key, str) and len(key) <= 120
                                                 and key.partition(":")[0] in ("topic", "like", "subj")):
                raise ValueError("feed_action")
            said = {"about": said["about"], "words": ""}
            if key:
                # What the lean was before, for an undo to put back.
                was = await asyncio.to_thread(lambda: profile.load(self.ws._runtime(), False)["leans"].get(key))
                said.update(key=key, was=was)
        if ((surface not in model.SURFACES and surface != "") or slot not in ("", "model", "explore", "character")
                or (rank is not None and (not isinstance(rank, int) or isinstance(rank, bool) or rank < 0))
                or not isinstance(seconds, (int, float)) or isinstance(seconds, bool)
                or not 0 <= seconds <= PLAY_MAX_S or (action in ("play", "read") and not seconds)
                or (action == "end" and end not in feed.ENDS)):
            raise ValueError("feed_action")
        if surface == "kept" and action != "seen":
            # In the list of what was kept for them a find is shown by the first thing they do with it: that
            # showing keeps the fact it waited on (recommend.facts), and the find then leaves the list.
            await asyncio.to_thread(feed.remember, self.ws._runtime(), item, "seen", surface=surface, rank=rank)
        if end == "close" and seconds < feed.QUICK_S:
            end = "quick"
        elif end == "timeout" and await asyncio.to_thread(activity.idle) >= seconds:
            # No key or mouse input the whole time it was out: the person was away, and it says nothing.
            end = "away"
        played = 0.0 if action == "end" else float(seconds)
        kept = await asyncio.to_thread(feed.remember, self.ws._runtime(), item, action, surface=surface, rank=rank,
                                       play_s=played, slot=slot, end=end, shown_s=float(seconds) - played,
                                       said=said, line=feed.on_card.get(item.id, {}).get("line", ""))
        if action == "seen" and surface == "card":
            self.ws.chooser.shown(item.id)
        elif action in ("like", "unlike"):
            # A liked thing is a kept one: the days and the chat see the same choice.
            await self.ws.mark_item(item.id, "keep", action == "like")
        elif action in ("skip", "hide_source"):
            topical = bool(said) and said["about"] == "topic"
            # The chat's card stays folded to the line that says which no it was.
            self.ws.fold_card(item.id, "topic" if topical else action)
            if kept and topical:
                await asyncio.to_thread(profile.edit, self.ws._runtime(), {"leans": {said["key"]: -1}})
            if kept and (topical or action == "hide_source"):
                self.ws.chooser.again()
        elif end == "known":
            self.ws.fold_card(item.id, end)
        return {"ok": True}

    async def undo(self, payload: dict) -> dict:
        """Take back a no said on a card (the pet's, within a few seconds; the chat's folded line): the thing
        is as it was before it, and a card of it in the chat unfolds."""
        item = self.ws._item(payload)
        await asyncio.to_thread(feed.take_back, self.ws._runtime(), item)
        self.ws.fold_card(item.id, "")
        self.ws.chooser.again()
        return {"ok": True}

    async def lean(self, payload: dict) -> dict:
        """More or less of what a card's reason names, from the chip under its site: the lean on that
        feature (profile "leans", as Settings sets it), `to` 1, -1, or None for neither."""
        await asyncio.to_thread(profile.edit, self.ws._runtime(), {"leans": {payload.get("key"): payload.get("to")}})
        self.ws.chooser.again()
        return {"ok": True}


def mount(app, workspace, body) -> None:
    panel = Feed(workspace)

    @app.get("/api/feed")
    async def feed_page(limit: int = feed.LIMIT, before: str = "", kept: bool = False, tab: str = ""):
        if tab == "foryou":
            return await asyncio.to_thread(panel.kept)
        return await asyncio.to_thread(panel.page, limit, before, kept)

    @app.get("/api/feed/next")
    async def feed_next(now: bool = False):
        return await panel.next(now)

    # The first run's round of sample finds, shown one at a time. On a fresh install the library is still
    # empty, or holds only the first round's language defaults, when the topics are chosen: while a sources
    # round is out (one was asked for as the topics were saved) its finds are waited for, FIRST_WAIT_S at most.
    @app.get("/api/feed/first")
    async def feed_first():
        started = life.clock()
        while app.state.sources.busy and life.clock() - started < FIRST_WAIT_S:
            await asyncio.sleep(1)
        return await asyncio.to_thread(panel.first)

    @app.get("/api/feed/numbers")
    async def feed_numbers():
        return await asyncio.to_thread(panel.numbers)

    # The situation table's view and the person's corrections (see `situation`).
    @app.get("/api/situation")
    async def situation_view():
        return await asyncio.to_thread(panel.situation)

    @app.post("/api/situation")
    async def situation_set(request: Request):
        return await asyncio.to_thread(panel.set_situation, await body(request))

    @app.post("/api/feed/react")
    async def feed_react(request: Request):
        return await panel.react(await body(request))

    @app.post("/api/feed/undo")
    async def feed_undo(request: Request):
        return await panel.undo(await body(request))

    @app.post("/api/feed/lean")
    async def feed_lean(request: Request):
        return await panel.lean(await body(request))

    # Finds kept for the person to look at when they choose (foryou.py): whether that is on, how many were
    # kept since they last looked and how many wait. The switch is Settings › Recommendations'; turned on, a
    # round goes through what is already found.
    @app.get("/api/foryou")
    async def foryou_view():
        return await asyncio.to_thread(workspace.kept)

    @app.post("/api/foryou")
    async def foryou_choose(request: Request):
        from ..welcome import save_app_settings
        on = (await body(request)).get("on")
        if not isinstance(on, bool):
            raise ValueError("feed_format")
        await asyncio.to_thread(save_app_settings, workspace._desktop, **{foryou.SWITCH: on})
        await workspace.keep()
        return await asyncio.to_thread(workspace.kept)

    # The person opened the list of what was kept for them: what is kept after this counts as new.
    @app.post("/api/foryou/looked")
    async def foryou_looked():
        await asyncio.to_thread(foryou.looked, workspace._runtime(), life.clock())
        return await asyncio.to_thread(workspace.kept)

    # The first find that waits, for the pet's card when the person presses its mark; {"item": None} with none.
    @app.get("/api/foryou/next")
    async def foryou_next():
        return await panel.kept_next()

    # The character's sentence on each find that waits, by id, asked for when the person looks at them: one
    # call for those that have none yet (recommend.Teller). A find without one keeps the catalog's sentence.
    @app.post("/api/foryou/lines")
    async def foryou_lines():
        return {"lines": await workspace.teller.lines()}

    # The sentence for a find the card showed before it was written ("more" on the item): "" with `wait`
    # while it is on its way.
    @app.get("/api/feed/line")
    async def feed_line(id: str = ""):
        return workspace.chooser.line(id)

    @app.get("/api/feed/interests")
    async def feed_interests(lang: str = ""):
        return await asyncio.to_thread(panel.interests, lang)

    @app.post("/api/feed/interests")
    async def feed_interests_choose(request: Request):
        chosen = await asyncio.to_thread(panel.choose, await body(request))
        # The sources go out for the topics at once, not at the next half hour: the first run's finds and
        # the first day's cards come from this round (catalog.pulls weighs the sources by the topics).
        app.state.sources.ask(even_if_running=True)
        return chosen
