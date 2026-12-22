"""What the page asks for itself while operate.Hands acts, put to the person on cards as Playwright's file
chooser, download and dialog events are handled: its alert closed and its words kept, its own confirm or prompt
answered Cancel and done again with OK on their yes, a file it wants given on their yes, a file it saves kept on
their yes. A mixin of operate.Hands: its state is set in Hands.__init__."""
from __future__ import annotations

import asyncio
import contextlib
import secrets
from pathlib import Path

from mibo import guards
from mibo.text.pagewords import clip, quote
from mibo.web import gate
from mibo.web.opoutside import HEAR_S, costly_read
from mibo.web.opsaid import SAID


def file_size(n: int) -> str:
    return f"{n} B" if n < 1024 else f"{n / 1024:.0f} KB" if n < 1024 ** 2 else f"{n / 1024 ** 2:.1f} MB"


class PageAsks:
    """What the page asks for itself, for operate.Hands."""

    async def _dialog(self, params: dict) -> None:
        """A page's own alert, confirm, prompt or leave-page question, answered at once: an alert closed, its words
        kept for the next line; OK for one that belongs to the press the person confirmed (`_belongs`), or that they
        said yes to on its card (`_again`); Cancel for any other, kept for its card when a step opened it (act)."""
        kind = str(params.get("type") or "")
        words = clip(" ".join(str(params.get("message") or "").split()), 200)
        press = self._pressing
        again = self._again == (kind, words)
        ok = kind == "alert" or again or (press is not None and await self._belongs(press, words, params))
        # In the lean set a step's own dialog is answered OK as part of the step, and its words join the press's one
        # reading of what the step sends (guards web.dialog); only for a press watched, else nothing it sends is
        # held for that reading. In read only it is Cancel as ever.
        watched = self._watching is not None or self._choice is not None
        joins = (not ok and self._acting and press is None and watched and self.mode() == "auto" and guards.settle(
            guards.Finding("web.dialog", {"text": words or kind}), self._facts) is None)
        ok = ok or joins
        await self.tab.cdp("Page.handleJavaScriptDialog", {"accept": ok, **(
            {"promptText": str(params.get("defaultPrompt") or "")} if kind == "prompt" and ok else {})})
        said = quote(words) if words else "nothing"
        if self._noting:
            self._dialogs.append(f"{kind} {said}")
        if kind == "alert":
            self._told.append(f"[alert] the page said {said}; it was closed")
        elif again:
            return
        elif joins:
            self._told.append(f"[dialog] the page asked {said}; answered OK as part of the step, and what the step "
                              f"sends goes to the review with its words")
        elif ok:
            self._told.append(f"[dialog] the page asked {said}; answered OK, as part of the press the person confirmed")
        elif self._acting and press is None:
            self._asked = {"type": kind, "words": words, "kind": "dialog"}
        elif press:
            self._told.append(f"[dialog] the page asked {said} as the press went out, and nothing read it as part of "
                              f"what the person confirmed; answered Cancel, so the press may not have taken effect: "
                              f"tell them what the page asked, for them to answer it")
        else:
            self._told.append(f"[dialog] the page asked {said} by itself; answered Cancel")

    async def _belongs(self, press: dict, words: str, params: dict) -> bool:
        """Whether the page's dialog after a confirmed press is that press's own: only when the reviewer read it whole
        and passed it, or read in it the very cost the person confirmed; anything else is answered Cancel."""
        if not words:
            return True
        decision, _, read = await self._decided("dialog", gate.site_of(str(params.get("url") or "")),
                                                {"text": words, "page_says": words})
        if read.get("by") != "review" or not read.get("complete"):
            return False
        return decision == "go" or (decision == "ask" and bool(read["costly"]) and read["costly"] == press["kind"])

    async def _card(self, kind: str, button: str, to: str, text: str, why: str, review: dict | None = None,
                    **more) -> dict | None:
        """Asks the person about what the page asks for itself: {"turned"}, {"yes", "passed"}, {"down"} by rule or the
        reviewer, else their answer; an earlier answer is reused, but a yes to a costly act is spent on one try."""
        url = await self._url()
        card = {"id": secrets.token_urlsafe(8), "kind": kind, "site": gate.site_of(url), "url": url, "button": button,
                "to": to, "text": text, "label": "", "why": why, "skippable": False, **more}
        card["act"] = act = ("card", kind, card["site"], button, text)
        never = self._never(card["site"])
        if never:
            return {"turned": never}
        kept, again = self._answer_to(act)
        if kept is not None and kept.get("yes") and kept.get("costly"):
            # A yes typed for this costly act after its turn ended (Operating.keep): spent on this one try, when the
            # page asks it of the same thing ("Are you sure?" is asked of every row).
            late = self.kept.pop(act)
            if late.get("shown") == card.get("shown") or "shown" not in late:
                return late
            kept, again = None, True
        if kept is not None:
            return kept
        if review is not None:
            decision, passed, read = await self._decided(kind, card["site"], review)
            costly_read(card, read)
            if decision == "read":
                return {"turned": "the person set the browser to read only, so nothing the page asks is answered OK"}
            if decision == "down":
                return {"down": passed}
            if decision == "turned" or (decision == "go" and not again):
                self.kept[act] = {"yes": True, "passed": passed} if decision == "go" else {"turned": passed}
                return self.kept[act]
        try:
            card["picture"] = await asyncio.wait_for(self.page.screenshot(), 3)
        except Exception:
            card["picture"] = ""
        answer = await self.ask(card)
        if answer is not None and not answer.get("waiting") and not (answer.get("yes")
                                                                     and card["kind"] in guards.costly()):
            self.kept[act] = {**answer, "step": self._step}
        return answer

    async def _answered(self, action: dict, result: dict) -> dict:
        """The step opened the page's own confirm, prompt or leave-page question, answered Cancel: on a card now,
        and on the person's yes the step is done again with it answered OK."""
        asked, self._asked = self._asked, None
        said = quote(asked["words"]) if asked["words"] else "whether to leave the page"
        text = asked["words"] or (SAID[self.lang]["leave"] if asked["type"] == "beforeunload" else "")
        pressed = {}
        if "id" in action:
            with contextlib.suppress(Exception):
                pressed = await self.page.facts(int(action["id"]))
        # The page's own question is what the person answers, so it stays in sight (asked.question).
        answer = await self._card(asked["kind"], "", "", text, f"the page's own {asked['type']}",
                                  review={"text": text, "page_says": asked["words"]}, sends=bool(asked["words"]),
                                  shown=[await self._url(), str(pressed.get("row") or "")])
        if answer and answer.get("turned"):
            return {**result, "status": "declined", "kind": asked["kind"],
                    "line": f"{result.get('line', '')}\n[declined] the page asked {said}; it was answered Cancel. "
                            f"{answer['turned']}".strip()}
        if answer and answer.get("down"):
            return {**result, "status": "review_down", "kind": asked["kind"],
                    "line": f"{result.get('line', '')}\n[not done] the page asked {said}; it was answered Cancel. "
                            f"{answer['down']}".strip()}
        if answer and answer.get("waiting"):
            return {**result, "status": "waiting", "kind": asked["kind"], "result": answer["waiting"],
                    "line": f"{result.get('line', '')}\n[waiting] the page asked {said}; it was answered Cancel "
                            f"for now, and the card waits for the person's answer".strip()}
        if not (answer and answer.get("yes")):
            return {**result, "status": "declined", "kind": asked["kind"],
                    "line": f"{result.get('line', '')}\n[declined] the page asked {said}; the person "
                            f"{'said no' if answer else 'did not answer'}, so it was answered Cancel".strip()}
        self._again = (asked["type"], asked["words"])
        if asked["type"] != "beforeunload":
            # What the step now sends is not held (opoutside.Outside), so no later gate tells of it.
            self.acted()
        try:
            again = await self._act(action)
        finally:
            self._again = None
        self.confirmed = True
        return {**again, "kind": asked["kind"], "outside": True,
                "line": f"[dialog] the page asked {said}; "
                        f"{answer.get('passed') or 'the person said yes on a card'}, so the step was done again "
                        f"and it was answered OK\n{again.get('line', '')}"}

    async def _upload(self, action: dict) -> dict:
        """The step opened the page's file chooser (caught, never shown): a card names the file the person named
        (`file`, which surface.act checks was named this turn) or lets them choose one, and on their yes it goes into
        the page's file field. Nothing is chosen without that yes."""
        chooser, self._file = self._file, None
        if self.mode() == "read":
            return {"status": "failed", "kind": "upload", "line": "[read-only] the page asked for a file; the person "
                                                                  "set the browser to read only, so none was given"}
        ident, many = chooser["backendNodeId"], chooser.get("mode") == "selectMultiple"
        named = str(action.get("file") or "")
        files = [named] if named and Path(named).is_file() else []
        field = clip(self.page.last.get(ident, ("", ""))[1] or str((await self.page.facts(ident)).get("label") or ""), 40)
        # Only a file their own words name goes to the reviewer; one a tool found, and choosing one, are theirs on
        # the card (design 3.1).
        theirs = bool(files) and Path(named).name.casefold() in self.said().casefold()
        answer = await self._card("upload", field, "、".join(Path(f).name for f in files), "\n".join(files),
                                  "the page asks for a file", many=many,
                                  review={"target": files, "page_says": field} if theirs else None)
        named = f" for {quote(field)}" if field else ""
        if answer and answer.get("turned"):
            return {"status": "declined", "kind": "upload",
                    "line": f"[declined] the page asked for a file{named}; nothing was chosen. {answer['turned']}"}
        if answer and answer.get("down"):
            return {"status": "review_down", "kind": "upload",
                    "line": f"[not done] the page asked for a file{named}; nothing was chosen. {answer['down']}"}
        if answer and answer.get("waiting"):
            return {"status": "waiting", "kind": "upload", "result": answer["waiting"],
                    "line": f"[waiting] the page asked for a file{named}; the card waits for the person's answer"}
        files = list(answer.get("files") or files) if answer and answer.get("yes") else []
        if not files:
            return {"status": "declined", "kind": "upload",
                    "line": f"[declined] the page asked for a file{named}; the person "
                            f"{'did not answer' if answer is None else 'gave none'}, so nothing was chosen"}
        files = files if many else files[:1]
        before = await self._seen(None)
        self.acted()
        await self.page.cdp("DOM.setFileInputFiles", files=files, backendNodeId=ident)
        await asyncio.sleep(HEAR_S)
        self.confirmed = True
        gave = ", ".join(f"{Path(f).name} ({file_size(Path(f).stat().st_size)})" for f in files)
        return {"status": "ok", "kind": "upload", "outside": True,
                "line": f"[ok] gave {gave} to the page's file field{named}: "
                        f"{answer.get('passed') or 'the person chose it on a card'}"
                        + await self._changed(None, before, "[ok]")}

    async def _saved(self) -> str:
        """Each file the page began to save since the last look (the pane holds it meanwhile). In the full set a card
        for it: saved to the download folder on the person's yes, dropped on no. In the lean set saved, with the mark
        the browser gives a file from the web, which crossing.downloaded reads before anything runs or opens it
        (guards web.download); the person's Never allow row for the site drops it in both, and their Ask every time
        asks in both. The run goes on either way."""
        lines = []
        for want in self.downloads():
            name = Path(want["path"]).name
            size = f" ({file_size(want['bytes'])})" if want["bytes"] else ""
            site = gate.site_of(await self._url())
            # The person's Ask every time for the site holds in both sets (safety/rules.py).
            if self.allowed.decision(site) != "ask" and guards.settle(guards.Finding("web.download"), {}) is None:
                never = self._never(site)
                await asyncio.to_thread(want["answer"], not never)
                self.confirmed = self.confirmed or not never
                lines.append(f"[declined] the page wanted to save {name}{size}; {never}" if never else
                             f"[download] {name}{size}: saved as {want['path']}, with the browser's mark of a file "
                             f"from the web, so it is never run or opened for them")
                continue
            answer = await self._card("download", "", name + size, want["path"], "the page saves a file to this computer")
            yes = bool(answer and answer.get("yes"))
            await asyncio.to_thread(want["answer"], yes)
            self.confirmed = self.confirmed or yes
            if answer and answer.get("waiting"):
                # Dropped with the call: a later yes goes to the same file saved again.
                self._turned = {"status": "waiting", "kind": "download", "result": answer["waiting"]}
                lines.append(f"[waiting] the page wanted to save {name}{size}; the person has not answered yet, so it "
                             f"was not saved. On their yes, start the download again")
                continue
            lines.append(f"[download] {name}{size}: the person said yes on a card; it is saved as {want['path']}"
                         if yes else f"[declined] the page wanted to save {name}{size}; {answer['turned']}"
                         if answer and answer.get("turned") else
                         f"[declined] the page wanted to save {name}{size}; the person "
                         f"{'said no' if answer else 'did not answer'}, so nothing was saved")
        return "\n".join(lines)

    async def _page_said(self) -> str:
        """What the page said and saved by itself since the last step: its alerts and other dialogs, how its own
        navigations' cards were answered, and a card for each download."""
        navs, self._navs = self._navs, []
        for task, _ in navs:
            await task
        told, self._told = self._told, []
        return "\n".join(x for x in [*told, await self._saved()] if x)
