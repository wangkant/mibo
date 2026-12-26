"""Character packs (data/characters/README.md), checked, listed and zipped.

    python tools/character_pack.py check <folder or zip> ...   what the app says does not fit, and the face it would cut
    python tools/character_pack.py list                        writes data/characters/packs.json from the folders beside it
    python tools/character_pack.py zip <folder> [<file>]       the pack as one file to add
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mibo.panels import packs  # noqa: E402
from mibo.skills import market  # noqa: E402
from mibo.text import i18n  # noqa: E402

OURS = ROOT / "data" / "characters"
# In the order Settings lists them.
ORDER = ("bailong", "dafeiyu", "daxiaojie")


def zipped(folder: Path) -> bytes:
    return market.zip_of(folder.name, {path.relative_to(folder).as_posix(): path.read_bytes()
                                       for path in sorted(folder.rglob("*")) if path.is_file()})


def check(place: Path) -> bool:
    try:
        found = packs.ready(zipped(place) if place.is_dir() else place.read_bytes())
    except ValueError as error:
        print(f"{place}: does not fit\n  {i18n.t(f'characters.errors.{error}', 'en')}")
        return False
    print(f"{place}: {'does not fit' if found.problems else 'fits'}")
    for line in packs.said(found, "en"):
        print(f"  {line}")
    if found.left:
        print(f"  Not used: {', '.join(found.left)}")
    if not found.problems:
        print(f"  {found.words[''][0]}, in {len(found.words)} language(s); kept: "
              + ", ".join(f"{name} {len(data) // 1024 or 1} KB" for name, data in sorted(found.files.items())))
    return not found.problems


def listing() -> dict:
    def one(folder: Path) -> dict:
        files = {path.name: path.read_bytes() for path in sorted(folder.iterdir())}
        return {"size": sum(map(len, files.values())),
                "files": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}}
    return {"packs": {key: one(OURS / key) for key in ORDER}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("do", choices=("check", "list", "zip"))
    parser.add_argument("places", type=Path, nargs="*")
    args = parser.parse_args()
    if args.do == "check":
        sys.exit(sum(not check(place) for place in args.places))
    if args.do == "list":
        (OURS / "packs.json").write_text(json.dumps(listing(), indent=1) + "\n", encoding="utf-8", newline="\n")
    else:
        folder = args.places[0].resolve()
        into = args.places[1] if len(args.places) > 1 else Path(f"{folder.name}.zip")
        into.write_bytes(zipped(folder))
        print(into)


if __name__ == "__main__":
    main()
