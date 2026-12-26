"""The pictures a model checks its deck or document by (shell/office/look.py) show every slide and page they are of, the last
as whole as the first: a blank one would be taken for a page with nothing wrong on it."""
from __future__ import annotations

import asyncio
import base64
import io

import pytest
from PIL import Image

from mibo.shell import office
from mibo.shell.office import look
from mibo.web import installed_browser

# The drawing itself, taken before every test's stand-in draws nothing (conftest.py).
DRAW = look.pictures


def _dark(shot: str, across: int, rows: int, row: int, column: int) -> int:
    """How many dark points, of words, one page of a picture has: `rows` of `across` pages."""
    picture = Image.open(io.BytesIO(base64.b64decode(shot))).convert("L")
    wide, high = picture.width / across, picture.height / rows
    cell = picture.crop((round(column * wide), round(row * high), round((column + 1) * wide), round((row + 1) * high)))
    return sum(cell.histogram()[:110])


@pytest.mark.browser
@pytest.mark.parametrize(("name", "text", "count", "across", "each"), [
    ("report.docx", "\n\n\\newpage\n\n".join(f"# Part {n}\n\n" + "Words that fill the line of this page. " * 40
                                             for n in range(10)), 10, 3, 3),
    ("plan.pptx", "---\nbackground: \"#FFFFFF\"\ntext: \"#111111\"\n---\n" + "\n\n".join(
        f"# Slide {n}\n- first point\n- second point\n- third point" for n in range(26)), 26, 2, 6)])
def test_the_last_page_is_in_the_pictures_as_whole_as_the_first(name, text, count, across, each, tmp_path):
    if not installed_browser.find_browser():
        pytest.skip("no Edge, Chrome or Chromium installed here")
    path = tmp_path / name
    path.write_bytes(office.make(path.suffix, text))
    shots = asyncio.run(DRAW(tmp_path, str(path)))
    assert len(shots) == -(-count // each)
    dark = [_dark(shots[n // each], min(across, count - n // each * each), -(-min(each, count - n // each * each) // across), n % each // across, n % across)
            for n in range(count)]
    # The first is a cover, and the sheets differ by a figure in their titles.
    assert min(dark[1:]) > 0.7 * max(dark[1:]) > 100, dark
