"""Runs one script of the model's: `python __main__.py [--held] <script>`, or `-m mibo.shell.bench` in the packaged app.

`--held` says that the system itself keeps the script to its folder. Without it, on a system that has no such wall, an
audit hook refuses what would leave the folder: another program, the network, native code, a file written elsewhere. It keeps
a mistake in; a script written to get past it can, so the app has such a script read and judged first (Shell.make)."""
import builtins
import io
import json
import logging
import os
import runpy
import signal
import sys
import tempfile
import traceback

# sys.audit's events (docs.python.org/3/library/audit_events.html), by what they do.
_REACHES_OUT = {"socket.connect", "socket.bind", "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr",
                "socket.getnameinfo", "socket.sendto", "socket.sendmsg", "subprocess.Popen", "_winapi.CreateProcess",
                "os.system", "os.exec", "os.fork", "os.forkpty", "os.posix_spawn", "os.spawn", "os.startfile",
                "os.startfile/2", "os.kill", "pty.spawn", "ctypes.dlopen", "ctypes.dlsym", "ctypes.dlsym/handle",
                "ctypes.call_function", "winreg.CreateKey", "winreg.SetValue", "winreg.DeleteKey", "winreg.DeleteValue"}
_CHANGES = {"os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.link", "os.symlink", "os.chmod", "os.chown", "os.truncate",
            "os.utime", "shutil.rmtree"}
# Python's copy on Windows, which opens neither file by `open`.
_COPIES = "_winapi.CopyFile2"
_WRITES = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
# What `import ctypes` itself looks up, for numpy and others that only name it.
_LOOKED_UP = {"GetLastError"}


def _hold(folders, closed) -> None:
    def named(path) -> str:
        return os.path.normcase(os.path.realpath(os.fsdecode(path))) + os.sep

    inside, shut = tuple(map(named, folders)), tuple(map(named, closed))

    def ours(path) -> bool:
        return path is None or isinstance(path, int) or named(path).startswith(inside) or os.fsdecode(path) == os.devnull

    def hook(event, args) -> None:
        if event == "open" and (args[2] or 0) & _WRITES and not ours(args[0]):
            raise PermissionError(f"only this folder can be written: {args[0]}")
        if event == _COPIES and not ours(args[1]):
            raise PermissionError(f"only this folder can be written: {args[1]}")
        if event in ("open", "os.listdir", "os.scandir", _COPIES) and shut and isinstance(args[0], (str, bytes, os.PathLike)) and (
                named(args[0]).startswith(shut)):
            raise PermissionError(f"closed to you: {args[0]}")
        if event == "import" and args[1] and ours(args[1]) and not args[1].endswith((".py", ".pyc")):
            raise PermissionError(f"no native module of its own: {args[1]}")
        if event in _REACHES_OUT and not _of_ctypes(event, args):
            raise PermissionError(f"not here: {event} (no network, no other program, no native library)")
        if event in _CHANGES and not all(ours(one) for one in args if isinstance(one, (str, bytes, os.PathLike))):
            raise PermissionError(f"only this folder can be changed: {args[0]}")
    sys.addaudithook(hook)


def _noting(here: str) -> list[str]:
    """The files opened to be read that are neither in `here` nor of this Python or the system, as they come."""
    system = (os.environ["SYSTEMROOT"],) if sys.platform == "win32" else ("/System", "/Library", "/usr", "/etc", "/lib", "/proc", "/dev")
    own, noted = tuple(os.path.normcase(os.path.realpath(one)) + os.sep for one in (here, sys.prefix, sys.base_prefix, *system)), []

    def hook(event, args) -> None:
        if (event == _COPIES or (event == "open" and not (args[2] or 0) & _WRITES)) and isinstance(args[0], str) and args[0] not in noted and len(noted) < 500 and not (
                os.path.normcase(os.path.abspath(args[0])).startswith(own)):
            noted.append(args[0])
    sys.addaudithook(hook)
    return noted


def _of_ctypes(event, args) -> bool:
    if event == "ctypes.dlopen":
        return args[0] is None or os.path.basename(str(args[0])).lower().startswith(("python", "libpython", "kernel32"))
    return event == "ctypes.dlsym" and args[1] in _LOOKED_UP


def _text_is_utf8() -> None:
    """A text file a script opens is UTF-8 unless it says otherwise, on Windows too, and so is what it prints."""
    opened = io.open

    def utf8(file, mode="r", buffering=-1, encoding=None, *more, **named):
        return opened(file, mode, buffering, encoding or (None if "b" in mode else "utf-8"), *more, **named)
    builtins.open = io.open = utf8
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)


def main() -> int:
    words = sys.argv[1:]
    held = words[:1] == ["--held"]
    script = words[-1]
    from mibo.shell.bench import workshop  # noqa: PLC0415 start
    sys.modules["workshop"] = workshop
    workshop.connect()
    _text_is_utf8()
    # It would name every one of the fonts it is given that this system has not (workshop.MATPLOTLIB).
    logging.lastResort.addFilter(lambda said: said.name != "matplotlib.font_manager")
    if hasattr(signal, "alarm"):
        # The app ends it at its time; this is for when the app itself is gone.
        signal.alarm(int(os.environ.get("MIBO_BENCH_SECONDS", "600")) + 60)
    here = os.getcwd()
    sys.path.insert(0, here)
    if not held:
        _hold([here, tempfile.gettempdir()], json.loads(os.environ["MIBO_BENCH_CLOSED"]))
    noted = _noting(here)
    sys.argv = [script]
    try:
        runpy.run_path(script, run_name="__main__")
    except SystemExit as e:
        if e.code is None or isinstance(e.code, int):
            return e.code or 0
        print(e.code, file=sys.stderr)
        return 1
    except BaseException as e:
        # From the script's own first line: how it was started is no concern of its writer's.
        frame = e.__traceback__
        while frame is not None and frame.tb_frame.f_code.co_filename != script:
            frame = frame.tb_next
        traceback.print_exception(type(e), e, frame or e.__traceback__)
        return 1
    finally:
        workshop.tell(read=[os.path.abspath(path) for path in noted])
    return 0


if __name__ == "__main__":
    if not __package__:
        sys.path[0] = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    raise SystemExit(main())
