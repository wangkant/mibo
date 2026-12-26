"""The look of "nothing here yet": no stylesheet draws a box with a dashed or dotted outline."""
from __future__ import annotations

import re
from pathlib import Path

import mibo

STATIC = Path(mibo.__file__).parent / "static"
# A dashed or dotted border, or a dashed stroke, in a stylesheet. No place keeps one on purpose.
OUTLINE = re.compile(r"border[\w-]*\s*:[^;{}]*\b(dashed|dotted)\b|stroke-dasharray")


def test_no_stylesheet_or_script_draws_a_dashed_or_dotted_outline():
    drawn = [f"{path.relative_to(STATIC)}:{n}" for path in sorted(STATIC.rglob("*")) if path.suffix in {".css", ".js", ".html"}
             # A vendored grammar names CSS's own words; it draws nothing.
             and "markdown-it" not in path.name and "highlight" not in path.parts and "pptx-renderer" not in path.parts
             for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if OUTLINE.search(line)]
    assert drawn == []
