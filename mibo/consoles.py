"""No console window for any process the app starts while it runs without a console of its own (Windows only).

CREATE_NO_WINDOW is added in _winapi.CreateProcess, which every Python process start goes through, because SW_HIDE
is not enough where Windows Terminal takes over new consoles; the child keeps a console, so its output still returns.
"""
from __future__ import annotations

import subprocess

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# A start that asks for a console of its own, or for none at all, keeps what it asked for.
OWN = getattr(subprocess, "CREATE_NEW_CONSOLE", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)


def hush() -> None:
    """Without a console window of its own, every process this one starts from now on gets CREATE_NO_WINDOW,
    unless it asked for a console of its own."""
    if not NO_WINDOW:
        return
    import ctypes  # noqa: PLC0415 platform
    if ctypes.windll.kernel32.GetConsoleWindow():
        return
    import _winapi  # noqa: PLC0415 patched
    create = _winapi.CreateProcess

    def quiet(application, command, process_attrs, thread_attrs, inherit, flags, *rest):
        return create(application, command, process_attrs, thread_attrs, inherit,
                      flags if flags & OWN else flags | NO_WINDOW, *rest)

    _winapi.CreateProcess = quiet
