"""Run without a console (pythonw, a packaged shell), the app starts console programs with no window of their own:
every start through subprocess or _winapi, the app's and its libraries', passes through one place (consoles.hush).
The scan of mibo/ looks for starts that go around subprocess and _winapi (os.system, os.spawn*, os.exec*,
Windows' CreateProcess* and WinExec called directly) and for the flag hush adds named again."""
from __future__ import annotations

import ast
import ctypes
import subprocess
import sys
import textwrap
import types
from pathlib import Path

from mibo import consoles

PACKAGE = Path(consoles.__file__).resolve().parent
NO_WINDOW, NEW_CONSOLE = 0x08000000, 0x00000010
# Starts that do not pass through CreateProcess in _winapi: the C runtime's own (os.system, os.spawn*, os.exec*)
# and Windows' called directly.
AROUND = ("os.system", "os.spawn", "os.exec", "os.posix_spawn", "CreateProcessW", "CreateProcessA",
          "WinExec")


def _stand_in(monkeypatch, window: int = 0) -> list:
    """A stand-in _winapi whose CreateProcess records the flags each start reaches Windows with, in a process whose
    console window is `window` (0: none)."""
    started = []
    fake = types.ModuleType("_winapi")
    fake.CreateProcess = lambda application, command, pa, ta, inherit, flags, env, cwd, startup: started.append(
        (command, flags))
    monkeypatch.setitem(sys.modules, "_winapi", fake)
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(kernel32=types.SimpleNamespace(
        GetConsoleWindow=lambda: window)), raising=False)
    monkeypatch.setattr(consoles, "NO_WINDOW", NO_WINDOW)
    monkeypatch.setattr(consoles, "OWN", NEW_CONSOLE | 0x00000008)
    return started


def test_after_hush_every_start_has_no_console_window_unless_it_asked_for_a_console(monkeypatch) -> None:
    started = _stand_in(monkeypatch)
    consoles.hush()
    create = sys.modules["_winapi"].CreateProcess
    create(None, "powershell -Command Get-Date", None, None, False, 0, None, None, None)
    create(None, "node driver.js", None, None, False, 0x00000200, None, None, None)
    create(None, "cmd /k", None, None, False, NEW_CONSOLE, None, None, None)
    assert started == [("powershell -Command Get-Date", NO_WINDOW), ("node driver.js", NO_WINDOW | 0x00000200),
                       ("cmd /k", NEW_CONSOLE)]


def test_in_a_terminal_what_it_starts_shares_the_terminals_window(monkeypatch) -> None:
    started = _stand_in(monkeypatch, window=0x1234)
    consoles.hush()
    sys.modules["_winapi"].CreateProcess(None, "powershell", None, None, False, 0, None, None, None)
    assert started == [("powershell", 0)]


def test_the_package_hushes_itself_when_it_is_imported_without_a_console(tmp_path) -> None:
    """In a fresh interpreter with no console window, as pythonw starts it, importing mibo is enough."""
    out = tmp_path / "flags.txt"
    script = textwrap.dedent(f"""
        import ctypes, subprocess, sys, types
        subprocess.CREATE_NO_WINDOW, subprocess.CREATE_NEW_CONSOLE, subprocess.DETACHED_PROCESS = {NO_WINDOW}, 16, 8
        ctypes.windll = types.SimpleNamespace(kernel32=types.SimpleNamespace(GetConsoleWindow=lambda: 0))
        fake = types.ModuleType("_winapi")
        seen = []
        fake.CreateProcess = lambda *args: seen.append(args[5])
        sys.modules["_winapi"] = fake
        import mibo
        fake.CreateProcess(None, "powershell", None, None, False, 0, None, None, None)
        open({str(out)!r}, "w").write(str(seen))
    """)
    subprocess.run([sys.executable, "-c", script], cwd=PACKAGE.parent, check=True, timeout=60)
    assert out.read_text() == f"[{NO_WINDOW}]"


# The one hush covers, and what a program is started in (shell/winwall.py), which starts none.
NOT_A_START = ("_winapi.CreateProcess", ".CreateProcessSecurityEnvironment")


def _starts_around_hush(tree: ast.AST) -> list[tuple[int, str]]:
    """Each start in `tree` that consoles.hush does not cover, or that names the flag hush already adds: (line, why)."""
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = ast.unparse(node.func)
        if any(name == a or name.startswith(a) or name.endswith("." + a) for a in AROUND):
            found.append((node.lineno, f"{name} goes around CreateProcess in _winapi"))
        elif "CreateProcess" in name.rsplit(".", 1)[-1] and not name.endswith(NOT_A_START) and not any(
                "CREATE_NO_WINDOW" in ast.unparse(a) for a in (*node.args, *(k.value for k in node.keywords))):
            # Windows' own CreateProcess* is not hushed: a start through it asks for no window itself.
            found.append((node.lineno, f"{name} starts a process without CREATE_NO_WINDOW"))
        flags = next((k.value for k in node.keywords if k.arg == "creationflags"), None)
        if flags is not None and ("NO_WINDOW" in ast.unparse(flags) or str(NO_WINDOW) in ast.unparse(flags)):
            found.append((node.lineno, "sets the flag consoles.hush already adds"))
    return found


def test_no_start_in_the_package_goes_around_hush_or_sets_its_flag_again() -> None:
    found = [f"{path.relative_to(PACKAGE.parent).as_posix()}:{line} {why}"
             for path in sorted(PACKAGE.rglob("*.py"))
             for line, why in _starts_around_hush(ast.parse(path.read_text(encoding="utf-8")))]
    assert found == [], found


def test_the_scan_finds_each_start_that_could_open_a_console_window_or_names_the_flag_twice() -> None:
    caught = textwrap.dedent("""
        subprocess.run(["ffmpeg"], creationflags=consoles.NO_WINDOW)
        subprocess.Popen(["node"], creationflags=subprocess.CREATE_NO_WINDOW | 0x200)
        os.system("dir")
        k32.CreateProcessAsUserW(token, None, line, None, None, True, CREATE_SUSPENDED, None, None, s, i)
        advapi.CreateProcessWithTokenW(token, 0, None, line, 0, None, None, s, i)
        os.spawnl(os.P_NOWAIT, "cmd")
        k32.WinExec(b"cmd", 1)
    """)
    passed = textwrap.dedent("""
        subprocess.run(["ffmpeg"], capture_output=True)
        subprocess.Popen(["node"], creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        k32.CreateProcessAsUserW(token, None, line, None, None, True, CREATE_SUSPENDED | CREATE_NO_WINDOW, None)
        _winapi.CreateProcess(None, "cmd", None, None, False, 0, None, None, None)
        model.CreateProcessSecurityEnvironment(spec, len(spec), 0, made)
    """)
    found = sorted(_starts_around_hush(ast.parse(caught)))
    assert [line for line, _ in found] == [2, 3, 4, 5, 6, 7, 8]
    # One case of each kind, for its own reason: by name, by prefix, by attribute, Windows' own, the flag again.
    assert found[2][1] == "os.system goes around CreateProcess in _winapi"
    assert found[5][1] == "os.spawnl goes around CreateProcess in _winapi"
    assert found[6][1] == "k32.WinExec goes around CreateProcess in _winapi"
    assert found[3][1] == "k32.CreateProcessAsUserW starts a process without CREATE_NO_WINDOW"
    assert found[0][1] == "sets the flag consoles.hush already adds"
    assert _starts_around_hush(ast.parse(passed)) == []
