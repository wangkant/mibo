"""Places that may not answer: a network folder or a disk that is gone holds whoever asks about it, off Windows for good.
What looks at places says at which it is (`at`), so that a long look is told from a silent one."""
from __future__ import annotations

import asyncio
import contextvars
import threading
import time
from collections.abc import Callable, Hashable, Iterable
from concurrent.futures import Future
from dataclasses import dataclass

# How long one place a step names may take to answer before the step is given up [own choice].
LOOK_S = 60
# How long one place that is only a rule's may take before what it last was is taken [own choice].
RULE_S = 2.0


@dataclass
class _Look:
    since: float
    place: str = ""


_LOOK: contextvars.ContextVar[_Look | None] = contextvars.ContextVar("look", default=None)


class Unanswered(Exception):
    """A place that did not answer for `seconds`; `place` is "" when which one is not known."""

    def __init__(self, place: str, seconds: float):
        super().__init__(place, seconds)
        self.place, self.seconds = place, seconds

    def told(self) -> str:
        return (f"{self.place or 'a place it names'} has not answered for {self.seconds:.0f} seconds, as a network folder or a "
                "disk that is gone does not, so nothing was done. Go on without it and tell them; the rest of this computer "
                "can be used.")


def at(place: str = "") -> None:
    """The look under way (`looked`) is at `place` now, and whatever it asked before has answered."""
    look = _LOOK.get()
    if look is not None:
        look.since, look.place = time.monotonic(), place


async def looked(work: Callable, *args, within: float | None = None):
    """`work` on a thread of its own, given up once one place has not answered for LOOK_S (or `within`). The thread is then
    left behind, which asyncio's own few must not be."""
    answer: Future = Future()
    answer.set_running_or_notify_cancel()
    here, look, most = contextvars.copy_context(), _Look(time.monotonic()), LOOK_S if within is None else within
    here.run(_LOOK.set, look)

    def run() -> None:
        try:
            answer.set_result(here.run(work, *args))
        except Exception as e:
            answer.set_exception(e)

    threading.Thread(target=run, daemon=True).start()
    waited = asyncio.wrap_future(answer)
    while not waited.done():
        left = look.since + most - time.monotonic()
        if left <= 0:
            waited.cancel()
            raise Unanswered(look.place, most)
        await asyncio.wait({waited}, timeout=left)
    return waited.result()


class _Asking(threading.Thread):
    """`work` of each of `items` in turn, until it is left behind."""

    def __init__(self, work: Callable, items: list):
        super().__init__(daemon=True)
        self.work, self.items, self.got, self.left = work, items, {}, False
        self.context = contextvars.copy_context()

    def run(self) -> None:
        for item in self.items:
            self.got[item] = self.context.run(self.work, item)
            if self.left:
                return


# The threads held by a place, by what they were asking, and what each place last answered.
_HELD: dict[Hashable, _Asking] = {}
_LAST: dict[Hashable, object] = {}


def hangs(item: Hashable) -> bool:
    """`item` did not answer when it was last asked about (`answered`), and still has not."""
    return item in _HELD and _HELD[item].is_alive()


def answered(work: Callable, items: Iterable[Hashable]) -> dict:
    """`work` of each of `items`, looked up now. One that does not answer within RULE_S is what it last was, or left out,
    and is not asked again while that look still hangs."""
    items = list(dict.fromkeys(items))
    todo = [item for item in items if not hangs(item)]
    got: dict = {}
    while todo:
        asking = _Asking(work, todo)
        asking.start()
        count = -1
        while asking.is_alive() and len(asking.got) > count:
            count = len(asking.got)
            asking.join(RULE_S)
            at()
        asking.left = True
        new = dict(asking.got)
        got |= new
        rest = [item for item in todo if item not in new]
        if rest:
            _HELD[rest[0]] = asking
        todo = rest[1:]
    _LAST.update(got)
    return {item: _LAST[item] for item in items if item in _LAST}
