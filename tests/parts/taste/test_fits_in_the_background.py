"""The taste model is fitted again in a worker thread (taste.fit): one fit of a home at a time, a change said
while one is under way fitted after it, and nothing written to the home once the app has stopped."""
from __future__ import annotations

import threading

import pytest

from mibo.feed import taste

# Longer than any fit here takes to start or end, short enough for a test.
SOON_S = 5


class Fits:
    """`train` replaced by one that waits to be let go: how many ran, and how many at the same moment."""

    def __init__(self, monkeypatch) -> None:
        self.started, self.go = threading.Semaphore(0), threading.Semaphore(0)
        self.count = self.together = self.most = 0
        self._lock = threading.Lock()
        monkeypatch.setattr(taste, "train", self._train)

    def _train(self, runtime) -> None:
        with self._lock:
            self.count += 1
            self.together += 1
            self.most = max(self.most, self.together)
        self.started.release()
        self.go.acquire(timeout=SOON_S)
        with self._lock:
            self.together -= 1

    def idle(self, runtime) -> bool:
        key = str(runtime)
        return key not in taste._under_way and key not in taste._pending


@pytest.fixture
def fits(monkeypatch):
    return Fits(monkeypatch)


def test_a_change_said_during_a_fit_is_fitted_after_it_and_never_beside_it(tmp_path, fits):
    taste.fit(tmp_path, soon=True)
    assert fits.started.acquire(timeout=SOON_S)
    # Three more changes while the first fit is under way: one more fit covers them all.
    for _ in range(3):
        taste.fit(tmp_path, soon=True)
        asked = taste._pending.get(str(tmp_path))
        if asked:
            asked.join(SOON_S)
    fits.go.release()
    assert fits.started.acquire(timeout=SOON_S)
    fits.go.release()
    taste.settle(tmp_path)
    assert (fits.count, fits.most) == (2, 1) and fits.idle(tmp_path)


def test_a_stop_waits_for_the_fit_under_way_and_drops_the_one_that_waits(tmp_path, fits):
    taste.fit(tmp_path, soon=True)
    assert fits.started.acquire(timeout=SOON_S)
    taste.fit(tmp_path, soon=True)
    stopped = threading.Thread(target=taste.settle, args=(tmp_path,))
    stopped.start()
    stopped.join(0.2)
    assert stopped.is_alive(), "the stop returned while a fit was still writing"
    fits.go.release()
    stopped.join(SOON_S)
    assert not stopped.is_alive() and fits.count == 1 and fits.idle(tmp_path)


def test_a_fit_that_waits_its_minute_is_dropped_at_a_stop(tmp_path, fits):
    taste.fit(tmp_path, soon=True)
    assert fits.started.acquire(timeout=SOON_S)
    fits.go.release()
    taste.settle(tmp_path)
    # Within REFIT_S of the last one, so this one waits.
    taste.fit(tmp_path)
    timer = taste._pending[str(tmp_path)]
    assert timer.interval > 0
    taste.settle(tmp_path)
    timer.join(SOON_S)
    assert fits.count == 1 and fits.idle(tmp_path)
