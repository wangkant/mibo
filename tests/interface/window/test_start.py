"""`mibo start`: the window instead of a browser tab, one running copy per home, the browser when there is no
window, and what is said when there is no terminal. The window and uvicorn are stood in for (harness/window.py)."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import httpx
import pytest
from harness.app import TOKEN
from harness.window import Server, fake_window

import mibo.app
from mibo import cli
from mibo import home as homes
from mibo.app import running, welcome
from mibo.connectors import mcp_client
from mibo.panels import compose
from mibo.shell import netguard
from mibo.store import settingsfile
from mibo.store.appfiles import page_info
from mibo.store.storage import FileLock
from mibo.window import app as window
from mibo.window import autostart, cocoa, notifier

HEADERS = {welcome.TOKEN_HEADER: TOKEN}


@pytest.fixture(autouse=True)
def logins(monkeypatch) -> list[Path]:
    """Start at sign-in, never turned on here: the homes a start asked it for."""
    asked: list[Path] = []
    monkeypatch.setattr(autostart, "first_run_soon", asked.append)
    return asked


@pytest.fixture
def started(client, workspace, monkeypatch):
    """The page's app with nothing running, and a browser that only takes notes."""
    opened: list[str] = []
    monkeypatch.setattr(running.webbrowser, "open", opened.append)
    return types.SimpleNamespace(app=client.app, opened=opened, home=workspace.home)


def test_closing_the_window_stops_the_server_and_opens_no_browser(started, monkeypatch) -> None:
    server = Server()
    made = fake_window(monkeypatch, lambda fake: server.ran.wait(5))
    welcome._serve_in_window(started.app, server, None, "http://127.0.0.1:1/#token=t", started.home)
    assert server.should_exit and started.opened == []
    assert made[0].storage == started.home / "webview"
    assert started.app.state.show() is True, "a second start can bring this window forward"


def test_quit_in_the_page_closes_the_window_too(started, monkeypatch) -> None:
    server = Server()

    def run(fake) -> bool:
        started.app.state.shutdown()
        return True

    made = fake_window(monkeypatch, run)
    welcome._serve_in_window(started.app, server, None, "http://127.0.0.1:1/", started.home)
    assert server.should_exit and made[0].closed >= 1


def test_no_window_falls_back_to_the_browser_and_keeps_serving(started, monkeypatch, capsys) -> None:
    server = Server()
    quit_pressed = threading.Event()

    def run(fake) -> bool:
        fake.error = "the WebView2 runtime is missing"
        # The page's Quit button, pressed in the browser once it has opened.
        threading.Thread(target=lambda: quit_pressed.wait(5) and started.app.state.shutdown()).start()
        return False

    monkeypatch.setattr(running.webbrowser, "open", lambda url: started.opened.append(url) or quit_pressed.set())
    fake_window(monkeypatch, run)
    welcome._serve_in_window(started.app, server, None, "http://127.0.0.1:1/#token=t", started.home)
    (address,) = started.opened
    assert re.fullmatch(r"http://127\.0\.0\.1:1/#code=[\w-]{40,}", address)
    assert started.app.state.show is None
    assert "WebView2" in capsys.readouterr().out


def test_ctrl_c_before_or_after_the_window_still_stops_the_server(started, monkeypatch) -> None:
    for outcome in (KeyboardInterrupt, False):
        server = Server()

        def run(fake, outcome=outcome) -> bool:
            if outcome is KeyboardInterrupt:
                raise KeyboardInterrupt
            return outcome  # closed before it opened: no error, no fallback

        fake_window(monkeypatch, run)
        welcome._serve_in_window(started.app, server, None, "http://127.0.0.1:1/", started.home)
        assert server.should_exit and started.opened == []


def test_the_window_hides_instead_of_closing_unless_the_person_turned_that_off(started, monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    made = fake_window(monkeypatch, lambda fake: True)
    welcome._serve_in_window(started.app, Server(), None, "http://127.0.0.1:1/", started.home, hidden=True)
    options = made[0].options
    assert options["background"]() is True and options["start_hidden"] is True
    welcome.save_app_settings(started.home, background=False)
    assert options["background"]() is False, "read at the moment of closing, not at start"
    assert set(options["words"]()) == {"open", "quit", "pet", "still", "stillKeys", "settings", "bring", "snooze", "unsnooze", "ends",
                                       "characters", "hide"}
    made = fake_window(monkeypatch, lambda fake: True)
    welcome._serve_in_window(started.app, Server(), None, "http://127.0.0.1:1/", started.home, hidden=True)
    assert made[0].options["start_hidden"] is False, "with nowhere to hide it opens"


@pytest.mark.parametrize("system", ["darwin", "linux"])
def test_off_windows_a_start_at_sign_in_waits_in_the_dock_or_tray_and_any_other_opens(started, monkeypatch, system) -> None:
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(cocoa, "on_quit", lambda done: None)
    for hidden in (True, False):
        made = fake_window(monkeypatch, lambda fake: True)
        welcome._serve_in_window(started.app, Server(), None, "http://127.0.0.1:1/", started.home, hidden=hidden)
        assert made[0].options["start_hidden"] is hidden


@pytest.mark.parametrize("system", ["darwin", "win32"])
def test_when_macos_ends_the_app_what_it_holds_is_written_before_the_process_goes(started, monkeypatch, system) -> None:
    monkeypatch.setattr(sys, "platform", system)
    written, parted, quits, waited = [], [], [], []
    join = threading.Thread.join

    class Closing(Server):
        def run(self, sockets=None) -> None:
            super().run(sockets)
            written.append(True)

    def joined(thread, timeout=None) -> None:
        waited.append(timeout)
        join(thread, timeout)

    def run(fake) -> bool:
        if system == "darwin":
            assert server.ran.wait(5)
            [ends] = quits
            # Command-Q: the process is gone as this returns, whatever is still to come here.
            ends()
            assert written == [True] and parted == ["told"]
            # Long enough for a reply under way and then for every connector's program to end before the writes.
            assert waited[0] > welcome.STOP_S + 2 * mcp_client.STOP_S
        return True

    fake_window(monkeypatch, run)
    monkeypatch.setattr(threading.Thread, "join", joined)
    monkeypatch.setattr(cocoa, "on_quit", quits.append)
    monkeypatch.setattr(notifier, "handed_over", lambda within: parted.append("told"))
    server = Closing()
    welcome._serve_in_window(started.app, server, None, "http://127.0.0.1:1/", started.home)
    assert len(quits) == (system == "darwin") and len(written) == 1


def test_a_start_at_sign_in_with_no_window_to_wait_in_opens_no_browser(tmp_path, monkeypatch) -> None:
    """Without the window's toolkit the page is the browser's, which nobody asked for at each sign-in."""
    monkeypatch.setenv("AGENT_HOME", str(tmp_path))
    monkeypatch.setattr(window, "available", lambda: False)
    monkeypatch.setattr(welcome, "page_server", lambda app, port: types.SimpleNamespace(run=lambda sockets: None))
    opened: list[str] = []
    monkeypatch.setattr(running, "open_page", lambda url, code: opened.append(url))
    for argv, times in ((["--background"], 0), ([], 1)):
        assert welcome.main(argv) == 0
        for timer in [thread for thread in threading.enumerate() if isinstance(thread, threading.Timer)]:
            timer.join(5)
        assert len(opened) == times


def test_keys_the_system_does_not_give_end_the_start_in_plain_words(tmp_path, monkeypatch) -> None:
    from keyring.errors import KeyringLocked

    def locked(home, name) -> str:
        raise KeyringLocked("the person chose Deny")

    monkeypatch.setenv("AGENT_HOME", str(tmp_path))
    monkeypatch.setattr(settingsfile.secretstore, "get", locked)
    said: list[str] = []
    monkeypatch.setattr(window, "alert", said.append)
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    try:
        assert cli.main(["start", "--no-browser"]) == 1
        log = sys.stdout
    finally:
        monkeypatch.undo()
    log.close()
    [words] = said
    assert "“Always Allow”" in words and "saved API keys" in words
    assert "Traceback" not in (tmp_path / "runtime" / "desktop" / "app.log").read_text(encoding="utf-8")
    again = running.take(tmp_path, restart=False)
    assert again is not None, "the lock is let go"
    again.release()


def test_show_needs_the_capability_and_reports_whether_a_window_came_forward(client) -> None:
    assert client.post("/api/show", json={}).status_code == 403
    assert client.post("/api/show", json={}, headers=HEADERS).json() == {"ok": True, "window": False}
    client.app.state.show = lambda: True
    assert client.post("/api/show", json={}, headers=HEADERS).json() == {"ok": True, "window": True}


def test_a_second_start_asks_the_first_for_its_window(monkeypatch) -> None:
    asked = {}

    def post(url, **options):
        asked.update(url=url, **options)
        return types.SimpleNamespace(json=lambda: {"ok": True, "window": True})

    monkeypatch.setattr(running.httpx, "post", post)
    assert running._raise_window("http://127.0.0.1:4321/#token=abc") is True
    assert asked["url"] == "http://127.0.0.1:4321/api/show"
    assert asked["headers"] == {welcome.TOKEN_HEADER: "abc"}
    assert asked["trust_env"] is False, "a system proxy must not get the local token"

    def refused(url, **options):
        raise httpx.ConnectError("gone")

    monkeypatch.setattr(running.httpx, "post", refused)
    assert running._raise_window("http://127.0.0.1:4321/#token=abc") is False


def _held_start(home: Path, url: str = ""):
    """The lock a running mibo holds, with the link it wrote."""
    lock = running.take(home, restart=False)
    if url:
        page_info(home).write_text(json.dumps({"url": url}), encoding="utf-8")
    return lock


# The command's entry, which decides before the app loads, and the app's own, which tools call.
ENTRIES = pytest.mark.parametrize("entry", [running.main, welcome.main], ids=["command", "app"])


@ENTRIES
@pytest.mark.parametrize("argv, has_window, opens", [
    ([], True, False), ([], False, True), (["--browser"], True, True), (["--no-browser"], False, False)])
def test_starting_twice_reuses_the_running_page(tmp_path, monkeypatch, capsys, logins, entry, argv, has_window,
                                                opens) -> None:
    monkeypatch.setenv("AGENT_HOME", str(tmp_path))
    url = "http://127.0.0.1:4321/#token=abc"
    lock = _held_start(tmp_path, url)
    opened: list[str] = []
    monkeypatch.setattr(running.webbrowser, "open", opened.append)
    monkeypatch.setattr(running, "_raise_window", lambda link: has_window)
    try:
        assert entry(argv) == 0
    finally:
        lock.release()
    assert capsys.readouterr().out.strip() == url
    assert opened == ([url] if opens else [])
    # The command turns start at sign-in on for a second start too; tools that call the app's entry never do.
    assert logins == ([homes.find_home()] if entry is running.main and "--no-browser" not in argv else [])


@ENTRIES
def test_started_without_a_terminal_it_logs_and_says_refusals_in_a_dialog(tmp_path, monkeypatch, entry) -> None:
    monkeypatch.setenv("AGENT_HOME", str(tmp_path))
    lock = _held_start(tmp_path)
    earlier = tmp_path / "runtime" / "desktop" / "app.log"
    earlier.write_text("what the running one logged\n", encoding="utf-8")
    said: list[str] = []
    monkeypatch.setattr(window, "alert", said.append)
    monkeypatch.setattr(running, "STARTING_S", 0.1)
    # pythonw leaves both streams unset.
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    try:
        assert entry([]) == 1
        log = sys.stdout
    finally:
        lock.release()
        monkeypatch.undo()
    log.close()
    assert len(said) == 1 and said[0] in earlier.read_text(encoding="utf-8")
    assert earlier.read_text(encoding="utf-8").startswith("what the running one logged"), \
        "its log is not this start's to empty"


@ENTRIES
def test_a_start_while_the_first_is_still_opening_waits_for_its_page_and_brings_its_window(
        tmp_path, monkeypatch, capsys, entry) -> None:
    monkeypatch.setenv("AGENT_HOME", str(tmp_path))
    info = page_info(tmp_path)
    info.parent.mkdir(parents=True)
    # What a run that was killed left behind: nothing listens there.
    info.write_text(json.dumps({"url": "http://127.0.0.1:59999/#token=old"}), encoding="utf-8")
    lock = running.take(tmp_path, restart=False)
    url = "http://127.0.0.1:4321/#token=abc"
    raised: list[str] = []
    monkeypatch.setattr(running, "_raise_window", lambda link: raised.append(link) or True)
    opened: list[str] = []
    monkeypatch.setattr(running.webbrowser, "open", opened.append)
    looks = []

    def step(seconds: float) -> None:
        # The first start's page comes up at the second start's third look.
        looks.append(seconds)
        if len(looks) == 3:
            info.write_text(json.dumps({"url": url}), encoding="utf-8")
    monkeypatch.setattr(running, "time", types.SimpleNamespace(sleep=step, monotonic=time.monotonic))
    try:
        assert entry([]) == 0
    finally:
        lock.release()
    assert raised == [url] and opened == [] and len(looks) == 3
    assert capsys.readouterr().out.strip() == url


def test_without_a_terminal_no_start_leaves_the_pages_token_in_its_log(tmp_path, monkeypatch) -> None:
    import uvicorn

    monkeypatch.setenv("AGENT_HOME", str(tmp_path))
    monkeypatch.setattr(running, "_raise_window", lambda link: True)
    logs = []

    def again(self, sockets=None) -> None:
        # While the first runs, the shortcut is pressed again.
        logs.append(sys.stdout)
        sys.stdout = sys.stderr = None
        assert running.main(["--no-browser"]) == 0

    monkeypatch.setattr(uvicorn.Server, "run", again)
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    try:
        assert running.main(["--no-browser"]) == 0
        logs.append(sys.stdout)
    finally:
        monkeypatch.undo()
    for log in logs:
        log.close()
    said = (tmp_path / "runtime" / "desktop" / "app.log").read_text(encoding="utf-8")
    assert len(re.findall(r"http://127\.0\.0\.1:\d+/", said)) == 2 and "token" not in said


def test_a_start_that_waits_for_one_that_gives_up_takes_the_home_itself(tmp_path, monkeypatch) -> None:
    lock = running.take(tmp_path, restart=False)
    monkeypatch.setattr(running, "time", types.SimpleNamespace(sleep=lambda seconds: lock.release(),
                                                               monotonic=time.monotonic))
    mine = running.take_or_wait(tmp_path, restart=False)
    assert mine is not None
    mine.release()


def test_that_it_goes_on_running_is_said_once_for_a_home(started, monkeypatch) -> None:
    made = fake_window(monkeypatch, lambda fake: True)
    desktop = started.home / "runtime" / "desktop"
    for said in (True, False):
        # The second is the app started again.
        welcome._serve_in_window(started.app, Server(), None, "http://127.0.0.1:1/", desktop)
        still, words = made[-1].options["still"], made[-1].options["words"]()["still"]
        assert words and still() == (words if said else "") and still() == ""


def test_the_first_time_it_goes_on_running_names_the_keys_that_bring_the_chat_up(started, monkeypatch) -> None:
    made = fake_window(monkeypatch, lambda fake: True)
    welcome._serve_in_window(started.app, Server(), None, "http://127.0.0.1:1/", started.home / "runtime" / "desktop")
    made[0].summon = types.SimpleNamespace(held="Ctrl+Alt+Space")
    said = made[0].options["still"]()
    assert said.startswith(made[0].options["words"]()["still"]) and "Ctrl+Alt+" in said.splitlines()[-1]


def test_closing_says_once_that_tasks_run_only_while_the_app_is_open_and_only_when_some_are_on(
        started, monkeypatch) -> None:
    made = fake_window(monkeypatch, lambda fake: True)
    desktop = started.home / "runtime" / "desktop"
    welcome._serve_in_window(started.app, Server(), None, "http://127.0.0.1:1/", desktop)
    parting = made[0].options["parting"]
    assert parting() == ""
    started.app.state.schedule.make({"title": "Water", "kind": "remind", "request": "Drink water",
                                     "rule": {"repeat": "daily", "time": "08:00"}}, "settings", time.time())
    assert parting() == made[0].options["words"]()["ends"] != "" and parting() == ""


def test_a_first_start_takes_the_lock_once_and_the_app_keeps_it(tmp_path, monkeypatch, capsys) -> None:
    import uvicorn

    monkeypatch.setenv("AGENT_HOME", str(tmp_path))
    taken: list[FileLock] = []
    acquire = FileLock.acquire
    home_lock = page_info(tmp_path).with_suffix(".lock")
    monkeypatch.setattr(FileLock, "acquire",
                        lambda self: (taken.append(self) if self.path == home_lock else None) or acquire(self))
    held: list[bool] = []

    def run(self, sockets=None) -> None:
        # While the page serves, the home is this start's: no other start gets it.
        held.append(running.take(tmp_path, restart=False) is None)

    monkeypatch.setattr(uvicorn.Server, "run", run)
    assert running.main(["--no-browser"]) == 0
    assert len(taken) == 2 and held == [True], "taken once by the start, tried once by the page's stand-in"
    assert "http://127.0.0.1:" in capsys.readouterr().out
    again = running.take(tmp_path, restart=False)
    assert again is not None, "released when the app ends"
    again.release()


def test_an_install_that_does_not_import_says_so_without_a_terminal(tmp_path, monkeypatch, logins) -> None:
    monkeypatch.setenv("AGENT_HOME", str(tmp_path))
    said: list[str] = []
    monkeypatch.setattr(window, "alert", said.append)
    # The app's module does not import, as with a library missing: the start decides first, then reaches it.
    monkeypatch.delattr(mibo.app, "welcome")
    monkeypatch.setitem(sys.modules, "mibo.app.welcome", None)
    with pytest.raises(ImportError):
        cli.main(["start"])  # a terminal shows the traceback itself
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    try:
        assert cli.main(["start"]) == 1
        log = sys.stdout
    finally:
        monkeypatch.undo()
    log.close()
    path = tmp_path / "runtime" / "desktop" / "app.log"
    assert len(said) == 1 and str(path) in said[0]
    assert "mibo.app.welcome" in path.read_text(encoding="utf-8")
    assert logins == [], "an app that cannot start must not open at every sign-in"
    again = running.take(tmp_path, restart=False)
    assert again is not None, "the lock is let go"
    again.release()


def test_a_start_command_that_does_not_import_says_so_without_a_terminal(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("AGENT_HOME", str(tmp_path))
    said: list[str] = []
    monkeypatch.setattr(window, "alert", said.append)
    # The start's own module does not import: cli is all that is left to say so.
    monkeypatch.delattr(mibo.app, "running")
    monkeypatch.setitem(sys.modules, "mibo.app.running", None)
    with pytest.raises(ImportError):
        cli.main(["start"])
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    try:
        assert cli.main(["start"]) == 1
    finally:
        monkeypatch.undo()
    path = tmp_path / "runtime" / "desktop" / "app.log"
    assert len(said) == 1 and str(path) in said[0]
    assert "mibo.app.running" in path.read_text(encoding="utf-8")


def test_what_the_app_starts_of_itself_is_itself_whatever_the_folder_it_was_started_in_holds(tmp_path, monkeypatch) -> None:
    (tmp_path / "mibo.py").write_text("print('a file of the same name')", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    asked: list[tuple[list[str], str | None]] = []
    with monkeypatch.context() as held:
        held.setattr(subprocess, "Popen", lambda command, **given: asked.append((command, given.get("cwd"))))
        welcome.relaunch(tmp_path, running.parser("mibo start", "en").parse_args([]))
        compose._snipper()
    assert len(asked) == 2
    for command, folder in asked:
        ran = subprocess.run([*command[:2], "mibo", "--version"], cwd=folder, capture_output=True, text=True)
        assert ran.stdout.startswith("mibo "), ran


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' administrator prompt")
def test_what_runs_as_administrator_starts_in_the_apps_own_folder(tmp_path, monkeypatch) -> None:
    # Python looks for modules in the current folder first: a file there named like one would run with full rights.
    asked: list[str] = []

    def declined(info) -> int:
        asked.append(info._obj.lpDirectory)
        return 0

    def other(*_given) -> int:
        return 0
    monkeypatch.setattr(netguard, "own_sid", lambda: "S-1-5-21-1")
    with monkeypatch.context() as held:
        held.setattr(netguard.ctypes, "WinDLL", lambda name, **given: types.SimpleNamespace(
            ShellExecuteExW=declined, WaitForSingleObject=other, GetExitCodeProcess=other, CloseHandle=other))
        assert netguard.elevate(True, tmp_path) in ("cancelled", "failed")
    assert asked == [str(homes.CHECKOUT)]


def test_a_lock_that_cannot_be_taken_says_so_without_a_terminal(tmp_path, monkeypatch, logins) -> None:
    monkeypatch.setenv("AGENT_HOME", str(tmp_path))
    said: list[str] = []
    monkeypatch.setattr(window, "alert", said.append)
    released: list[FileLock] = []
    monkeypatch.setattr(FileLock, "release", released.append)
    home_lock = page_info(tmp_path).with_suffix(".lock")
    acquire = FileLock.acquire

    def refused(self) -> FileLock:
        if self.path == home_lock:
            raise PermissionError(13, "Access is denied", str(self.path))
        return acquire(self)

    monkeypatch.setattr(FileLock, "acquire", refused)
    with pytest.raises(PermissionError):
        cli.main(["start"])
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    try:
        assert cli.main(["start"]) == 1
        log = sys.stdout
    finally:
        monkeypatch.undo()
    log.close()
    path = tmp_path / "runtime" / "desktop" / "app.log"
    assert len(said) == 1 and str(path) in said[0]
    assert "PermissionError" in path.read_text(encoding="utf-8")
    assert released == [] and logins == [], "a lock never taken is not let go"


def test_a_crash_without_a_terminal_names_the_log(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("AGENT_HOME", str(tmp_path))
    said: list[str] = []
    monkeypatch.setattr(window, "alert", said.append)

    def broken(args, home, refuse, log=None, lock=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(welcome, "_start", broken)
    with pytest.raises(RuntimeError):
        welcome.main([])  # with a terminal the traceback is the message
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    try:
        assert welcome.main([]) == 1
        log = sys.stdout
    finally:
        monkeypatch.undo()
    log.close()
    path = tmp_path / "runtime" / "desktop" / "app.log"
    assert len(said) == 1 and str(path) in said[0]
    assert "RuntimeError: boom" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("argv, available, windowed", [
    ([], True, True), ([], False, False), (["--browser"], True, False), (["--no-browser"], True, False)])
def test_start_opens_the_window_when_it_can(tmp_path, monkeypatch, capsys, argv, available, windowed) -> None:
    import uvicorn

    monkeypatch.setenv("AGENT_HOME", str(tmp_path))
    monkeypatch.setattr(welcome.appwindow, "available", lambda: available)
    opened = threading.Event()
    monkeypatch.setattr(running.webbrowser, "open", lambda url: opened.set())
    in_window: list[str] = []
    monkeypatch.setattr(welcome, "_serve_in_window",
                        lambda app, server, sock, url, desktop, hidden=False: in_window.append(url))
    monkeypatch.setattr(uvicorn.Server, "run", lambda self, sockets=None: None)
    assert welcome.main(argv) == 0
    out = capsys.readouterr().out
    link = re.search(r"http://127\.0\.0\.1:\d+/#token=\S+", out).group(0)
    assert in_window == ([link] if windowed else [])
    assert ("Close the Mibo window to stop." in out) is windowed
    # The browser opens from a timer thread once the page listens; no start that skips it starts one.
    browser = not windowed and argv != ["--no-browser"]
    assert (opened.wait(5) if browser else opened.is_set()) is browser
    assert not (tmp_path / "runtime" / "desktop" / "welcome.json").exists()
