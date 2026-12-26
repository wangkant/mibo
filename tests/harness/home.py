"""A home as a floor reads it back: every file under it that holds given words, and the same home served again
after a restart, so what a turn left behind is found wherever the app put it."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from harness.app import App

# storage.atomic_write_text's temporary file, .<name>.<8 random>.tmp, which becomes its final file whole: a writer
# that outlives the app's stop (a taste refit's timer) may remove it, or still hold it, while a scan reads it.
WRITING = re.compile(r"\..+\.[a-z0-9_]{8}\.tmp")


def files(root: Path) -> list[Path]:
    """Every file under `root` as a floor reads it back, but an atomic write's temporary file (WRITING)."""
    return [path for path in sorted(root.rglob("*")) if path.is_file() and not WRITING.fullmatch(path.name)]


def forms(words: str) -> list[bytes]:
    """The ways `words` can sit in a file: as UTF-8, and as JSON writes it with ensure_ascii."""
    return list(dict.fromkeys([words.encode("utf-8"), json.dumps(words)[1:-1].encode("ascii")]))


def holding(root: Path, words) -> dict[str, list[str]]:
    """{words: the files under `root` that hold them}, each file read whole as bytes."""
    found: dict[str, list[str]] = {w: [] for w in words}
    for path in files(root):
        data = path.read_bytes()
        for w in words:
            if any(form in data for form in forms(w)):
                found[w].append(path.relative_to(root).as_posix())
    return found


def as_it_lies(app: App, place: Path) -> Path:
    """The home of `app` as it lies on the disk now, copied to `place`: what a start finds after the app's sudden end."""
    return Path(shutil.copytree(app.home, place, ignore=shutil.ignore_patterns("*-shm", "*.lock")))


def restarted(app: App) -> App:
    """`app` stopped (its character closed with it) and its home served again by a new one behind the same model;
    the home keeps the settings the first was given."""
    app.close()
    return App(app.home, app.model).open()
