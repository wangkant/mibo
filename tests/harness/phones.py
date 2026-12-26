"""The messaging services a result is sent to a phone by (mibo/system/phone.py), as one stand-in on 127.0.0.1 that
answers each as its documentation states, read 2026-12-23 (the page beside each row of phone.SERVICES). `taken` holds
every message as (host, title or "", text, the whole body); `wrote` who wrote to the Telegram bot; `answers` what is
answered next in place of a message taken, as (status, body)."""
from __future__ import annotations

import dataclasses
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from mibo.system import phone

TOPIC = "mibo-k3vq-9d2m"
TOKEN = "110201543:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw"
WECOM = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=693a91f6-7a0b-4bc4-97a0-0ec2sifa5aaa"
FEISHU = "https://open.feishu.cn/open-apis/bot/v2/hook/0b1f7c1e-22aa-4f0e-9d2c-5a4b3c2d1e0f"
ADDRESSES = {"ntfy": TOPIC, "telegram": TOKEN, "wecom": WECOM, "feishu": FEISHU}
ANNA = {"message": {"chat": {"id": 4711, "type": "private", "first_name": "Anna", "username": "anna_b"}, "text": "/start"}}
GROUP = {"message": {"chat": {"id": -100, "type": "group", "title": "Neighbours"}, "text": "hello"}}


class Phones:
    def __init__(self, monkeypatch) -> None:
        self.taken: list[tuple] = []
        self.wrote: list[dict] = [ANNA]
        self.answers: list[tuple[int, dict]] = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

        def here(url: str) -> str:
            return url.replace("https://", f"http://127.0.0.1:{self.server.server_port}/")
        for name, row in phone.SERVICES.items():
            monkeypatch.setitem(phone.SERVICES, name, dataclasses.replace(
                row, url=here(row.url), writers=here(row.writers), usual={key: here(value) for key, value in row.usual.items()}))
        monkeypatch.setattr(phone, "TRIES_S", (0, 0, 0))

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def _message(self, path: str, body: dict) -> tuple[int, dict, tuple | None]:
        """The service's own answer to a message, and the message when it took it."""
        host = path.split("/")[1]
        if host == "ntfy.sh":
            if path.strip("/") != "ntfy.sh" or len(body["message"].encode()) > 4096:
                return 400, {"code": 40009, "http": 400, "error": "invalid request"}, None
            return 200, {"id": "xE73Iyuabi", "event": "message", "topic": body["topic"]}, (body["title"], body["message"])
        if host == "api.telegram.org":
            if f"bot{TOKEN}" not in path.split("/"):
                return 401, {"ok": False, "error_code": 401, "description": "Unauthorized"}, None
            if not 0 < len(body["text"]) <= 4096:
                return 400, {"ok": False, "error_code": 400, "description": "Bad Request: message is too long"}, None
            return 200, {"ok": True, "result": {"message_id": 1}}, ("", body["text"])
        if host == "qyapi.weixin.qq.com":
            if len(body["text"]["content"].encode()) > 2048:
                return 200, {"errcode": 40058, "errmsg": "text.content exceed max length 2048"}, None
            return 200, {"errcode": 0, "errmsg": "ok"}, ("", body["text"]["content"])
        return 200, {"code": 0, "msg": "success", "data": {}}, ("", body["content"]["text"])

    def _handler(self):
        phones = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def _send(self, status: int, body: dict) -> None:
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                known = self.path == f"/api.telegram.org/bot{TOKEN}/getUpdates"
                self._send(200 if known else 401, {"ok": True, "result": phones.wrote} if known else {
                    "ok": False, "error_code": 401, "description": "Unauthorized"})

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if phones.answers:
                    self._send(*phones.answers.pop(0))
                    return
                status, answer, message = phones._message(self.path, body)
                if message:
                    phones.taken.append((self.path.split("/")[1], *message, body))
                self._send(status, answer)

        return Handler
