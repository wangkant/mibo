"""What read_file gives the model, as Claude Code's Read does: a notice for an empty file and for an offset past the
last line, at most 25,000 tokens a call by the context's own estimate, and a Jupyter notebook as its cells with their
outputs, a picture output given as pictures are."""
from __future__ import annotations

import base64
import io
import json

from harness.model import call, say
from harness.page import measured
from PIL import Image

from mibo.model import context
from mibo.shell import files


def _han(n: int, chars: int) -> str:
    # Distinct Chinese text, each line its own.
    return "".join(chr(0x4E00 + (n * 997 + i * 7) % 20000) for i in range(chars))


def _body(out: str) -> list[str]:
    # The numbered lines of a read, without its head line and its note of what is left.
    return [line for line in out.split("\n")[1:] if "\t" in line]


def test_an_empty_file_is_said_to_exist_with_nothing_in_it_and_is_not_taken_for_a_missing_one(tmp_path):
    empty = tmp_path / "empty.txt"
    empty.write_bytes(b"")
    out = files.read(str(empty))
    assert out == f"{empty} exists, but its contents are empty (0 B, utf-8)."
    # Found, so nothing by that name is not what it says (the MCP servers are not offered for it).
    assert not files.nothing(out)


def test_an_offset_past_the_last_line_is_told_with_the_files_line_count(tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("one\ntwo\nthree\n", encoding="utf-8")
    out = files.read(str(notes), offset=10)
    assert out.startswith(f"{notes} has 3 lines (")
    assert out.endswith("so offset 10 is past its end: read it with an offset from 1 to 3.")
    # The last line itself is still read.
    assert _body(files.read(str(notes), offset=3)) == ["    3\tthree"]


def test_a_read_stops_at_25000_tokens_so_chinese_text_is_cut_before_its_characters_would_be(tmp_path):
    wide = tmp_path / "wide.txt"
    wide.write_text("\n".join(_han(n, 90) for n in range(500)), encoding="utf-8")
    out = files.read(str(wide))
    body = _body(out)
    # Under the 51,200 characters a read used to stop at, yet past 25,000 tokens: cut by tokens, with the way on.
    assert len("\n".join(_han(n, 90) for n in range(500))) < 51_200
    assert context.text_tokens("".join(row + "\n" for row in body)) <= files.ANSWER_TOKENS
    assert context.text_tokens("".join(row + "\n" for row in body)) + context.text_tokens(
        f"{len(body) + 1:>5}\t{_han(len(body), 90)}\n") > files.ANSWER_TOKENS
    assert out.endswith(f"[{500 - len(body)} more lines: read again with offset {len(body) + 1}]")
    # The 2000 lines and 2000 characters a line stay: plain text of that size comes whole, a longer line cut.
    plain = tmp_path / "plain.txt"
    plain.write_text("\n".join(f"line {n:04d} " + "x" * 30 + ("y" * 2100 if n == 7 else "") for n in range(2500)),
                     encoding="utf-8")
    rows = _body(files.read(str(plain)))
    assert len(rows) == files.READ_LINES and rows[7].endswith("x" * 30 + "y" * (2000 - 40) + " […]")


def _picture(width: int, height: int) -> str:
    # A PNG half clear, as matplotlib saves a figure with a transparent background.
    image = Image.new("RGBA", (width, height), (200, 30, 30, 255))
    image.paste((0, 0, 0, 0), (0, 0, width // 2, height))
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode() + "\n"


def _notebook(path, plot: str) -> None:
    cells = [
        {"cell_type": "markdown", "metadata": {}, "source": ["# Sales\n", "By month."]},
        {"cell_type": "code", "execution_count": 1, "metadata": {}, "outputs": [
            {"output_type": "stream", "name": "stdout", "text": ["rows: 12\n"]},
            {"output_type": "execute_result", "execution_count": 1, "metadata": {},
             "data": {"text/plain": ["   month  total\n", "0  Jan    10"]}}],
         "source": "import pandas as pd\ndf = pd.read_csv('sales.csv')\ndf.head(1)"},
        {"cell_type": "code", "execution_count": 2, "metadata": {}, "outputs": [
            {"output_type": "display_data", "metadata": {},
             "data": {"image/png": plot, "text/plain": ["<Figure size 1600x400 with 1 Axes>"]}},
            {"output_type": "error", "ename": "KeyError", "evalue": "'cost'",
             "traceback": ["\x1b[1;31mKeyError\x1b[0m: 'cost'"]}],
         "source": ["df.plot()\n", "df['cost']"]},
    ]
    path.write_text(json.dumps({"cells": cells, "metadata": {}, "nbformat": 4, "nbformat_minor": 5}),
                    encoding="utf-8")


def test_a_notebook_is_read_as_its_cells_with_their_outputs_and_its_picture_given_as_a_picture(tmp_path):
    book = tmp_path / "sales.ipynb"
    _notebook(book, _picture(1600, 400))
    out = files.read(str(book))
    assert "a Jupyter notebook read as its cells and their outputs; lines 1-" in out.split("\n")[0]
    assert [row.split("\t", 1)[1] for row in _body(out)] == [
        "[cell 1: markdown]", "# Sales", "By month.",
        "[cell 2: code]", "import pandas as pd", "df = pd.read_csv('sales.csv')", "df.head(1)",
        "[output]", "rows: 12", "[output]", "   month  total", "0  Jan    10",
        "[cell 3: code]", "df.plot()", "df['cost']",
        # The picture is named where it is, its text stand-in left out; a traceback without its colour codes.
        "[output: a picture, image/png]", "[output: error]", "KeyError: 'cost'"]
    # Its picture, as a picture file's: JPEG on white, its long edge at most what the model is shown.
    told, pictures = files.notebook(str(book))
    assert told == out
    [shown] = pictures
    picture = Image.open(io.BytesIO(base64.b64decode(shown)))
    assert picture.format == "JPEG" and picture.size == (files.PICTURE_EDGE, 392)
    assert min(picture.getpixel((10, 196))) >= 250
    # Only the pictures of the lines a read shows come with it.
    assert files.notebook(str(book), offset=1, limit=8)[1] == []
    assert len(files.notebook(str(book), offset=16, limit=1)[1]) == 1
    assert files.notebook(str(tmp_path / "other.txt")) is None


def test_a_file_named_as_a_notebook_that_is_not_one_is_read_as_its_text(tmp_path):
    odd = tmp_path / "odd.ipynb"
    odd.write_text('{"worksheets": []}', encoding="utf-8")
    assert _body(files.read(str(odd))) == ['    1\t{"worksheets": []}']
    assert files.notebook(str(odd)) == (files.read(str(odd)), [])


def test_a_notebook_nested_too_deep_to_parse_is_read_as_its_text(tmp_path):
    deep = tmp_path / "deep.ipynb"
    deep.write_text("[" * 100000 + "]" * 100000, encoding="utf-8")
    [first] = _body(files.read(str(deep)))
    assert first.split("\t", 1)[1].startswith("[[[[")


def test_read_file_gives_the_model_a_notebooks_cells(app, turn, tmp_path):
    book = tmp_path / "open" / "sales.ipynb"
    book.parent.mkdir()
    _notebook(book, _picture(160, 40))
    done = turn("What does sales.ipynb do?", call("read_file", path=str(book)), say("It plots sales."),  # copy: voice
                cards="no")
    seen = done.result_of(done.calls()[0]["id"])
    assert "[cell 2: code]" in seen and "rows: 12" in seen and "[output: a picture, image/png]" in seen
    assert '"cell_type"' not in seen


def test_a_notebooks_picture_output_reaches_a_model_that_takes_pictures(app, turn, tmp_path):
    measured(app, pictures="yes")
    book = tmp_path / "open" / "sales.ipynb"
    book.parent.mkdir()
    _notebook(book, _picture(160, 40))
    done = turn("What does sales.ipynb plot?", call("read_file", path=str(book)), say("Sales."),  # copy: voice
                cards="no")
    last = done.asked()[-1]["messages"][-1]["content"]
    assert [p["image_url"]["url"][:23] for p in last if p["type"] == "image_url"] == ["data:image/jpeg;base64,"]
