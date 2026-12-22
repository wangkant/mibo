"""The address a browser is started with stands in its command line, which on Linux every user of the computer can
read: it carries a one-time code, never the page's token. The code buys the token once, within a minute, for the page
itself alone; a second start asks the running app for one of its own."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from harness.app import TOKEN

from mibo.app import running, welcome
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
