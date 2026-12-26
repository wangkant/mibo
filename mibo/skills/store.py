"""Where skills live (<home>/skills, one level deep), how each is read and checked, added or removed. Mibo's own
records go to runtime/skills.json, never into a skill's folder, so it stays as its author wrote it. A skill that does not
read is listed with what is wrong, never offered to the model; nothing in a folder runs when it is added."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import stat
import threading
import time
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import yaml

from mibo.store.appfiles import json_to_change, read_json
from mibo.store.paths import runtime_dir_for
from mibo.store.storage import atomic_write_text, read_waiting
from mibo.text import i18n

SKILL_FILE = "SKILL.md"
# The spec's limits.
NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_NAME = 64
MAX_DESCRIPTION = 1024
# A SKILL.md larger than this is not instructions.
MAX_SKILL_FILE = 512 * 1024
# What one added archive may hold.
MAX_MEMBERS = 2000
MAX_UNPACKED = 64 * 1024 * 1024
MAX_MEMBER = 16 * 1024 * 1024
MAX_DEPTH = 8
# Characters of the steps of a skill written in the app: what one chat message may hold (page.MAX_BODY).
MAX_STEPS = 8000
# Where the record says a skill written in the app came from; its folder holds one SKILL.md of `compose`.
WRITTEN = "written"
# What reading a damaged or crafted archive's member raises.
_BROKEN = (zipfile.BadZipFile, NotImplementedError, EOFError, zlib.error)
RECORDS = "skills.json"
# How many turns used each skill (`used`), apart from the person's switches so a count never writes over one.
USES = "skill-uses.json"
# The line that names the skill for a command that runs a file in a skill's folder (shell/panel.py), per interface
# language, its {name} left to fill.
FROM_SKILL = {code: i18n.t("skillscan.fromSkill", code) for code in i18n.CODES}

_lock = threading.Lock()
_parsed: dict[tuple, tuple] = {}


@dataclass
class Skill:
    name: str
    description: str
    folder: Path
    on: bool = True
    # Codes of what is wrong; any makes the skill unusable. Warnings are shown but do not stop it.
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)
    origin: str = ""
    source: str = ""
    added: float = 0.0
    # The Chinese title and description Settings shows for a skill: its own metadata's, or made when it was added.
    title_zh: str = ""
    description_zh: str = ""
    # The title a skill written in the app was given, in the person's own words.
    title: str = ""
    digest: str = ""
    # Turns that used it (`used`): the list keeps the descriptions of the skills used most (tool.listing).
    used: int = 0

    @property
    def usable(self) -> bool:
        return self.on and not self.problems

    @property
    def model_invocable(self) -> bool:
        # disable-model-invocation: true (Claude Code's field): started only when the person types /name.
        return self.meta.get("disable-model-invocation") != "true"

    @property
    def user_invocable(self) -> bool:
        # user-invocable: false: loaded by the model alone, never by /name.
        return self.meta.get("user-invocable") != "false"

    @property
    def file(self) -> Path:
        return self.folder / SKILL_FILE


def skills_dir(home: Path) -> Path:
    return Path(home) / "skills"


def _records_path(home: Path) -> Path:
    return runtime_dir_for(Path(home), os.getenv("AGENT_RUNTIME_DIR", "")) / RECORDS


def records(home: Path, name: str = RECORDS) -> dict:
    return read_json(_records_path(home).with_name(name))


def used(home: Path, name: str) -> None:
    """One more turn that used the skill."""
    # Held by another program, one use goes uncounted and the turn goes on.
    with _lock, contextlib.suppress(PermissionError):
        counts = json_to_change(_records_path(home).with_name(USES))
        counts[name] = int(counts.get(name) or 0) + 1
        atomic_write_text(_records_path(home).with_name(USES), json.dumps(counts, ensure_ascii=False), fsync=False)


def _save(home: Path, data: dict) -> None:
    atomic_write_text(_records_path(home), json.dumps(data, ensure_ascii=False, indent=1))


def _front(text: str) -> tuple[dict, str]:
    """(front matter, body) of a SKILL.md; ValueError with a problem code when it does not read."""
    text = text.lstrip("﻿").replace("\r\n", "\n")
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        raise ValueError("no_front_matter")
    end = next((n for n in range(1, len(lines)) if lines[n].strip() == "---"), 0)
    if not end:
        raise ValueError("no_front_matter")
    head, body = "\n".join(lines[1:end]), "\n".join(lines[end + 1:]).strip()
    try:
        data = yaml.safe_load(head)
    except yaml.YAMLError:
        # Skills written for other hosts often leave a colon in an unquoted value ("description: Use when: ...");
        # their parsers take it, so it is quoted here and read again, as the integration guide suggests.
        fixed = re.sub(r"^([A-Za-z0-9_-]+):[ \t]+(?![\"'|>\[{])(.*:.*)$",
                       lambda m: f"{m.group(1)}: '" + m.group(2).replace("'", "''") + "'", head, flags=re.M)
        try:
            data = yaml.safe_load(fixed)
        except yaml.YAMLError:
            raise ValueError("bad_yaml") from None
    if not isinstance(data, dict):
        raise ValueError("bad_yaml")
    return data, body


def read(folder: Path) -> tuple[Skill, str]:
    """The skill in `folder` and its instructions, with what is wrong with it noted rather than raised."""
    path = folder / SKILL_FILE
    try:
        info = path.stat()
    except OSError:
        return Skill(folder.name, "", folder, problems=["no_skill_file"]), ""
    key = (str(path), info.st_mtime_ns, info.st_size)
    with _lock:
        hit = _parsed.get(key)
    if hit is None:
        try:
            hit = _read_file(path, info.st_size)
        except OSError:
            # Looked at anew each time: its time and size stay as they are when it can be read again.
            return Skill(folder.name, "", folder, problems=["unreadable"]), ""
        with _lock:
            if len(_parsed) > 400:
                _parsed.clear()
            _parsed[key] = hit
    name, description, meta, body, problems, warnings, digest = hit
    return Skill(name or folder.name, description, folder, problems=list(problems),
                 warnings=list(warnings), meta=dict(meta), digest=digest), body


def readable(raw: bytes) -> str | None:
    """A skill's file as text, None for one that is not text: what use_skill hands the model, and so what the check
    before a skill is added reads."""
    return None if b"\0" in raw[:4096] else raw.decode("utf-8", "replace")


def _read_file(path: Path, size: int) -> tuple:
    folder = path.parent
    if size > MAX_SKILL_FILE:
        return "", "", {}, "", ["too_large"], [], ""
    raw = read_waiting(path, Path.read_bytes)
    digest = hashlib.sha256(raw).hexdigest()[:16]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return "", "", {}, "", ["not_text"], [], digest
    if "\0" in text:
        return "", "", {}, "", ["not_text"], [], digest
    try:
        data, body = _front(text)
    except ValueError as e:
        return "", "", {}, "", [str(e)], [], digest
    problems, warnings = [], []
    name = data.get("name")
    name = name.strip() if isinstance(name, str) else ""
    if not name:
        problems.append("no_name")
    elif len(name) > MAX_NAME or not NAME.match(name):
        # The name is what the model calls the skill by and what "/name" names, so it must be the spec's kind.
        problems.append("bad_name")
    elif name != folder.name:
        warnings.append("name_folder")
    description = data.get("description")
    description = " ".join(description.split()) if isinstance(description, str) else ""
    if not description:
        problems.append("no_description")
    elif len(description) > MAX_DESCRIPTION:
        warnings.append("long_description")
        description = description[:MAX_DESCRIPTION]
    if not body:
        problems.append("no_body")
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    meta = {str(k): str(v) for k, v in meta.items() if isinstance(v, (str, int, float))}
    for key in ("license", "compatibility", "allowed-tools"):
        if isinstance(data.get(key), str):
            meta[key] = data[key][:500]
    for key in ("disable-model-invocation", "user-invocable"):
        if isinstance(data.get(key), bool):
            meta[key] = str(data[key]).lower()
    return name, description, meta, body, problems, warnings, digest


def _folders(root: Path) -> list[Path]:
    try:
        return sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")
                      and not p.is_symlink())
    except OSError:
        return []


def all_skills(home: Path) -> list[Skill]:
    """Every skill, each with its switch and where it came from."""
    kept = records(home)
    sources = kept.get("sources") or {}
    titles = kept.get("titles") or {}
    off = kept.get("off") or []
    uses = records(home, USES)
    found: list[Skill] = []
    seen: set[str] = set()
    for folder in _folders(skills_dir(home)):
        skill, _ = read(folder)
        if skill.name in seen:
            skill.problems.append("duplicate")
        seen.add(skill.name)
        row = sources.get(folder.name)
        if isinstance(row, dict):
            skill.origin, skill.source = str(row.get("origin") or ""), str(row.get("source") or "")
            skill.added = float(row.get("at") or 0)
        else:
            skill.origin = "folder"
        made = titles.get(skill.name) if isinstance(titles.get(skill.name), dict) else {}
        if made.get("digest") != skill.digest:
            made = {}
        skill.title_zh = skill.meta.get("mibo-title-zh", "") or str(made.get("title_zh") or "")
        skill.description_zh = skill.meta.get("mibo-description-zh", "") or str(made.get("description_zh") or "")
        skill.title = skill.meta.get("mibo-title", "")
        skill.used = int(uses.get(skill.name) or 0)
        skill.on = skill.name not in off
        found.append(skill)
    return found


def _switched_anew(data: dict, name: str) -> None:
    """A skill starts on, whatever the switch of an earlier one of its name was (a skill once built into the app, too)."""
    data["off"] = [one for one in data.get("off") or [] if one != name]


def usable(home: Path) -> list[Skill]:
    return [s for s in all_skills(home) if s.usable]


def get(home: Path, name: str) -> tuple[Skill, str] | None:
    """A usable skill by name, with its instructions."""
    for skill in usable(home):
        if skill.name == name:
            return read(skill.folder)
    return None


def set_on(home: Path, name: str, on: bool) -> None:
    """Switches a skill by its name."""
    data = json_to_change(_records_path(home))
    off = [n for n in data.get("off") or [] if n != name]
    data["off"] = off if on else [*off, name]
    _save(home, data)


def skill_in(command: str, home: Path) -> str:
    """The name of the skill whose folder a command names, or "": what the command card says it comes from."""
    text = os.path.normcase(command.replace("/", "\\"))
    for skill in all_skills(home):
        place = os.path.normcase(str(skill.folder.resolve()))
        if place in text:
            return skill.name
    return ""


# ------------------------------------------------------------------ writing

def compose(name: str, title: str, description: str, steps: str) -> str:
    """The SKILL.md of a skill written in the app: `name` is its folder's, `title` what the person calls it. ValueError
    with the page's code when a part is empty or too long."""
    title, description, steps = " ".join(title.split()), " ".join(description.split()), steps.strip()
    if not (title and description and steps):
        raise ValueError("skill_unfinished")
    if len(title) > MAX_NAME or len(description) > MAX_DESCRIPTION or len(steps) > MAX_STEPS:
        raise ValueError("skill_too_large")
    head = yaml.safe_dump({"name": name, "description": description, "metadata": {"mibo-title": title}},
                          allow_unicode=True, sort_keys=False, width=MAX_DESCRIPTION)
    return f"---\n{head}---\n\n{steps}\n"


def _written(home: Path, folder: str) -> dict | None:
    """The record of a skill written in the app; None for any other."""
    row = (records(home).get("sources") or {}).get(folder)
    return row if isinstance(row, dict) and row.get("origin") == WRITTEN and (skills_dir(home) / folder).is_dir() \
        else None


def written(home: Path, folder: str) -> dict:
    """The parts of a skill written in the app, for the page to change them; ValueError "skill_gone" for any other."""
    if _written(home, folder) is None:
        raise ValueError("skill_gone")
    skill, steps = read(skills_dir(home) / folder)
    return {"title": skill.meta.get("mibo-title", "") or skill.name, "description": skill.description, "steps": steps}


def write(home: Path, title: str, description: str, steps: str, folder: str = "") -> str:
    """A skill the person wrote on the app's own page, or with `folder` the changed text of one written in the app;
    returns its folder. No reviewer reads it: the words are theirs."""
    root = skills_dir(home)
    row = _written(home, folder) if folder else {}
    if row is None:
        raise ValueError("skill_gone")
    if not folder:
        base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:MAX_NAME - 4].strip("-") or "skill"
        folder = next(name for name in (base, *(f"{base}-{n}" for n in range(2, MAX_MEMBERS)))
                      if not (root / name).exists())
    text = compose(folder, title, description, steps)
    data = json_to_change(_records_path(home))
    if not (root / folder).exists():
        _switched_anew(data, folder)
    atomic_write_text(root / folder / SKILL_FILE, text)
    data.setdefault("sources", {})[folder] = {"origin": WRITTEN, "source": "", "within": folder, "ref": "", **row,
                                              "at": time.time()}
    _save(home, data)
    return folder


# ------------------------------------------------------------------ adding

def _member_path(info: zipfile.ZipInfo) -> tuple[PurePosixPath, bool]:
    """A member's path inside the archive and whether it can be written as a plain file here. A path that would
    land outside the archive stops the whole add."""
    name = info.filename.replace("\\", "/")
    path = PurePosixPath(name)
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or ".." in path.parts:
        raise ValueError("skill_bad_archive")
    plain = not (stat.S_ISLNK(info.external_attr >> 16) or len(path.parts) > MAX_DEPTH + 3 or any(
        re.match(r"^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$", p, re.I) or p.endswith((" ", "."))
        or re.search(r'[<>:"|?*\x00-\x1f]', p) for p in path.parts))
    return path, plain


_Members = dict[PurePosixPath, tuple[zipfile.ZipInfo, bool]]


def _members(archive: zipfile.ZipFile) -> _Members:
    """The archive's files by path, each with whether it can be written as a plain file here."""
    members = archive.infolist()
    if len(members) > 50 * MAX_MEMBERS:
        raise ValueError("skill_too_large")
    files: _Members = {}
    for info in members:
        path, plain = _member_path(info)
        if not info.is_dir():
            files[path] = (info, plain)
    return files


def _roots(files: _Members, within: str) -> list[PurePosixPath]:
    """The skills to add: the topmost folders holding SKILL.md at or under `within`, or else the one `within` lies
    in. A skill nested in another belongs to it."""
    inside = PurePosixPath(within.strip("/")) if within.strip("/") else PurePosixPath()
    roots = sorted({p.parent for p in files if p.name == SKILL_FILE}, key=lambda p: len(p.parts))
    wanted = [r for r in roots if _under(r, inside)]
    if not wanted:
        # The address names a file or folder inside one skill: that skill.
        wanted = [r for r in roots if _under(inside, r)][-1:]
    chosen: list[PurePosixPath] = []
    for root in wanted:
        if not any(_under(root, c) for c in chosen):
            chosen.append(root)
    if not chosen:
        raise ValueError("skill_none_found")
    return chosen


def found_in(data: bytes, within: str = "") -> list[dict]:
    """The skills a zip holds at or under `within`, or else whose folder bears its last name (skills.sh names a skill, not
    where its repository keeps it), by path: each {"path", "name", "description"}. ValueError as install_zip's."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("skill_bad_archive") from None
    files = _members(archive)
    try:
        chosen = _roots(files, within)
    except ValueError:
        named = PurePosixPath(within).name
        chosen = [p.parent for p in files if p.name == SKILL_FILE and p.parent.name == named]
        if not chosen:
            raise
    # Bounded before any is read: nothing of the archive has been checked yet.
    if sum(files[root / SKILL_FILE][0].file_size for root in chosen) > MAX_UNPACKED:
        raise ValueError("skill_too_large")
    rows = []
    for root in sorted(chosen):
        info, meta = files[root / SKILL_FILE][0], {}
        if info.file_size <= MAX_SKILL_FILE:
            with contextlib.suppress(ValueError, *_BROKEN):
                meta, _ = _front(archive.read(info).decode("utf-8", "replace"))
        # Text only: another YAML value may write out a thousand times its size.
        name, description = (meta[part] if isinstance(meta.get(part), str) else "" for part in ("name", "description"))
        rows.append({"path": str(root), "name": (name or root.name)[:MAX_NAME],
                     "description": " ".join(description.split())[:300]})
    return rows


def _plans(archive: zipfile.ZipFile, files: _Members, chosen: list[PurePosixPath], target_root: Path,
           sources: dict, source: str, market: dict | None) -> list[tuple[PurePosixPath, str]]:
    """Each skill with the folder it goes in, named as its skill, else as it was in the archive; ValueError when
    that folder holds a skill from elsewhere. A market entry is told by its id, as its
    address names a commit and so changes with each version."""
    plans = []
    for root in chosen:
        try:
            meta, _ = _front(archive.read(files[root / SKILL_FILE][0]).decode("utf-8", "replace"))
        except ValueError:
            meta = {}
        except _BROKEN:
            raise ValueError("skill_bad_archive") from None
        name = meta.get("name") if isinstance(meta.get("name"), str) and NAME.match(meta["name"].strip()) else ""
        folder = name.strip() if name else re.sub(r"[^a-z0-9-]+", "-", (root.name or "skill").lower()).strip("-")
        folder = folder[:MAX_NAME] or "skill"
        row = sources.get(folder) if isinstance(sources.get(folder), dict) else {}
        same = (row.get("source") == source and row.get("within", "") == str(root)) or bool(
            market and row.get("market") and row["market"]["id"] == market["id"])
        if (target_root / folder).exists() and not same:
            raise ValueError("skill_exists")
        plans.append((root, folder))
    return plans


def _unpack(archive: zipfile.ZipFile, taken: list, plans: list[tuple[PurePosixPath, str]],
            target_root: Path) -> dict[str, Path]:
    """Every skill unpacked beside its place before any is put in place; a member that does not unpack as its
    directory says (a wrong checksum, a size it lied about, entries sharing one member's bytes) stops the add with
    nothing kept."""
    incoming = {folder: target_root / f".incoming-{folder}-{os.getpid()}" for _, folder in plans}
    try:
        for root, folder in plans:
            shutil.rmtree(incoming[folder], ignore_errors=True)
            incoming[folder].mkdir()
            for path, info, _ in taken:
                if not _under(path, root):
                    continue
                dest = incoming[folder].joinpath(*path.relative_to(root).parts)
                dest.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out, 1 << 16)
    except _BROKEN:
        for place in incoming.values():
            shutil.rmtree(place, ignore_errors=True)
        raise ValueError("skill_bad_archive") from None
    return incoming


def install_zip(home: Path, data: bytes, origin: str, source: str, within: str = "", ref: str = "",
                market: dict | None = None, *, ask) -> list[str]:
    """Adds every skill in a zip (a folder holding SKILL.md, at any depth, at or under `within` when given), each
    checked first with the reviewer `ask` (`_scanned`); returns the folder names added. Only files are written:
    nothing in it is run. A skill already there from the same place is replaced; one from elsewhere stops the add.
    `market` is the catalog entry it came from (id, commit, hash), kept so an update can be told (market.py)."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("skill_bad_archive") from None
    files = _members(archive)
    chosen = _roots(files, within)
    taken = [(p, info, plain) for p, (info, plain) in files.items() if any(_under(p, c) for c in chosen)]
    if any(not plain for _, _, plain in taken):
        raise ValueError("skill_bad_archive")
    if len(taken) > MAX_MEMBERS or sum(i.file_size for _, i, _ in taken) > MAX_UNPACKED \
            or any(i.file_size > MAX_MEMBER for _, i, _ in taken):
        raise ValueError("skill_too_large")
    target_root = skills_dir(home)
    target_root.mkdir(parents=True, exist_ok=True)
    plans = _plans(archive, files, chosen, target_root, json_to_change(_records_path(home)).get("sources") or {},
                   source, market)
    incoming = _unpack(archive, taken, plans, target_root)
    _scanned(incoming, ask)
    # Read again: what they switched while the check ran stays.
    kept = json_to_change(_records_path(home))
    sources = kept.setdefault("sources", {})
    added: list[str] = []
    for root, folder in plans:
        there = target_root / folder
        if there.exists():
            shutil.rmtree(there)
        else:
            _switched_anew(kept, folder)
        incoming[folder].rename(there)
        sources[folder] = {"origin": origin, "source": source, "within": str(root), "ref": ref,
                           "sha256": hashlib.sha256(data).hexdigest(), "at": time.time(),
                           **({"market": market} if market else {})}
        added.append(folder)
    _save(home, kept)
    return added


def _scanned(incoming: dict[str, Path], ask) -> None:
    """A skill from a zip, a folder, an address, another app or the market gets one check (market.rated_high: the
    signatures, and the reviewer `ask` reading its text): one it rates high is not added, one whose check cannot
    complete waits, and nothing of the add is kept either way."""
    from mibo.skills import market  # noqa: PLC0415 cycle: skills.market imports skills.store

    async def any_high() -> bool:
        for place in incoming.values():
            files = {p.relative_to(place).as_posix(): p.read_bytes() for p in sorted(place.rglob("*")) if p.is_file()}
            if b"\0" in files.get(SKILL_FILE, b""):
                raise ValueError("skill_bad_archive")
            if await market.rated_high(files, ask):
                return True
        return False

    try:
        if asyncio.run(any_high()):
            raise ValueError("skill_high_risk")
    except ValueError:
        for each in incoming.values():
            shutil.rmtree(each, ignore_errors=True)
        raise


def _under(path: PurePosixPath, root: PurePosixPath) -> bool:
    return not root.parts or path.parts[:len(root.parts)] == root.parts


def remove(home: Path, folder_name: str) -> None:
    """Deletes a skill and its switch."""
    root = skills_dir(home)
    there = root / folder_name
    if not folder_name or folder_name.startswith(".") or there.parent != root or not there.is_dir() \
            or there.is_symlink():
        raise ValueError("skill_gone")
    data = json_to_change(_records_path(home))
    shutil.rmtree(there)
    (data.get("sources") or {}).pop(folder_name, None)
    _switched_anew(data, folder_name)
    _save(home, data)


def keep_titles(home: Path, skill: Skill, made: dict) -> None:
    """The Chinese title and description made for a skill, kept by its file's digest."""
    data = json_to_change(_records_path(home))
    data.setdefault("titles", {})[skill.name] = {"digest": skill.digest, **{
        k: " ".join(str(made.get(k) or "").split())[:limit]
        for k, limit in (("title_zh", 40), ("description_zh", 300))}}
    _save(home, data)


# ---------------------------------------------------------------- addresses

# A public git host's page for a repository, or a folder in it, and the archive that holds it.
_HOSTS = (
    (re.compile(r"^https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/(?:tree|blob)/([^/]+)(?:/(.*))?)?/?$"),
     lambda o, r, ref: f"https://codeload.github.com/{o}/{r}/zip/{ref or 'HEAD'}"),
    (re.compile(r"^https://gitlab\.com/((?:[\w.-]+/)+?)([\w.-]+?)(?:\.git)?(?:/-/(?:tree|blob)/([^/]+)(?:/(.*))?)?/?$"),
     lambda o, r, ref: f"https://gitlab.com/{o}{r}/-/archive/{ref or 'HEAD'}/{r}-{ref or 'HEAD'}.zip"),
    (re.compile(r"^https://codeberg\.org/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/src/(?:branch|tag|commit)/([^/]+)(?:/(.*))?)?/?$"),
     lambda o, r, ref: f"https://codeberg.org/{o}/{r}/archive/{ref or 'main'}.zip"),
    (re.compile(r"^https://gitee\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/(?:tree|blob)/([^/]+)(?:/(.*))?)?/?$"),
     lambda o, r, ref: f"https://gitee.com/{o}/{r}/repository/archive/{ref or 'master'}.zip"),
)


# "owner/repo" or "owner/repo@skill", the command that adds it (`npx skills add owner/repo --skill name`), or the skill's
# page on skills.sh.
_SHORT = re.compile(r"^(?:npx\s+(?:-y\s+)?skills\s+add\s+)?(?:(?:https?://)?(?:www\.)?skills\.sh/)?(?:https://github\.com/)?"
                    r"([\w-]+)/([\w.-]+)(?:[/@]([\w.-]+))?/?(?:\s+(?:.*?\s)?(?:-s|--skill)[\s=]+([\w.-]+).*|\s.*)?$")


def full_address(text: str) -> tuple[str, str]:
    """(the repository's page, the skill named in it or "") for one of the short forms above; any other text as it is."""
    short = _SHORT.match(text.strip())
    return (f"https://github.com/{short.group(1)}/{short.group(2)}", short.group(3) or short.group(4) or "") if short \
        else (text.strip(), "")


def archive_for(address: str) -> tuple[str, str, str]:
    """(archive address, folder inside the repository, ref) for a repository or folder page on GitHub, GitLab,
    Codeberg or Gitee; ValueError for anything else."""
    address = address.strip().split("#", 1)[0].split("?", 1)[0]
    if not address.startswith("http"):
        address = "https://" + address.removeprefix("//")
    for pattern, archive in _HOSTS:
        m = pattern.match(address)
        if m:
            owner, repo, ref, inner = m.group(1), m.group(2), m.group(3) or "", (m.group(4) or "").strip("/")
            if inner.endswith(SKILL_FILE):
                inner = inner[:-len(SKILL_FILE)].strip("/")
            return archive(owner, repo, ref), inner, ref
    raise ValueError("skill_bad_address")


def archive_top(data: bytes) -> str:
    """The single top folder a host's archive puts everything in ("skills-main"), or ""."""
    try:
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    except zipfile.BadZipFile:
        return ""
    tops = {n.replace("\\", "/").split("/", 1)[0] for n in names}
    return tops.pop() if len(tops) == 1 and all("/" in n for n in names) else ""


def archive_commit(data: bytes) -> str:
    """The commit GitHub writes as an archive's comment, for the record of what was added."""
    try:
        comment = zipfile.ZipFile(io.BytesIO(data)).comment.decode("ascii", "ignore")
    except (zipfile.BadZipFile, ValueError):
        return ""
    return comment if re.fullmatch(r"[0-9a-f]{40}", comment) else ""
