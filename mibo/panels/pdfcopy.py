"""“Save as PDF” in the panel beside the chat (madefiles.js): a deck or a Word document a reply gave, as the panel draws
it (shell/office/look.py), printed by the installed browser, headless, each slide or page on one of its own size.

A file the panel does not draw as it is (`_whole`) is left to its own program: the PDF would lack a part, or show it
otherwise, without a word."""
from __future__ import annotations

import asyncio
import io
import os
import zipfile
from pathlib import Path

from fastapi import Request

from mibo.panels.page import error_response, own_page
from mibo.panels.shell import TURN
from mibo.shell import library
from mibo.shell.office import look
from mibo.shell.office.preview_kit import FORMATS
from mibo.web import installed_browser

ERRORS: frozenset[str] = frozenset({"pdf_parts", "pdf_browser"})
# How long the printing may take, the browser's start with it [own choice].
PRINT_S = 60
# The elements of a part that the panel's drawing leaves out or shows otherwise. Of a document (preview_doc.py): notes, text
# boxes and other drawings, embedded objects, pictures the text runs around, hidden text, equations, SmartArt, ink. Of a
# deck (deckview.js): sound and film, embedded objects, ink.
UNDRAWN = {
    "pages": frozenset(("footnoteReference", "endnoteReference", "pict", "object", "altChunk", "vanish", "anchor", "wsp",
                        "wgp", "wpc", "relIds", "contentPart", "oMath")),
    "deck": frozenset(("oleObj", "contentPart", "media", "videoFile", "audioFile"))}
# The parts of a chart in a document that its drawing there leaves out (preview_chart.py).
UNDRAWN_CHART = frozenset(("trendline", "errBars", "bubbleChart", "radarChart", "stockChart", "surfaceChart", "ofPieChart"))


def _parts(kind: str, path: str) -> list[bytes]:
    """The parts of the file that are drawn: the document with its headers, footers and charts, or the slides with their layouts
    and masters."""
    if kind == "pages":
        from docx import Document  # noqa: PLC0415 start
        part = Document(path).part
        return [part.blob, *(rel.target_part.blob for rel in part.rels.values()
                             if not rel.is_external and rel.reltype.endswith(("/header", "/footer", "/chart")))]
    from pptx import Presentation  # noqa: PLC0415 start
    found = {}
    for slide in Presentation(path).slides:
        layout = slide.slide_layout
        found.update((part.partname, part.blob) for part in (slide.part, layout.part, layout.slide_master.part))
    return list(found.values())


def _shown(value, key: str):
    """Every value the preview `value` holds under `key`, at any depth."""
    if isinstance(value, list):
        for item in value:
            yield from _shown(item, key)
    elif isinstance(value, dict):
        for name, item in value.items():
            if name == key:
                yield item
            else:
                yield from _shown(item, key)


def _length(words) -> int:
    return sum(len("".join(str(text or "").split())) for text in words)


def _drawable(name: str, data: bytes) -> bool:
    """A picture a browser draws: none kept as Windows' own drawing calls (EMF, WMF)."""
    from PIL import Image, UnidentifiedImageError  # noqa: PLC0415 start
    if name.lower().endswith(".svg"):
        return True
    try:
        Image.open(io.BytesIO(data), formats=FORMATS).close()
    except (UnidentifiedImageError, OSError):
        return False
    return True


def _whole(kind: str, path: str, shown) -> bool:
    """Whether the file is drawn as it is, all of it: a page of one size and in one column, every word of the text and every
    picture among them."""
    from lxml import etree  # noqa: PLC0415 start

    from mibo.shell.office.preview_doc import W_  # noqa: PLC0415 start
    trees = [etree.fromstring(part) for part in _parts(kind, path)]
    for tree in trees:
        names = {etree.QName(one).localname for one in tree.iter(etree.Element)}
        if (UNDRAWN[kind] | UNDRAWN_CHART) & names or any(one.get(W_ + "num", "1") != "1" for one in tree.iter("{*}cols")):
            return False
    if kind == "deck":
        with zipfile.ZipFile(path) as package:
            return all(_drawable(name, package.read(name)) for name in package.namelist() if name.startswith("ppt/media/"))
    pages = {(one.get(W_ + "w"), one.get(W_ + "h")) for one in trees[0].iter(W_ + "pgSz")}
    # A tab is no letter, and a page number stands in a field.
    return len(pages) <= 1 and "" not in _shown(shown, "img") and _length(
        run.get("t") for runs in _shown(shown["blocks"], "runs") for run in runs) >= _length(one.text for one in trees[0].iter(W_ + "t"))


def drawn(path: str) -> tuple[str, object] | None:
    """(kind, what it is drawn from) of a deck or a document drawn whole (`_whole`); None for any other file."""
    kind = look.KINDS.get(os.path.splitext(path)[1].lower())
    if kind not in UNDRAWN:
        return None
    shown = look.view(kind, Path(path).read_bytes())
    cut = isinstance(shown, dict) and shown.get("cut")
    return (kind, shown) if not cut and _whole(kind, path, shown) else None


async def _print(home: Path, kind: str, shown) -> bytes:
    # A profile of its own: the pictures for the model may be drawn meanwhile (look.py).
    browser = installed_browser.Browser(home / "runtime" / "print", headless=True)
    context = await browser.start()
    try:
        await context.route("**/*", lambda route: route.abort())
        return await look.printed(await context.new_page(), kind, shown)
    finally:
        await browser.stop()


async def printed(home: Path, kind: str, shown) -> bytes:
    """The PDF of a preview; ValueError with a code of ERRORS or "generic"."""
    task = asyncio.ensure_future(_print(home, kind, shown))
    done, _ = await asyncio.wait({task}, timeout=PRINT_S)
    if not done:
        # Not awaited: the browser closes behind the answer (look.pictures).
        task.cancel()
        raise ValueError("generic")
    try:
        return task.result()
    except RuntimeError as error:
        missing = str(error) in (installed_browser.NO_BROWSER, installed_browser.NO_DRIVER)
        raise ValueError("pdf_browser" if missing else "generic") from None
    except ConnectionError:
        raise ValueError("generic") from None


def mount(app, workspace, body) -> None:
    printing = asyncio.Lock()

    def given(turn, n) -> tuple[str, str, bool] | None:
        """File `n` the turn `turn` gave the person, as the panel's other presses find it (panels/shell.py)."""
        shell = getattr(app.state, "shell", None)
        if shell is None or not isinstance(turn, str) or not TURN.fullmatch(turn) or type(n) is not int:
            return None
        if shell.checkpoints.has(turn) and shell.checkpoints.turn(turn).state["undone"]:
            return None
        return library.place(shell.home, turn, n, shell.grants.places)

    @app.post("/api/shell/made/pdf")
    async def made_pdf(request: Request):
        """The person's own press: where it goes is asked first, in the system's Save As dialog."""
        if not own_page(request):
            return error_response("local_only", 403)
        payload = await body(request)
        found = await asyncio.to_thread(given, payload.get("turn"), payload.get("n"))
        if not found:
            return error_response("gone", 404)
        window = getattr(app.state, "window", None)
        if window is None:
            return error_response("no_window", 400)
        real, name, _ = found
        whole = await asyncio.to_thread(drawn, real)
        if whole is None:
            raise ValueError("pdf_parts")
        target = await asyncio.to_thread(window.pick_save, os.path.splitext(name)[0] + ".pdf")
        if not target:
            return {"saved": False}
        async with printing:
            data = await printed(Path(workspace.home), *whole)
        try:
            await asyncio.to_thread(Path(target).write_bytes, data)
        except OSError:
            raise ValueError("generic") from None
        return {"saved": True}
