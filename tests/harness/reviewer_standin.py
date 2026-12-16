"""A stand-in for the reviewer's reading (review.review) that answers by its own rule, whatever policy the set under way
sends: code's floor (review.precheck) runs first, as in the real one, and each action it is given is kept, facts and
all, for a test to read."""
from __future__ import annotations

from mibo.safety import review


class Reviewer:
    """Answers `decision` ("go", "ask" or "refuse") with `costly` to every act code's floor leaves to it; `read` holds
    the actions it was given."""

    def __init__(self, decision: str = "go", costly: str = ""):
        self.decision, self.costly = decision, costly
        self.read: list[dict] = []

    async def __call__(self, request, action: dict, *, ask=None, lang: str = "en", now=None, rules=(), kept=()):
        stopped = review.precheck(request, action, lang, now, kept)
        if stopped is not None:
            return stopped
        self.read.append(action)
        return review.Verdict(self.decision, "The stand-in's reading.", "review", does="the step",
                              costly=self.costly, complete=True)


def standing_in(monkeypatch, decision: str = "go", costly: str = "") -> Reviewer:
    """The stand-in in review.review's place for the test."""
    reviewer = Reviewer(decision, costly)
    monkeypatch.setattr(review, "review", reviewer)
    return reviewer
