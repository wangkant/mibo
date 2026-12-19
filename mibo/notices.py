"""The licences of the software a Mibo program carries: Python's, and those of every distribution
`pip install "mibo[app,web]"` brings, read from their own metadata. tools/notices.py writes them beside a frozen program
as THIRD_PARTY_NOTICES.txt and checks them; Settings › About shows them (panels/runtime.py), as Google's oss-licenses
plugin shows the collected terms inside the app.

The distributions are followed through Requires-Dist with each marker evaluated here, as PyInstaller's
copy_metadata(recursive=True) follows it, and with the extras asked for, which it leaves out. A distribution's texts are
the files its core metadata names (License-File, PEP 639), else the files pip-licenses 6 finds by name; a text its own
files lack is added from packaging/notices/<name>.txt.
"""
from __future__ import annotations

import platform
import re
import sys
import sysconfig
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from mibo import home

# What the freeze installs (packaging/windows/build.ps1, .github/workflows/release.yml).
FROZEN = "mibo[app,web]"
THIRD_PARTY = "THIRD_PARTY_NOTICES.txt"
# The texts no wheel carries; a checkout has them, an installed copy has only what the freeze wrote.
ADDED = home.CHECKOUT / "packaging" / "notices"
# pip-licenses 6's names for a distribution's licence files when its metadata names none
# (piplicenses/constants.py: LEGACY_LICENSE_BY_FILE_PATTERN, LEGACY_NOTICE_BY_FILE_PATTERN); code files that match
# (a module named license.py) are not texts. [own choice: leaving code out]
LEGACY = re.compile(r"[Ll][Ii][Cc][Ee][Nn][CScs][Ee].*|[Cc][Oo][Pp][Yy][Ii][Nn][Gg].*|NOTICE.*")
CODE = (".py", ".pyc", ".pyi", ".pyd", ".so", ".dll", ".dylib")
RULE = "=" * 79
# Python's own page of its history and licence, for a Python whose installer left no LICENSE.txt.
PYTHON = "https://docs.python.org/3/license.html"
ELSEWHERE = "Its distribution carries no licence text: the text is at its address above."


def _distribution(name: str, path: list[str] | None) -> metadata.Distribution:
    found = next(iter(metadata.distributions(name=name, path=path or sys.path)), None)
    if found is None:
        raise metadata.PackageNotFoundError(name)
    return found


def bundled(requirement: str = FROZEN, path: list[str] | None = None, present: bool = False
            ) -> list[metadata.Distribution]:
    """Every distribution `requirement` brings in here, its own first; with `present`, those of them installed here
    (a pip copy may have been installed without an extra)."""
    asked: dict[str, set[str]] = {}
    found: dict[str, metadata.Distribution] = {}
    todo = [Requirement(requirement)]
    while todo:
        wanted = todo.pop(0)
        name = canonicalize_name(wanted.name)
        if name in asked and set(wanted.extras) <= asked[name]:
            continue
        asked[name] = asked.get(name, set()) | set(wanted.extras)
        if name not in found:
            try:
                found[name] = _distribution(name, path)
            except metadata.PackageNotFoundError:
                if not present:
                    raise
                continue
        for line in found[name].requires or []:
            needed = Requirement(line)
            if needed.marker is None or any(needed.marker.evaluate({"extra": extra}) for extra in asked[name] | {""}):
                todo.append(needed)
    return list(found.values())


def read(path: Path) -> str:
    return path.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n").strip()


def texts(dist: metadata.Distribution) -> list[tuple[str, str]]:
    """(name, text) of each licence file `dist` carries: the ones its metadata names, by that name (in .dist-info/
    licenses/, or in .dist-info/ before metadata 2.4), else the ones pip-licenses finds, by their path."""
    named = set(dist.metadata.get_all("License-File") or [])
    found = {}
    for file in dist.files or []:
        inside = "/".join(file.parts[2:] if file.parts[1:2] == ("licenses",) else file.parts[1:])
        if file.parts[0].endswith(".dist-info") and inside in named:
            found.setdefault(inside, file)
    if not found:
        found = {file.as_posix(): file for file in dist.files or []
                 if LEGACY.fullmatch(file.name) and not file.name.lower().endswith(CODE)}
    return [(name, read(Path(found[name].locate()))) for name in sorted(found)]


def added(dist: metadata.Distribution, folder: Path | None) -> list[tuple[str, str]]:
    """The text packaging/notices/ adds for `dist`, as (name, text), when `folder` holds one."""
    extra = folder / f"{canonicalize_name(dist.metadata['Name'])}.txt" if folder else None
    return [(extra.name, read(extra))] if extra and extra.is_file() else []


def declared(dist: metadata.Distribution) -> str:
    """Its licence as its metadata states it: License-Expression, else the licence classifiers, else License, as
    pip-licenses' --from=mixed takes them."""
    meta = dist.metadata
    classifiers = [c.split(" :: ")[-1] for c in meta.get_all("Classifier") or []
                   if c.startswith("License :: ") and c.split(" :: ")[-1] != "OSI Approved"]
    short = (meta.get("License") or "").strip()
    return (meta.get("License-Expression") or ", ".join(classifiers)
            or (short if short and "\n" not in short else "") or "not stated")


def _home(dist: metadata.Distribution) -> str:
    meta = dist.metadata
    urls = [u.split(",", 1)[-1].strip() for u in meta.get_all("Project-URL") or []]
    return meta.get("Home-page") or next(iter(urls), "") or f"https://pypi.org/project/{dist.metadata['Name']}/"


def _section(title: str, homepage: str, licence: str, parts: list[tuple[str, str]]) -> str:
    body = "\n\n".join(f"--- {name} ---\n\n{text}" for name, text in parts)
    return f"{RULE}\n{title} ({licence})\n{homepage}\n{RULE}\n\n{body}\n"


def python_licence() -> Path | None:
    """Python's own LICENSE.txt, which holds the licences of what it bundles: beside the interpreter from python.org's
    Windows installer, in the standard library elsewhere (CPython's Makefile installs it as $(LIBDEST)/LICENSE.txt)."""
    places = (Path(sys.base_prefix) / "LICENSE.txt", Path(sysconfig.get_path("stdlib")) / "LICENSE.txt")
    return next((place for place in places if place.is_file()), None)


def third_party(requirement: str = FROZEN, path: list[str] | None = None, python: Path | None = None,
                folder: Path | None = None, present: bool = False) -> tuple[str, list[str]]:
    """THIRD_PARTY_NOTICES.txt's text, with the texts `folder` adds, and the distributions with no licence text found,
    by name."""
    own, *others = bundled(requirement, path, present)
    python = python or python_licence()
    sections = [_section(f"Python {platform.python_version()}", PYTHON, "PSF-2.0",
                         [("LICENSE.txt", read(python))] if python else [("", ELSEWHERE)])]
    missing = []
    for dist in sorted(others, key=lambda d: canonicalize_name(d.metadata["Name"])):
        parts = texts(dist) + added(dist, folder)
        if not parts:
            missing.append(canonicalize_name(dist.metadata["Name"]))
            parts = [("", ELSEWHERE)]
        sections.append(_section(f"{dist.metadata['Name']} {dist.version}", _home(dist), declared(dist), parts))
    head = (f"{own.metadata['Name']} {own.version} includes the software below. Each part keeps its own licence, whose "
            "text follows its name.\n\n")
    return head + "\n".join(sections), missing


def shipped() -> Path:
    """Where the freeze put THIRD_PARTY_NOTICES.txt (packaging/windows/mibo.spec): in mibo.app's Resources on macOS,
    beside the program elsewhere."""
    program = Path(sys.executable).parent
    return (program.parent / "Resources" if sys.platform == "darwin" else program) / THIRD_PARTY


def carried() -> str:
    """The notices of this copy: the file its freeze wrote, else built from what is installed here."""
    if getattr(sys, "frozen", False):
        return read(shipped())
    return third_party(folder=ADDED if home.is_checkout() else None, present=True)[0]
