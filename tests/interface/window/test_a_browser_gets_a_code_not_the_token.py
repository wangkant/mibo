"""The address a browser is started with stands in its command line, which on Linux every user of the computer can
read: it carries a one-time code, never the page's token. The code buys the token once, within a minute, for the page
itself alone, in a browser of the person's own; a second start asks the running app for one of its own."""
from __future__ import annotations

import os
import socket
import struct
import sys
import threading
from types import SimpleNamespace

import pytest
from harness.app import TOKEN
from harness.wait import until

from mibo.app import running, welcome
from mibo.panels import signin, tools
from mibo.store.appfiles import CODE_HEADER, page_info


@pytest.fixture
def opened(monkeypatch) -> list[str]:
    addresses: list[str] = []
    monkeypatch.setattr(running.webbrowser, "open", addresses.append)
    return addresses


def spend(client, code: str, **headers):
    return client.get(welcome.CODE_PATH, headers={CODE_HEADER: code, **headers})


def test_a_code_buys_the_token_once_and_not_after_a_minute(client, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(welcome, "time", SimpleNamespace(monotonic=lambda: now[0]))
    codes = client.app.state.codes
    first, late = codes.new(), codes.new()
    assert spend(client, first).json() == {"token": codes.token}
    assert spend(client, first).status_code == spend(client, "").status_code == spend(client, "guess").status_code == 403
    now[0] += welcome.CODE_S
    assert spend(client, late).status_code == 403


@pytest.mark.parametrize("extra", [{"Origin": "https://other.example"}, {"Host": "other.example"},
                                   {"X-Forwarded-For": "127.0.0.1"}])
def test_another_site_or_a_proxy_neither_gets_the_token_nor_spends_the_code(client, extra):
    code = client.app.state.codes.new()
    assert spend(client, code, **extra).status_code == 403
    assert spend(client, code).status_code == 200


def test_a_second_start_opens_the_page_with_a_code_of_the_running_app(app, opened, capsys):
    args = SimpleNamespace(no_browser=False, browser=True)
    assert running.show(args, page_info(app.home), lambda line: 1, "en") == 0
    (address,) = opened
    base, _, code = address.partition("/#code=")
    assert base == app.url and code and TOKEN not in address
    assert app._client.get(app.url + welcome.CODE_PATH, headers={CODE_HEADER: code}).json() == {"token": TOKEN}
    # The person's own terminal still says the whole address.
    assert capsys.readouterr().out.strip() == f"{app.url}/#token={TOKEN}"


def test_a_running_app_that_gives_no_code_is_opened_as_before(opened):
    running.open_page("http://127.0.0.1:1/#token=t", "")
    assert opened == ["http://127.0.0.1:1/#token=t"]


linux = pytest.mark.skipif(not sys.platform.startswith("linux"),
                           reason="other users read a program's command line on Linux alone")


@linux
def test_another_user_who_read_the_address_gets_neither_the_token_nor_a_sign_in(app, monkeypatch):
    """A connection's owner is the kernel's word for it: here the app stands in for one run by somebody else."""
    code = app.app.state.codes.new()
    port = app.url.rpartition(":")[2]

    def asked() -> list[int]:
        backs = [app._client.get(f"{app.url}{path}?code=c&state=s", headers={"Host": f"localhost:{port}"}).status_code
                 for path in (signin.CALLBACK_PATH, tools.CALLBACK_PATH)]
        return [app._client.get(app.url + welcome.CODE_PATH, headers={CODE_HEADER: code}).status_code, *backs]

    own = os.getuid()
    with monkeypatch.context() as other:
        other.setattr(os, "getuid", lambda: own + 1)
        assert asked() == [403, 403, 403]
    # Their own browser: the code still buys the token, and each sign-in is looked at (none waits for this state).
    assert asked() == [200, 400, 400]


@linux
@pytest.mark.parametrize("linger", [(1, 0), (0, 0)], ids=["cut off", "closed"])
def test_a_caller_who_hangs_up_before_its_user_is_known_finishes_no_sign_in(app, monkeypatch, linger):
    """The kernel lists an end its program has closed as root's, or no longer; and a sign-in needs no one to read the
    answer."""
    gone, told, another_user = threading.Event(), [], signin.another_user

    def asked(request) -> bool:
        gone.wait(30)
        told.append(another_user(request))
        return told[-1]

    monkeypatch.setattr(signin, "another_user", asked)
    port = int(app.url.rpartition(":")[2])
    with socket.create_connection(("127.0.0.1", port), timeout=30) as caller:
        caller.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", *linger))
        for path, last in (("/health", b"}"), (f"{signin.CALLBACK_PATH}?code=c&state=s", b"")):
            caller.sendall(f"GET {path} HTTP/1.1\r\nHost: localhost:{port}\r\n\r\n".encode())
            # The first is answered, so the server knows the caller by its address.
            while last and not caller.recv(4096).endswith(last):
                pass
    gone.set()
    until(lambda: told)
    assert told == [True]
