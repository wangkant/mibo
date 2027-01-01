"""Settings › Connectors, the connector market, the asking cards for MCP servers, and the service's tool calls.
The servers run in the page's process, started and stopped with it (connectors/mcp_hub.py). Allowing a local program to
start (the press that adds it here is that), allowing a tool and signing in to a remote server each take a press on the app's own page. A server's values go to the
system's credential store, never to a file. /signin/mcp sits outside /api/, a navigation carrying no token, and admits
this computer alone."""
from __future__ import annotations

import asyncio
import html
from urllib.parse import parse_qs, urlsplit

from fastapi import Request
from fastapi.responses import HTMLResponse

from mibo.connectors import mcp_market, runtimes
from mibo.connectors import mcp_tools as mt
from mibo.connectors.mcp_hub import SIGNIN_S, Hub
from mibo.panels.page import error_response, own_page
from mibo.panels.signin import admitted, result_page
from mibo.safety.rules import wider
from mibo.skills import market as skill_market
from mibo.skills import store as skills
from mibo.store import secretstore
from mibo.text import i18n
from mibo.text.langs import normalize

# Where a consent page sends the browser back.
CALLBACK_PATH = "/signin/mcp"
# Where it sends it back to a fixed callback port: Claude Code's pre-registered redirect URI,
# http://localhost:PORT/callback (code.claude.com/docs/en/mcp, "Use pre-configured OAuth credentials").
FIXED_PATH = "/callback"
# Bytes of the browser's request read on that port. [own choice]
REQUEST_MOST = 16384
# How a sign-in can end that the page the browser shows then names (connectors.signin.<code>); "failed" otherwise.
SIGNIN_SAID = ("denied", "link_invalid")

# Error codes this panel raises as ValueError, which the page may show.
ERRORS: frozenset[str] = frozenset({
    "tools_bad_snippet", "tools_bad_name", "tools_bad_url", "tools_name_taken", "tools_too_many",
    "tools_unknown_server", "tools_unknown_tool", "tools_write_failed", "tools_file_damaged", "tools_required",
    "tools_port_taken", "tools_bad_port",
    "market_gone", "market_search_failed", "market_sync_failed",
})
MAX_TEXT = 200_000


def return_page(lang: str, error: str) -> str:
    """What the browser shows once the consent page sent it back, in `lang`, a code of the interface's languages."""
    def say(key: str) -> str:
        return html.escape(i18n.t(f"connectors.signin.{key}", lang))

    text = say((error if error in SIGNIN_SAID else "failed") if error else "ok")
    return result_page(lang, say("title_failed" if error else "title_ok"), f"<p>{text}</p>", bool(error))


def mount(app, workspace, body) -> None:
    app.state.mcp = hub = Hub(workspace)
    hub.cards.window = lambda: getattr(app.state, "window", None)

    def keeping() -> tuple:
        """One press's writer of a server's values to the credential store (an empty one is deleted), and the names
        it kept: those go only to the servers the same press wrote (Hub.bind), as a browser saves a password for
        the site it was typed on."""
        kept: set[str] = set()

        def keep(values: dict) -> None:
            secretstore.put_many(workspace.home, values)
            kept.update(name for name, value in values.items() if value)
        return keep, kept

    def looking_up() -> None:
        """The latest versions of pinned packages, asked in the background at most once a day (mcp_market)."""
        task = getattr(app.state, "mcp_latest", None)
        if task is None or task.done():
            app.state.mcp_latest = asyncio.get_running_loop().create_task(mcp_market.refresh_latest(workspace.home))

    # Installs that go on past their press, by the name of the server each added: held here until they end, as the loop
    # keeps no hold of its own on a task.
    carrying: dict[str, asyncio.Task] = {}

    def callback(request: Request) -> str:
        return f"http://localhost:{(request.scope.get('server') or ('', 0))[1]}{CALLBACK_PATH}"

    async def returning(reader, writer) -> None:
        """The browser at the fixed callback port: admitted and answered as /signin/mcp is; the port closes once the
        sign-in it was opened for has ended."""
        try:
            line, *fields = (await reader.readuntil(b"\r\n\r\n"))[:REQUEST_MOST].decode("latin-1").split("\r\n")
            target = urlsplit(line.split(" ", 2)[1])
            query = {key: values[0] for key, values in parse_qs(target.query).items()}
            seen = Request({"type": "http", "method": "GET", "path": target.path, "query_string": b"",
                            "client": writer.get_extra_info("peername")[:2], "server": writer.get_extra_info("sockname")[:2],
                            "headers": [(name.strip().lower().encode("latin-1"), value.strip().encode("latin-1"))
                                        for name, _, value in (field.partition(":") for field in fields) if name.strip()]})
            ui = await asyncio.to_thread(lambda: i18n.lang(workspace.config()))
            let_in = target.path == FIXED_PATH and admitted(seen)
            lang, error = await hub.returned(query.get("code", "")[:2048], query.get("state", "")[:256],
                                             query.get("iss", "")[:512]) if let_in else ("", "link_invalid")
            status = "403 Forbidden" if target.path == FIXED_PATH and not let_in else \
                "400 Bad Request" if error else "200 OK"
            if error != "link_invalid":
                app.state.mcp_callback.close()
            page = return_page(normalize(lang) or ui, error).encode()
            writer.write(f"HTTP/1.1 {status}\r\nContent-Type: text/html; charset=utf-8\r\n"
                         f"Content-Length: {len(page)}\r\nConnection: close\r\n\r\n".encode() + page)
            await writer.drain()
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, IndexError, ConnectionError):
            pass
        finally:
            writer.close()

    async def signin_callback(request: Request, name: str) -> str:
        """Where the browser comes back from the sign-in the person started: the app's own page, or the fixed port the
        server's sign-in app was registered with, listened on, on this computer alone, while that sign-in lasts."""
        runner = hub.runners.get(name)
        port = (runner.spec.get("oauth") or {}).get("callbackPort") if runner is not None else None
        if not port:
            return callback(request)
        held = getattr(app.state, "mcp_callback", None)
        if held is not None:
            held.close()
        try:
            # On the address the app's own page is served on (app/welcome.PAGE_HOST), which /signin/mcp admits.
            app.state.mcp_callback = await asyncio.start_server(returning, request.scope["server"][0], port)
        except OSError:
            raise ValueError("tools_port_taken") from None
        asyncio.get_running_loop().call_later(SIGNIN_S, app.state.mcp_callback.close)
        return f"http://localhost:{port}{FIXED_PATH}"

    async def carry_on(name: str, returns: Request | None, lang: str) -> None:
        """The rest of what an Install press began, once the server has tried to start: the sign-in its button named
        (`returns`, the press that asked for it; None for none), or the download its page named of the runtime its
        program needs."""
        while (runner := hub.runners.get(name)) and runner.state == "starting":
            await asyncio.sleep(0.1)
        if runner is None:
            return
        if runner.state == "signin" and returns:
            hub.sign_in(name, await signin_callback(returns, name), lang)
        need = runtimes.needed(runner.spec.get("command", "")) if runner.error == "not_found" else ""
        if need and runtimes.offer(need):
            hub.fetch_runtime(need)

    def renew(server: str, own: bool, keep) -> None:
        """One server moved to its latest version. A program already allowed to start goes on with the new one: the
        press on the app's own page (`own`) was for that version."""
        before = mt.load_config(workspace.home)["mcpServers"].get(server, {})
        mcp_market.update(workspace.home, server, keep)
        if own and before.get("command") and hub.grants.started(server, before):
            after = mt.load_config(workspace.home)["mcpServers"][server]
            hub.grants.follow(server, after)
            hub.grants.allow_start(server, after)

    def seen() -> dict:
        """Settings' rows with their versions and updates. One whose install goes on is still starting, so that the page
        asks again rather than take what comes before the sign-in for where it ended."""
        # Asked first: one that ends meanwhile would leave its state of just before as where it ended.
        going = set(carrying)
        view = hub.view()
        for row in view["servers"]:
            if row["name"] in going:
                row["state"] = "starting"
        return mcp_market.annotate(view, workspace.home)

    @app.get("/api/mcp")
    async def mcp_view():
        looking_up()
        return await asyncio.to_thread(seen)

    @app.get("/api/mcp/market")
    async def market_view():
        return await asyncio.to_thread(mcp_market.view, workspace.home)

    @app.get("/api/mcp/market/carried")
    async def market_carried(skill: str = ""):
        """The servers a market skill brings, each with the name it is installed as, for its install form."""
        one = await asyncio.to_thread(skill_market.by_id, workspace.home, skill)
        if one is None:
            return error_response("market_gone", 404)
        connected = await asyncio.to_thread(mcp_market.connected, workspace.home)
        return {"servers": [connected(server) for server in mcp_market.brought(one)]}

    @app.get("/api/mcp/market/search")
    async def market_search(q: str = ""):
        return {"servers": await mcp_market.search(workspace.home, q)}

    @app.post("/api/mcp/market")
    async def market_change(request: Request):
        """Install an entry, update one server or all, list or bring over other apps' servers, sync ModelScope.
        The answer carries Settings' rows and the market as they now are, the names added, and for an update of all
        which went through and why any did not."""
        payload = await body(request)
        home = workspace.home
        added: list[str] = []
        together = {}
        own = own_page(request)
        keep, kept = keeping()
        if isinstance(payload.get("install"), str):
            values = payload.get("values") if isinstance(payload.get("values"), dict) else {}
            way = payload.get("way") if isinstance(payload.get("way"), int) else 0
            added = [await mcp_market.install(home, payload["install"], way, values, keep, str(payload.get("skill") or ""))]
        elif isinstance(payload.get("update"), str):
            await asyncio.to_thread(renew, payload["update"], own, keep)
        elif payload.get("update_all") is True:
            done, failed = [], {}
            for row in (await asyncio.to_thread(seen))["servers"]:
                if row["latest"]:
                    try:
                        await asyncio.to_thread(renew, row["name"], own, keep)
                        done.append(row["name"])
                    except mt.ToolsError as why:
                        failed[row["name"]] = str(why)
            together["updates"] = {"updated": done, "failed": failed}
        elif payload.get("apps") is True:
            # Other apps' files, read on the person's press only.
            return {"found": await asyncio.to_thread(mcp_market.other_apps, home),
                    "apps": list(dict.fromkeys(app for app, _ in mcp_market.places()))}
        elif isinstance(payload.get("import"), list) and all(isinstance(k, str) for k in payload["import"]):
            added = await asyncio.to_thread(mcp_market.import_from, home, payload["import"], keep)
        elif isinstance(payload.get("modelscope"), str):
            added = await mcp_market.sync_modelscope(home, payload["modelscope"][:500], keep)
        else:
            raise ValueError("generic")
        if kept:
            await asyncio.to_thread(hub.bind, added, kept)
        if own:
            await asyncio.to_thread(hub.pressed, added)
        hub.reconcile()
        if own and isinstance(payload.get("install"), str):
            # Waited for a moment, so that the answer already says what goes on [own choice].
            task = carrying[added[0]] = asyncio.create_task(carry_on(
                added[0], request if payload.get("signin") is True else None, str(payload.get("lang") or "")))
            task.add_done_callback(lambda _: carrying.pop(added[0], None))
            await asyncio.wait({task}, timeout=1.0)
        view, market = await asyncio.gather(asyncio.to_thread(seen), asyncio.to_thread(mcp_market.view, home))
        return {"view": view, "market": market, "added": added, **together}

    @app.post("/api/mcp")
    async def mcp_change(request: Request):
        """Settings: add, remove, switch, retry, fetch Node.js or uv, allow a start, a tool's mode, the mode of the
        tools that write, a value."""
        payload = await body(request)
        home = workspace.home
        written: list[str] = []
        # The servers this press lets start as they are now written (Hub.pressed).
        pressed: list[str] = []
        keep, kept = keeping()
        if isinstance(payload.get("add"), str):
            if len(payload["add"]) > MAX_TEXT:
                raise ValueError("tools_bad_snippet")
            servers = mt.parse_snippet(payload["add"], str(payload.get("name") or ""))
            written = pressed = await asyncio.to_thread(mt.write_servers, home, servers, keep)
        elif isinstance(payload.get("remove"), str):
            keys = await asyncio.to_thread(mt.remove_server, home, payload["remove"])
            if keys:
                await asyncio.to_thread(keep, dict.fromkeys(keys, ""))
            await asyncio.to_thread(hub.grants.forget, payload["remove"])
            await hub.forget_sign_in(payload["remove"])
        elif isinstance(payload.get("disabled"), bool) and isinstance(payload.get("server"), str):
            await asyncio.to_thread(mt.set_disabled, home, payload["server"], payload["disabled"])
        elif isinstance(payload.get("retry"), str):
            hub.poke(payload["retry"])
        elif payload.get("runtime") in runtimes.RELEASES and runtimes.offer(payload["runtime"]):
            # Downloads a program onto this computer: a press on the app's own page only.
            if not own_page(request):
                return error_response("local_only", 403)
            hub.fetch_runtime(payload["runtime"])
        elif isinstance(payload.get("signin"), str):
            # Opens a browser on this computer: a press on the app's own page only.
            if not own_page(request):
                return error_response("local_only", 403)
            hub.sign_in(payload["signin"], await signin_callback(request, payload["signin"]), str(payload.get("lang") or ""))
        elif isinstance(payload.get("signin_cancel"), str):
            hub.cancel_sign_in(payload["signin_cancel"])
        elif isinstance(payload.get("signout"), str):
            if not own_page(request):
                return error_response("local_only", 403)
            revoked = await hub.sign_out(payload["signout"])
            return {**await asyncio.to_thread(seen), "revoked": revoked}
        elif isinstance(payload.get("start"), str) and payload.get("answer") in ("once", "always", "no"):
            if not own_page(request):
                return error_response("local_only", 403)
            hub.answer_start(payload["start"], payload["answer"])
        elif isinstance(payload.get("tool"), dict):
            row = payload["tool"]
            runner = hub.runners.get(str(row.get("server") or ""))
            tool = next((t for t in (runner.tools if runner else []) if t["name"] == row.get("tool")), None)
            if tool is None or row.get("mode") not in mt.MODES:
                raise ValueError("tools_unknown_tool")
            # A rule that lets a tool do more is the person's click on the app's own page (safety/rules.py).
            now = (await asyncio.to_thread(hub.grants.mode, runner.name, tool))[0]
            if wider(mt.DECISION_OF.get(row["mode"], ""), mt.DECISION_OF.get(now, "")) and not own_page(request):
                return error_response("local_only", 403)
            await asyncio.to_thread(hub.grants.set_mode, runner.name, tool, row["mode"])
        elif isinstance(payload.get("group"), dict):
            # One mode for a server's tools that write and delete, set at once: auto, ask or never, never always.
            row = payload["group"]
            runner = hub.runners.get(str(row.get("server") or ""))
            if runner is None or row.get("group") != "write" or row.get("mode") not in (mt.AUTO, mt.ASK, mt.NEVER):
                raise ValueError("generic")
            # Its tools' own Never allow or Ask every time give way to it too: that lets them do more.
            held = await asyncio.to_thread(hub.grants.group_held, runner.name, runner.tools)
            if any(wider(mt.DECISION_OF.get(row["mode"], ""), d) for d in held) and not own_page(request):
                return error_response("local_only", 403)
            await asyncio.to_thread(hub.grants.set_group, runner.name, row["mode"], runner.tools)
        elif isinstance(payload.get("oauth"), dict):
            # A sign-in app the person registered with the service, for one that has no automatic registration.
            row = payload["oauth"]
            port = row.get("callback_port")
            if port not in (None, "", 0) and not (isinstance(port, int) and not isinstance(port, bool)):
                raise ValueError("tools_bad_port")
            written = [str(row.get("server") or "")]
            await asyncio.to_thread(mt.set_oauth, home, written[0], str(row.get("client_id") or "").strip(),
                                    str(row.get("client_secret") or ""), port or 0, keep)
        elif isinstance(payload.get("value"), dict):
            row = payload["value"]
            written = [str(row.get("server") or "")]
            spec = (await asyncio.to_thread(mt.load_config, home))["mcpServers"].get(written[0], {})
            # A value they give a program already allowed to start changes what it was allowed for.
            pressed = written if await asyncio.to_thread(hub.grants.started, written[0], spec) else []
            await asyncio.to_thread(mt.set_value, home, written[0], str(row.get("kind") or ""),
                                    str(row.get("name") or ""), str(row.get("value") or ""), keep)
        else:
            raise ValueError("generic")
        if kept:
            await asyncio.to_thread(hub.bind, written, kept)
        if own_page(request):
            await asyncio.to_thread(hub.pressed, pressed)
        hub.reconcile()
        if isinstance(payload.get("value"), dict):
            hub.poke(str(payload["value"].get("server") or ""))
        return await asyncio.to_thread(seen)

    @app.get(CALLBACK_PATH)
    async def mcp_signin_return(request: Request, code: str = "", state: str = "", iss: str = ""):
        """The browser, sent back by a server's consent page with a code (or an error and no code), answered in the
        language of the Settings page the sign-in was started from, else the interface's."""
        ui = await asyncio.to_thread(lambda: i18n.lang(workspace.config()))
        if not admitted(request):
            return HTMLResponse(return_page(ui, "link_invalid"), status_code=403)
        lang, error = await hub.returned(code[:2048], state[:256], iss[:512])
        return HTMLResponse(return_page(normalize(lang) or ui, error), status_code=400 if error else 200)

    @app.get("/api/mcp/log")
    async def mcp_log(n: int = 40):
        return {"rows": await asyncio.to_thread(hub.grants.log_rows, max(1, min(n, 200)))}

    @app.post("/api/mcp/log")
    async def mcp_log_clear(request: Request):
        if (await body(request)).get("clear") is not True:
            raise ValueError("generic")
        await asyncio.to_thread(hub.grants.clear_log)
        return {"rows": []}

    # ---- What the character service asks for its turn: never from another device.

    @app.post("/api/mcp/find")
    async def mcp_find(request: Request):
        payload = await body(request)
        return await hub.find_for(str(payload.get("query") or "")[:200], str(payload.get("server") or ""),
                                  str(payload.get("conversation") or ""))

    @app.post("/api/mcp/prompt")
    async def mcp_prompt(request: Request):
        """A server's prompt the person typed as /mcp__server__prompt, for their turn."""
        payload = await body(request)
        return await hub.prompt(str(payload.get("server") or ""), str(payload.get("prompt") or ""),
                                str(payload.get("words") or "")[:4000], str(payload.get("conversation") or ""))

    @app.get("/api/commands")
    async def commands():
        """What the '/' menu offers: the skills the person may start by name, then their servers' prompts, as Claude Code
        lists both under '/'."""
        own = [{"command": f"/{s.name}", "label": f"/{s.name}", "description": s.description, "kind": "skill",
                "arguments": []} for s in await asyncio.to_thread(skills.usable, workspace.home) if s.user_invocable]
        theirs = [{"command": f"/{mt.prompt_command(p['server'], p['name'])}", "label": f"/{p['server']}:{p['name']}",
                   "description": p["title"] or p["description"], "kind": "mcp", "arguments": p["arguments"]}
                  for p in hub.prompts()]
        return {"commands": own + theirs}

    @app.post("/api/mcp/call")
    async def mcp_call(request: Request):
        """One call from the character's turn: started, checked, asked about, run. Waits for the person's yes."""
        payload = await body(request)
        return await hub.call(str(payload.get("server") or ""), str(payload.get("tool") or ""),
                              payload.get("arguments"), str(payload.get("conversation") or ""))

    @app.get("/api/mcp/card")
    async def mcp_card():
        """The question waiting for the person, if any: a server's form, which toolcard.js draws; any other is said
        in the chat as the character's message (safety/cardwait.py)."""
        return {"card": hub.cards.card}

    @app.post("/api/mcp/card")
    async def mcp_press(request: Request):
        """A server's form, filled in and sent or not, from the app's own page; every other question is answered
        by the person's yes typed in the chat (/api/confirm)."""
        if not own_page(request):
            return error_response("local_only", 403)
        payload = await body(request)
        ident, answer = payload.get("id"), payload.get("answer")
        if not isinstance(ident, str) or answer not in ("once", "no"):
            raise ValueError("generic")
        # A server's form comes with what the person filled in; a value that does not fit keeps the card up.
        pressed = hub.press(ident, answer, payload.get("values"))
        return {"ok": pressed == "ok", **({"problem": pressed} if pressed not in ("ok", "gone") else {})}
