"""Character packs: a character besides Mibo as a folder of plain files, one more kind of what skills are added as
(skills/store.py): CHARACTER.md names it in a SKILL.md's front matter and holds its words to the model, beside pictures of
it (data/characters/README.md). Kept as runtime/desktop/characters/<name>/, checked whole first (skills/packcheck.py): nothing
in a pack runs or is fetched, and the model reads its text alone."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import threading
import time
from dataclasses import dataclass, field
from functools import cache, cached_property, lru_cache
from pathlib import Path

import yaml

from mibo import __version__
from mibo.config import setup_wizard as sw
from mibo.home import resource
from mibo.skills import market, store
from mibo.store import settingsfile
from mibo.store.appfiles import app_settings, save_app_settings
from mibo.store.storage import atomic_write_text, dated_copy, replace, swap_in

logger = logging.getLogger("mibo.skills")

FILE = "CHARACTER.md"
# The same in another language of the interface: CHARACTER.zh.md.
SPOKEN = re.compile(r"^CHARACTER(?:\.(" + "|".join(sw.LANGS) + r"))?\.md$")
# Where a pack came from and when, the app's own note beside its files; the folder is as it was checked otherwise.
RECORD = "record.json"
# What the page and the pet may be given of a pack, by name.
SERVED = {"figure.webp": "image/webp", "face.webp": "image/webp", "pet.webp": "image/webp", "pet.json": "application/json",
          "model.vrm": "model/gltf-binary", "meta.json": "application/json"}
# Names that mean another character: Mibo, one's own of 0.5.0 (panels/look.py) and the basic persona.
TAKEN = frozenset({sw.MIBO, sw.TEMPLATE, sw.OWN_AVATAR, "custom"})
# The app's own packs, each with its files' sha256 and size (tools/character_pack.py), and their place in the repository.
LISTED = ("data", "characters")
REPOSITORY = {"host": "github.com", "repo": "wangkant/mibo"}
# What 0.5.0 and before called them: homes set up then still do.
RENAMED = {"chatgpt": "bailong", "deepseek": "dafeiyu", "claude": "daxiaojie"}
OURS = "mibo"
# How long a press waits for the download of a pack this copy of the app carries as well [own choice].
SOON_S = 15
_changing = threading.Lock()


@dataclass(frozen=True)
class Pack:
    key: str
    folder: Path
    # By language, "" the pack's own: (its name, what it is like in a line, its words to the model).
    words: dict[str, tuple[str, str, str]]
    license: str = ""
    author: str = ""
    source: str = ""
    color: str = ""
    # Where it was added from: OURS, an address, or the name of a file.
    origin: str = ""
    added: float = 0.0
    files: frozenset[str] = field(default_factory=frozenset)

    def said(self, lang: str) -> tuple[str, str, str]:
        """Its name, line and words in `lang`, else in the language it is a kind of, else in its own."""
        return next(self.words[code] for code in (lang, lang.split("-")[0], "") if code in self.words)

    @cached_property
    def shapes(self) -> tuple:
        """Its words as a home that speaks any language of the interface holds them (setup_wizard.held)."""
        return tuple((self.key, lang, sw.shape(self.said(lang)[2], lang)) for lang in sw.LANGS)

    @property
    def names(self) -> frozenset[str]:
        return frozenset(name for name, _, _ in self.words.values())


def folder(home: Path) -> Path:
    return Path(home) / "runtime" / "desktop" / "characters"


# ------------------------------------------------------------------ reading

def front(raw: bytes) -> tuple[dict, str]:
    """(front matter, words) of a CHARACTER.md; ValueError with store._front's code when it does not read."""
    return store._front(raw.decode("utf-8", "replace"))


def slug(name: str) -> str:
    """`name` as a pack's folder is named."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:store.MAX_NAME].strip("-") or "my-character"


def compose(head: dict, text: str) -> bytes:
    """A CHARACTER.md of this front matter, its empty lines left out, and these words."""
    head = yaml.safe_dump({k: v for k, v in head.items() if v}, allow_unicode=True, sort_keys=False, width=10_000)
    return f"---\n{head}---\n\n{text}\n".encode()


@lru_cache(64)
def _read(place: Path, stamps: tuple) -> Pack:
    heads, words = {}, {}
    for name, *_ in stamps:
        if spoken := SPOKEN.match(name):
            head, text = front((place / name).read_bytes())
            heads[spoken[1] or ""] = head
            words[spoken[1] or ""] = head["title"], head.get("description", ""), text
    head = heads[""]
    record = json.loads((place / RECORD).read_text(encoding="utf-8")) if (place / RECORD).is_file() else {}
    return Pack(place.name, place, words, **{k: head.get(k, "") for k in ("license", "author", "source", "color")},
                origin=record.get("origin", ""), added=record.get("at", 0.0),
                files=frozenset(name for name, *_ in stamps if name in SERVED))


def read(place: Path) -> Pack | None:
    """The pack kept in the folder `place`; None where there is none, or one changed by hand that no longer reads."""
    try:
        stamps = tuple(sorted((p.name, (s := p.stat()).st_mtime_ns, s.st_size) for p in place.iterdir()
                              if p.is_file() and not p.is_symlink()))
        return _read(place, stamps) if FILE in {name for name, *_ in stamps} else None
    except (OSError, ValueError, LookupError, TypeError):
        return None


def kept(home: Path) -> list[Pack]:
    """The packs added, in the order they were."""
    packs = [read(place) for place in store._folders(folder(home)) if store.NAME.match(place.name)]
    return sorted(filter(None, packs), key=lambda pack: (pack.added, pack.key))


def get(home: Path, key: str) -> Pack | None:
    return read(folder(home) / key) if store.NAME.match(key) else None


def persona_text(pack: Pack, lang: str, *, name: str) -> str:
    """Its words as a home's persona.txt holds them."""
    return sw.render_persona(pack.said(lang)[2], name=name, lang=lang)


def _held(packs: list[Pack], text: str) -> tuple[str, str, str] | None:
    return sw.held(text, (shape for pack in packs for shape in pack.shapes))


def origin(home: Path, text: str, figure: str = "") -> tuple[str, str, str] | None:
    """(key, lang, name) of the shipped character or the pack that a home's persona `text` is, unedited; None for a text
    of the person's own. Of packs with one text, drawn anew under another name, the one whose `figure` is shown."""
    return sw.shipped_persona(text) or _held(sorted(kept(home), key=lambda pack: pack.key != figure), text)


def ours(text: str) -> tuple[str, str, str] | None:
    """The same of the characters that come from Mibo, the ones this copy carries included."""
    return sw.shipped_persona(text) or _held(offered(), text)


def back_up_persona(home: Path) -> Path | None:
    """Copy a persona.txt someone wrote to persona.txt.bak and a dated copy
    before it is replaced; a character's own words need no copy."""
    path = Path(home) / "persona.txt"
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    if not text.strip() or origin(home, text) is not None:
        return None
    aside = path.with_name("persona.txt.bak")
    atomic_write_text(aside, text)
    # The next replacement writes persona.txt.bak again: this one stays.
    return dated_copy(aside)


# ----------------------------------------------------------- adding and removing

def keep(home: Path, key: str, files: dict[str, bytes], came: str) -> Pack:
    """The checked `files` kept as the pack `key`, added from `came`, in place of an earlier one from there. ValueError
    "character_exists" for one of its name from elsewhere."""
    with _changing:
        there = get(home, key)
        if there is not None and there.origin != came:
            raise ValueError("character_exists")
        record = json.dumps({"origin": came, "at": there.added if there else time.time()}, ensure_ascii=False)
        swap_in(folder(home), key, {**files, RECORD: record.encode("utf-8")})
    logger.info("[Skills] the character pack %s was added", key)
    return get(home, key)


def remove(home: Path, key: str) -> None:
    aside = folder(home) / f"{key}.aside"
    with _changing:
        shutil.rmtree(aside, ignore_errors=True)
        # Out of the list at once and whole: a picture of it another program still reads leaves it as it was.
        replace(folder(home) / key, aside)
        shutil.rmtree(aside, ignore_errors=True)


# ------------------------------------------------------------------- the app's own packs

def carried() -> Path:
    """The packs of the repository as this copy of the app carries them. A home that had one of them before 0.6.0 takes it
    from here at the update (`settle`), with no network and nothing asked, and Settings shows their pictures from here;
    anyone else downloads one, and is given this copy where that fails (`fetch`)."""
    return resource(*LISTED)


@cache
def _listed(path: Path, stamp: tuple) -> dict[str, dict]:
    return json.loads(path.read_text(encoding="utf-8"))["packs"]


def listed() -> dict[str, dict]:
    """The app's own packs by name: {"files": {name: sha256}, "size": bytes}."""
    path = carried() / "packs.json"
    return _listed(path, (path.stat().st_mtime_ns, path.stat().st_size))


def offered() -> list[Pack]:
    return [read(carried() / key) for key in listed()]


def named(words: str) -> str:
    """The app's own pack that `words` name, by its folder or its name in any language; "" for none."""
    asked = words.strip().casefold()
    return next((pack.key for pack in offered() if asked in {pack.key, *(name.casefold() for name in pack.names)}), "")


async def fetch(home: Path, key: str) -> dict[str, bytes]:
    """The app's own pack `key`: downloaded, or the same files as this copy of the app carries them where the repository does
    not give them within SOON_S (no network, a slow mirror, a version newer than what is published)."""
    if key not in listed():
        raise ValueError("character_gone")
    copy = carried() / key
    if not copy.is_dir():
        return await _downloaded(home, key)
    try:
        return await asyncio.wait_for(_downloaded(home, key), SOON_S)
    except (ValueError, asyncio.TimeoutError) as error:
        logger.info("[Skills] the character pack %s is taken from this copy of the app: %r", key, error)
        return await asyncio.to_thread(lambda: {name: (copy / name).read_bytes() for name in listed()[key]["files"]})


async def _downloaded(home: Path, key: str) -> dict[str, bytes]:
    """From the public repository or its mirrors, as a market skill's files come (market._checked): each file checked against
    the sha256 this app carries, at this version's tag, else on main."""
    gate, silent = asyncio.Semaphore(market.AT_ONCE), set()

    async def take(name: str, sha: str) -> tuple[str, bytes]:
        async with gate:
            for ref in (f"v{__version__}", "main"):
                try:
                    where = {**REPOSITORY, "commit": ref, "path": "/".join((*LISTED, key))}
                    return name, await market._checked(home, where, name, sha, store.MAX_MEMBER, 60, silent)
                except ValueError as error:
                    failed = error
            raise failed

    return dict(await asyncio.gather(*(take(name, sha) for name, sha in listed()[key]["files"].items())))


async def add(home: Path, key: str) -> Pack:
    """The app's own pack `key`, downloaded and kept."""
    return await asyncio.to_thread(keep, home, key, await fetch(home, key), OURS)


def settle(home: Path) -> None:
    """A home whose character, picture or pet is one that 0.5.0 carried as its own goes on with it as a pack, at the update,
    after a reinstall and after a backup of then is put back."""
    values, desktop = settingsfile.values(home, keys=False), folder(home).parent
    settings = app_settings(desktop)
    card = Path(home) / "persona.txt"
    spoken = ours(card.read_text(encoding="utf-8")) if card.is_file() else None
    picture, pet = str(values.get("PERSONA_AVATAR") or "").strip(), settings.get("pet")
    wanted = {RENAMED.get(one, one) for one in (picture, pet, spoken and spoken[0])} & set(listed())
    for key in wanted:
        if get(home, key) is None:
            keep(home, key, {name: (carried() / key / name).read_bytes() for name in listed()[key]["files"]}, OURS)
    if picture in RENAMED:
        settingsfile.write(home, {"PERSONA_AVATAR": RENAMED[picture]})
    if pet in RENAMED:
        save_app_settings(desktop, pet=RENAMED[pet])
