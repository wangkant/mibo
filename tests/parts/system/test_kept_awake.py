"""The computer kept from idle sleep (system/awake.py) as Codex's sleep inhibitor keeps it, each system's calls stood in
for: Windows' power request, macOS' IOKit assertion, Linux's systemd-inhibit or gnome-session-inhibit. One hold for runs
that overlap, let go when the last ends however it ends; none with the switch off; a run goes on where none can be had."""
from __future__ import annotations

import asyncio
import ctypes
import subprocess
import sys
from types import SimpleNamespace

import pytest

from mibo.store.appfiles import save_app_settings
from mibo.system import awake

# The real hold, before the suite stands it in (conftest._the_computer_sleeps_as_it_would).
HOLD = awake._hold


class Fn:
    """A stand-in for a function of a system library: its calls, and what it answers."""

    def __init__(self, answer=None, does=None) -> None:
        self.calls, self.answer, self.does = [], answer, does

    def __call__(self, *args):
        self.calls.append(args)
        if self.does:
            self.does(*args)
        return self.answer


@pytest.fixture
def holds(monkeypatch):
    seen = []

    def hold():
        seen.append("taken")
        return lambda: seen.append("given")
    monkeypatch.setattr(awake, "_hold", hold)
    return seen


def test_runs_that_overlap_share_one_hold_let_go_when_the_last_ends_even_by_an_error(holds) -> None:
    with awake.held():
        with pytest.raises(RuntimeError), awake.held():
            assert holds == ["taken"]
            raise RuntimeError
        assert holds == ["taken"]
    assert holds == ["taken", "given"]
    with awake.held():
        pass
    assert holds == ["taken", "given", "taken", "given"]


def test_with_the_switch_off_nothing_is_held(holds, tmp_path) -> None:
    assert awake.wanted(tmp_path) is True
    save_app_settings(tmp_path, awake=False)
    with awake.held(awake.wanted(tmp_path)):
        pass
    assert holds == []


async def test_a_cancelled_run_lets_it_go(holds) -> None:
    async def run() -> None:
        with awake.held():
            await asyncio.sleep(30)
    task = asyncio.create_task(run())
    await asyncio.sleep(0)
    assert holds == ["taken"]
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert holds == ["taken", "given"]


def test_a_run_goes_on_where_no_hold_can_be_had(monkeypatch) -> None:
    def refused():
        raise OSError("no power requests here")
    monkeypatch.setattr(awake, "_hold", refused)
    with awake.held():
        ran = True
    assert ran and awake._count == 0


def _kernel(monkeypatch, set_answer: int = 1) -> SimpleNamespace:
    kernel = SimpleNamespace(PowerCreateRequest=Fn(answer=0x55), PowerSetRequest=Fn(answer=set_answer),
                             PowerClearRequest=Fn(answer=1), CloseHandle=Fn(answer=1))
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WinDLL", lambda name, use_last_error: kernel, raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 5, raising=False)
    monkeypatch.setattr(ctypes, "WinError", lambda code: OSError(code, "denied"), raising=False)
    return kernel


def test_on_windows_a_system_required_power_request_is_set_and_cleared(monkeypatch) -> None:
    kernel = _kernel(monkeypatch)
    release = HOLD()
    ((given,),) = kernel.PowerCreateRequest.calls
    context = given._obj
    assert (context.version, context.flags, context.reason.simple) == (0, 1, awake.REASON)
    assert kernel.PowerSetRequest.calls == [(0x55, 1)] and kernel.PowerClearRequest.calls == []
    release()
    assert kernel.PowerClearRequest.calls == [(0x55, 1)] and kernel.CloseHandle.calls == [(0x55,)]


def test_on_windows_a_request_windows_refuses_is_closed(monkeypatch) -> None:
    kernel = _kernel(monkeypatch, set_answer=0)
    with pytest.raises(OSError):
        HOLD()
    assert kernel.CloseHandle.calls == [(0x55,)]


def _mac(monkeypatch, failed: int = 0) -> SimpleNamespace:
    made, strings = iter((0x10, 0x20)), []

    def string(alloc, text, encoding):
        strings.append((text, encoding))
        return next(made)
    iokit = SimpleNamespace(IOPMAssertionCreateWithName=Fn(failed, lambda kind, level, name, ident: setattr(ident._obj, "value", 7)),
                            IOPMAssertionRelease=Fn(0))
    cf = SimpleNamespace(CFStringCreateWithCString=string, CFRelease=Fn())
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(ctypes, "CDLL", lambda path: iokit if path == awake.IOKIT else cf)
    return SimpleNamespace(iokit=iokit, cf=cf, strings=strings)


def test_on_a_mac_an_idle_sleep_assertion_is_taken_and_released(monkeypatch) -> None:
    mac = _mac(monkeypatch)
    release = HOLD()
    assert mac.strings == [(b"PreventUserIdleSystemSleep", awake.CF_UTF8),
                                                      (awake.REASON.encode(), awake.CF_UTF8)]
    ((kind, level, name, _ident),) = mac.iokit.IOPMAssertionCreateWithName.calls
    assert (kind, level, name) == (0x10, 255, 0x20) and mac.cf.CFRelease.calls == [(0x10,), (0x20,)]
    release()
    assert mac.iokit.IOPMAssertionRelease.calls == [(7,)]


def test_on_a_mac_a_refused_assertion_is_an_error(monkeypatch) -> None:
    mac = _mac(monkeypatch, failed=0xE00002C2)
    with pytest.raises(OSError):
        HOLD()
    assert mac.cf.CFRelease.calls == [(0x10,), (0x20,)]


class Blocker:
    def __init__(self, ended: int | None) -> None:
        self.ended, self.stdin, self.steps = ended, SimpleNamespace(close=lambda: self.steps.append("closed")), []

    def poll(self):
        return self.ended

    def kill(self) -> None:
        self.steps.append("killed")

    def wait(self) -> int:
        self.steps.append("waited")
        return -9


@pytest.mark.parametrize("systemd", ["missing", "ends at once"])
def test_on_linux_gnome_session_inhibit_stands_in_for_a_systemd_inhibit_that_cannot(monkeypatch, systemd) -> None:
    started, blocker = [], Blocker(None)

    def popen(command, **options):
        started.append(command)
        assert options["stdin"] == subprocess.PIPE
        if command[0] == "systemd-inhibit":
            if systemd == "missing":
                raise FileNotFoundError(command[0])
            return Blocker(1)
        return blocker
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "Popen", popen)
    release = HOLD()
    assert [command[0] for command in started] == ["systemd-inhibit", "gnome-session-inhibit"]
    assert "--what=idle" in started[0] and started[1][1:3] == ("--inhibit", "idle")
    # Each blocker is `cat` on the app's pipe: it ends with the app.
    assert all(command[-1] == "cat" for command in started)
    release()
    assert blocker.steps == ["closed", "killed", "waited"]


def test_on_linux_with_neither_nothing_is_held_and_that_is_told_once(monkeypatch, caplog) -> None:
    def popen(command, **options):
        raise FileNotFoundError(command[0])
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(awake, "_hold", HOLD)
    monkeypatch.setattr(awake, "_missing_told", False)
    for _ in range(3):
        with awake.held():
            assert awake._release is None
    assert awake._count == 0
    assert [r.getMessage() for r in caplog.records if r.name == "agent.awake"] == [
        "no sleep hold: neither systemd-inhibit nor gnome-session-inhibit runs here"]
