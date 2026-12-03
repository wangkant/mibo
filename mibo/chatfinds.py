"""What the character found, in the main chat: a find the person asked for, one a reply brought or the person
answered, and the cards that keep their choices. Nothing comes here unasked. A part of the page's Workspace
(workspace.py), which gives it the main chat, the chat lock and the character."""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

from . import foryou, life, profile, quiet
from .library import Library

# A thing the character saw, as the library names it.
ITEM_ID = re.compile(r"[0-9a-f]{16}")


class ChatFinds:
    """The finds' side of the Workspace, on its main chat (`_main`, `_save_chat`, `history`), its chat lock, its
    runtime folder and the character."""

    async def _chat_finds(self, items: list, entries: list, answered: dict | None = None) -> None:
        """What a reply did with finds: one it brought is seen in the feed and told, so nothing brings it
        again, and what the person said of one is kept as their reaction from the chat (feed.remember).
        `answered`: the find this message of theirs answers, which is a reaction to it by itself."""
        from .panels import feed
        runtime = self._runtime()
        item = self._library().get(answered["id"]) if answered else None
        if item is not None:
            await asyncio.to_thread(feed.remember, runtime, item, "talk", surface="chat")
        for entry in entries:
            ident = (entry.get("card") or {}).get("id")
            item = self._library().get(ident) if ident else None
            if item is not None:
                # Why it was shown is what the reply said of it.
                await asyncio.to_thread(feed.remember, runtime, item, "seen", surface="chat", rank=0,
                                        line=str(entry.get("text") or ""))
                await self.mark_item(item.id, "told")
        for said in (f for i in items for f in i.get("feedback") or [] if isinstance(f, dict)):
            item = self._library().get(str(said.get("id") or ""))
            if item is not None:
                await self._reaction(runtime, item, said)

    async def _reaction(self, runtime: Path, item: life.Item, said: dict) -> None:
        """What the person said in the chat of one find, kept as their reaction to it."""
        from .panels import feed
        liked = said.get("liked") is True
        # "Not this source" is the feed's "less like this source".
        action = "like" if liked else "hide_source" if said.get("about") == "source" and item.source else "skip"
        words = {"about": str(said.get("about") or "")[:20], "words": str(said.get("words") or "")[:120]}
        await asyncio.to_thread(feed.remember, runtime, item, action, surface="chat", said=words)
        if liked:
            await self.mark_item(item.id, "keep", True)
        else:
            self.fold_card(item.id, action)

    def _library(self) -> Library:
        return Library(self._runtime())

    def _item(self, payload) -> life.Item:
        ident = str((payload or {}).get("id") or "")
        item = self._library().get(ident) if ITEM_ID.fullmatch(ident) else None
        if item is None:
            raise ValueError("item_gone")
        return item

    def _main_cards(self, ident: str) -> list[dict]:
        """The cards of one find in the main chat."""
        return [m["card"] for m in self._main.shared() if m["card"]["id"] == ident]

    async def mark_item(self, ident: str, action: str, kept: bool = True) -> dict:
        """Keep, dismiss or mark told one thing the character saw."""
        done = await asyncio.to_thread(self.character.mark, ident, action, kept)
        if done is None:
            raise ValueError("item_gone")
        if action == "keep":
            # A card in the main chat shows the same choice the next time it is drawn.
            cards = self._main_cards(ident)
            for card in cards:
                card["liked"] = done
            if cards:
                self._save_chat()
        return {"ok": True, "kept": done}

    def fold_card(self, ident: str, action: str) -> None:
        """A card turned down in the main chat stays folded the next time it is drawn, to the line `action`
        names (skip, topic, hide_source, or known for seen already); "" unfolds it (the no was taken back)."""
        cards = self._main_cards(ident)
        for card in cards:
            card["skipped"] = action
        if cards:
            self._save_chat()

    async def _say(self, items: list, served: dict | None = None) -> dict:
        """Bring things it saw into the main chat as its own messages, each with
        its card; each is then seen in the feed and told, so neither the pet's
        card nor this chat brings it again. `served`: the choice's fields by id: the
        character's line, said as the message, the ranking's slot, and "kept" as its surface for one kept for
        the person (its showing keeps the fact it waited on); its rank is its
        place in the batch. Without it, a find the pet's card showed keeps what the card was handed."""
        from .panels import feed

        served = (feed.on_card if served is None else served) or {}
        since = self._main.seq
        if items:
            messages = [life.said(item) for item in items]
            for rank, (item, message) in enumerate(zip(items, messages)):
                shaped = served.get(item.id, {})
                if shaped.get("line"):
                    message["text"] = shaped["line"]
                if message.get("card"):
                    # The chip under its site and the topic a no may name, as the chooser dressed it (recommend.Why).
                    message["card"].update(rank=rank, slot=shaped.get("slot", ""), why=shaped.get("why"),
                                           topic=shaped.get("topic"))
            self._append(messages)
            self._save_chat()
            for rank, item in enumerate(items):
                shaped = served.get(item.id, {})
                await asyncio.to_thread(feed.remember, self._runtime(), item, "seen",
                                        surface="kept" if shaped.get("surface") == "kept" else "chat", rank=rank,
                                        slot=shaped.get("slot", ""), line=shaped.get("line", ""))
                await self.mark_item(item.id, "told")
        return {"count": len(items), **self.history(since)}

    def found(self) -> None:
        """Something new came in (a sources round kept some, the tour ended): what a fact about the person bears
        out is kept for them (`keep`), and the pet looks (news)."""
        self._keeping = asyncio.get_running_loop().create_task(self.keep())
        self.news()

    async def keep(self) -> None:
        """One round of keeping finds for the person (foryou.keep) while they have it on: not while a reply or
        a scheduled run is under way or a game or full screen is in front; the next round takes it up."""
        if (not foryou.on(self._desktop) or self._chat_lock.locked() or quiet.active()
                or (self.schedule is not None and self.schedule.running)):
            return
        lang = profile.character(self.home, self.config())[2]
        here = frozenset(m["card"]["id"] for m in self._main.shared())
        await asyncio.to_thread(foryou.keep, self._runtime(), life.clock(), lang, here)

    def kept(self) -> dict:
        """{"on", "count", "waiting"}: whether finds are kept for the person, how many were kept since they
        last looked, and how many wait in all."""
        if not foryou.on(self._desktop):
            return {"on": False, "count": 0, "waiting": 0}
        lang = profile.character(self.home, self.config())[2]
        rows, count = foryou.waiting(self._runtime(), life.clock(), lang)
        return {"on": True, "count": count, "waiting": len(rows)}

    def news(self) -> None:
        """The window app replaces this to have the pet look at once (window.py)."""

    async def bring(self, payload: dict) -> dict:
        """One thing into the main chat (the pet's card opens it there): the message
        that already carries it, else the character shares it now."""
        item = self._item(payload)
        async with self._chat_lock:
            here = [m for m in self._main.shared() if m["card"]["id"] == item.id]
            if not here:
                await self._say([item])
                here = [m for m in self._main.shared() if m["card"]["id"] == item.id]
            return {"seq": here[-1]["seq"]}

    def library_picture(self, ident: str) -> Path | None:
        return self._library().picture_path(ident) if ITEM_ID.fullmatch(str(ident or "")) else None
