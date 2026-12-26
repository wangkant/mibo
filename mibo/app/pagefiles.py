"""The app page's own files: its pages, scripts and styles, its catalogs of words and Mibo's figure, each served by name
from the page's folder (`mount`, called by welcome.create_app)."""
from __future__ import annotations

import asyncio
import functools
import hashlib
import json
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from mibo.app.workspace import Workspace
from mibo.store.appfiles import ASSETS
from mibo.text import i18n, langs

# Each /locale.js answer as last built, with the catalog files' stamps it was built from.
_locale_scripts: dict[str, tuple[tuple, bytes]] = {}
# In a page's head: a run of its own style sheets or of its scripts, each file of one, and what is said beside them.
_RUN = re.compile(r'(?:<link rel="stylesheet" href="/assets/[^"]+" />\s*)+|(?:<script src="/assets/[^"]+" defer></script>\s*)+')
_PART = re.compile(r'(?:<link rel="stylesheet" href|<script src)="/assets/([^"]+)"')
_COMMENT = re.compile(r"<!--.*?-->\s*", re.DOTALL)
# Each page as last put together, with the stamps of the files it was built from, and the joined files they name.
_pages: dict[str, tuple[tuple, bytes]] = {}
_joined: dict[str, bytes] = {}
JOINED_TYPES = {"css": "text/css", "js": "text/javascript"}


@functools.cache
def served(folder: str, pattern: str) -> frozenset[str]:
    """The files under ASSETS/`folder` matching `pattern`: a requested name is matched against this set, never joined
    into a path unchecked."""
    root = (ASSETS / folder).resolve()
    # A link or a junction in the folder serves nothing from outside it.
    return frozenset(path.relative_to(root).as_posix() for path in root.glob(pattern)
                     if path.is_file() and path.resolve().is_relative_to(root) and not path.is_symlink())


def page_assets() -> frozenset[str]:
    """The page's own scripts and styles: the .js and .css files beside app.html."""
    return served(".", "*.js") | served(".", "*.css")


def setup_parts() -> frozenset[str]:
    """Settings' sections and the scripts they draw on, each a file of its own under ASSETS/setup (setup.js is their
    shell)."""
    return served("setup", "*.js") | served("setup", "*.css")


def vendored() -> frozenset[str]:
    """The vendored scripts (NOTICE), each at the path its own imports expect: the 3D model's, and what the code view
    colours code and a program's output with (codeview.js)."""
    return served("vendor", "**/*.js")


def _stamp(path: Path) -> tuple[int, int]:
    found = path.stat()
    return found.st_mtime_ns, found.st_size


def page(name: str) -> bytes:
    """A page (app.html, pet.html) as it is served: each run of its style sheets and of its scripts as one file, named by
    what it holds, so that opening it asks for a few files and not a hundred. Built again when one of its files changes."""
    text = (ASSETS / name).read_text(encoding="utf-8")
    stamp = tuple(_stamp(ASSETS / part) for part in (name, *_PART.findall(text)))
    kept = _pages.get(name)
    if kept is None or kept[0] != stamp:
        kept = _pages[name] = stamp, _RUN.sub(_join, _COMMENT.sub("", text)).encode()
    return kept[1]


def _join(run: re.Match) -> str:
    parts = _PART.findall(run[0])
    kind = parts[0].rpartition(".")[2]
    # A script that ends without its semicolon does not run on into the next.
    end = "\n;\n" if kind == "js" else "\n"
    body = "".join(f"/* {part} */\n{(ASSETS / part).read_text(encoding='utf-8')}{end}" for part in parts).encode()
    name = f"{hashlib.sha256(body).hexdigest()[:16]}.{kind}"
    _joined[name] = body
    return (f'<link rel="stylesheet" href="/assets/joined/{name}" />' if kind == "css"
            else f'<script src="/assets/joined/{name}" defer></script>') + "\n    "


def locale_script(lang: str) -> bytes:
    """/locale.js for `lang`: its catalog, English's and the language menu (langs.NAMES), built again only when a
    catalog file (a developer's edit shows on reload) or the name for the Recycle Bin (i18n.bin_name) changes."""
    stamp = (*(_stamp(i18n.LOCALES / f"{code}.json") for code in (lang, "en")), i18n.bin_name(lang), i18n.bin_name("en"))
    kept = _locale_scripts.get(lang)
    if kept is None or kept[0] != stamp:
        data = json.dumps([lang, i18n.read_catalog(lang), i18n.read_catalog("en"), list(langs.NAMES.items())],
                          ensure_ascii=False)
        kept = _locale_scripts[lang] = stamp, f"paI18n.load(...{data});\n".encode()
    return kept[1]


def mount(app: FastAPI, workspace: Workspace) -> None:
    _mount_pages(app, workspace)
    _mount_assets(app, workspace)


def _mount_pages(app: FastAPI, workspace: Workspace) -> None:
    @app.get("/")
    async def index():
        # The app: what the character found, and the chat.
        return HTMLResponse(await asyncio.to_thread(page, "app.html"))

    @app.get("/pet")
    async def pet():
        # The character alone, for the small window mibo starts as.
        return HTMLResponse(await asyncio.to_thread(page, "pet.html"))

    @app.get("/compact")
    async def compact():
        # The app page again, laid out as the small chat beside the pet (compact.js).
        return HTMLResponse(await asyncio.to_thread(page, "app.html"))

    @app.get("/pill")
    async def pill():
        # The pill at the top of the screen (window/pill.py).
        return HTMLResponse(await asyncio.to_thread(page, "pill.html"))

    @app.get("/deck")
    async def deck():
        # The frame in the panel beside the chat that draws a deck's slides (fileview.js, welcome.DECK_FRAME).
        return FileResponse(ASSETS / "deckview.html")

    @app.get("/locale.js")
    async def page_locale():
        # The interface's language, its catalog, English's and the language table, for the page's scripts (i18n.js).
        script = await asyncio.to_thread(lambda: locale_script(i18n.lang(workspace.config())))
        return Response(script, media_type="text/javascript; charset=utf-8", headers={"Cache-Control": "no-store"})

    @app.get("/assets/locales/{name}")
    async def locale_file(name: str):
        # A language's catalog, for a page that changes to it.
        if name.removesuffix(".json") not in langs.CODES or not name.endswith(".json"):
            raise HTTPException(404)
        return JSONResponse(await asyncio.to_thread(i18n.read_catalog, name.removesuffix(".json")))

    @app.get("/health")
    async def health():
        # That the page answers, nothing more.
        return {"ok": True}


def _mount_assets(app: FastAPI, workspace: Workspace) -> None:
    @app.get("/assets/{name}")
    async def asset(name: str):
        if name not in page_assets():
            raise HTTPException(404)
        return FileResponse(ASSETS / name)

    @app.get("/assets/joined/{name}")
    async def joined(name: str):
        # Another name when what it holds changes (`page`).
        if name not in _joined:
            raise HTTPException(404)
        return Response(_joined[name], media_type=JOINED_TYPES[name.rpartition(".")[2]],
                        headers={"Cache-Control": "max-age=31536000, immutable"})

    @app.get("/assets/vendor/{path:path}")
    async def vendor_file(path: str):
        if path not in vendored():
            raise HTTPException(404)
        # As released and never changed while the app runs: kept a day.
        return FileResponse(ASSETS / "vendor" / path, media_type="text/javascript",
                            headers={"Cache-Control": "max-age=86400"})

    @app.get("/assets/figures/mibo.svg")
    async def mibo_figure():
        # Mibo's drawing; another character's files are the home's own (panels/packs.py, panels/vrm.py), behind the token.
        return FileResponse(ASSETS / "figures" / "mibo.svg", media_type="image/svg+xml")

    @app.get("/assets/setup/{name}")
    async def setup_part(name: str):
        # A section's script, and the styles of the one that has its own (skills.css).
        if name not in setup_parts():
            raise HTTPException(404)
        return FileResponse(ASSETS / "setup" / name)
