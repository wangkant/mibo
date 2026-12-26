"""The suite in parts for machines of their own (pytest --part 1/2): each test file is in one part, and the parts are
about as long."""
from __future__ import annotations

import re
from pathlib import Path

SUITE = Path(__file__).resolve().parents[1]
TEST = re.compile(r"^(?:async )?def test_", re.MULTILINE)
# [own choice] How many tests without a browser take as long as one that opens a page: measured on the hosted runners.
BROWSER = 4


def weight(path: Path) -> int:
    source = path.read_text(encoding="utf-8")
    return len(TEST.findall(source)) * (BROWSER if "pytest.mark.browser" in source else 1)


def parts(count: int) -> list[set[Path]]:
    """Every test file in one of `count` parts: the heaviest first, each to the lightest part so far."""
    found: list[set[Path]] = [set() for _ in range(count)]
    held = [0] * count
    weights = {path: weight(path) for path in SUITE.rglob("test_*.py")}
    for path in sorted(weights, key=lambda path: (-weights[path], path.relative_to(SUITE).as_posix())):
        lightest = held.index(min(held))
        found[lightest].add(path)
        held[lightest] += weights[path]
    return found
