"""What a check of a condition keeps for the next one (`seen` on its task): whether the condition held, what it saw, and the
pages and folders it read, each with a mark of its text. Code looks at those again before any model is asked, and the
same text means nothing changed. A place that cannot be looked at is no change either; one that stays so is said once."""
from __future__ import annotations

import asyncio
import logging

from mibo.engine import schedule as sd
from mibo.engine.schedule_tool import HOLDS, SAW_MAX, UNKNOWN
from mibo.shell.answers import looked
from mibo.text.textproc import clip
from mibo.web import fetch, sites

logger = logging.getLogger("agent")

# What code finds ahead of a check: nothing changed, a place that cannot be looked at just now, or work for the model.
SAME, UNREAD, ASK = "same", "unread", "ask"
# [own choice] The model is asked again after this long though nothing changed: a condition it took for one the pages
# alone decide may turn on the date after all, and a check nobody hears from would stay wrong for good.
ASK_AGAIN_S = 7 * 86400
# [own choice] A check that finds nothing out this many times in a row, and for this long, says so. Visualping's health
# notice waits a day for a page checked hourly and a week for one checked daily.
SILENT_CHECKS, SILENT_S = 3, 86400


async def _now(runtime, state, one: dict) -> str | None:
    """The mark of one look made again now; None when it cannot be made."""
    if one["tool"] != "read_page":
        shell = await looked(state.open_shell)
        text = await shell.again(one["tool"], one["args"])
        return None if text is None else sd.mark(text)
    url = one["args"]["url"]
    page = None if sites.held(runtime, url, "signed_out") else await fetch.again(url, one.get("etag", ""))
    if page is None:
        return None
    mark = one["mark"] if page.status == 304 else sd.mark(page.text)
    if mark == one["mark"] and page.etag:
        one["etag"] = page.etag
    return mark


async def look(runtime, state, seen: dict, now: float) -> tuple[str, list | None]:
    """What code finds of what the check before read (SAME, UNREAD or ASK), with the marks it found, None when it did not
    look. A place that fails once is waited for; at the second time the model looks, which has a browser; once it could
    not tell either, it is asked again only when something there changes."""
    if not seen.get("by_code") or now - seen["asked"] >= ASK_AGAIN_S:
        return ASK, None
    marks = await asyncio.gather(*(_now(runtime, state, one) for one in seen["read"]), return_exceptions=True)
    for failed in (mark for mark in marks if isinstance(mark, Exception)):
        logger.warning("[schedule] a check could not look by itself", exc_info=failed)
    marks = [None if isinstance(mark, Exception) else mark for mark in marks]
    before, blind = [one["mark"] for one in seen["read"]], seen.get("blind") or {}
    if marks == before:
        return SAME, marks
    first_miss = not blind and all(mark in (None, was) for mark, was in zip(marks, before))
    return (UNREAD if first_miss or marks == blind.get("marks") else ASK), marks


def unchanged(seen: dict, now: float) -> dict:
    return {**{k: v for k, v in seen.items() if k != "blind"}, "at": now}


def missed(seen: dict, now: float, marks: list | None = None) -> dict:
    """After a check that found nothing out: what the one before found stands."""
    blind = seen.get("blind") or {"since": now, "times": 0}
    return {**seen, "blind": {**blind, "times": blind["times"] + 1, **({"marks": marks} if marks is not None else {})}}


def kept(seen: dict, report: dict | None, words: str, marks: list | None, now: float) -> dict:
    """After a check the model made: `report` is its report_check (schedule_tool._report), `words` what they were told,
    `marks` what code had found ahead of it."""
    told = {"told": {"at": now, "text": clip(words, SAW_MAX)}} if words else {}
    if report is None:
        # Answered in words alone: what it read is no measure, so the model is asked again.
        return {**seen, "by_code": False, **told}
    if report["result"] == UNKNOWN:
        return missed({**(seen if "holds" in seen else {"read": report["read"]} if report["read"] else {}), "asked": now, **told},
                      now, marks)
    return {"at": now, "asked": now, "holds": report["result"] == HOLDS, "saw": report["saw"], "read": report["read"],
            "by_code": report["by_code"], **({"told": seen["told"]} if "told" in seen else {}), **told}


def silent(seen: dict, now: float) -> bool:
    """Whether they are to be told now that the check finds nothing out."""
    blind = seen.get("blind") or {}
    return blind.get("times", 0) >= SILENT_CHECKS and now - blind["since"] >= SILENT_S and not blind.get("said")
