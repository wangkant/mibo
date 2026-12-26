"""The agents panel: the agents of theirs in the sidebar (engine/agentchats.py), each a kept helper with a chat of its own.

Making, editing, stopping and deleting one is taken only from the app's own page (`own_page`), as the person's own act,
so no tool, model or other page reaches them and nothing more is asked. The page begins one in a chat (`agents/new`);
POST /api/agents makes one as written.
"""
from __future__ import annotations

import time

from fastapi import Request

from mibo.engine import kepthelpers
from mibo.panels.page import error_response, own_page

ERRORS: frozenset[str] = frozenset({"agent_name_required", "agent_name_long", "agent_name_taken",
                                    "agent_task_required", "agent_task_long", "agent_too_many", "agent_gone",
                                    "agent_changed", "agent_look"})


def mount(app, workspace, body) -> None:
    def view() -> dict:
        """The agents, and the lengths the name and the instructions of one take."""
        return {"agents": workspace.list_agents(), "nameMax": kepthelpers.NAME_MAX, "taskMax": kepthelpers.TASK_MAX}

    def gone(ident: str) -> None:
        if kepthelpers.by_id(workspace.helpers_folder(), ident) is None:
            raise ValueError("agent_gone")

    @app.get("/api/agents")
    async def agents():
        return view()

    # The helpers file is written on the event loop, as the turn's own keep_subagent writes it: one write at a time.
    @app.post("/api/agents")
    async def make(request: Request):
        if not own_page(request):
            return error_response("local_only", 403)
        payload = await body(request)
        made = kepthelpers.make(workspace.helpers_folder(), str(payload.get("name") or ""),
                                str(payload.get("task") or ""), payload.get("readsOnly") is True, time.time())
        return {"id": made["id"], **view()}

    @app.post("/api/agents/new")
    async def begin(request: Request):
        if not own_page(request):
            return error_response("local_only", 403)
        await body(request)
        return {"chat": await workspace.new_agent()}

    @app.post("/api/agents/undo")
    async def undo(request: Request):
        if not own_page(request):
            return error_response("local_only", 403)
        payload = await body(request)
        workspace.undo_told(str(payload.get("chat") or ""), payload.get("seq"))
        return view()

    @app.post("/api/agents/edit")
    async def edit(request: Request):
        if not own_page(request):
            return error_response("local_only", 403)
        payload = await body(request)
        # What the form sent changes; what it left out stays.
        given = {key: value for key, value in payload.items() if key in ("name", "task") and isinstance(value, str)}
        if isinstance(payload.get("readsOnly"), bool):
            given["reads_only"] = payload["readsOnly"]
        kepthelpers.change(workspace.helpers_folder(), str(payload.get("id") or ""), **given)
        return view()

    @app.get("/api/agents/looks")
    async def looks(id: str):
        return kepthelpers.looks(workspace.helpers_folder(), id)

    @app.post("/api/agents/look")
    async def look(request: Request):
        if not own_page(request):
            return error_response("local_only", 403)
        payload = await body(request)
        kepthelpers.wear(workspace.helpers_folder(), str(payload.get("id") or ""),
                         **{part: str(payload.get(part) or "") for part in ("kind", "colour", "finish")})
        return view()

    @app.post("/api/agents/delete")
    async def delete(request: Request):
        if not own_page(request):
            return error_response("local_only", 403)
        ident = str((await body(request)).get("id") or "")
        gone(ident)
        # Its chat first, as a chat is deleted (workspace.delete_chat): an agent left without one gets a new one.
        chat = next((agent["chat"] for agent in view()["agents"] if agent["id"] == ident), "")
        if chat:
            await workspace.delete_chat({"id": chat})
        kepthelpers.drop(workspace.helpers_folder(), ident)
        workspace.agent_runs.pop(ident, None)
        return view()

    @app.post("/api/agents/stop")
    async def stop(request: Request):
        if not own_page(request):
            return error_response("local_only", 403)
        payload = await body(request)
        return {"stopped": await workspace.stop_assignment(str(payload.get("id") or ""),
                                                           str(payload.get("runId") or ""))}

    @app.post("/api/agents/chat")
    async def chat(request: Request):
        ident = str((await body(request)).get("id") or "")
        gone(ident)
        return {"chat": await workspace.agent_chat(ident)}
