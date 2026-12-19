"""What Mibo's MCP client declares and how it checks a result (MCP 2026-07-28): roots and sampling, both deprecated in
that revision, are never declared; a structured result is checked against the tool's outputSchema, and one that
fails the check reaches the model as a named, held-back part of a call that did run, not as a failed call. The server
is a stdio stand-in written here that logs every message it receives."""
from __future__ import annotations

import json
import sys
import textwrap
from pathlib import Path

from mibo.connectors import mcp_schema
from mibo.connectors.mcp_client import OFF_SCHEMA, Connection, result_of

SERVER = textwrap.dedent('''
    import json, sys
    LOG = sys.argv[1]
    SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}
    RESULTS = {
        "good": {"content": [{"type": "text", "text": "three"}], "structuredContent": {"n": 3}},
        "good_only": {"content": [], "structuredContent": {"n": 3}},
        "bad": {"content": [{"type": "text", "text": "three"}], "structuredContent": {"n": "three"}},
        "bad_only": {"content": [], "structuredContent": {"n": "three"}},
        "missing": {"content": [{"type": "text", "text": "three"}]},
        "failed": {"content": [{"type": "text", "text": "no"}], "structuredContent": {"n": "x"}, "isError": True},
    }
    TOOLS = [{"name": n, "description": n, "inputSchema": {"type": "object"}, "outputSchema": SCHEMA} for n in RESULTS]
    for line in sys.stdin:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line)
        m = json.loads(line)
        if "id" not in m:
            continue
        method, params = m.get("method"), m.get("params") or {}
        if method == "initialize":
            r = {"protocolVersion": params.get("protocolVersion"), "capabilities": {"tools": {}},
                 "serverInfo": {"name": "checks", "version": "1"}}
        elif method == "tools/list":
            r = {"tools": TOOLS}
        elif method == "tools/call":
            r = RESULTS[params["name"]]
        elif method == "ping":
            r = {}
        else:
            print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "no"}}), flush=True)
            continue
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
''')


async def _open(tmp_path: Path, **named) -> tuple[Connection, Path]:
    script, log = tmp_path / "checks.py", tmp_path / "checks.log"
    script.write_text(SERVER, encoding="utf-8")
    conn = Connection({"command": sys.executable, "args": [str(script), str(log)]}, folder=tmp_path / "server", **named)
    await conn.open(30)
    return conn, log


def _declared(log: Path) -> list[dict]:
    """Every capabilities object the client sent: the handshake's, and any a request carries in its _meta."""
    found = []
    for line in log.read_text(encoding="utf-8").splitlines():
        params = json.loads(line).get("params") or {}
        if isinstance(params.get("capabilities"), dict):
            found.append(params["capabilities"])
        meta = params.get("_meta") or {}
        if isinstance(meta.get("io.modelcontextprotocol/clientCapabilities"), dict):
            found.append(meta["io.modelcontextprotocol/clientCapabilities"])
    return found


async def _elicit(request: dict) -> dict:
    return {"action": "decline"}


async def test_roots_and_sampling_are_never_declared(tmp_path: Path) -> None:
    conn, log = await _open(tmp_path, elicit=_elicit)
    try:
        await conn.list_tools(10, 50)
        await conn.call_tool("good", {}, 10)
    finally:
        await conn.close()
    declared = _declared(log)
    # What the client does declare is on the wire: the elicitation it was given.
    assert declared and all("elicitation" in c for c in declared)
    assert not any("roots" in c or "sampling" in c for c in declared)


async def test_a_result_that_fails_the_output_schema_is_held_back_and_named(tmp_path: Path) -> None:
    conn, _ = await _open(tmp_path)
    try:
        await conn.list_tools(10, 50)
        good = await conn.call_tool("good", {}, 10)
        assert (good.text, good.is_error, good.left_out) == ("three", False, [])
        # Structured content alone is passed on as its JSON when it matches.
        assert json.loads((await conn.call_tool("good_only", {}, 10)).text) == {"n": 3}
        # The tool ran: its text is passed on, its structured part is not, and the result says why.
        bad = await conn.call_tool("bad", {}, 10)
        assert (bad.text, bad.is_error, bad.left_out) == ("three", False, [OFF_SCHEMA])
        alone = await conn.call_tool("bad_only", {}, 10)
        assert (alone.text, alone.left_out) == ("", [OFF_SCHEMA])
        # Nothing structured came, so nothing is held back; a result the tool marks as an error is not checked.
        missing = await conn.call_tool("missing", {}, 10)
        assert (missing.text, missing.left_out) == ("three", [])
        failed = await conn.call_tool("failed", {}, 10)
        assert failed.is_error and failed.left_out == []
        # The flag is the call's own: the next good call carries no trace of the last bad one.
        assert (await conn.call_tool("good", {}, 10)).left_out == []
    finally:
        await conn.close()


def test_the_model_reads_a_held_back_part_as_such() -> None:
    held = result_of({"content": [], "structuredContent": {"n": "three"}}, off_schema=True)
    line = mcp_schema.result_for_model("checks", "bad_only", held.text, held.is_error, held.left_out)
    assert f"(not shown: {OFF_SCHEMA} content)" in line and '"three"' not in line
    # The line names at most eight left-out parts; the failed check is never the one cut.
    sounds = [{"type": "audio", "data": "", "mimeType": "audio/wav"}] * 9
    crowded = result_of({"content": sounds, "structuredContent": {"n": "three"}}, off_schema=True)
    line = mcp_schema.result_for_model("checks", "bad_only", crowded.text, crowded.is_error, crowded.left_out)
    assert f"(not shown: {OFF_SCHEMA}, audio," in line
