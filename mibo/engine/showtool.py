"""show: the character points at things on the person's own screen and draws there (desk/guide.py), so that they do a step
themselves or see what is meant. It presses nothing and asks nothing. Steps wait for the person, outside the turn's limit; what
they did is noticed by the app, and the model reads the window again only when its marks are done."""
from __future__ import annotations

import base64
import io
import sys
import time

from mibo.desk import tool as desk_tool
from mibo.engine import places, surface
from mibo.feed import today
from mibo.model.llm import home_only, purpose
from mibo.see import ask as see_ask
from mibo.see import profile
from mibo.see.frame import Frame
from mibo.text import i18n
from mibo.web.apppage import unanswered

NAME = "show"
DRAWS = ("circle", "underline", "arrow", "box", "bracket", "tick", "cross", "strike", "line", "route", "write")
# [own choice] Marks one call may ask for: more at once are a page to read, not a place to see.
MARKS_MAX = 12
# Characters of a note: eight words in most languages.
WORDS_MAX = 60
# How long one request for how it stands may take: longer than the app holds it (desk/guide.py WAIT_S).
ANSWER_S = 40
_MARK = {"type": "object", "properties": {
    "ref": {"type": "integer", "description": "the control, by its ref in your latest look"},
    "draw": {"type": "string", "enum": list(DRAWS), "description": "left out, the app picks what suits"},
    "say": {"type": "string", "description": "at most eight words beside it, in their language; for write the label"},
    "through": {"type": "array", "items": {"type": "integer"}, "description": "route, line, arrow: the refs on its way"},
    "points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}},
               "description": "route, line, arrow, write: [x, y] of 1000 across ref's box, or on the look's picture"},
    "box": {"type": "array", "items": {"type": "number"},
            "description": "a place with no ref: [left, top, right, bottom] on the look's picture"},
    "what": {"type": "string", "description": "with box: what you see there"},
    "second": {"type": "boolean", "description": "true for the other colour, to tell two things apart"}}}
TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": (
        "Show them on their own screen, with your pen: where something is, how to do it step by step (they do it, you press "
        "nothing), or a circle, a tick, a way or a sketch. For \"where is\", \"how do I\", \"show me\", \"teach me\", \"circle this\", "
        "rather than words alone; what they want done for them, do. Each mark is a step: it stays until they did it, then the "
        "next comes, and you get what the window shows then; give the steps you see now. together true draws all at once and "
        "leaves it. With no marks it reads the window in front of them, with its refs. A place you are not sure of you tell in words."),
    "parameters": {"type": "object", "properties": {
        "place": {"type": "string", "description": "the place id of your latest look"},
        "marks": {"type": "array", "items": _MARK, "maxItems": MARKS_MAX},
        "together": {"type": "boolean"}}}}}
# The pen draws over the windows of one system so far.
OFFERED = [TOOL] if sys.platform == "win32" else []

# How a lesson ended, for the model.
ENDS = {
    "done": "They did {done} of {of}.",
    "opened": "They did {done} of {of} and clicked into the field of the next, where something opened.",
    "moved": ("They did {done} of {of}. What the next mark was on is gone: the page moved on, or they did something else, which is no "
              "mistake of theirs. Go on from what the window shows now."),
    "gone": "They did {done} of {of}; then the window was closed or showed something else, and the marks went.",
    "wiped": "They did {done} of {of} and wiped the marks. Do not draw them again unless they ask.",
    "hand": "They did {done} of {of} and pressed “{finish}”: do the rest yourself now, with the tools that act in the window.",
    "left": "They did {done} of {of}; nothing happened for some minutes, so the marks were taken off. Say in a sentence what is left.",
    "over": "They did {done} of {of} and wrote you something, which comes to you next: end here in a sentence.",
}
# After these the window is read again for the next marks.
GOES_ON = ("done", "opened", "moved", "hand")


async def use(agent, args: dict, lookups) -> str:
    home = today.runtime_of(agent).parent
    refusal = await surface._programs_on(agent, home, lookups)
    if refusal:
        return refusal
    marks = args.get("marks") or []
    if not marks:
        return await _in_front(agent, home, lookups)
    place = places.get(lookups.conversation, str(args.get("place") or ""))
    if place is None or place.kind in ("file", "folder"):
        return "Error: name the place of your latest look at the window; with no marks, show reads the window in front of them."
    long = next((mark for mark in marks if len(str(mark.get("say") or "")) > WORDS_MAX), None)
    if long:
        return f"Error: invalid arguments: say is at most eight words; put the rest in your reply. Too long: {long['say'][:80]}"
    reach, pointing = desk_tool._eyes(agent, agent.llm_dm_model)
    scale = profile.profile(agent.llm_dm_model, pointing).scale if reach == "act" else ""
    free = [mark for mark in marks if mark.get("ref") is None and (mark.get("box") or mark.get("points"))]
    if free and not scale:
        return ("Error: nothing was drawn: your model was not measured to point well on pictures, so a mark goes by the ref of a "
                "control. Tell them in words where the rest is.")
    unsure = [mark["what"] for mark in marks if mark.get("box") and mark.get("ref") is None
              and not await _sure(agent, home, place, mark, scale, lookups)]
    if unsure:
        return f"Error: nothing was drawn: a second look did not find {'; '.join(unsure)} there. Tell them in words where it is."
    step = _step(home, place.where, args.get("together") is True)
    lookups.doing("look", place.title[:80] or place.where)
    out = await surface._desk(home, "show", 60, conversation=lookups.conversation, hwnd=place.handle, tab=place.tab, steps=marks,
                              together=args.get("together") is True, scale=scale, lang=i18n.step_lang(home))
    if out.get("status") != "ok":
        return _not_shown(out, place)
    lookups.trace.append(step)
    if args.get("together") is True:
        unseen = ", ".join(map(str, out.get("unseen") or []))
        return ((f"Mark {unseen} is not in view now and shows once all of it is: tell them to scroll there. " if unseen else "")
                + "Drawn. It stays until they wipe it (Esc, or the key on the pill at the top) or ask the next thing. Say in a "
                "sentence what it shows; do not describe the strokes.")
    end = await _waited(home, lookups)
    said = ENDS.get(end["status"], ENDS["gone"]).format(done=end.get("done", 0), of=len(marks),
                                                        finish=i18n.t("pill.finish", i18n.step_lang(home)))
    if end["status"] not in GOES_ON:
        return said
    return f"{said}\n{await surface.look(agent, {'place': place.id}, lookups)}"


def _step(home, where: str, together: bool) -> dict:
    return surface._in_window(home, where, "drew" if together else "showed")


def _not_shown(out: dict, place) -> str:
    if out.get("status") == "unseen":
        return f"Error: nothing was drawn: look at place {place.id} first, for the refs of its controls."
    return unanswered(out) or f"Error: nothing was drawn: {out.get('line') or out.get('status')}."


async def _waited(home, lookups) -> dict:
    """Until the person did the steps or it ended otherwise. The wait is theirs, not the turn's."""
    lookups.away_since = time.monotonic()
    try:
        while True:
            out = await surface._desk(home, "show_wait", ANSWER_S, conversation=lookups.conversation)
            if out.get("status"):
                return out
    finally:
        lookups.away_s, lookups.away_since = lookups.away(), None


async def _in_front(agent, home, lookups) -> str:
    """The page or the window they have in front, as a place, read."""
    page = await surface._desk(home, "page_front", 20, conversation=lookups.conversation)
    if page.get("status") == "ok":
        return await surface.look(agent, {}, lookups)
    out = await surface._desk(home, "place_open", 60, conversation=lookups.conversation, program="", lang=i18n.step_lang(home))
    if out.get("status") != "ok":
        return unanswered(out) or f"Error: {out.get('line') or out.get('status')}"
    # A browser that shows no page of the web, or a private one, says so when it is looked at: it is not read another way.
    place = places.add(lookups.conversation, "page" if out.get("page") else "window", out["hwnd"], out.get("title") or "",
                       out.get("program") or "", shown=True)
    return await surface.look(agent, {"place": place.id}, lookups)


async def _sure(agent, home, place, mark: dict, scale: str, lookups) -> bool:
    """Whether a second look, at an enlarged cut-out, finds the same thing at the same place."""
    out = await surface._desk(home, "page_look" if place.kind == "page" else "place_look", 120, conversation=lookups.conversation, hwnd=place.handle,
                              tab=place.tab, most=2000, picture=True, lang=i18n.step_lang(home))
    if not out.get("picture"):
        return False
    from PIL import Image  # noqa: PLC0415 heavy
    image = Image.open(io.BytesIO(base64.b64decode(out["picture"]))).convert("RGB")
    frame = Frame(image, "window", (0, 0), 1.0, image.size)
    left, top, right, bottom = (side / 1000 * image.size[n % 2] if scale == "norm" else side for n, side in enumerate(mark["box"]))
    content, back = see_ask.zoom(frame, ((left + right) / 2, (top + bottom) / 2), str(mark.get("what") or mark.get("say") or ""))
    home_only.set(True)
    with purpose("operate"):
        answer = await agent.models.ask("You point at things in pictures.", [{"role": "user", "content": content}], agent.llm_dm_model,
                                        max_tokens=200, disable_thinking=True, temperature=0, json_object=True)
    at = see_ask.read_zoom(str(answer or ""), back)
    # As much off as half the thing, and never less than a finger's breadth.
    room = max(12, (right - left) / 2, (bottom - top) / 2)
    return at is not None and left - room / 2 <= at[0] <= right + room / 2 and top - room / 2 <= at[1] <= bottom + room / 2
