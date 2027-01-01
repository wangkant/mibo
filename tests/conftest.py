"""What every test shares: a home of its own, no network past this computer, no real credential store
or window, the small model catalogue in data/, the markers, and coroutine tests."""
from __future__ import annotations

import asyncio
import functools
import inspect
import ipaddress
import itertools
import json
import os
import socket
import socketserver
import sys
import webbrowser
from asyncio import proactor_events
from collections.abc import Iterator
from pathlib import Path

import pytest
from harness import drawn, split
from uvicorn import server as uvicorn_server

from mibo import guards as _guards
from mibo.feed import reactions as _reactions
from mibo.model import abilities as _abilities
from mibo.model import modelcatalog as _modelcatalog
from mibo.model import transport as _transport
from mibo.model.answer import exact_object
from mibo.safety import cardwait as _cardwait
from mibo.safety import review as _review
from mibo.shell import grants as _shell_grants
from mibo.shell import run as _shell_run
from mibo.shell import scratch as _scratch
from mibo.shell.office import design as _office_design
from mibo.shell.office import look as _look
from mibo.store import db as _db
from mibo.store import paths as _paths
from mibo.store import settingsfile as _settingsfile
from mibo.system import awake as _awake
from mibo.system import quiet as _quiet
from mibo.system import shown as _shown
from mibo.text import i18n as _i18n

SUITE = Path(__file__).resolve().parent
# The shared harness's fixtures (model, app, turn) for every folder.
pytest_plugins = ("harness.moved", "harness.fixtures")
# This system's name, read before any test stands in another.
SYSTEM = os.name
LOOPBACK_NAMES = {"localhost"}
# The files of the part of the suite this run is (--part), or None for all.
PART = pytest.StashKey[set | None]()


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--part", default="1/1", metavar="N/M",
                     help="only the test files of part N of M (harness/split.py), for M machines side by side")
    parser.addoption("--model-route", choices=("own", "plan"), default="own", help="how the scripted model is reached")


def pytest_configure(config: pytest.Config) -> None:
    number, _, count = config.getoption("--part").partition("/")
    config.stash[PART] = None if count == "1" else split.parts(int(count))[int(number) - 1]


def pytest_ignore_collect(collection_path: Path, config: pytest.Config) -> bool | None:
    part = config.stash[PART]
    return True if part is not None and collection_path.match("test_*.py") and collection_path not in part else None


class NetworkBlocked(RuntimeError):
    """A test reached for an address past this computer."""


@pytest.fixture(scope="session")
def _rooms(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """A new folder for each that asks, numbered here: tmp_path_factory.mktemp reads through every folder made before to
    find its number, and on Windows that took longer than many of the tests."""
    base = tmp_path_factory.mktemp("rooms")

    def rooms() -> Iterator[Path]:
        for number in itertools.count():
            room = base / str(number)
            room.mkdir()
            yield room
    return rooms()


@pytest.fixture(autouse=True)
def _one_home_at_a_time(_rooms: Iterator[Path]):
    """Each test gets a home of its own in the temporary folder: AGENT_HOME, paths.ROOT and the
    runtime folder point there, so nothing reaches the checkout's runtime/. A page a test starts takes
    its home's settings into the environment (engine/character.py); environment and roots are put back."""
    environment, from_file, root = dict(os.environ), set(_settingsfile.FROM_SETTINGS), _paths.ROOT
    own = next(_rooms)
    os.environ["AGENT_HOME"] = str(own)
    os.environ.pop("AGENT_RUNTIME_DIR", None)
    _paths.use_home(own)
    yield own
    # Every database a test opened is closed with it: a run of a thousand homes would hold three files open for each.
    for opened in list(_db._open):
        _db.close(Path(opened).parent)
    # And a page a test started is let go with it. What it left with the process would keep it for the rest of the
    # run, its connections and their threads too: what hears of the window in front, and the model clients kept for
    # its event loop (they hold the loop they are kept under). And a find's card would lend its chip to the next test's
    # find of the same address.
    _quiet._listeners.clear()
    _quiet._front_listeners.clear()
    _transport._clients.clear()
    _abilities.windows.clear()
    _abilities._silent.clear()
    _reactions.on_card.clear()
    for key in set(os.environ) - set(environment):
        del os.environ[key]
    os.environ.update(environment)
    _settingsfile.FROM_SETTINGS.clear()
    _settingsfile.FROM_SETTINGS.update(from_file)
    # A test may still be standing in another system's name here (its monkeypatch is put back later), and
    # before Python 3.12 a path cannot be made under a foreign name.
    with pytest.MonkeyPatch.context() as real:
        real.setattr(os, "name", SYSTEM)
        _paths.use_home(root)


@pytest.fixture(autouse=True)
def _small_model_catalogue(monkeypatch):
    """Tests read the small model catalogue in data/, not the snapshot a release refreshes."""
    monkeypatch.setattr(_modelcatalog, "PATH", SUITE / "data" / "modelcatalog.json")


@pytest.fixture(autouse=True)
def _the_catalogs_own_words(monkeypatch):
    """A page a test starts names the Recycle Bin as this system does (i18n.speak_here), in that test alone."""
    monkeypatch.setattr(_i18n, "_system", "win32")


@pytest.fixture(autouse=True)
def _only_what_the_page_was_drawn_with(monkeypatch):
    """Nothing is asked of the person or kept in a chat that the page was never drawn with (harness/drawn.py)."""
    new = drawn.watched(monkeypatch)
    yield
    assert new == [], "\n".join(new)


# The floors that run under both guardrail sets (guards.py): their folders, and the manifest's lists of those floors.
TWICE = ("asked", "grants", "injection", "private", "secrets", "able")


@functools.cache
def _set_lists() -> tuple[dict[str, str], dict[str, set[str]]]:
    """The manifest's tests by floor, and its "sets": full_only, lean_only and once."""
    manifest = json.loads((SUITE / "floors" / "manifest.json").read_text(encoding="utf-8"))
    named = {node: floor for floor, nodes in manifest["floors"].items() for node in nodes}
    return named, {key: set(manifest["sets"][key]) for key in ("full_only", "lean_only", "once")}


def _sets_of(node: str) -> tuple[str, ...]:
    """The guardrail sets a test runs under: both for a floor of TWICE, one when a list says so, else the full set."""
    named, lists = _set_lists()
    file = node.split("::")[0]
    floor = file.split("/")[2] if file.startswith("tests/floors/") else named.get(node, "")
    if floor not in TWICE or file in lists["once"] or node in lists["once"]:
        return (_guards.FULL,)
    if file in lists["full_only"] or node in lists["full_only"]:
        return (_guards.FULL,)
    if file in lists["lean_only"] or node in lists["lean_only"]:
        return (_guards.LEAN,)
    return _guards.SETS


# What calls tools, reads a stream or stops one runs by the ChatGPT plan as well (harness/plan.py).
BY_PLAN = frozenset(f"tests/{name}.py" for name in (
    "interface/page_chat/test_failed_model_calls", "interface/page_chat/test_page_chat",
    "layers/chat/test_a_first_run_they_watch", "layers/chat/test_a_reply_is_heard_as_it_is_written", "layers/chat/test_checks",
    "layers/chat/test_live_step_kept", "layers/mcp/test_mcp_server_calls",
    "layers/tool/test_calls_checked", "layers/tool/test_calls_with_no_answer", "layers/tool/test_forgiving_calls",
    "layers/tool/test_found_tools", "layers/tool/test_read_pictures",
    "layers/memory/test_memory_updated"))


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """A floor runs under each guardrail set it holds in (`guard_set`), a file of BY_PLAN by both routes to a model."""
    if metafunc.definition.nodeid.split("::")[0] in BY_PLAN and "model_route" in metafunc.fixturenames:
        metafunc.parametrize("model_route", ("own", "plan"), indirect=True)
    sets = _sets_of(metafunc.definition.nodeid.split("[")[0])
    if sets != (_guards.FULL,):
        metafunc.parametrize("guard_set", sets, indirect=True)


@pytest.fixture(autouse=True)
def guard_set(request, monkeypatch) -> str:
    """The guardrail set a test runs under, the full one unless a floor runs under both; the tests' own list of strong
    models (data/guardsets.json) in place of the bundled one. Lean pins guards.now, whatever the models."""
    monkeypatch.setattr(_guards, "PATH", SUITE / "data" / "guardsets.json")
    which = getattr(request, "param", _guards.FULL)
    if which == _guards.LEAN:
        monkeypatch.setattr(_guards, "now", lambda workspace=None: _guards.LEAN)
        monkeypatch.setattr(_review, "review", _in_the_lean_shape(_review.review))
        monkeypatch.setattr(_review, "second", _agrees)
    return which


async def _agrees(*_args) -> bool:
    """The floors' stand-in reviewers answer the first reading alone: the second look (review.second) agrees with its go,
    but in the floors about it, which put the real one back."""
    return True


_agrees.real = _review.second


def _in_the_lean_shape(review):
    """The floors' stand-in reviewers answer the full policy's object; under the lean set the same answer is given in
    the lean policy's shape: its four checks as the one `asked`, true when all four are. An answer that leaves a check
    out, or is no object, is passed on as it is, so what a floor says of a broken answer holds in both sets."""
    def lean(answer):
        value = exact_object(answer) if isinstance(answer, str) else None
        if value is None or not set(_review.CHECKS) <= set(value):
            return answer
        checks = [value.pop(check) for check in _review.CHECKS]
        # A check that is no boolean stays one that is not, so the answer is as broken in this shape.
        odd = [check for check in checks if not isinstance(check, bool)]
        return json.dumps({**value, "asked": odd[0] if odd else all(checks)}, ensure_ascii=False)

    async def reviewed(request, action, *, ask, **more):
        async def answered(system, messages):
            return lean(await ask(system, messages))
        answered.room = getattr(ask, "room", _review.ROOM_LEAST)
        return await review(request, action, ask=answered, **more)
    return reviewed


@pytest.fixture(autouse=True)
def _questions_asked_stay_in_their_test(monkeypatch) -> None:
    """What a turn asked is kept by (chat, turn token) until its record takes it (cardwait.exchange): a test run
    under both guardrail sets reuses its tokens, so each run starts with none. Nor do the reviewer's passes and refusals of
    a day add up over a whole run of tests, which would reach its cap (review.Tally)."""
    monkeypatch.setattr(_cardwait, "_TOLD", {})
    for name, none in vars(_review.Tally()).items():
        if name != "lock":
            monkeypatch.setattr(_review.TALLY, name, none)


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return False
    return True


def _name(host) -> str:
    return host.decode("ascii", "replace") if isinstance(host, bytes) else str(host)


def _loopback(host) -> bool:
    host = _name(host)
    if _is_ip(host):
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    return host.lower().rstrip(".") in LOOPBACK_NAMES


# Addresses past loopback that code under test asked for and was refused, for the run's summary.
REFUSED: list[str] = []


@pytest.fixture(autouse=True)
def _loopback_only(monkeypatch: pytest.MonkeyPatch):
    """No test reaches past this computer: connecting to, or looking up, anything but loopback raises
    NetworkBlocked. A test that meets it fails; code that swallows it is named in the run's summary."""

    def refuse(where) -> None:
        REFUSED.append(_name(where[0] if isinstance(where, tuple) else where))
        raise NetworkBlocked(f"a test reached the network: {_name(where)}")

    def check(sock, address) -> None:
        if sock.family in (socket.AF_INET, socket.AF_INET6) and not _loopback(address[0]):
            refuse(address)

    def guard(real):
        def connect(sock, address):
            check(sock, address)
            return real(sock, address)
        return connect

    def guard_loop(real):
        def sock_connect(loop, sock, address):
            check(sock, address)
            return real(loop, sock, address)
        return sock_connect

    real_lookup = socket.getaddrinfo

    def lookup(host, *rest, **named):
        # Turning an address written as numbers into itself asks no server.
        if host is not None and not _loopback(host) and not _is_ip(_name(host)):
            refuse(host)
        return real_lookup(host, *rest, **named)

    # A proxy on this computer (a local Clash or Mihomo, set in the environment or Windows' settings) is loopback
    # too, and would carry a request past it: none is used. A "no" entry also keeps urllib off the registry's proxy.
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setattr(socket.socket, "connect", guard(socket.socket.connect))
    monkeypatch.setattr(socket.socket, "connect_ex", guard(socket.socket.connect_ex))
    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    # Windows' asyncio loop connects through the I/O completion port, not socket.connect.
    monkeypatch.setattr(proactor_events.BaseProactorEventLoop, "sock_connect",
                        guard_loop(proactor_events.BaseProactorEventLoop.sock_connect))


def pytest_terminal_summary(terminalreporter) -> None:
    """One line naming the addresses code under test asked for and was refused."""
    if REFUSED:
        counts = {host: REFUSED.count(host) for host in dict.fromkeys(REFUSED)}
        terminalreporter.write_line("refused past loopback: " + ", ".join(
            f"{host} x{count}" for host, count in sorted(counts.items(), key=lambda kv: -kv[1])))


@pytest.fixture(autouse=True)
def _no_update_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test asks PyPI; tests/parts/packaging/test_update_notice.py turns the check back on."""
    monkeypatch.setenv("UPDATE_CHECK_ENABLED", "false")


@pytest.fixture(autouse=True)
def _no_browser_started(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test opens a window of this person's browser, which open does for a page on Windows (system/browser.py): one that
    gets that far fails."""
    if sys.platform == "win32":
        def refuse(command) -> None:
            raise AssertionError(f"a test started {command[0]}")
        monkeypatch.setattr("mibo.system.browser._start", refuse)


@pytest.fixture(autouse=True)
def _no_real_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test places an entry on a real folder or key of this computer (shell/guards.py): only the test's own home is
    guarded; the guards' tests lay out stand-ins of their own."""
    monkeypatch.setenv("MIBO_GUARD_PLACES", "")


@pytest.fixture(autouse=True)
def _own_folders_of_the_test(_rooms: Iterator[Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """The person's own folders (shell/grants.KNOWN) are empty ones of the test's, never this computer's, as
    tools/scratchhome.py stands them in: Windows resolves a known folder once a process, from USERPROFILE as it is
    then, so a test that had moved USERPROFILE left its own Documents to every later test of its worker. A test lays
    out a profile of its own with harness/folders.py."""
    root = next(_rooms)
    for name in _shell_grants.DIRS:
        (root / name).mkdir()
    monkeypatch.setenv(_shell_grants.DIRS_ENV, os.pathsep.join(str(root / name) for name in _shell_grants.DIRS))


@pytest.fixture(autouse=True)
def _nothing_opened_on_the_desk(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test opens a page in this computer's browser, nor on macOS and Linux a file in its program: it finds none
    there. On Windows a test stands in for os.startfile itself."""
    monkeypatch.setattr(webbrowser, "open", lambda *args, **named: False)
    monkeypatch.setattr(_shown, "_run", lambda *command: False)
    # What opens a file differs from one computer to the next.
    monkeypatch.setattr(_shown, "program_for", lambda path: "")


@pytest.fixture(autouse=True)
def _the_computer_sleeps_as_it_would(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test asks this computer to stay awake (system/awake.py): the hold is a stand-in that holds nothing;
    tests/parts/system/test_kept_awake.py checks the real one against stand-ins of each system's calls."""
    monkeypatch.setattr(_awake, "_hold", lambda: None)
    monkeypatch.setattr(_awake, "_count", 0)
    monkeypatch.setattr(_awake, "_release", None)


@pytest.fixture(autouse=True)
def _no_pictures_of_documents(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test starts the installed browser to draw a deck or a document it made (shell/office/look.py); the browser
    tests of those pictures put the drawing back."""
    async def none(home, path, only=None) -> list:
        return []
    monkeypatch.setattr(_look, "pictures", none)


@pytest.fixture(scope="session", autouse=True)
def _scratch_in_the_runs_folder(tmp_path_factory):
    """The chats' scratch folders (shell/scratch.py) are made in the run's own temporary folder, which pytest clears,
    not in this computer's."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_scratch, "BASE", tmp_path_factory.mktemp("scratch"))
        yield


class _SoonerAsyncio:
    """asyncio as uvicorn's server uses it, each of its waits a tenth as long."""

    def __getattr__(self, name: str):
        return getattr(asyncio, name)

    @staticmethod
    async def sleep(seconds: float) -> None:
        await asyncio.sleep(seconds / 10)


@pytest.fixture(scope="session", autouse=True)
def _servers_without_waits() -> Iterator[None]:
    """The page's server looks for its end every tenth of a second and gives its connections another tenth, which over the
    suite's two thousand apps is minutes. The stand-in services send what they write at once: Linux holds a small write
    back 40 ms until the one before it is received."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(uvicorn_server, "asyncio", _SoonerAsyncio())
        patch.setattr(socketserver.StreamRequestHandler, "disable_nagle_algorithm", True)
        yield


@pytest.fixture(autouse=True)
def _no_credential_store(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test writes to this computer's credential store (store/secretstore.py): a dictionary stands in."""
    import keyring

    from mibo.store import secretstore
    held: dict = {}
    monkeypatch.setattr(secretstore, "_known", {})
    monkeypatch.setattr(keyring, "get_password", lambda service, name: held.get((service, name)))
    monkeypatch.setattr(keyring, "set_password", lambda service, name, value: held.__setitem__((service, name), value))
    monkeypatch.setattr(keyring, "delete_password", lambda service, name: held.pop((service, name)))


@pytest.fixture(autouse=True, scope="session")
def _documents_on_a4() -> Iterator[None]:
    """Documents on A4 whatever the paper of the region the suite runs in, so a document made once for a whole
    module is the same as one made in a test."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_office_design, "regional_paper", lambda: "a4")
        yield


@pytest.fixture(autouse=True)
def _same_on_every_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """English output whatever the system language, no waiting on the disk (no test checks that a write
    was flushed), and not as an administrator, whoever runs the suite: the app starts no local program
    of a connector while it is elevated, and CI's Windows runner is."""
    monkeypatch.setenv("AGENT_LANG", "en")
    monkeypatch.setattr(os, "fsync", lambda fd: None)
    monkeypatch.setattr(_shell_run, "elevated", lambda: False)
    # A browser test draws no window, not even a minimized one, on the desk of whoever runs the suite.
    monkeypatch.setenv("PERSONA_BROWSER_HEADLESS", "1")


@pytest.fixture
def tmp(tmp_path: Path) -> Path:
    """The per-test scratch directory the floor files take as `tmp`; every other file takes `tmp_path`
    (parts/suite/test_hygiene.py)."""
    return tmp_path


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Everything under floors/ and every test floors/manifest.json names carries the `floor` marker."""
    manifest = json.loads((SUITE / "floors" / "manifest.json").read_text(encoding="utf-8"))
    named = {node for nodes in manifest["floors"].values() for node in nodes}
    for item in items:
        if item.nodeid.startswith("tests/floors/") or item.nodeid.split("[")[0] in named:
            item.add_marker(pytest.mark.floor)


def pytest_runtest_setup(item: pytest.Item) -> None:
    """A test that drives a real window, pointer or keys runs only in the sandbox on CI."""
    if item.get_closest_marker("window") and not (
            os.environ.get("CI") == "true" and os.environ.get("MIBO_SANDBOX") == "1"):
        pytest.fail("window tests run only in the sandbox (CI=true and MIBO_SANDBOX=1)", pytrace=False)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item):
    """With MIBO_REQUIRE_BROWSER=1 (CI), a browser test that skips fails instead, so coverage is not lost; but for
    one that skips because the runner cannot draw a 3D model in time or tests a part only Windows has
    (harness.skips)."""
    from harness.skips import CANNOT_DRAW, WINDOWS_ONLY
    report = yield
    if (report.skipped and item.get_closest_marker("browser") and os.environ.get("MIBO_REQUIRE_BROWSER") == "1"
            and not str(report.longrepr[2]).removeprefix("Skipped: ").startswith((CANNOT_DRAW, WINDOWS_ONLY))):
        # A skip's report is (file, line, reason).
        report.outcome = "failed"
        report.longrepr = f"MIBO_REQUIRE_BROWSER=1, and this test skipped: {report.longrepr[2]}"
    return report


def pytest_pyfunc_call(pyfuncitem: pytest.Function):
    """Run an `async def` test on its own event loop, so pytest stays the only test dependency."""
    if not inspect.iscoroutinefunction(pyfuncitem.obj):
        return None
    arguments = {
        name: pyfuncitem.funcargs[name]
        for name in pyfuncitem._fixtureinfo.argnames
    }
    asyncio.run(pyfuncitem.obj(**arguments))
    return True
