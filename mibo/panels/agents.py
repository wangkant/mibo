"""The agents panel: the agents of theirs in the sidebar (engine/agentchats.py), each a kept helper with a chat of its own.

`GET /api/agents` lists them with the lengths the form takes. `POST /api/agents` makes one, `POST /api/agents/edit` renames it,
gives it other instructions or switches it to reading only, and `POST /api/agents/delete` deletes it with its chat:
each is the person's own act on the app's own page, as an answer to a question is (safety/cardwait.py), so no tool, model or
other page reaches them and nothing more is asked. `POST /api/agents/chat` opens an agent's chat, made the first time.
"""
from __future__ import annotations

import time

from fastapi import Request

from mibo.engine import kepthelpers
from mibo.ownpage import own_page
from mibo.welcome import error_response

ERRORS: frozenset[str] = frozenset({"agent_name_required", "agent_name_long", "agent_name_taken",
                                    "agent_task_required", "agent_task_long", "agent_too_many", "agent_gone"})


def mount(app, workspace, body) -> None:
    def view() -> dict:
        """The agents, and the lengths the form's fields take."""
        return {"agents": workspace.list_agents(),
                "nameMax": kepthelpers.NAME_MAX, "taskMax": kepthelpers.TASK_MAX}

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
