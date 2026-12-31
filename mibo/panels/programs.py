"""Other programs' routes, on Windows: the steps of a task in a program, the questions waiting on them, and Settings'
section in Privacy & security (desk/panel.py's Desk)."""
from __future__ import annotations

import asyncio

from fastapi import Request

from mibo.desk import grants as g
from mibo.desk.panel import PARTS, STEPS_MAX, Desk
from mibo.desk.tool import TASK_MAX
from mibo.engine.showtool import DRAWS, MARKS_MAX, WORDS_MAX
from mibo.panels.page import error_response, own_page
from mibo.see import when
from mibo.system import quiet
from mibo.text import i18n
from mibo.text.langs import normalize
from mibo.web.gate import web

# Characters of a tab's key at most, which is a few numbers [own choice].
TAB_MAX = 200


def _mark(step) -> bool:
    """Whether a mark is formed as the show tool gives it (engine/showtool.py)."""
    def numbers(row, count: int) -> bool:
        return isinstance(row, list) and len(row) == count and all(isinstance(n, (int, float)) and not isinstance(n, bool) for n in row)
    return (isinstance(step, dict) and isinstance(step.get("ref") or 0, int) and (step.get("draw") or DRAWS[0]) in DRAWS
            and len(str(step.get("say") or "")) <= WORDS_MAX and (step.get("box") is None or numbers(step["box"], 4))
            and all(numbers(p, 2) for p in step.get("points") or []) and all(isinstance(ref, int) for ref in step.get("through") or []))


def _tab(payload: dict) -> bool:
    """Whether a page's tab is named as the app gives it: the key of its element, short (desk/panel.py)."""
    return isinstance(payload.get("tab") or "", str) and len(payload.get("tab") or "") <= TAB_MAX


def mount(app, workspace, body) -> None:
    def desk() -> Desk:
        if getattr(app.state, "desk", None) is None:
            app.state.desk = Desk(app, workspace)
        return app.state.desk

    # The window in front, as system/quiet.py's watch follows it: what "the window in front of them" means.
    quiet.on_front(lambda: desk().fronted())

    @app.get("/api/programs")
    async def desk_view():
        return await asyncio.to_thread(desk().view)

    @app.post("/api/programs")
    async def desk_change(request: Request):
        """Settings › Privacy & security: pictures of windows, a kept grant's tier or the grant taken back, the
        person's own never list. The one acting mode is /api/shell's. Only on the computer the app runs on."""
        payload = await body(request)
        state = desk()
        # Turning off and tightening need no more than this computer; loosening needs the app's own page: pictures on,
        # a word unblocked, a higher tier up to the category's, or a grant taken back that held its program below its
        # category's tier.
        if (payload.get("pictures") is True or "unblock" in payload
                or (payload.get("tier") or {}).get("tier") in ("full", "click")
                or state.grants.narrowed(str(payload.get("revoke") or ""))) and not own_page(request):
            return error_response("local_only", 403)
        if isinstance(payload.get("tier"), dict):
            # A tier above the program's category is refused from any page: tiers are lowered, never raised past it.
            if payload["tier"].get("tier") not in g.TIERS or not await asyncio.to_thread(
                    state.grants.set_tier, str(payload["tier"].get("key") or ""), payload["tier"]["tier"]):
                raise ValueError("generic")
            return await asyncio.to_thread(state.view)
        if isinstance(payload.get("block"), str) or isinstance(payload.get("unblock"), str):
            word = payload.get("block") if isinstance(payload.get("block"), str) else payload["unblock"]
            await asyncio.to_thread(state.grants.block, word, "block" in payload)
            return await asyncio.to_thread(state.view)
        if isinstance(payload.get("pictures"), bool):
            await asyncio.to_thread(when.Switch(state.desktop).set, payload["pictures"])
            state.grants.log({"do": "switch", "line": f"pictures turned {'on' if payload['pictures'] else 'off'}"})
        elif isinstance(payload.get("revoke"), str):
            await asyncio.to_thread(state.grants.revoke, payload["revoke"])
        else:
            raise ValueError("generic")
        return await asyncio.to_thread(state.view)

    @app.get("/api/programs/log")
    async def desk_log(n: int = 60):
        rows = await asyncio.to_thread(desk().grants.recent, max(1, min(n, 300)))
        return {"rows": rows[::-1]}

    @app.post("/api/programs/log")
    async def desk_log_clear(request: Request):
        if (await body(request)).get("clear") is not True:
            raise ValueError("generic")
        await asyncio.to_thread(desk().clear_log)
        return {"rows": []}

    @app.post("/api/programs/op")
    async def desk_op(request: Request):
        """One step of the character's task in a program, from the service's loop. Waits for the person's yes."""
        payload = await body(request)
        op, state = payload.get("op"), desk()
        if op == "begin":
            task, program, conversation = payload.get("task"), payload.get("program"), payload.get("conversation")
            also = payload.get("also") or []
            if (not isinstance(task, str) or not task.strip() or len(task) > TASK_MAX or not isinstance(program, str)
                    or len(program) > 80 or not isinstance(conversation, str) or not isinstance(also, list)
                    or len(also) > PARTS - 1 or not all(isinstance(a, str) and 0 < len(a) <= 80 for a in also)):
                raise ValueError("generic")
            lang = normalize(payload.get("lang")) or i18n.lang(workspace.config())
            return await state.begin(task.strip(), " ".join(program.split()), conversation, lang,
                                     str(payload.get("sight") or "")[:120], tuple(" ".join(a.split()) for a in also))
        if op in ("place_open", "place_look"):
            if not (isinstance(payload.get("hwnd") or 0, int) and isinstance(payload.get("program") or "", str)
                    and isinstance(payload.get("most") or 0, int) and isinstance(payload.get("ref") or 0, int)
                    and isinstance(payload.get("from") or 0, int)):
                raise ValueError("generic")
            return await state.place(op, payload)
        if op in ("show", "show_wait"):
            steps = payload.get("steps")
            if op == "show" and not (isinstance(payload.get("hwnd"), int) and isinstance(steps, list) and 0 < len(steps) <= MARKS_MAX
                                     and all(map(_mark, steps)) and _tab(payload)):
                raise ValueError("generic")
            return await state.show(op, payload)
        if op in ("page_front", "page_open", "page_look", "page_act", "window_act"):
            steps = payload.get("steps")
            if not (all(isinstance(payload.get(key) or 0, int) for key in ("hwnd", "most", "ref", "from")) and _tab(payload)
                    and (op != "page_open" or web(str(payload.get("url") or "")))
                    and (not op.endswith("_act") or (isinstance(steps, list) and 0 < len(steps) <= STEPS_MAX and all(
                        isinstance(step, dict) for step in steps)))):
                raise ValueError("generic")
            return await state.place_act(op, payload)
        if op == "heard":
            if not isinstance(payload.get("conversation"), str):
                raise ValueError("generic")
            return state.heard(payload["conversation"], payload.get("last") is True)
        if op == "end":
            await state.end(str(payload.get("status") or "")[:20], str(payload.get("note") or ""))
            return {"status": "ok"}
        if op in ("look", "picture", "act", "batch", "step", "words", "reply", "see_allow", "see_look", "see_act"):
            if op in ("act", "see_act") and not isinstance(payload.get("action"), dict):
                raise ValueError("generic")
            if op == "batch" and not isinstance(payload.get("actions"), list):
                raise ValueError("generic")
            return await state.op(op, payload)
        raise ValueError("generic")

    @app.post("/api/programs/say")
    async def desk_say(request: Request):
        """What the person typed on the pill while the character works in a program (Desk.say): {"text", "pasted"}. Only from
        the app's own page, as it counts as theirs."""
        payload = await body(request)
        text = payload.get("text")
        if not own_page(request):
            return error_response("local_only", 403)
        if not isinstance(text, str) or not text.strip() or len(text) > TASK_MAX:
            raise ValueError("invalid_message")
        return await desk().say(text, payload.get("pasted") or [])

    @app.get("/api/programs/card")
    async def desk_card():
        """The gate's reading of the step waiting for the person's yes, if any (said in the chat as the character's message (safety/cardwait.py); /api/confirm answers it)."""
        return {"card": desk().cards.card}
