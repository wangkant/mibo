"""Every path filter in the workflows names something the repository tracks: a filter left naming a file that
moved or went never fires, and its workflow quietly stops running."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from mibo import consoles

ROOT = Path(consoles.__file__).parents[1]
KEYS = ("paths:", "paths-ignore:")


def _filters(text: str) -> list[str]:
    """The items of every `paths:` and `paths-ignore:` list in a workflow."""
    found, depth = [], None
    for line in text.splitlines():
        indent, item = len(line) - len(line.lstrip()), line.strip()
        if item in KEYS:
            depth = indent
        elif depth is not None and item and indent <= depth:
            depth = None
        elif depth is not None and item.startswith("- "):
            found.append(item[2:].strip().strip("'\"").lstrip("!"))
    return found


def _pattern(glob: str) -> re.Pattern[str]:
    """GitHub's filter globs: `**` crosses folders, `*` and `?` do not."""
    parts = {"**": ".*", "*": "[^/]*", "?": "[^/]"}
    return re.compile("".join(parts.get(piece) or re.escape(piece) for piece in re.findall(r"\*\*|\*|\?|[^*?]+", glob)))


def test_every_path_filter_in_the_workflows_matches_a_tracked_file():
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True, timeout=60,
                             creationflags=consoles.NO_WINDOW).stdout.splitlines()
    filters = [(workflow.name, glob) for workflow in sorted((ROOT / ".github" / "workflows").glob("*.yml"))
               for glob in _filters(workflow.read_text(encoding="utf-8"))]
    assert filters, "the workflows' filters were not read"
    stale = [f"{name}: {glob}" for name, glob in filters
             if not any(_pattern(glob).fullmatch(path) for path in tracked)]
    assert stale == []
