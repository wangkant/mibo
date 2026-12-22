"""The app page's own files: its pages, scripts and styles, its catalogs of words, the pet's figures and the
characters' portraits, each served by name from the page's folder (`mount`, called by welcome.create_app)."""
from __future__ import annotations

import asyncio
import functools
import json

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response

from mibo.app.workspace import Workspace
from mibo.config import setup_wizard as sw
from mibo.store.appfiles import ASSETS, PET_FIGURES
from mibo.text import i18n, langs

FIGURE_TYPES = {"svg": "image/svg+xml", "webp": "image/webp", "pet.webp": "image/webp", "pet.json": "application/json"}
# Each /locale.js answer as last built, with the catalog files' stamps it was built from.
_locale_scripts: dict[str, tuple[tuple, bytes]] = {}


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


def _stamp(lang: str) -> tuple[int, int]:
    found = (i18n.LOCALES / f"{lang}.json").stat()
    return found.st_mtime_ns, found.st_size


def locale_script(lang: str) -> bytes:
    """/locale.js for `lang`: its catalog, English's and the language menu (langs.NAMES), built again only when a
    catalog file (a developer's edit shows on reload) or the name for the Recycle Bin (i18n.bin_name) changes."""
    stamp = (_stamp(lang), _stamp("en"), i18n.bin_name(lang), i18n.bin_name("en"))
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
        return FileResponse(ASSETS / "app.html")

    @app.get("/pet")
    async def pet():
        # The character alone, for the small window mibo starts as.
        return FileResponse(ASSETS / "pet.html")

    @app.get("/compact")
    async def compact():
        # The app page again, laid out as the small chat beside the pet (compact.js).
        return FileResponse(ASSETS / "app.html")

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

    @app.get("/assets/vendor/{path:path}")
    async def vendor_file(path: str):
        if path not in vendored():
            raise HTTPException(404)
        # As released and never changed while the app runs: kept a day, as the portraits are.
        return FileResponse(ASSETS / "vendor" / path, media_type="text/javascript",
                            headers={"Cache-Control": "max-age=86400"})

    @app.get("/assets/figures/{name}")
    async def pet_figure(name: str):
        # A figure is a drawing (<key>.svg) or a sheet of frames cut from a painting (<key>.webp),
        # and a painted one has the pet's poses too (<key>.pet.webp, laid out in <key>.pet.json).
        # A 3D model the person imported is their own file: panels/vrm.py serves it, behind the token.
        key, _, kind = name.partition(".")
        path = ASSETS / "figures" / name
        if key not in PET_FIGURES or kind not in FIGURE_TYPES or not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, media_type=FIGURE_TYPES[kind])

    @app.get("/assets/setup/{name}")
    async def setup_part(name: str):
        # A section's script, and the styles of the one that has its own (skills.css).
        if name not in setup_parts():
            raise HTTPException(404)
        return FileResponse(ASSETS / "setup" / name)

    @app.get("/assets/characters/{name}")
    async def character_portrait(name: str):
        path = sw.portrait(name.removesuffix(".webp")) if name.endswith(".webp") else None
        if path is None:
            raise HTTPException(404)
        return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "max-age=86400"})
