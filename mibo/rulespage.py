"""Settings' table of the person's permission rules (rules.py), after Claude Code's /permissions list
(code.claude.com/docs/en/permissions) and Windows' per-agent file access page
(support.microsoft.com/en-us/windows/ai/ai-features/experimental-agentic-features).

A change that lets the character do more is taken only from the app window's own page, as the acting mode is; one
that lets it do less needs only this computer. For a folder that is what the gate says of it before and after
(Grants.decision), the folder named by its real path. A folder row is checked as a grant is (Places.grantable). A
program is always allowed only by changing a row of that program, never by adding one [own choice].
"""
from __future__ import annotations

import asyncio
import ipaddress
import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse

from .rules import DECISIONS, Rules, fold

# The longest key the page sends: a path, a site or a word.
KEY_MAX = 400
WORD_MAX = 60
# The kinds the page adds; connector rows come from the Connectors page, sentences from the chat.
ADDED = ("folder", "site", "program")


def _rank(decision: str) -> int:
    """How much a decision lets the character do: Never allow, Ask every time, no row (the gate's own default),
    Always allow."""
    return {"deny": 0, "ask": 1, "": 2, "allow": 3}[decision]


def _site(text: str) -> str:
    """A site as the rows name it (web/gate.site_of), or "" for text that names none."""
    from .web.gate import site_of
    url = text.strip() if "://" in text else f"https://{text.strip()}"
    host = urlsplit(url).hostname or ""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if "." not in host.strip("."):
            return ""
    return site_of(url) if host else ""


class Page:
    """The table as the page shows it and changes it, over the shell's grants (folders, programs run as commands)."""

    def __init__(self, home: Path):
        from .shell.grants import Grants
        self.desktop = Path(home) / "runtime" / "desktop"
        self.grants = Grants(self.desktop, Path(home))
        self.table = Rules(self.desktop)

    def own(self) -> set[str]:
        from .shell.grants import own_folders
        return {fold(p) for p in own_folders()}

    def rows(self) -> list[dict]:
        """Every row, folders first with the person's own as default rows where no row names them."""
        from .shell.grants import own_folders
        rows = self.table.rows()
        named = {fold(row["key"]) for row in rows if row["kind"] == "folder"}
        own = self.own()
        shown = [{**row, "own": fold(row["key"]) in own} if row["kind"] == "folder" else row for row in rows]
        defaults = [{"id": None, "kind": "folder", "key": place, "decision": "allow", "access": "change", "own": True,
                     "by": "default"} for place in own_folders() if fold(place) not in named]
        order = {kind: i for i, kind in enumerate(("folder", "program", "site", "connector", "said"))}
        return sorted(defaults + shown, key=lambda row: order[row["kind"]])

    def _opens(self, key: str, row: dict | None) -> bool:
        """Whether the folder `key` may be viewed or changed with fewer questions once its row is `row` (None: no
        row) than now, by what the gate says of it with every row above and the person's own folders counted."""
        from .shell.grants import norm
        now = self.table.rows("folder")
        then = [r for r in now if norm(r["key"]) != norm(key)] + ([row] if row else [])
        before, after = self.grants._folders(now), self.grants._folders(then)
        return any(_rank(self.grants.decision(norm(key), write, after)) > _rank(
            self.grants.decision(norm(key), write, before)) for write in (False, True))

    def _put(self, row: dict, own_page: bool, before: str) -> str:
        """Keeps `row` in place of a row that said `before`; the error, or ""."""
        if row["decision"] not in DECISIONS:
            return "rules_invalid"
        kind = row["kind"]
        wider = self._opens(row["key"], row) if kind == "folder" else _rank(row["decision"]) > _rank(before)
        if wider and not own_page:
            return "local_only"
        if kind == "folder":
            why = self.grants.set_folder(row["key"], row["decision"], row.get("access") == "read")
            return f"folder_{why}" if why else ""
        if kind == "program" and row["decision"] == "allow" and row.get("match") == "name":
            return "program_allow"
        if kind == "connector" and row["decision"] == "allow" and not (row.get("tool") and row.get("fp")):
            return "rules_invalid"
        if kind == "said" and row["decision"] != "allow":
            return "rules_invalid"
        self.table.put({k: v for k, v in row.items() if k not in ("id", "at", "own")} | {"by": "settings"})
        return ""

    def add(self, payload: dict, own_page: bool) -> str:
        kind, key, decision = payload.get("kind"), payload.get("key"), payload.get("decision")
        if kind not in ADDED or not isinstance(key, str) or not key.strip() or len(key) > KEY_MAX:
            return "rules_invalid"
        key = os.path.expandvars(key.strip().strip('"'))
        row: dict = {"kind": kind, "decision": decision}
        if kind == "folder":
            # As Grants.set_folder keeps it: a folder named through a link is the folder itself.
            row.update(key=os.path.realpath(os.path.abspath(key)),
                       **({"access": "read" if payload.get("access") == "read" else "change"}
                          if decision == "allow" else {}))
        elif kind == "site":
            row["key"] = _site(key)
            if not row["key"]:
                return "site_invalid"
        elif decision == "allow":
            return "program_allow"
        elif os.path.isabs(key) and key.lower().endswith(".exe"):
            from .shell.grants import norm
            row.update(key=norm(key), match="path", shown=os.path.basename(key))
        elif len(key) <= WORD_MAX and not any(c in key for c in "\\/"):
            row.update(key=" ".join(key.split()), match="name")
        else:
            return "program_invalid"
        same = next((r for r in self.table.rows(kind) if _same(r, row)), None)
        return self._put(row, own_page, same["decision"] if same else "")

    def change(self, payload: dict, own_page: bool) -> str:
        """{id, decision[, access]} for a row, or {kind: "folder", key, decision[, access]} for an own folder's
        default row."""
        decision = payload.get("decision")
        access = ("read" if payload.get("access") == "read" else "change") if decision == "allow" else ""
        if payload.get("id") is None:
            if payload.get("kind") != "folder" or not isinstance(payload.get("key"), str) or (
                    fold(payload["key"]) not in self.own()):
                return "rules_invalid"
            row = {"kind": "folder", "key": payload["key"], "decision": decision}
            return self._put(row | ({"access": access} if access else {}), own_page, "allow")
        row = next((r for r in self.table.rows() if r["id"] == payload["id"]), None)
        if row is None:
            return "rules_gone"
        new = {k: v for k, v in row.items() if k != "access"} | {"decision": decision} | (
            {"access": access} if row["kind"] == "folder" and access else {})
        return self._put(new, own_page, row["decision"])

    def remove(self, ident, own_page: bool) -> str:
        row = next((r for r in self.table.rows() if r["id"] == ident), None)
        if row is None:
            return "rules_gone"
        wider = self._opens(row["key"], None) if row["kind"] == "folder" else _rank("") > _rank(row["decision"])
        if wider and not own_page:
            return "local_only"
        self.table.drop(lambda r: r["id"] == ident)
        return ""


def _same(a: dict, b: dict) -> bool:
    if a["kind"] != b["kind"] or a.get("match", "") != b.get("match", ""):
        return False
    if a["kind"] == "folder" or a.get("match") == "path":
        return fold(a["key"]) == fold(b["key"]) and not a.get("within")
    return a["key"].lower() == b["key"].lower()


def mount(app, workspace, body) -> None:
    from .panels.runtime import WINDOW_HEADER
    page: list[Page] = []

    def table() -> Page:
        if not page:
            page.append(Page(Path(workspace.home)))
        return page[0]

    def own_page(request: Request) -> bool:
        """The app window's own page on this computer, the only place a rule that lets the character do more comes
        from; with no window (a page in a browser on this computer), the page there."""
        window = getattr(app.state, "window", None)
        return window is None or window.is_own_page(request.headers.get(WINDOW_HEADER, ""))

    @app.get("/api/guardset")
    async def guardset_view():
        """The guardrail set the person's models give and why (acting.guardrails), for Settings."""
        from . import acting
        return await asyncio.to_thread(acting.guardrails, workspace)

    @app.post("/api/guardset")
    async def guardset_change(request: Request):
        """{"choice": "model" | "full"} -> the view. The full set for every model is taken from this computer; back
        to "by model" lets the character do more, so only the app's own page gives it, as a rule that allows."""
        from . import acting, guards
        choice = (await body(request)).get("choice")
        if choice not in guards.CHOICES:
            return JSONResponse({"error": "generic"}, status_code=400)
        now = await asyncio.to_thread(acting.guardrails, workspace)
        if choice == guards.BY_MODEL and now["choice"] != guards.BY_MODEL and not own_page(request):
            return JSONResponse({"error": "local_only"}, status_code=403)
        await asyncio.to_thread(acting.choose_guardrails, workspace, choice)
        return await asyncio.to_thread(acting.guardrails, workspace)

    @app.get("/api/rules")
    async def rules_view():
        return {"rows": await asyncio.to_thread(table().rows)}

    @app.post("/api/rules")
    async def rules_change(request: Request):
        """{"add": {kind, key, decision[, access]}}, {"change": {...}} or {"remove": id} -> {"rows"}."""
        payload = await body(request)
        mine = own_page(request)
        if isinstance(payload.get("add"), dict):
            error = await asyncio.to_thread(table().add, payload["add"], mine)
        elif isinstance(payload.get("change"), dict):
            error = await asyncio.to_thread(table().change, payload["change"], mine)
        elif type(payload.get("remove")) is int:
            error = await asyncio.to_thread(table().remove, payload["remove"], mine)
        else:
            error = "rules_invalid"
        if error:
            status = 403 if error == "local_only" else 404 if error == "rules_gone" else 400
            return JSONResponse({"error": error}, status_code=status)
        return {"rows": await asyncio.to_thread(table().rows)}
