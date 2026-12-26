"""The workshop: a Python script of the model's, run on the app's own Python in the chat's scratch folder, with the
libraries the app carries, so it works on a computer that has no Python and no Office.

The system holds it: it writes in that folder alone and reaches no network, so nothing is asked (wall.py, winwall.py).
Where the system cannot (`holds`), it is first read and judged as any command that runs code is (Shell.make), and runs at low
integrity on Windows and everywhere under the audit hook of bench/__main__.py, which keeps mistakes in and is no wall.
A page it wants drawn it asks the app for, by its own output and input: the app opens no file for it."""
from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import IO

from mibo.shell import confine, posixrun, run, scratch, wall, winwall
from mibo.shell.output import Kept, hide_secret_names

BENCH = Path(__file__).resolve().parent / "bench" / "__main__.py"
# matplotlib draws no Chinese, Japanese or Korean in its own first font: the ones each system has, then its own. It looks for a
# missing letter in the next one only of a list that is the family itself.
MATPLOTLIB = ("backend: agg\naxes.unicode_minus: False\nfont.family: Microsoft YaHei, PingFang SC, Hiragino Sans GB, "
              "Noto Sans CJK SC, Noto Sans SC, Malgun Gothic, Apple SD Gothic Neo, Yu Gothic, Segoe UI, Arial, DejaVu Sans\n")
TICK_S = 0.1
# The most a script may write to files: what all scratch folders together may hold.
WRITES_MOST = scratch.MOST_BYTES
# The longest thing it may ask of the app at once, a deck or a page with its pictures in it [own choice].
ASK_MOST = 1 << 27
REFUSED = ("It can write only in this folder, and reach no network, no other program and none of the places closed to you. "
           "Look things up or fetch pictures with your other tools first.")


# What a script is for, by what it makes and by what its text says it makes, told to the person in those words (locales `steps.work`).
_MAKES = {".pptx": "deck", ".docx": "document", ".pdf": "document", ".xlsx": "workbook"}
_SAYS = (("deck", r"\bpptx\b|\bworkshop\.deck\b"), ("document", r"\bdocx\b"), ("workbook", r"\bopenpyxl\b|\bxlsxwriter\b"),
         ("chart", r"\bmatplotlib\b"), ("picture", r"\bPIL\b|\bworkshop\.draw\b"))
_SAVES = re.compile(r"\.(?:save|savefig|close|draw)\(")
_PICTURES = {".png", ".jpg", ".jpeg", ".svg", ".gif", ".webp"}


def work(code: str, made: Sequence[str] | None = None) -> str:
    """One of `steps.work`: by the files it `made`, or before it ran (None) by its text."""
    said = [kind for kind, sign in _SAYS if re.search(sign, code)]
    if made is None:
        return [*said, "data"][0] if _SAVES.search(code) else "data"
    ends = [os.path.splitext(path)[1].lower() for path in made]
    kinds = {_MAKES[end] for end in ends if end in _MAKES}
    drawn = ["chart" if "chart" in said else "picture"] if _PICTURES.intersection(ends) else []
    return [*(kind for kind, _ in _SAYS if kind in kinds), *drawn, "data"][0]


def holds(folder: str) -> bool:
    """Whether the system itself keeps a script to `folder` and off the network here."""
    return (winwall.proven() and winwall.gives(folder)) if sys.platform == "win32" else wall.holds_work()


def _command(script: str, held: bool) -> list[str]:
    started = ["-m", "mibo.shell.bench"] if getattr(sys, "frozen", False) else ["-X", "utf8", str(BENCH)]
    return [sys.executable, *started, *(["--held"] if held else []), script]


def _start(script: str, folder: str, temp: str, closed: Sequence[str], more: dict, held: bool) -> tuple:
    """(the process, what ends all of it, what closes it, how much it wrote) of a script behind the system's wall, or `held` False without it."""
    if sys.platform == "win32":
        env = {**scratch.offline(run.environment()), **more}
        if held:
            process, job = winwall.start(subprocess.list2cmdline(_command(script, True)), folder, env, [folder], closed)
            return process, job.end, job.close, job.written
        process, job = confine.start(subprocess.list2cmdline(_command(script, False)), folder, env, "scratch")
        return process, job.end, lambda: (job.close(), process.clean()), job.written
    keywords = {"cwd": folder, "env": {**posixrun.environment(False, temp), "TMPDIR": temp, **more}, "stdin": subprocess.PIPE,
                "stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "start_new_session": True}
    argv, wrote = _command(script, held), _grown(folder, temp)
    try:
        process = wall.popen(argv, closed, temp, [folder], **keywords) if held else subprocess.Popen(argv, **keywords)
    except OSError as e:
        raise confine.Unconfined(e.errno, e.strerror or str(e)) from e

    def end() -> None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)

    def close() -> None:
        end()
        if held:
            wall.sweep(temp)
    return process, end, close, wrote


def _said(stream: IO[bytes], mark: bytes) -> Iterator[tuple[bytes, bool]]:
    """What the script prints as it comes, and whether it is a question to the app (bench/workshop.py, `tell`): of a line, no
    more than is kept of it, so that no output fills the app's memory; of a question past ASK_MOST, its beginning. An empty line
    waits for the next, since a question brings one before it."""
    begun, empty = True, False
    for part in iter(lambda: stream.readline(posixrun.LINE_MOST), b""):
        first, begun = begun, part.endswith(b"\n")
        asked = first and part.startswith(mark)
        if asked and not begun:
            part += stream.readline(ASK_MOST)
            begun = part.endswith(b"\n")
        if first:
            if empty and not asked:
                yield b"\n", False
            empty = not part.strip(b"\r\n")
            if not empty:
                yield part.removeprefix(mark) if asked else part, asked


def _grown(*folders: str) -> Callable[[], int]:
    """What stands in `folders` past what stood there now, as a call; 0 until the disk itself has lost WRITES_MOST."""
    def size() -> int:
        return sum(info.st_size for folder in folders for path, info in scratch.walk(folder) if path is not None)

    def grown() -> int:
        nonlocal free
        now = shutil.disk_usage(folders[0]).free
        if free - now <= WRITES_MOST:
            return 0
        free = now
        return size() - stood
    free, stood = shutil.disk_usage(folders[0]).free, size()
    return grown


def make(script: str, folder: str, *, held: bool, closed: Sequence[str] = (), limit_s: float, stop: threading.Event | None = None,
         progress: dict | None = None, draw: Callable[[dict], bytes]) -> dict:
    """Runs the file `script` of `folder` there, behind the system's wall when `held` (`holds`): {"code", "out", "clipped",
    "timed_out", "stopped", "filled": ended for how much it wrote, "seconds", "refused", "reads": the files it opened elsewhere}.
    `draw` gives the bytes of a page the script asks for (bench/workshop.py); that time is not the script's own.
    confine.Unconfined, and nothing has run, when no hold can be set up."""
    own = os.path.join(folder, scratch.WORKSHOP)
    os.makedirs(own, exist_ok=True)
    with open(os.path.join(own, "matplotlibrc"), "w", encoding="utf-8") as settings:
        settings.write(MATPLOTLIB)
    mark = "mibo-asks-" + secrets.token_hex(8) + ":"
    more = {"MIBO_BENCH_MARK": mark, "MIBO_BENCH_SECONDS": str(int(limit_s)), "MIBO_BENCH_CLOSED": json.dumps(list(closed)),
            "MPLCONFIGDIR": own, "PYTHONDONTWRITEBYTECODE": "1"}
    kept, lock, drawing, reads = Kept(), threading.Lock(), [0.0, 0.0], []

    def answer(asked: bytes) -> None:
        drawing[1] = time.monotonic()
        try:
            if not asked.endswith(b"\n"):
                raise ValueError(f"more than {ASK_MOST >> 20} MB at once")
            said = json.loads(asked)
            if "read" in said:
                reads.extend(one for one in said["read"] if isinstance(one, str))
                return
            told = {"data": base64.b64encode(draw(said)).decode("ascii")}
        except Exception as e:  # whatever a page, a browser or a file of the script's own brings: its script is told
            told = {"error": f"not drawn: {e}"}
        finally:
            drawing[:] = [drawing[0] + time.monotonic() - drawing[1], 0.0]
        with contextlib.suppress(OSError):
            process.stdin.write(json.dumps(told).encode("ascii") + b"\n")
            process.stdin.flush()

    def drain(stream) -> None:
        for raw, asked in _said(stream, mark.encode()):
            if asked:
                answer(raw)
                continue
            line = hide_secret_names(raw.decode("utf-8", "replace").rstrip("\r\n"))
            with lock:
                kept.add(line)
                if progress is not None:
                    progress["last"] = kept.last
                    progress["live"].add(line)

    with tempfile.TemporaryDirectory(prefix="mibo-make-", ignore_cleanup_errors=True) as temp:
        process, end, close, wrote = _start(script, folder, temp, closed, more, held)
        began = time.monotonic()
        readers = [threading.Thread(target=drain, args=(stream,), daemon=True) for stream in (process.stdout, process.stderr)]
        for reader in readers:
            reader.start()
        timed_out = stopped = filled = False
        while process.poll() is None and not (timed_out or stopped or filled):
            now = time.monotonic()
            filled = wrote() > WRITES_MOST
            timed_out = not drawing[1] and now - began - drawing[0] > limit_s
            stopped = stop is not None and stop.is_set()
            time.sleep(TICK_S)
        if timed_out or stopped or filled:
            end()
        code = process.wait()
        close()
        for reader in readers:
            reader.join(posixrun.REST_S)
        with contextlib.suppress(OSError):
            process.stdin.close()
        for stream, reader in zip((process.stdout, process.stderr), readers):
            if not reader.is_alive():
                stream.close()
    out = kept.text()
    return {"code": code, "out": out, "clipped": bool(kept.dropped), "timed_out": timed_out, "stopped": stopped, "filled": filled,
            "reads": reads, "seconds": round(time.monotonic() - began - drawing[0], 1),
            "refused": bool(code) and bool(run.REFUSED.search(out) or posixrun.REFUSED.search(out))}
