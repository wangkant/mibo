"""Adding a character pack (skills/characters.py): one of the app's own by a press in Settings › Character or a word in the
chat, any other from a file or an address the person typed, shown with its whole text before it is added; and the files of
the packs, for the pages that draw them."""
from __future__ import annotations

import asyncio
import base64
import re
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse

from mibo.panels import look, vrm
from mibo.panels.page import error_response, own_page
from mibo.panels.shell import _reveal
from mibo.safety import acting
from mibo.safety.cardwait import Card
from mibo.safety.given import chat_record, typed
from mibo.shell.grants import KNOWN, known_folder
from mibo.skills import characters, market, packcheck, store
from mibo.store.storage import disk_full
from mibo.text import chatlangs, i18n, langs
from mibo.web import ingestion

ERRORS = frozenset({"character_exists", "character_gone", "character_no_archive", "character_too_large", "skill_high_risk",
                    "market_check_unavailable", "market_fetch_failed", "market_hash_mismatch"})
# How long a pack read from a file waits for the press that adds it [own choice].
READ_S = 1800


def ready(data: bytes, root: str = "") -> packcheck.Found:
    """The pack in a zip as it would be kept, its 3D model read and written anew like one's own (panels/vrm.py)."""
    found = packcheck.check(data, root)
    if packcheck.MODEL in found.files:
        try:
            found.files.update(vrm.read_in(found.files.pop(packcheck.MODEL)))
        except ValueError as error:
            found.unfit("model", error=str(error))
    return found


def brought(data: bytes, root: str = "") -> packcheck.Found:
    """The same of a pack from elsewhere, which cannot pass for one of the app's own by its name."""
    found = ready(data, root)
    if found.key in characters.listed():
        found.unfit("name_taken", name=found.key)
    return found


def said(found: packcheck.Found, lang: str) -> list[str]:
    """What does not fit in a pack, a sentence each."""
    lines = []
    for problem in found.problems:
        slots = {key: value for key, value in problem.items() if key != "code"}
        if problem["code"] == "model":
            lines.append(i18n.t(f"characters.errors.{slots['error']}", lang))
        else:
            lines.append(i18n.t(f"characters.problems.{problem['code']}", lang, **slots))
    return lines


async def fetched(address: str) -> tuple[bytes, str]:
    """(the zip, the folder in it) an address names: a zip itself, or a repository or a folder of one as a skill's address is
    read (store.archive_for)."""
    page, named = store.full_address(address)
    url, inner = page, ""
    if not urlsplit(page).path.lower().endswith(".zip"):
        url, inner, _ = store.archive_for(page.removesuffix(characters.FILE))
    got = await ingestion.safe_fetch_url(url, timeout=60, max_wire_bytes=packcheck.MAX_PACK,
                                         max_decoded_bytes=packcheck.MAX_PACK, headers={"User-Agent": "Mibo"}, max_redirects=5)
    if got is None:
        raise ValueError("market_fetch_failed")
    top = await asyncio.to_thread(store.archive_top, got.content)
    return got.content, "/".join(part for part in (top, inner or named) if part)


def spoken(found: packcheck.Found, lang: str) -> str:
    """Which of a pack's languages stands for `lang`, as characters.Pack.said picks it."""
    return next(one for one in (lang, lang.split("-")[0], "") if one in found.words)


def whole(found: packcheck.Found, lang: str) -> str:
    """All a pack may ever say to the model: its text in the language the chats are in, then its name and text in each other
    it has."""
    first = spoken(found, lang)
    return "\n\n".join([found.words[first][2], *(
        f"{langs.NAMES.get(code, 'CHARACTER.md')}: {found.words[code][0]}\n{found.words[code][2]}"
        for code in found.words if code != first)])


def own_address(address: str) -> str | None:
    """The app's own pack an address of its repository names, "" for the repository or the folder of them all; None for any
    other address."""
    page, named = store.full_address(address)
    path = urlsplit(page if "://" in page else f"https://{page}").path.rstrip("/").removesuffix(f"/{characters.FILE}")
    owner, last = f"/{characters.REPOSITORY['repo']}", named or path.rpartition("/")[2]
    if path.lower() != owner and not path.lower().startswith(f"{owner}/"):
        return None
    if last in characters.listed():
        return last
    return "" if not named and (path.lower() == owner or path.endswith("/".join(characters.LISTED))) else None


def _theirs(address: str, words: list[str]) -> bool:
    """Whether `address` stands in the person's typed `words`, or is one pack of a repository that does (owner/repo/pack)."""
    def stands(one: str) -> bool:
        whole = re.compile(rf"(?<![A-Za-z0-9_.-]){re.escape(one)}(?![A-Za-z0-9_-]|\.[A-Za-z0-9])")
        return typed(one, words) or any(whole.search(line) for line in words)

    page, named = store.full_address(address)
    return stands(address) or (bool(named) and (stands(page) or stands(page.removeprefix("https://github.com/"))))


def card(found: packcheck.Found, address: str, lang: str) -> dict:
    """The question before a pack from an address is added: what it is, its licence and origin, and its whole text, that of
    `lang`, the chats' language, first."""
    def words(code: str) -> dict:
        title, about, _ = found.words[spoken(found, code)]
        licence = i18n.t("characters.licence", code, license=found.head["license"]) if found.head["license"] \
            else i18n.t("characters.noLicence", code)
        return {"title": i18n.t("ask.addCharacter", code, name=title), "lines": [
            *([about] if about else []), " · ".join(filter(None, (licence, found.head["author"]))),
            i18n.t("characters.from", code, address=address), whole(found, lang)]}
    picture = found.files.get("figure.webp") or found.files.get("face.webp")
    return {"type": "character", **{code: words(code) for code in chatlangs.CODES},
            **({"picture": base64.b64encode(picture).decode()} if picture else {})}


def mount(app, workspace, body) -> None:
    home = Path(workspace.home)
    cards = Card(workspace, lambda: getattr(app.state, "window", None))
    # What was read from a file and waits for the press, by its token.
    waiting: dict[str, tuple[packcheck.Found, str]] = {}

    async def reviewed(found: packcheck.Found) -> None:
        """Its words read by the person's own model as a skill's are before one is added (market.rated_high)."""
        texts = {name: found.files[name] for name in found.files if name.endswith(".md")}
        if await market.rated_high(texts, lambda system, messages: acting.reviewer(workspace)(system, messages)):
            raise ValueError("skill_high_risk")

    def taken(found: packcheck.Found, came: str) -> None:
        """Kept; the one in use, replaced by a newer copy from the same place, is put on again as it is now."""
        worn = look.chosen(workspace, workspace.config()) == found.key
        there = characters.get(home, found.key)
        if there is not None and there.origin != came:
            raise ValueError("character_exists")
        if worn:
            look.choose(workspace, look.sw.MIBO)
        try:
            characters.keep(home, found.key, found.files, came)
        finally:
            if worn:
                look.choose(workspace, found.key)

    def preview(found: packcheck.Found, lang: str) -> dict:
        """A pack read from a file, as the page shows it before it is added."""
        name, about, text = found.words[spoken(found, lang)] if "" in found.words else ("", "", "")
        picture = found.files.get("figure.webp") or found.files.get("face.webp")
        return {"key": found.key, "name": name, "line": about, "text": text and whole(found, look.lang_of(workspace.config())), **found.head, "left": found.left,
                "problems": said(found, lang),
                "picture": f"data:image/webp;base64,{base64.b64encode(picture).decode()}" if picture else ""}

    @app.post("/api/characters/add")
    async def add_ours(request: Request):
        payload = await body(request)
        await characters.add(home, str(payload.get("key") or ""))
        return await asyncio.to_thread(look.characters, workspace, str(payload.get("lang") or ""))

    @app.post("/api/characters/read")
    async def read_file(request: Request, name: str = "", lang: str = "en"):
        """A pack chosen as a file: what it is and what does not fit, and the token that adds it."""
        raw = await vrm.read_upload(request, packcheck.MAX_PACK, "character_too_large")
        found = await asyncio.to_thread(brought, raw)
        token = secrets.token_urlsafe(10)
        waiting.clear()
        if not found.problems:
            waiting[token] = found, Path(name).name[:200]
            asyncio.get_running_loop().call_later(READ_S, waiting.pop, token, None)
        return {**preview(found, lang), "token": token}

    @app.post("/api/characters/keep")
    async def keep_read(request: Request):
        payload = await body(request)
        if not own_page(request):
            return error_response("local_only", 403)
        found, came = waiting.get(str(payload.get("token") or ""), (None, ""))
        if found is None:
            raise ValueError("character_gone")
        await reviewed(found)
        await asyncio.to_thread(taken, found, came)
        waiting.clear()
        return await asyncio.to_thread(look.characters, workspace, str(payload.get("lang") or ""))

    @app.post("/api/characters/remove")
    async def remove(request: Request):
        payload = await body(request)
        return await asyncio.to_thread(look.remove, workspace, str(payload.get("key") or ""), str(payload.get("lang") or ""))

    @app.post("/api/characters/export")
    async def export(request: Request):
        """The person's own character as a pack in their Downloads folder, shown there."""
        await body(request)

        def written() -> Path:
            name, data = look.export(workspace)
            into = Path(known_folder(dict(KNOWN)["downloads"]) or Path.home())
            place = next(path for n in range(1, 1000) if not (path := into / (name if n == 1 else f"{Path(name).stem} ({n}).zip")).exists())
            place.write_bytes(data)
            return place
        place = await asyncio.to_thread(written)
        await _reveal(str(place))
        return {"name": place.name}

    @app.get("/api/packs/card")
    async def pack_card():
        """The gate's reading of the question waiting, if any (/api/confirm answers it)."""
        return {"card": cards.card}

    @app.post("/api/packs/ask")
    async def ask(request: Request):
        """From the character's turn (engine/packtool.py): the pack the person asked for by its name or by an address they
        typed. The app's own is added at once, any other shown first and added on their yes."""
        payload = await body(request)
        asked, conversation = str(payload.get("pack") or "").strip(), str(payload.get("conversation") or "")
        kept = {pack.key: pack for pack in await asyncio.to_thread(characters.kept, home)}
        own = own_address(asked)
        key = await asyncio.to_thread(characters.named, asked) or own or next(
            (pack.key for pack in kept.values() if asked.casefold() in {pack.key, *(name.casefold() for name in pack.names)}), "")

        def there(status: str, pack: characters.Pack) -> dict:
            return {"status": status, "key": pack.key, "name": pack.said(i18n.lang(workspace.config()))[0]}

        if key in kept:
            return there("there", kept[key])
        if key:
            try:
                return there("added", await characters.add(home, key))
            except ValueError as error:
                return {"status": str(error)}
            except OSError as error:
                if not disk_full(error):
                    raise
                return {"status": "disk_full"}
        if own == "" or "/" not in asked:
            return {"status": "list", "packs": [{"pack": pack.key, "name": pack.said("en")[0], "line": pack.said("en")[1]}
                                                for pack in await asyncio.to_thread(characters.offered) if pack.key not in kept],
                    "added": sorted(kept)}
        if not _theirs(asked, chat_record(workspace, conversation)[1]):
            return {"status": "not_typed"}
        try:
            data, within = await fetched(asked)
            roots = await asyncio.to_thread(packcheck.roots, data, within)
            if len(roots) != 1:
                # The names are the address's own words: only what a pack may be called reaches the model.
                called = [name for name in (Path(root).name for root in roots) if len(name) <= store.MAX_NAME and store.NAME.match(name)]
                return {"status": "several" if roots else "none", "packs": called[:40]}
            found = await asyncio.to_thread(brought, data, roots[0])
            if found.problems:
                return {"status": "unfit", "problems": said(found, "en")}
            await reviewed(found)
        except ValueError as error:
            return {"status": str(error)}
        if found.key in kept and kept[found.key].origin != asked:
            return {"status": "character_exists"}
        question = card(found, asked, look.lang_of(workspace.config()))
        yes = await cards.ask(question, conversation, {code: question[code]["title"] for code in chatlangs.CODES}, alone=True)
        if not yes:
            return {"status": "declined" if yes is False else "unanswered"}
        try:
            await asyncio.to_thread(taken, found, asked)
        except OSError as error:
            if not disk_full(error):
                raise
            return {"status": "disk_full"}
        return there("added", characters.get(home, found.key))

    @app.get("/api/characters/{key}")
    async def holds(key: str):
        """The files of a pack a page may ask for, so that it asks for no other."""
        pack = await asyncio.to_thread(characters.get, home, key)
        return {"files": sorted(pack.files) if pack else []}

    @app.get("/api/characters/{key}/{name}")
    async def file(key: str, name: str):
        """A picture, the poses or the 3D model of a pack kept, or the pictures of one the app offers."""
        pack = await asyncio.to_thread(characters.get, home, key)
        if pack is None and key in characters.listed():
            pack = await asyncio.to_thread(characters.read, characters.carried() / key)
        if pack is None or name not in pack.files:
            raise HTTPException(404)
        return FileResponse(pack.folder / name, media_type=characters.SERVED[name])
