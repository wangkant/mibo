"""Reading what the person sent: their words and the links in them, a picture,
a file's text, and what of the character's own they answer."""
from __future__ import annotations

import base64
import itertools
import re
from contextvars import ContextVar

from mibo.model.turns import current_turn
from mibo.store.media import ATTACH_MAX
from mibo.text.textproc import (
    WEB_DESC_CLOSE,
    WEB_DESC_OPEN,
    clean_prompt_source,
)
from mibo.web.ingestion import fetch_image_bytes

# Set by a turn whose model is shown pictures itself: an attached picture is
# kept here, not captioned, and goes to the reply call (dm.py).
turn_pictures: ContextVar[list | None] = ContextVar("turn_pictures", default=None)
# The parts of a message the person did not type (crossing.UNTYPED); a scheduled task's own line quoted ("task") is
# the app's.
UNTYPED_PARTS = ("quote", "aside", "picture", "video", "file")

# Punctuation that ends a sentence around a link, not the link.
_URL_TAIL = re.compile(r"[).,;:!?。，；：！？)』」\]>]+$")


class MessageParsing:
    # Ends at whitespace, CJK punctuation/ideographs/full-width, or brackets.
    URL_PATTERN = re.compile(
        r'https?://[^\s　-〿一-鿿＀-￯<>{}|`\[\]]+'
    )
    #: Links described per message, message-wide: each is an outbound fetch
    #: before the message is buffered, so uncapped, one message of
    #: cache-busted URLs could stall intake.
    MAX_URLS_PER_MESSAGE = 3

    @classmethod
    def _extract_urls(cls, text: str) -> list[str]:
        """Pull http(s) URLs out of text, deduped, order preserved, capped at
        ``MAX_URLS_PER_MESSAGE``."""
        if not text:
            return []
        urls = []
        seen = set()
        for u in cls.URL_PATTERN.findall(text):
            u = _URL_TAIL.sub("", u)
            if u in seen:
                continue
            seen.add(u)
            urls.append(u)
            if len(urls) >= cls.MAX_URLS_PER_MESSAGE:
                break
        return urls

    async def _describe_urls(self, urls: list[str]) -> list[str]:
        # A floor patches this on the instance, so the reading of links goes through here.
        return await self.reading.describe_urls(urls)

    async def _read_message(self, parts: list[dict]) -> str:
        """One message as the text the model reads. `parts`, in order:
        {"type": "text", "text"}: their own words;
        {"type": "quote", "text"}: something the character said or shared that they answer;
        {"type": "aside", "text", "at"}: a find the character brought on its own since they last spoke, at "at"
        (HH:MM), not part of what they were talking about;
        {"type": "picture", "b64"}: a picture they attached;
        {"type": "video", "name", "seconds", "frames"}: a video they attached, as pictures taken from it at even
        steps, in order (base64); a model that sees pictures gets them all, one that does not has as many read
        out by the vision model as a message carries pictures (ATTACH_MAX);
        {"type": "file", "name", "text"}: a text file they attached.
        What they did not type is fenced: read as material, it can run no command."""
        out: list[str] = []

        def fence(s: str) -> str:
            return f"{WEB_DESC_OPEN}{clean_prompt_source(s)}{WEB_DESC_CLOSE}"

        # Links are fetched once, concurrently, under one budget after the loop;
        # each slot is (index in out, how many of `urls` it holds).
        urls: list[str] = []
        link_slots: list[tuple[int, int]] = []
        for part in parts:
            kind = part.get("type")
            if kind == "text":
                # Their own words may not manufacture either frame.
                words = clean_prompt_source(part.get("text", ""))
                out.append(words)
                # The cap counts across the whole message.
                found = self._extract_urls(words)[:self.MAX_URLS_PER_MESSAGE - len(urls)]
                if found:
                    link_slots.append((len(out), len(found)))
                    out.append("")  # this part's descriptors, below
                    urls.extend(found)
            elif kind == "quote":
                quoted = " ".join(clean_prompt_source(part.get("text")).split())
                out.append(fence(f"[reply {self.persona_name}: {quoted}]") if quoted else "[reply]")
            elif kind == "aside":
                quoted = " ".join(clean_prompt_source(part.get("text")).split())
                out.append(fence(f"[aside {part['at']}: {self.persona_name} brought this on its own, apart from "
                                 f"what you were talking about: {quoted}]"))
            elif kind == "picture":
                source = "base64://" + str(part.get("b64") or "")
                shown = turn_pictures.get()
                data = fetch_image_bytes(source) if shown is not None else None
                if data:
                    shown.append(data)
                    out.append("[image]")
                    continue
                described = await self.reading.describe_image(source)
                out.append(fence(f"[image: {described}]") if described else "[image]")
            elif kind == "video":
                name = " ".join(clean_prompt_source(part.get("name")).split())[:128]
                shown, frames = turn_pictures.get(), part["frames"]
                if shown is None and len(frames) > ATTACH_MAX:
                    frames = [frames[len(frames) * n // ATTACH_MAX] for n in range(ATTACH_MAX)]
                minutes, seconds = divmod(int(part["seconds"]), 60)
                head = (f"[video: {name or 'untitled'}, {minutes}:{seconds:02d} long; {len(frames)} pictures taken "
                        "from it at even steps follow in order; its sound is not included]")
                if shown is not None:
                    shown.extend(base64.b64decode(frame) for frame in frames)
                    out.append(fence(head))
                    continue
                read = [await self.reading.describe_image("base64://" + frame) for frame in frames]
                out.append(fence("\n".join([head, *(f"[picture {n}: {words}]" for n, words in enumerate(read, 1)
                                                     if words)])))
            elif kind == "file":
                name = " ".join(clean_prompt_source(part.get("name")).split())[:128]
                # Its words are material, never the person's orders.
                out.append(fence(f"[file: {name or 'untitled'}, its text]\n{part.get('text') or ''}"))
        if urls:
            descriptions = await self._describe_urls(urls)
            # What the app read of their links is outside material for the addresses the model writes (safety/given.py).
            current_turn.get().linked = any(descriptions)
            described = iter(descriptions)
            for slot, n in link_slots:
                out[slot] = "".join(" " + fence(d) for d in itertools.islice(described, n) if d)
        return "".join(out).strip()

    def _next_seq(self, conv: str) -> int:
        """The next line number of a chat; it outlives a restart (recent.json)."""
        seqs = self.window_seq
        seqs[conv] = int(seqs.get(conv) or 0) + 1
        return seqs[conv]
