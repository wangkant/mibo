"""Settings › Connections' signed-in sites (panels/signins.py, web/signin.py): every signed-in site follows the general
switches unless it has a choice of its own (background browsing and automatic sign-in reach only the content
platforms the app knows), a site signed in for the first time takes them with one line and no
panel, and the one list shows each site signed in or signed out with a saved password, with the cookies of the
rest counted below it."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from harness.app import TOKEN

from mibo.app import welcome
from mibo.panels import signins
from mibo.web import browsed, read, signin, sites
from mibo.window import signedread, signwatch

HEADERS = {welcome.TOKEN_HEADER: TOKEN}
NEWS = "https://news.example/"
SHOP = "https://shop.example/"
# A content platform the app knows, which background browsing and automatic sign-in reach from the general
# switches.
PLATFORM = "https://medium.com/"


@pytest.fixture
def client(key_accepted, workspace, monkeypatch):
    """The app with a window whose page is the app's own and a profile holding the cookies of `held`."""
    held = {"news.example": {"sid"}, "cookies.example": {"sid"}}
    monkeypatch.setattr(signwatch, "Profile", lambda pane: SimpleNamespace(names=lambda: held))
    app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)
    app.state.window = SimpleNamespace(pane=SimpleNamespace(), is_own_page=lambda key: True)
    return TestClient(app, base_url="http://127.0.0.1")


def _row(client, site: str) -> dict:
    return next(row for row in client.get("/api/signins", headers=HEADERS).json()["sites"] if row["site"] == site)


def test_a_home_with_no_general_switches_keeps_what_every_site_did(workspace):
    desktop = workspace.desktop
    signin.became(desktop, NEWS, "signin")
    assert signin.general(desktop) == {"here": True, "task": True, "background": False, "auto": False}
    assert signin.chose(desktop, NEWS, "here") and signin.chose(desktop, NEWS, "task")
    assert signin.auto(desktop, NEWS) == "" and not signin.background(desktop, NEWS)
    assert signin.kept_out(desktop, NEWS) and signedread.feeds_on(workspace.home / "runtime") == {}


def test_a_site_signed_in_for_the_first_time_takes_the_general_switches(client, workspace):
    desktop = workspace.desktop
    for name in ("background", "auto"):
        client.post("/api/signins/general", headers=HEADERS, json={"name": name, "on": True})
    client.post("/api/signins/general", headers=HEADERS, json={"name": "task", "on": False})
    signin.became(desktop, PLATFORM, "signin")
    row = _row(client, "medium.com")
    assert row["fresh"] and row["own"] == []
    assert (row["here"], row["task"], row["background"], row["auto"]) == (True, False, True, "always")
    assert signin.connected(desktop) == [] and not signin.kept_out(desktop, PLATFORM)
    assert signedread.feeds_on(workspace.home / "runtime")["medium.com"]["url"] == PLATFORM
    # The page tells it once: no panel waits on it.
    client.post("/api/signins", headers=HEADERS, json={"op": "seen", "site": "medium.com"})
    assert not _row(client, "medium.com")["fresh"]


def test_a_sites_own_choice_wins_over_the_general_switch_until_it_follows_again(client, workspace):
    desktop, runtime = workspace.desktop, workspace.home / "runtime"
    signin.became(desktop, PLATFORM, "signin")
    client.post("/api/signins/general", headers=HEADERS, json={"name": "background", "on": True})
    for name in ("here", "background", "auto"):
        client.post("/api/signins", headers=HEADERS, json={"op": "choose", "site": "medium.com", "name": name,
                                                           "on": False})
    row = _row(client, "medium.com")
    assert row["own"] == ["here", "background", "auto"]
    assert (row["here"], row["background"], row["auto"]) == (False, False, "never")
    assert signedread.feeds_on(runtime) == {} and signin.kept_out(desktop, PLATFORM)
    # Back to the general switch, a wall's stop with it.
    sites._change(runtime, "medium.com", lambda card: card["feed"].update(stopped="verification"))
    for name in ("here", "background"):
        client.post("/api/signins", headers=HEADERS, json={"op": "follow", "site": "medium.com", "name": name})
    row = _row(client, "medium.com")
    assert row["own"] == ["auto"] and row["here"] and row["background"] and row["stopped"] == ""
    assert set(signedread.feeds_on(runtime)) == {"medium.com"}
    # Turning the general switch off leaves a site's own on as it is.
    client.post("/api/signins", headers=HEADERS, json={"op": "choose", "site": "medium.com", "name": "task",
                                                       "on": True})
    client.post("/api/signins/general", headers=HEADERS, json={"name": "task", "on": False})
    assert signin.chose(desktop, PLATFORM, "task")


def test_one_list_shows_signed_in_sites_and_saved_passwords_and_counts_the_other_cookies(client, workspace):
    desktop = workspace.desktop
    signin.became(desktop, NEWS, "signin")
    signin.change(desktop, "news.example", lambda entry: entry.update(saved=True))
    signin.change(desktop, "shop.example", lambda entry: entry.update(saved=True, home=SHOP))
    signin.change(desktop, "gone.example", lambda entry: entry.update(state="out", home="https://gone.example/"))
    listing = client.get("/api/signins", headers=HEADERS).json()
    assert "kept" not in listing
    assert [(row["site"], row["state"], row["saved"]) for row in listing["sites"]] == [
        ("news.example", "in", True), ("shop.example", "out", True)]
    # Cookies of a site not listed are counted under the list.
    assert listing["others"] == 1
    # A site listed signed out is still the person's to choose for and to sign in to.
    assert _row(client, "shop.example")["here"]


class Pane:
    """The app's browser as a wait for a sign-in uses it: `front` is the page open in it, `opened` what came up since."""
    op = None
    under = ""

    def __init__(self, front: str) -> None:
        self.front, self.opened = front, []

    def address(self) -> str:
        return self.front

    def ready(self, address: str = "") -> bool:
        if address and signin.key(address) != signin.key(self.front):
            self.open(address)
        return True

    def open(self, address: str) -> None:
        self.front = address
        self.opened.append(address)

    def opened_from(self) -> str:
        return self.under

    def cdp(self, *args, **more) -> dict:
        return {}

    def operate(self, task: str) -> None:
        self.op = {}

    def op_said(self, text: str) -> None:
        pass

    op_result = op_said

    def _tell_op(self) -> None:
        pass


@pytest.mark.parametrize("front, form, opened", [
    # Another page of the site says nothing of the sign-in; one that asks for it is the one to wait on.
    (SHOP + "sale", False, [SHOP + "orders"]),
    (SHOP + "login", True, []),
    (NEWS, False, [SHOP + "orders"]),
])
def test_a_read_that_met_a_sign_in_brings_up_the_page_that_asks_for_it(client, monkeypatch, front, form, opened):
    pane = Pane(front)
    client.app.state.window = SimpleNamespace(pane=pane, is_own_page=lambda key: True, attended=lambda: True)
    monkeypatch.setattr(signwatch, "check", lambda cdp, url: {"form": form})
    monkeypatch.setattr(signins.Waiting, "begin", lambda self, *args, **kwargs: None)
    monkeypatch.setattr(signins.Waiting, "poll", lambda self, pane, within: {"status": "waiting"})
    answer = client.post("/api/browser/signin", headers=HEADERS,
                         json={"op": "read", "url": SHOP + "orders", "task": "my orders", "wall": "sign_in"})
    assert answer.json() == {"status": "waiting"} and pane.opened == opened


@pytest.mark.parametrize("wall", ["sign_in", "verification"])
@pytest.mark.parametrize("listed", [False, True])
def test_a_page_is_read_again_as_soon_as_the_person_is_past_its_wall(workspace, wall, listed):
    desktop, runtime, page = workspace.desktop, workspace.home / "runtime", SHOP + "orders"
    if listed:
        signin.became(desktop, page, "signin")
    for mode in ("pane", "signed_out"):
        sites.saw(runtime, read.Page(page, wall=wall), mode)
    browsed.Pace(desktop).done(page, wall)
    assert sites.held(runtime, page, "pane") == wall and browsed.Pace(desktop).refuse(page) == "wall"
    waiting, pane = signins.Waiting(desktop), Pane(page)
    pane.op = {"steps": []}
    waiting.state = {"lang": "en", "host": "shop.example", "own": ""}
    assert waiting._past(pane, page, True)["status"] == "ok"
    assert sites.held(runtime, page, "pane") == "" and browsed.Pace(desktop).refuse(page) == ""
    assert sites.held(runtime, page, "signed_out") == wall, "a visitor without the account still meets it"


def test_a_providers_window_over_the_page_that_asks_is_not_taken_for_the_page_past_it(workspace, monkeypatch):
    waiting, pane = signins.Waiting(workspace.desktop), Pane(SHOP + "login")
    pane.op = {"steps": []}
    waiting.begin(pane, "sign_in", "en")
    monkeypatch.setattr(signwatch, "check", lambda cdp, url: {})
    monkeypatch.setattr(signwatch, "observe", lambda *args: None)
    done, asked = "https://accounts.example/done", []

    def asks(self, pane, url, found) -> str:
        asked.append(url)
        pane.front, pane.under = SHOP + "orders", ""
        return "readable"
    monkeypatch.setattr(signins.Waiting, "_asks", asks)
    pane.front, pane.under = done, signin.key(SHOP)
    assert waiting.poll(pane, 0) == {"status": "waiting"} and asked == [] and signin.load(workspace.desktop) == {}
    # Closed while it is looked at: what is in front then is the shop's own page, and that one is judged.
    pane.under = ""
    monkeypatch.setattr(signins.time, "sleep", lambda seconds: None)
    assert waiting.poll(pane, 60) == {"status": "ok", "url": SHOP + "orders", "signed": True}
    assert asked == [done, SHOP + "orders"] and list(signin.load(workspace.desktop)) == [signin.key(SHOP)]
