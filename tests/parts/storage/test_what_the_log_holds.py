"""app.log, which people attach to a report, names what the app did and how it went (app/running.py `output`): never what a
picture showed, what a video they sent is about, or what was searched for."""
from __future__ import annotations

import functools
import logging

import httpx

from mibo.engine import loop, mcp_offer
from mibo.web import bilibili
from mibo.web.ingestion import ContentIngestion

SAID = "the passport of Ada Quill"
VIDEO = "BV1xx411c7mD"


async def test_the_log_holds_nothing_of_what_was_read_or_asked(monkeypatch, caplog):
    def answered(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/nav"):
            image = {"img_url": "https://i0.hdslib.com/a.png", "sub_url": "https://i0.hdslib.com/b.png"}
            return httpx.Response(200, json={"code": 0, "data": {"wbi_img": image}})
        if request.url.path.endswith("/view"):
            return httpx.Response(200, json={"code": 0, "data": {"title": SAID, "cid": 1, "owner": {"mid": 2}}})
        return httpx.Response(200, json={"code": 0, "data": {"model_result": {"result_type": 1, "summary": SAID}}})

    monkeypatch.setattr(bilibili.httpx, "AsyncClient",
                        functools.partial(httpx.AsyncClient, transport=httpx.MockTransport(answered)))
    monkeypatch.setattr(mcp_offer, "offer_source", lambda: {"names": ["notes"]})
    monkeypatch.setattr(mcp_offer, "_ask", lambda *args, **sent: {"status": "ok", "tools": []})
    caplog.set_level(logging.INFO, "agent")
    reading = ContentIngestion(None, "", "", "")
    assert reading._accept_vision_caption("https://pictures.example/a.png", SAID) == SAID
    assert not reading._accept_vision_caption("https://pictures.example/b.png", "Ada")
    read = await reading._fetch_bili_info(f"https://www.bilibili.com/video/{VIDEO}")
    assert read["title"] == read["summary"] == SAID
    await mcp_offer._find({"query": SAID}, loop.ChatLookups(None, "c"))
    log = "\n".join(record.getMessage() for record in caplog.records)
    for done in ("vision (", "vision gave too little", "bili view", "bili summary", "MCP find"):
        assert done in log, log
    assert "Ada" not in log and VIDEO not in log, log
