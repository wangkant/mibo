"""The person's phone in Settings › General (system/phone.py): the one address messages go to, kept only once a test
message to it was taken and never sent back. Set, tested and removed from the app's own page alone."""
from __future__ import annotations

import asyncio

from fastapi import Request

from mibo.panels.page import Refused, error_response, own_page
from mibo.system import phone
from mibo.text import i18n

ERRORS: frozenset[str] = frozenset({"phone_invalid", "phone_no_chat", "phone_many", "phone_unreached", "phone_refused"})


def mount(app, workspace, body) -> None:
    def view() -> dict:
        kept = phone.read(workspace.home)
        return {"service": kept.get("service", ""), "to": kept.get("to", ""), "titles": kept.get("titles", False)}

    @app.get("/api/phone")
    async def phone_view():
        return await asyncio.to_thread(view)

    @app.post("/api/phone")
    async def phone_change(request: Request):
        """{"service", "address"}: a test message, and the address kept; {"test": true}: another; {"titles"}: whether the
        title is all that is sent; {"service": ""}: removed."""
        if not own_page(request):
            return error_response("local_only", 403)
        payload = await body(request)
        lang = i18n.lang(await asyncio.to_thread(workspace.config))
        kept = await asyncio.to_thread(phone.read, workspace.home)
        name = payload.get("service")
        try:
            if name in phone.SERVICES:
                kept = await phone.set_up(name, str(payload.get("address") or "").strip(), lang)
            elif name == "":
                kept = {}
            elif payload.get("test") is True and kept:
                await phone.test(kept, lang)
            elif isinstance(payload.get("titles"), bool) and kept:
                kept["titles"] = payload["titles"]
            else:
                raise ValueError("phone_invalid")
        except phone.Unsent as error:
            raise Refused(error.code, said=error.said) from None
        await asyncio.to_thread(phone.keep, workspace.home, kept)
        # The next message that is not taken is said in the chat anew.
        workspace.schedule.unsent = False
        return await asyncio.to_thread(view)
