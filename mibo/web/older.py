"""The web's behaviours of the full set alone, reached through guards.older("web"): in the lean set each hook returns
None at the same point, so a boolean hook reads as "no" and a step goes on as the lean set has it."""
from __future__ import annotations

from urllib.parse import urlsplit

from mibo import guards


class Older:
    """One method a behaviour."""

    async def new_site(self, hands, site: str, url: str) -> dict | None:
        """A `go` to a site the run has not been on and the person did not name is the reviewer's first, then a card
        (opsteps._go_read). The lean set lets it open: going only reads."""
        guards.mark("web.leave", "asked")
        return await hands._go_read(site, url)

    def leaves(self) -> bool:
        """The page's own navigation to a site that is not the run's is held for the reviewer or a card."""
        return True

    def asks_only(self, request: dict) -> bool:
        """A GraphQL body that only asks goes by rule, with no reading (opcarry.asks_only)."""
        from mibo.safety.opcarry import asks_only
        return asks_only(request)

    def says_delete(self, request: dict) -> bool:
        """A delete verb in a request's path or its body's action field makes it a DELETE (opcarry.DELETE_VERB)."""
        from mibo.safety.opcarry import says_delete
        return says_delete(request)

    def one_by_one(self) -> bool:
        """Each request a press holds is read and asked on its own; the lean set reads a press's requests once."""
        return True

    async def cancelled(self, hands, card: dict, params: dict, carried: list[dict], top: bool,
                        what: tuple[str, str]) -> dict | None:
        """A held request the review did not pass, of the page's own site and carrying nothing of theirs, is dropped
        with no question; what the model's own press or choice sends is then not done, unless word lists show it was
        the site's statistics (opcarry.statistics). None when it is asked instead: the person's words name the press
        and its site, or it carries what was theirs."""
        request = params.get("request") or {}
        pressed = next((c for c in carried if c.get("watch") or c.get("choice")), None)
        if not _cancels(hands, card, request, top) or (pressed and hands._asked_for(pressed)):
            return None
        await hands._drop(params, top)
        path = urlsplit(str(request.get("url") or "")).path
        if pressed and not _statistics(hands, request, carried):
            return {"status": "not_done", "kind": card["kind"],
                    "line": f"[not done] {what[1]}, and the review did not pass it, so nothing was sent to "
                            f"{path} and the change did not take effect; tell them it was not done"}
        return {"status": "ok", "kind": card["kind"],
                "line": f"[not sent] the review did not pass the page's request to {path}, so it was not sent"}

    def no_double(self) -> bool:
        """A double click on a control with an effect outside is refused: it would press it twice."""
        return True

    def judge(self, ask):
        """The page judge's model call for a page whose structure cannot tell what it asks (pagejudge.judge); in the
        lean set the main model reads the page itself."""
        return ask

    def sticky(self, store, conversation: str, read: dict) -> bool:
        """Outside material read once marks the whole conversation for composed addresses (given.Given.steered, and
        crossing.EARLIER in the turn's record); in the lean set the turn's material of any kind counts
        (given.opens)."""
        from mibo.safety.crossing import EARLIER
        return store.steered(conversation) or bool(read.get(EARLIER))


def _cancels(hands, card: dict, request: dict, top: bool) -> bool:
    """A held request the review did not pass that is cancelled with no question: the page's own request to its own
    site, from a press or a choice that is not a costly kind, carrying nothing typed in the run (the person's words
    for the site too) and no identity number. Cancelled, a site's statistics cost nothing and a real act does not
    happen."""
    from mibo.safety.opcarry import bears, leaves_of, measuring, texts_of
    from mibo.web import gate
    url = str(request.get("url") or "")
    texts = texts_of(request)
    return (not top and card["kind"] not in guards.costly() and card["kind"] != "leave"
            and (gate.site_of(url) == gate.site_of(hands._address) or measuring(url))
            and not any(bears(texts, t["text"]) for t in hands.typed)
            and not gate.hands_over("\n".join(leaves_of(request)[2])))


def _statistics(hands, request: dict, carried: list[dict]) -> bool:
    """A cancelled request that was the site's statistics, by opcarry.statistics: none of what the person said,
    typed or chose in the run in it."""
    from mibo.safety.crossing import own_words
    from mibo.safety.opcarry import leaves_of, statistics
    said = hands.said()
    own = [t["text"] for t in hands.typed] + [str(c.get("text") or "") for c in carried] + [
        v for v in leaves_of(request)[2] if own_words(v, said)]
    return statistics(request, own)
