"""Every tools/ path the workflows, the build and the contributor documents name is tracked, and CI and the build
run nothing under tools/measure or tools/fixtures: what they run sits at the top of tools/."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from mibo import consoles

ROOT = Path(consoles.__file__).parents[1]
NAMED = re.compile(r"(?<![\w-])tools/[\w./-]*\w")
TRACKED = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True, timeout=60,
                         creationflags=consoles.NO_WINDOW).stdout.splitlines()


def _named(*prefixes: str) -> list[tuple[str, str]]:
    files = [path for path in TRACKED if path.startswith(prefixes)]
    return [(path, found) for path in files
            for found in NAMED.findall((ROOT / path).read_bytes().decode("utf-8", "ignore"))]


def test_every_tools_path_the_workflows_build_and_guides_name_is_tracked():
    named = _named(".github/", "packaging/")
    assert len(named) > 20, "the paths were not read"
    folders = {str(Path(path).parent.as_posix()) for path in TRACKED}
    folders |= {parent.as_posix() for folder in list(folders) for parent in Path(folder).parents}
    stale = [f"{where}: {found}" for where, found in named
             if found.rstrip("/.") not in TRACKED and found.rstrip("/.") not in folders]
    assert stale == []


def test_ci_and_the_build_run_nothing_under_measure_or_fixtures():
    named = _named(".github/workflows/", "packaging/")
    assert named, "the paths were not read"
    assert [f"{where}: {found}" for where, found in named if found.startswith(("tools/measure", "tools/fixtures"))] == []
