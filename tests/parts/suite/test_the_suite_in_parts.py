"""The suite run in parts on CI (harness/split.py): each file in exactly one, and every part asked for."""
from __future__ import annotations

import re
from types import SimpleNamespace

import pytest
from harness import split

ROOT = split.SUITE.parent


@pytest.mark.parametrize("count", [1, 2, 3, 4])
def test_every_file_is_in_one_part_and_the_parts_weigh_alike(count: int) -> None:
    parts = split.parts(count)
    files = sorted(path for part in parts for path in part)
    assert files == sorted(split.SUITE.rglob("test_*.py"))
    held = [sum(map(split.weight, part)) for part in parts]
    assert max(held) - min(held) <= max(map(split.weight, files))


def test_ci_asks_for_every_part() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    asked: dict[str, list[str]] = {}
    for system, part in re.findall(r"^          - \{(os: .+), part: (\d/\d)\}$", ci, re.MULTILINE):
        asked.setdefault(system, []).append(part)
    assert len(asked) == 5 and "--part ${{ matrix.part }}\n" in ci
    for system, parts in asked.items():
        assert parts == [f"{n}/{len(parts)}" for n in range(1, len(parts) + 1)], system


def test_a_run_of_one_part_leaves_out_the_other_test_files_alone(request: pytest.FixtureRequest) -> None:
    suite = request.config.pluginmanager.get_plugin(str(split.SUITE / "conftest.py"))
    config = SimpleNamespace(stash=pytest.Stash(), getoption=lambda name: "2/3")
    suite.pytest_configure(config)
    left_out = {path for path in split.SUITE.rglob("*.py") if suite.pytest_ignore_collect(path, config)}
    assert left_out == set(split.SUITE.rglob("test_*.py")) - split.parts(3)[1]
