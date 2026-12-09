"""Write the licence notices a frozen Mibo ships with its program: Mibo's own LICENSE and NOTICE, and
THIRD_PARTY_NOTICES.txt with the licence of Python and of every distribution the freeze takes in.

    python tools/notices.py <folder>

The freeze (packaging/windows/mibo.spec) writes them with the interpreter it freezes from: beside mibo.exe on Windows,
in mibo.app's Resources on macOS. As VS Code ships ThirdPartyNotices.txt beside its program (build/gulpfile.vscode.ts)
and Python's Windows installer its LICENSE.txt with the licences of what it bundles.

The distributions are the ones `pip install "mibo[app,web]"` brought: Requires-Dist followed with each marker evaluated
here, as PyInstaller's copy_metadata(recursive=True) follows it, and with the extras asked for, which it leaves out. A
distribution's texts are the files its core metadata names (License-File, PEP 639), else the files pip-licenses 6 finds
by name; a text its own files lack is added from packaging/notices/<name>.txt.
"""
from __future__ import annotations

import argparse
import platform
import re
import sys
import sysconfig
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]
# What the freeze installs (packaging/windows/build.ps1, .github/workflows/release.yml).
FROZEN = "mibo[app,web]"
ADDED = ROOT / "packaging" / "notices"
# Mibo's own files, written beside the program as Python's installer writes LICENSE.txt.
OWN = {"LICENSE": "LICENSE.txt", "NOTICE": "NOTICE.txt"}
THIRD_PARTY = "THIRD_PARTY_NOTICES.txt"
WRITTEN = (*OWN.values(), THIRD_PARTY)
# pip-licenses 6's names for a distribution's licence files when its metadata names none
# (piplicenses/constants.py: LEGACY_LICENSE_BY_FILE_PATTERN, LEGACY_NOTICE_BY_FILE_PATTERN); code files that match
# (a module named license.py) are not texts. [own choice: leaving code out]
LEGACY = re.compile(r"[Ll][Ii][Cc][Ee][Nn][CScs][Ee].*|[Cc][Oo][Pp][Yy][Ii][Nn][Gg].*|NOTICE.*")
CODE = (".py", ".pyc", ".pyi", ".pyd", ".so", ".dll", ".dylib")
RULE = "=" * 79


def _distribution(name: str, path: list[str] | None) -> metadata.Distribution:
    found = next(iter(metadata.distributions(name=name, path=path or sys.path)), None)
    if found is None:
        raise metadata.PackageNotFoundError(name)
    return found


def bundled(requirement: str = FROZEN, path: list[str] | None = None) -> list[metadata.Distribution]:
    """Every distribution `requirement` brings in here, its own first."""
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
            found[name] = _distribution(name, path)
        for line in found[name].requires or []:
            needed = Requirement(line)
            if needed.marker is None or any(needed.marker.evaluate({"extra": extra}) for extra in asked[name] | {""}):
                todo.append(needed)
    return list(found.values())


def _read(path: Path) -> str:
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
    return [(name, _read(Path(found[name].locate()))) for name in sorted(found)]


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


def _section(title: str, home: str, licence: str, parts: list[tuple[str, str]]) -> str:
    body = "\n\n".join(f"--- {name} ---\n\n{text}" for name, text in parts)
    return f"{RULE}\n{title} ({licence})\n{home}\n{RULE}\n\n{body}\n"


def python_licence() -> Path:
    """Python's own LICENSE.txt, which holds the licences of what it bundles: beside the interpreter from python.org's
    Windows installer, in the standard library elsewhere (CPython's Makefile installs it as $(LIBDEST)/LICENSE.txt)."""
    for place in (Path(sys.base_prefix) / "LICENSE.txt", Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"):
        if place.is_file():
            return place
    raise SystemExit("Python's LICENSE.txt is not where its installers put it, and a frozen Mibo carries Python")


def write(folder: Path, requirement: str = FROZEN, path: list[str] | None = None, python: Path | None = None,
          added: Path = ADDED) -> list[str]:
    """Writes the notices into `folder`; the distributions with no licence text found, by name."""
    own, *others = bundled(requirement, path)
    for name, text in texts(own):
        if name in OWN:
            (folder / OWN[name]).write_text(text + "\n", encoding="utf-8")
    python = python or python_licence()
    sections = [_section(f"Python {platform.python_version()}", "https://www.python.org/", "PSF-2.0",
                         [("LICENSE.txt", _read(python))])]
    missing = []
    for dist in sorted(others, key=lambda d: canonicalize_name(d.metadata["Name"])):
        name = canonicalize_name(dist.metadata["Name"])
        parts = texts(dist)
        extra = added / f"{name}.txt"
        if extra.is_file():
            parts.append((extra.name, _read(extra)))
        if not parts:
            missing.append(name)
            parts = [("", "Its distribution carries no licence text: the text is at its address above.")]
        sections.append(_section(f"{dist.metadata['Name']} {dist.version}", _home(dist), declared(dist), parts))
    head = (f"{own.metadata['Name']} {own.version} includes the software below. Each part keeps its own licence, whose "
            "text follows its name.\n\n")
    (folder / THIRD_PARTY).write_text(head + "\n".join(sections), encoding="utf-8")
    return missing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folder", type=Path, help="the frozen app's folder the notices go into")
    folder = parser.parse_args(argv).folder
    missing = write(folder)
    for name in missing:
        print(f"{name}: no licence text in its distribution; add it as packaging/notices/{name}.txt", file=sys.stderr)
    print(f"{', '.join(WRITTEN)} written in {folder}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
