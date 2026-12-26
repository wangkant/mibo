"""The desk panel: start at sign-in, and the home as one archive: back it up, restore it, or reset it.

A restore or reset waits in PENDING for the next start (apply_pending), before anything opens the home's files, and
the app starts itself again; a restore checks the whole archive before the home changes. HERE never comes in one."""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import errno
import json
import logging
import math
import os
import re
import shutil
import sqlite3
import sys
import time
import zipfile
import zlib
from collections.abc import Callable, Collection, Iterable, Iterator
from pathlib import Path, PureWindowsPath

from fastapi import Request
from keyring.errors import KeyringError

from mibo import __version__, updates
from mibo import home as homes
from mibo.connectors import mcp_market, mcp_tools
from mibo.engine import schedule, search
from mibo.model import chatgpt
from mibo.panels.page import Refused
from mibo.recall import tooltrace
from mibo.shell import guards, library, netguard, scratch

# The one switch for the person's folders (tests and scratch homes): DIRS_ENV.
from mibo.shell.grants import DIRS_ENV, KNOWN, known_folder, stand_in  # noqa: F401
from mibo.shell.paths import _is_link as linked
from mibo.store import db, secretstore, settingsfile
from mibo.store.appfiles import app_settings, page_info, read_json, save_app_settings
from mibo.store.storage import (
    LAST,
    PRIVATE_FILE_MODE,
    FileLock,
    LockUnavailable,
    atomic_write_text,
    file_stamp,
    forget_known,
    num,
    remove,
)
from mibo.system import phone
from mibo.system.shown import open_path
from mibo.text import i18n
from mibo.window import autostart

logger = logging.getLogger("agent")

ERRORS: frozenset[str] = frozenset({
    "desk_unsupported", "desk_shortcut_failed", "desk_invalid_place", "desk_missing",
    "desk_open_failed", "desk_backup_failed", "desk_invalid_backup", "desk_newer_backup", "desk_bad_names",
    "desk_no_room"})

# Where an archive may be written and found; nothing from a request is ever a path.
TARGETS = ("desktop", "documents", "backups")
# On a Mac the first look into the Desktop or Documents has macOS ask the person whether the app may, which opening
# Settings must not bring up: the places they had the app look in or save a backup to, kept in app.json by this name.
LOOKED = "backup_places"
PREFIX = "mibo-backup-"
BACKUP_NAME = re.compile(r"mibo-backup-[0-9A-Za-z_-]{1,64}\.zip")
MANIFEST = "mibo-backup.json"
# What the credential store holds for the home (key_names), in an archive made with secrets; a restore puts it
# back there.
KEYS = "mibo-keys.json"
KEY_NAME = re.compile(r"[A-Za-z0-9_]{1,120}")
# What the next start does ({"restore": path}, {"reset": true} or, once a reset is through, {"left": ...}, the files it
# could not delete, each with its stamp), what a restore came to, and where the next start unpacks an archive and checks
# it before anything of the home changes.
PENDING = ("runtime", "desktop", "pending.json")
RESTORED = ("runtime", "desktop", "restored.json")
STAGING = ("runtime", "desktop", "restoring")
# Never in an archive, and an archive holding one is refused, as no backup of this app writes it: the archives
# themselves; the app page's own WebView2 storage and the visitor browser's throwaway profile; what means something only
# to the start that wrote it (its link and token, the restore or reset the next start is to do, what the last
# one came to, a restore half unpacked, locks, logs, half-written files); the developers' record of tool calls, a log
# too (recall/tooltrace.py); a .env, which every backup moves into the settings and the credential store first; the values
# kept on a system with no credential store (KEYS carries the keys).
NEVER = ("backups", "runtime/desktop/webview", "runtime/visitor", ".env", "/".join(PENDING), "/".join(RESTORED),
         "/".join(STAGING))
NEVER_NAMES = frozenset({"welcome.json", "__pycache__", secretstore.FILE, *tooltrace.NAMES})
NEVER_SUFFIXES = (".lock", ".tmp", ".part", ".pyc", ".log", "-wal", "-shm", "-journal")
# Where these names are the person's own files, not the app's: what they were given (shell/library.py).
GIVEN = "library/files/"
# What the app keeps at the top of a home (`_own`): all a backup takes there, a restore writes and a reset deletes.
# The rest of the folder is not its own: in a clone Mibo runs from, the program and the work on it; in a folder given
# with --home, whatever was there; in an archive, code that Python would import, as it starts in the home.
OWN = re.compile(r"\.?(settings|mcp|credentials)\.json(\..+)?|\.{1,2}env(\..+)?|\.?(persona|avatar)\..+|"
                 r"skills|library|runtime|backups")
# The settings that give one of these another place under the home.
PLACED = ("AGENT_RUNTIME_DIR", "PERSONA_FILE", "PERSONA_CARD_FILE")
# What stays on this computer: a backup leaves it out and a restore leaves this computer's own as it is (an
# older archive's copy is passed over).
# - What the browser of versions before 0.6.0 kept (runtime/desktop/browser, signins.json), until the person deletes it
#   (app/pastbrowser.py): Chromium seals cookies and saved passwords with a key DPAPI binds to this Windows user.
# - Every yes given here to one program, server, tool, site, folder or kind of step, which later skips a
#   question: the one rule table of folders, programs, sites, connectors and standing rules (rules.json, with
#   the copies a damaged one was kept as, and the files earlier versions kept them in, renamed .migrated), local
#   servers allowed to start (mcp-grants.json). Claude Code keeps a "don't ask
#   again" in settings.local.json and its approval of a project's .mcp.json servers in the user's own state,
#   never in a file that can be copied in; macOS keeps privacy consents (TCC) on the Mac. So on another
#   computer, or from an archive someone changed, nothing starts or skips a question without a yes given on
#   this one; the person's servers are listed and start on one yes.
# - What is about this computer: the guards on its folders and the firewall hardening, the update under way and
#   its signed-only mark, the folder its keys are kept under, checkpoints of its files, the runtimes fetched for it,
#   caches, spilled tool results and the turn under way (Android's Auto Backup leaves out getCacheDir() and
#   getNoBackupFilesDir() the same way).
HERE = ("runtime/desktop/browser",
        "runtime/desktop/mcp-grants.json", "runtime/desktop/browser-allow.json", "runtime/desktop/shell.json",
        "runtime/desktop/desk.json", "runtime/desktop/standing-rules.json", "runtime/desktop/signins.json",
        "runtime/desktop/rules.json", *(f"runtime/desktop/{name}.migrated" for name in (
            "browser-allow.json", "shell.json", "desk.json", "standing-rules.json")),
        "runtime/desktop/guards.json", "runtime/desktop/netguard.json", "runtime/desktop/netguard.json.error",
        "runtime/updates", "runtime/desktop/update.json", "runtime/checkpoints", "runtime/bin", "runtime/cache",
        "runtime/spill", "runtime/desktop/chat-doing.json", "runtime/desktop/tidied.json", "runtime/desktop/mcp-latest.json",
        secretstore.PLACE)
COPY = re.compile(r"(runtime/(desktop/)?)?[^/]+\.json" + re.escape(LAST))
# The runtime database, copied whole and consistent through SQLite's backup API, without the chat
# record, which a forget must reach in full (db.snapshot); a restore takes it back table by table.
DB = f"runtime/{db.FILE}"
# What a reset leaves besides the archives: what the start doing it holds open, and the record of the stronger limits,
# which Windows goes on holding and only an administrator takes away.
HELD = frozenset({"runtime/desktop/welcome.lock", "runtime/desktop/app.log", "/".join(PENDING),
                  f"runtime/desktop/{netguard.RECORD}"})
# [own choice] The starts that take a reset up which was cut short or failed, before the app opens without it; and the
# tries, 50 ms apart, at the files another program holds: the page's WebView2 may still be closing.
RESET_STARTS = 3
RESET_TRIES = 200
# [own choice] The drive's space a restore leaves free, and what a file takes at least (a cluster of NTFS or APFS).
SPARE = 512 * 1024 ** 2
CLUSTER = 4096


def _known_folder(kind: str) -> Path | None:
    given = stand_in(kind)
    if given is not None:
        return Path(given) if given else None
    # The folder the grants and Settings read (shell.grants.known_folder): right when OneDrive or user-dirs.dirs moved it.
    path = known_folder(dict(KNOWN)[kind])
    return Path(path) if path and os.path.isdir(path) else None


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _norm(member: str) -> str:
    """`member` as the file system matches it: Windows opens a name case-blind and drops trailing dots and spaces
    from each part (Win32 path normalization), so "Runtime/Desktop/Pending.json." is runtime/desktop/pending.json."""
    return "/".join(part.rstrip(". ").casefold() for part in member.split("/"))


def _under(member: str, places: tuple[str, ...]) -> bool:
    return any(member == p or member.startswith(p + "/") for p in places)


def _never(member: str) -> bool:
    """A normalized name no backup holds (NEVER)."""
    if member.startswith(GIVEN):
        return False
    parts = member.split("/")
    return _under(member, NEVER) or bool(NEVER_NAMES & set(parts)) or parts[-1].endswith(NEVER_SUFFIXES)


def _here(member: str) -> bool:
    """A normalized name of what stays on this computer: HERE, the copies that stand in for a file once it is damaged
    (storage.LAST), and what a damaged one was kept as, the rule table (rules.json.corrupted.<time>) or the database with
    its chat record."""
    return (_under(member, HERE) or bool(COPY.fullmatch(member))
            or member.startswith(("runtime/desktop/rules.json.", DB + db.DAMAGED)))


def _left_out(member: str) -> bool:
    member = _norm(member)
    return _never(member) or _here(member)


def _unfit(names: list[str]) -> list[str]:
    """Those of an archive's file names that leave the home or that a restore could not take on every system: Windows
    reads one otherwise than it is written (a drive, a device), or it is another's as the file system matches names."""
    unfit, seen = [], set()
    for name in names:
        normal = _norm(name)
        if ("\\" in name or name.startswith("/") or ":" in name or "" in normal.split("/") or normal in seen
                # CON, NUL, COM1 and the rest open a device in any folder (pathlib.PureWindowsPath.is_reserved).
                or any(PureWindowsPath(part).is_reserved() for part in name.split("/"))):
            unfit.append(name)
        seen.add(normal)
    return unfit


def _own(home: Path) -> Callable[[str], bool]:
    """Whether a name at the top of `home` is the app's own: OWN, one its settings give (PLACED), or data/, where the
    home may keep its own copies of what the app ships (store/paths.py) and a clone keeps the program's."""
    saved = read_json(settingsfile.path(home))
    placed = {str(saved.get(name) or os.environ.get(name, "")).strip().replace("\\", "/").split("/")[0]
              for name in PLACED}
    if not homes.is_checkout(home):
        placed.add("data")
    return lambda name: name in placed or bool(OWN.fullmatch(name))


def _walk(home: Path) -> Iterator[tuple[str, list[str], list[str]]]:
    """os.walk of what is the app's own in `home`."""
    own = _own(home)
    for folder, dirs, files in os.walk(home):
        if Path(folder) == home:
            dirs[:] = [name for name in dirs if own(name)]
            files = [name for name in files if own(name)]
        yield folder, dirs, files


def members(home: Path, through_links: bool = True) -> list[tuple[Path, str]]:
    """(file on disk, name in the archive) for everything an archive of `home` holds; without `through_links`, none in
    a folder the home only links to."""
    found = []
    for folder, dirs, files in _walk(home):
        base = Path(folder).relative_to(home).as_posix()
        prefix = "" if base == "." else base + "/"
        dirs[:] = [d for d in dirs if not _left_out(prefix + d) and (through_links or not linked(Path(folder) / d))]
        for name in files:
            path = Path(folder) / name
            if not path.is_symlink() and not _left_out(prefix + name) and _norm(prefix + name) != DB:
                found.append((path, prefix + name))
    return sorted(found, key=lambda pair: pair[1])


def _folders(home: Path) -> list[Path]:
    """The folders of `home` an archive's members may be in, deepest first."""
    found = []
    for folder, dirs, _ in _walk(home):
        base = Path(folder).relative_to(home).as_posix()
        prefix = "" if base == "." else base + "/"
        dirs[:] = [d for d in dirs if not _left_out(prefix + d)]
        found.extend(Path(folder) / d for d in dirs)
        dirs[:] = [d for d in dirs if not linked(Path(folder) / d)]
    return found[::-1]


def key_names(home: Path) -> list[str]:
    """Every name the credential store holds for `home`: the model keys, the search API's key, the phone's address, and
    the values and sign-ins of the connectors in mcp.json."""
    servers = mcp_tools.load_config(home)["mcpServers"]
    refs = {found.group(1) for found in mcp_tools.REF_RE.finditer(json.dumps(servers))
            if found.group(1).startswith(mcp_tools.SECRET_PREFIX)}
    return [*settingsfile.KEYS, search.SEARCH_KEY, phone.KEY, mcp_market.TOKEN_KEY, *sorted(refs),
            *(f"MIBO_OAUTH_{server}" for server in servers)]


def _entry(source: Path, member: str) -> zipfile.ZipInfo:
    # A ZIP holds no date before 1980 or after 2107, which a file taken out of another archive may carry.
    return zipfile.ZipInfo.from_file(source, member, strict_timestamps=False)


def _opened(source: Path, member: str):
    """(its entry, `source` open to read). On Windows a file the running app is replacing (storage.replace) refuses
    an open for an instant: waited out as safety.rules.Rules._read does, before anything goes into the archive."""
    for _ in range(19):
        try:
            return _entry(source, member), open(source, "rb")
        except PermissionError:
            time.sleep(0.05)
    return _entry(source, member), open(source, "rb")


def _of_turn(member: str, turns: set[str]) -> bool:
    """Whether an archive's member is a file given in one of `turns`, or the list of them (shell/library.py)."""
    parts = member.split("/")
    return parts[0] == "library" and len(parts) > 2 and parts[2].removesuffix(".json") in turns


def write(home: Path, folder: Path, secrets: bool, tag: str = "", without: Collection[str] = ()) -> Path:
    """One archive of `home` in `folder`; what the credential store holds for it only when `secrets`. Nothing of a
    temporary chat: not the files it gave, nor those named in `without`, what an open one shows."""
    # Moves a .env, or a key typed into settings.json, where it belongs before anything is copied.
    settingsfile.values(home, keys=False)
    if settingsfile.unread(home):
        raise ValueError("desk_backup_failed")
    try:
        library.fit_names(home)
        unkept = library.unkept(home)
    except OSError:
        # One of them is held: its name, or whose it is, cannot be told.
        raise ValueError("desk_backup_failed") from None
    found = [(source, member) for source, member in members(home)
             if not _of_turn(member, unkept) and source.name not in without]
    if unfit := _unfit([member for _, member in found]):
        raise Refused("desk_bad_names", names=", ".join(unfit[:5]))
    keys = {name: value for name in key_names(home) if secrets and (value := secretstore.get(home, name))}
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path, n = folder / f"{PREFIX}{stamp}{tag}.zip", 1
    while path.exists():
        n += 1
        path = folder / f"{PREFIX}{stamp}{tag}-{n}.zip"
    partial = path.with_suffix(".zip.part")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        # The person's alone, as the home is: it may carry the keys, into a folder other users of the computer may open.
        partial.touch(mode=PRIVATE_FILE_MODE)
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(MANIFEST, json.dumps({"version": __version__, "created": int(time.time()),
                                                   "secrets": secrets}))
            if keys:
                archive.writestr(KEYS, json.dumps(keys))
            for source, member in found:
                try:
                    info, held = _opened(source, member)
                except FileNotFoundError:
                    # Replaced mid-walk by an atomic write; nothing to copy.
                    continue
                info.compress_type = zipfile.ZIP_DEFLATED
                with held, archive.open(info, "w") as into:
                    shutil.copyfileobj(held, into)
            copy = home / "runtime" / f"{db.FILE}.part"
            try:
                if db.snapshot(home / "runtime", copy):
                    archive.write(copy, DB)
            finally:
                copy.unlink(missing_ok=True)
        # One a restore would refuse is no backup, and a reset asked for with it must not follow.
        _inspect(partial)
        partial.replace(path)
    except (OSError, ValueError, sqlite3.Error):
        raise ValueError("desk_backup_failed") from None
    finally:
        # The folder itself may be what is wrong, so tidying up can fail too.
        with contextlib.suppress(OSError):
            partial.unlink()
    return path


def _inspect(path: Path) -> tuple[list[zipfile.ZipInfo], dict, dict]:
    """The members an archive puts back, its manifest and the keys it carries; ValueError unless it is one of ours
    whole and made by this version or an earlier one, since what a later one keeps in ways unknown here would be lost
    without a word. Refused: a name that leaves the home, that Windows does not take as written or that no backup holds
    (NEVER), a name twice as the file system matches names, a manifest that is not one, and keys the manifest does
    not say it carries or that are not names and values. What stays on this computer (HERE), which an older
    backup holds, is passed over."""
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            # Ours are stored or deflated and never encrypted (APPNOTE 4.4.4, bit 0); the rest zipfile reads with
            # errors of other kinds, or not at all.
            if any(i.flag_bits & 0x1 or i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                   for i in infos):
                raise ValueError("desk_invalid_backup")
            manifest = json.loads(archive.read(MANIFEST))
            keys = json.loads(archive.read(KEYS)) if KEYS in archive.namelist() else None
    except (OSError, KeyError, ValueError, EOFError, zipfile.BadZipFile, zlib.error):
        raise ValueError("desk_invalid_backup") from None
    if (not isinstance(manifest, dict) or not isinstance(manifest.get("secrets", False), bool)
            or _unfit([i.filename for i in infos if not i.is_dir()])):
        raise ValueError("desk_invalid_backup")
    if updates.newer(str(manifest.get("version") or "")):
        raise Refused("desk_newer_backup", version=manifest["version"])
    if keys is not None and (manifest.get("secrets") is not True or not isinstance(keys, dict)
                             or not all(isinstance(value, str) for value in keys.values())):
        raise ValueError("desk_invalid_backup")
    plan = []
    for info in infos:
        name, normal = info.filename, _norm(info.filename)
        if info.is_dir():
            continue
        if _never(normal) or (normal in (MANIFEST, KEYS)) != (name in (MANIFEST, KEYS)):
            raise ValueError("desk_invalid_backup")
        if name not in (MANIFEST, KEYS) and not _here(normal):
            plan.append(info)
    # A name no credential store entry may have (a connector's sign-in named after a server with a dash) is
    # passed over, as before.
    return plan, manifest, {name: value for name, value in (keys or {}).items() if KEY_NAME.fullmatch(name)}


def check(path: Path) -> tuple[list[zipfile.ZipInfo], dict]:
    """The members an archive puts back and its manifest; ValueError if it is not one of ours."""
    plan, manifest, _ = _inspect(path)
    return plan, manifest


def _room(home: Path, plan: list[zipfile.ZipInfo]) -> None:
    """Refused unless the home's drive holds what a restore needs of it beside what is there: the archive unpacked,
    its database twice more while it is taken back, and the backup of the present, at most as large as that."""
    unpacked = sum(max(info.file_size, CLUSTER) * (3 if _norm(info.filename) == DB else 1) for info in plan)
    present = sum(_size(source) for source, _ in members(home)) + _size(home / DB)
    need = unpacked + present + SPARE
    if need > shutil.disk_usage(home).free:
        raise Refused("desk_no_room", size=math.ceil(need / 1024 ** 3))


def _reaches(home: Path, name: str) -> str:
    """The place `name` reaches in `home`, normalized: the folders there by their own names, so a Windows short
    (8.3) name or a link is the place it leads to; ".." first when that is outside the home."""
    real = os.path.realpath(home)
    return _norm(Path(os.path.relpath(os.path.realpath(home.joinpath(*name.split("/"))), real)).as_posix())


def _staged(home: Path, name: str) -> Path:
    return home.joinpath(*STAGING, "home", *name.split("/"))


def _stage(home: Path, path: Path, plan: list[zipfile.ZipInfo]) -> Path | None:
    """The archive's members unpacked in STAGING, each read whole (zipfile checks its CRC-32 as it reads) and each
    reaching the place its own name says, and its database taken back once into an empty one there, so a database
    the restore could not take fails here; the staged database, or None. ValueError when the archive is not
    right, OSError when the disk is; nothing of the home changes."""
    staging = home.joinpath(*STAGING)
    shutil.rmtree(staging, ignore_errors=True)
    archived = settings = None
    with zipfile.ZipFile(path) as archive:
        for info in plan:
            if _reaches(home, info.filename) != _norm(info.filename):
                raise ValueError("desk_invalid_backup")
            target = _staged(home, info.filename)
            if _norm(info.filename) == DB:
                archived = target
            elif _norm(info.filename) == settingsfile.FILE:
                settings = target
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                # "x": a name that is another member's file by its short name never writes over it.
                with archive.open(info) as source, open(target, "xb") as out:
                    shutil.copyfileobj(source, out)
            except FileExistsError:
                raise ValueError("desk_invalid_backup") from None
    if settings is not None:
        try:
            saved = json.loads(settings.read_text(encoding="utf-8-sig"))
        except ValueError:
            saved = None
        # A backup moves every key out of settings.json first (write): one there would reach the credential store
        # (settingsfile.move_in) with no word of it in the manifest.
        if isinstance(saved, dict) and any(settingsfile.SECRET.search(name) for name in saved):
            raise ValueError("desk_invalid_backup")
    if archived is not None:
        trial = staging / "trial"
        trial.mkdir(parents=True)
        try:
            db.take_back(trial, archived)
        except sqlite3.Error:
            raise ValueError("desk_invalid_backup") from None
        finally:
            db.close(trial)
    return archived


def _swap(home: Path, plan: list[zipfile.ZipInfo], archived: Path | None, keys: dict) -> None:
    """The staged archive in place of the home's own, and the keys it carries in the credential store; keys an
    archive without them does not carry, what stays on this computer and what is not the home's (OWN) stay as they
    are."""
    own = _own(home)
    forget_known()
    if remove(source for source, _ in members(home, through_links=False)):
        raise PermissionError("a file of the home is in use")
    for folder in _folders(home):
        # Only the ones the archive's members left empty go.
        with contextlib.suppress(OSError):
            folder.rmdir()
    for info in plan:
        if _norm(info.filename) != DB and own(info.filename.split("/")[0]):
            target = home.joinpath(*info.filename.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(_staged(home, info.filename), target)
    db.take_back(home / "runtime", archived)
    if keys:
        secretstore.put_many(home, keys)


def _addresses(home: Path) -> dict[str, str]:
    """Each model key's address setting and its value ("" for the default): a key goes only to its own address's
    host (endpoints.endpoint_for). PermissionError while another program holds the settings and they are not known."""
    if settingsfile.unread(home):
        raise PermissionError(errno.EACCES, "in use", str(settingsfile.path(home)))
    saved = settingsfile.values(home, keys=False)
    return {name: saved.get(name, "") for name in (key.removesuffix("_API_KEY") + "_BASE_URL"
                                                   for key in settingsfile.KEYS)}


def _take(home: Path, path: Path) -> None:
    """The archive at `path` in place of the home's own, checked whole first."""
    plan, _, keys = _inspect(path)
    _swap(home, plan, _stage(home, path, plan), keys)


def _restore(home: Path, path: Path) -> str:
    """Put the archive back, checked whole before anything of the home changes and the present kept in backups/
    first; '' or what went wrong, Refused where its sentence names something. A failure midway puts the present back
    whole and leaves its backup there."""
    try:
        try:
            plan, manifest, keys = _inspect(path)
            _room(home, plan)
            archived = _stage(home, path, plan)
        except Refused:
            raise
        except (ValueError, EOFError, zipfile.BadZipFile, zlib.error):
            # A member damaged past its header: zlib's and zipfile's own errors as it is read.
            return "desk_invalid_backup"
        except OSError:
            return "desk_restore_undone"
        try:
            # With the present keys when the archive's would replace them.
            safety = write(home, home / "backups", manifest.get("secrets") is True, "-before-restore")
            # A key this computer keeps goes on to the address it was kept for, never to one an archive without
            # that key names, as the setup form asks for the key again when its address changes (setupform).
            held = {key.removesuffix("_API_KEY") + "_BASE_URL" for key in settingsfile.KEYS
                    if key not in keys and secretstore.get(home, key)}
            addresses = {name: value for name, value in _addresses(home).items() if name in held}
            acting = schedule.acts_of(home / "runtime")
            servers = mcp_tools.load_config(home)["mcpServers"]
        except Refused:
            raise
        except ValueError as error:
            return str(error)
        except KeyringError:
            return "desk_restore_undone"
        try:
            _swap(home, plan, archived, keys)
            now = _addresses(home)
            if moved := {name: value for name, value in addresses.items() if now[name] != value}:
                settingsfile.write(home, moved)
            schedule.restored(home / "runtime", acting)
            # The same for an MCP server's value or sign-in (mcp_tools.Grants): one this computer kept stays bound to
            # this home's server and destination, a home from before binding bound to its servers as they were, not
            # as the archive names them; the archive's own values go to the archive's servers, and a program getting
            # one asks again. Last, so a failure before leaves the grants as the rollback needs them.
            grants = mcp_tools.Grants(home)
            grants.adopt(servers)
            if keys:
                grants.restored(mcp_tools.load_config(home)["mcpServers"], set(keys))
        except (OSError, sqlite3.Error, KeyringError):
            try:
                _take(home, safety)
            except (OSError, ValueError, sqlite3.Error, zipfile.BadZipFile, KeyringError):
                return "desk_restore_failed"
            return "desk_restore_undone"
        return ""
    finally:
        shutil.rmtree(home.joinpath(*STAGING), ignore_errors=True)


def _reset(home: Path, keys: Iterable[str] = ()) -> list[Path]:
    """Everything the app keeps in the home (OWN) but its archives, as before the first run, a folder it links to as the
    link, and the chats' working files outside it (shell/scratch.py); then its keys in the credential store, `keys` among
    them. The files that could not be deleted."""
    # First: where the system has no credential store, the sign-in is in a file that goes.
    with contextlib.suppress(KeyringError):
        chatgpt.sign_out(home)
    db.close(home / "runtime")
    names = {*keys, *key_names(home), chatgpt.ENTRY, secretstore.MARK}
    files, folders = [], []
    for folder, dirs, held in _walk(home):
        here = Path(folder)
        if here == home:
            dirs[:] = [d for d in dirs if d != "backups"]
        links = [d for d in dirs if linked(here / d)]
        dirs[:] = [d for d in dirs if d not in links]
        files += [here / name for name in (*held, *links) if (here / name).relative_to(home).as_posix() not in HELD]
        folders += [here / d for d in dirs]
    left = remove(files, RESET_TRIES)
    if home / DB in left:
        # Its rows go all the same: a new start would show the chats again, and write its own into the file.
        db.empty(home / "runtime")
        left.remove(home / DB)
    for folder in reversed(folders):
        # A folder still holding what this start keeps open stays.
        with contextlib.suppress(OSError):
            folder.rmdir()
    scratch.remove(scratch.root(home.resolve()))
    for name in sorted(names):
        secretstore.delete(home, name)
    return left


def erase(argv: list[str] | None = None, prog: str = "mibo erase") -> int:
    """`mibo erase`: everything the app keeps of a person goes, for an uninstall (packaging/windows/mibo.iss): the home
    but for its archives, its keys in the credential store, its start at sign-in and its limits in Windows. 0 once
    nothing is left."""
    lang = i18n.lang()
    parser = argparse.ArgumentParser(prog=prog, description=i18n.t("start.erase", lang))
    parser.add_argument("--yes", action="store_true", help=i18n.t("start.eraseYes", lang))
    home, info = homes.find_home(), page_info(homes.find_home())
    if not parser.parse_args(argv).yes:
        print(i18n.t("start.eraseAsk", lang, path=home))
        return 1
    if not info.parent.is_dir():
        return 0
    try:
        with FileLock(info.with_suffix(".lock"), timeout=0):
            with contextlib.suppress(RuntimeError, ValueError):
                if autostart.supported() and autostart.status(home) == "on":
                    autostart.set_login(home, False)
            if sys.platform == "win32":
                if netguard.state(info.parent)["on"]:
                    netguard.elevate(False, info.parent)
                guards.keeper(home).remove(everything=True)
            left = _reset(home)
    except LockUnavailable:
        print(i18n.t("start.stillRunning", lang))
        return 1
    # The administrator prompt declined, the limits hold on, and their record stays to take them away by.
    still = {info.parent / netguard.RECORD} if netguard.state(info.parent)["on"] else set()
    left += [*still, *remove({home / name for name in HELD} - still)]
    for folder in (info.parent, info.parent.parent, home):
        with contextlib.suppress(OSError):
            folder.rmdir()
    for path in left:
        print(path)
    return 1 if left else 0


def _start_over(home: Path, pending: Path, asked: dict) -> None:
    """The reset the page asked for. The request stays until the home is empty, so a start cut short or failed is
    followed by one that goes on with it, RESET_STARTS in all."""
    starts = num(asked.get("starts"), int) + 1
    if starts > RESET_STARTS:
        pending.unlink()
        return
    # Named here too: mcp.json, which names the connectors' own, goes before the keys do.
    keys = sorted({*asked.get("keys", ()), *key_names(home)})
    atomic_write_text(pending, json.dumps({"reset": True, "starts": starts, "keys": keys}))
    if sys.platform == "win32":
        # The entries the app placed for its commands go first, with the record of them in the home.
        guards.keeper(home).remove(everything=True)
    _note_left(home, pending, _reset(home, keys))


def _note_left(home: Path, pending: Path, left: list[Path]) -> None:
    """Kept for Settings and the next start: the files a reset could not delete, each as it is now."""
    if not left:
        pending.unlink()
        return
    names = {path.relative_to(home).as_posix(): file_stamp(path) for path in left}
    logger.warning("the reset left %d file(s) another program holds", len(names))
    atomic_write_text(pending, json.dumps({"left": names}, ensure_ascii=False))


def _left(home: Path, asked: dict) -> list[Path]:
    """The files the last reset could not delete, still as they were: one changed since is the home's anew."""
    return [home / name for name, stamp in (asked.get("left") or {}).items()
            if stamp and stamp == list(file_stamp(home / name) or ())]


def apply_pending(home: Path) -> None:
    """The restore or reset the page asked for, before this start opens anything of the home."""
    pending = home.joinpath(*PENDING)
    asked = read_json(pending)
    if asked.get("left"):
        _note_left(home, pending, remove(_left(home, asked), 1))
    elif asked.get("reset"):
        _start_over(home, pending, asked)
    elif isinstance(asked.get("restore"), str):
        pending.unlink()
        try:
            told = {"error": _restore(home, Path(asked["restore"]))}
        except Refused as refused:
            told = {"error": str(refused), "slots": refused.slots}
        atomic_write_text(home.joinpath(*RESTORED), json.dumps(told))


class Desk:
    def __init__(self, workspace):
        self.workspace = workspace
        self.home: Path = workspace.home

    # ---- start at sign-in

    def shortcuts(self) -> dict:
        if not autostart.supported():
            return {"login_supported": False, "login": "off"}
        try:
            return {"login_supported": True, "login": autostart.status(self.home)}
        except (RuntimeError, ValueError):
            raise ValueError("desk_shortcut_failed") from None

    def set_login(self, on: bool) -> dict:
        if not autostart.supported():
            raise ValueError("desk_unsupported")
        if autostart.set_login(self.home, on):
            raise ValueError("desk_shortcut_failed")
        # The person chose: the first start's default no longer applies.
        autostart.remember(self.home)
        return self.shortcuts()

    # ---- the archive

    def target(self, name: str) -> Path | None:
        if name not in TARGETS:
            raise ValueError("desk_invalid_place")
        return self.home / "backups" if name == "backups" else _known_folder(name)

    def _folder(self, name: str) -> Path:
        folder = self.target(name)
        if folder is None:
            raise ValueError("desk_missing")
        return folder

    def data(self) -> dict:
        restored = self.home.joinpath(*RESTORED)
        told = read_json(restored)
        restored.unlink(missing_ok=True)
        return {"targets": [{"id": name, "path": str(path)} for name in TARGETS
                            if (path := self.target(name)) is not None],
                **self.backups(), "restored": told or None, "settings": self.settings(),
                "left": [path.relative_to(self.home).as_posix()
                         for path in _left(self.home, read_json(self.home.joinpath(*PENDING)))]}

    def settings(self) -> dict:
        """Where the settings and the keys are kept, and the names in settings.json that change nothing."""
        kept = secretstore.kept_in(self.home)
        return {"file": str(settingsfile.path(self.home)), "keys": kept,
                "store": secretstore.store_name() if kept == "store" else str(self.home / secretstore.FILE),
                **settingsfile.problems(self.home)}

    def _looked(self) -> list[str]:
        return app_settings(self.home / "runtime" / "desktop").get(LOOKED) or []

    def unread(self) -> list[str]:
        """The places no backup is looked for in until they ask (`look`)."""
        if sys.platform != "darwin":
            return []
        looked = self._looked()
        return [name for name in TARGETS[:2] if name not in looked and self.target(name) is not None]

    def look(self, places: tuple[str, ...] = TARGETS[:2]) -> dict:
        """The backups with those in `places`, which they have the app look in from now on."""
        if new := [name for name in self.unread() if name in places]:
            save_app_settings(self.home / "runtime" / "desktop", **{LOOKED: [*self._looked(), *new]})
        return self.backups()

    def backups(self) -> dict:
        """The newest backups, the places not looked in (`unread`) and those the system keeps closed to the app, as macOS
        does once the person said no."""
        found, unread, closed = [], self.unread(), []
        for where in TARGETS:
            folder = self.target(where)
            if folder is None or where in unread or not folder.is_dir():
                continue
            try:
                names = os.listdir(folder)
            except PermissionError:
                closed.append(where)
                continue
            found.extend({"place": where, "name": name, "size": _size(folder / name), "when": int((folder / name).stat().st_mtime)}
                         for name in names if BACKUP_NAME.fullmatch(name) and (folder / name).is_file())
        return {"backups": sorted(found, key=lambda item: -item["when"])[:20], "unread": unread, "closed": closed}

    def backup(self, to: str, secrets: bool) -> dict:
        path = write(self.home, self._folder(to), secrets, without=self.workspace.private_media())
        return {"path": str(path), "name": path.name, "size": _size(path), **self.look((to,))}

    def open(self, place: str) -> dict:
        folder = self._folder(place)
        folder.mkdir(parents=True, exist_ok=True)
        try:
            open_path(folder)
        except OSError:
            raise ValueError("desk_open_failed") from None
        return {"ok": True}

    def _ask(self, request: dict) -> None:
        atomic_write_text(self.home.joinpath(*PENDING), json.dumps(request))

    def restore(self, place: str, name: str) -> dict:
        folder = self.target(place) if place in TARGETS else None
        if folder is None or not BACKUP_NAME.fullmatch(name):
            raise ValueError("desk_invalid_backup")
        path = folder / name
        if not path.is_file():
            raise ValueError("desk_missing")
        _room(self.home, check(path)[0])
        self._ask({"restore": str(path)})
        return {"restarting": True}

    def reset(self, backup_to: str, secrets: bool) -> dict:
        saved = str(write(self.home, self._folder(backup_to), secrets, without=self.workspace.private_media())
                    ) if backup_to else ""
        self._ask({"reset": True})
        return {"restarting": True, "path": saved}


def mount(app, workspace, body) -> None:
    desk = Desk(workspace)

    async def start_again() -> None:
        # As Quit does, with a new start waiting to take the home over (welcome.relaunch).
        await asyncio.to_thread(app.state.relaunch)
        await asyncio.to_thread(workspace.close)
        app.state.shutdown()

    @app.get("/api/desk/shortcuts")
    async def shortcuts():
        return await asyncio.to_thread(desk.shortcuts)

    @app.post("/api/desk/shortcut")
    async def set_shortcut(request: Request):
        payload = await body(request)
        return await asyncio.to_thread(desk.set_login, payload.get("on") is True)

    @app.get("/api/desk/data")
    async def data():
        return await asyncio.to_thread(desk.data)

    @app.post("/api/desk/look")
    async def look(request: Request):
        await body(request)
        return await asyncio.to_thread(desk.look)

    @app.post("/api/desk/backup")
    async def backup(request: Request):
        payload = await body(request)
        return await asyncio.to_thread(desk.backup, str(payload.get("to") or ""), payload.get("secrets") is True)

    @app.post("/api/desk/open")
    async def open_place(request: Request):
        payload = await body(request)
        return await asyncio.to_thread(desk.open, str(payload.get("place") or ""))

    @app.post("/api/desk/restore")
    async def restore(request: Request):
        payload = await body(request)
        done = await asyncio.to_thread(desk.restore, str(payload.get("place") or ""), str(payload.get("name") or ""))
        await start_again()
        return done

    @app.post("/api/desk/reset")
    async def reset(request: Request):
        payload = await body(request)
        done = await asyncio.to_thread(desk.reset, str(payload.get("backupTo") or ""),
                                       payload.get("secrets") is True)
        await start_again()
        return done
