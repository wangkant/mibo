"""The home's settings: settings.json, hand-editable JSON checked against the Settings model; keys live in the
credential store (secretstore.py), never in the file. A value that does not fit, or a name the model does not know,
is kept as written, logged and named in Settings; it reads as the default. A file that is no JSON object, as after a
slip in a text editor, reads as it last did whole, which the chat and Settings say (`broken`). The starting environment
wins over the file. A .env left in the home, or a key typed into the file, is moved in once (unreadable lines to .env.unmoved)."""
from __future__ import annotations

import errno
import io
import json
import logging
import os
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mibo.store import secretstore
from mibo.store.appfiles import parsed
from mibo.store.homeperms import secure_home
from mibo.store.storage import (
    FileLock,
    atomic_write_text,
    keep_whole,
    last_whole,
    read_text_known,
    read_text_waiting,
)

logger = logging.getLogger("agent")

FILE = "settings.json"
#: The file settings were kept in before settings.json, moved in once (move_in).
OLD = ".env"
#: A name that holds a key, a token or a password: kept in the credential store, never in the file.
SECRET = re.compile(r"(_KEY|_TOKEN|_SECRET)$|PASSWORD|^MIBO_MCP_")


class Settings(BaseModel):
    """Every setting a home's settings.json may hold. Blank or absent means the default described."""
    model_config = ConfigDict(extra="allow")

    # ---- the model ----------------------------------------------------------------------------------
    LLM_API_KEY: str | None = Field(None, description="The chat model's key; kept in the credential store")
    LLM_BASE_URL: str | None = Field(None, description=(
        "The API address as the provider documents it: a root such as https://api.deepseek.com, a version base "
        "such as .../v1, or the full /chat/completions URL. While it is blank no model is connected"))
    LLM_MODEL: str | None = Field(None, description=(
        "The model id as the service names it. While it is blank no model is connected"))
    LLM_TIMEOUT_S: float | None = Field(None, description=(
        "Per-request timeout in seconds; a turn's calls share 1.5 times it. Blank = 120"))
    LLM_MAX_RETRIES: int | None = Field(None, description=(
        "Retries after a transient error, for every call. Blank = 5 for the chat's reply, as many as its time allows "
        "for a scheduled task's run with no fallback model left, and 2 for any other call"))
    CONTEXT_WINDOW: int | None = Field(None, description=(
        "The main model's context window in tokens. Blank = what the host lists, else the catalogue, else what "
        "an overflow error named, else 32768"))
    LLM_DM_MODEL: str | None = Field(None, description=(
        "Another model for the chat's replies, on the same endpoint and key. Blank = LLM_MODEL"))
    LLM_JUDGE_MODEL: str | None = Field(None, description=(
        "The model for the short calls beside a reply. Blank = LLM_FALLBACK_MODEL, else the main model"))
    LLM_FALLBACK_MODEL: str | None = Field(None, description="A cheaper model while the main one fails or is busy")
    LLM_FALLBACK_BASE_URL: str | None = Field(None, description=(
        "The fallback model's own endpoint. Blank = LLM_BASE_URL with LLM_API_KEY"))
    LLM_FALLBACK_API_KEY: str | None = Field(None, description="The fallback endpoint's key; kept in the credential store")
    LLM_FALLBACK_THINKING: bool | None = Field(None, description=(
        "Send DeepSeek's thinking field to the fallback's host without asking first. Blank = false"))
    LLM_FALLBACK_DURATION_S: int | None = Field(None, description="Seconds a failed model is skipped. Blank = 5")
    LLM_RATE_LIMIT_COOLDOWN_S: int | None = Field(None, description=(
        "Seconds a model that answered 429 is skipped. Blank = 5"))

    # ---- the character ------------------------------------------------------------------------------
    PERSONA_NAME: str | None = Field(None, description="The character's name")
    PERSONA_AVATAR: str | None = Field(None, description=(
        "The figure: the name of a character pack in the home, or own for avatar.png/.jpg/.webp in it. Blank = Mibo"))
    AGENT_LANG: str | None = Field(None, description=(
        "The character's language: en, zh, zh-TW, ja, ko, es, fr, de, pt-BR or ru. Blank = en"))
    UI_LANG: str | None = Field(None, description="The app's own screens' language. Blank = AGENT_LANG")
    PERSONA_FILE: str | None = Field(None, description="The persona document, under the home. Blank = persona.txt")
    PERSONA_CARD_FILE: str | None = Field(None, description=(
        "The persona's reply-style card, under the home. Blank = persona.card.json"))
    PERSONA_TZ_OFFSET_HOURS: float | None = Field(None, description=(
        "The character's time zone as a UTC offset in hours, -12 to 14. Blank = UTC+8 for zh and zh-TW, this "
        "computer's otherwise"))
    ADMIN_NAME: str | None = Field(None, description="What the character calls the person at the app")
    ADMIN_RELATIONSHIP: str | None = Field(None, description="What that person is to the character")

    # ---- the page, updates and storage --------------------------------------------------------------
    PAGE_PORT: int | None = Field(None, ge=0, le=65535, description="The page's port on 127.0.0.1. Blank = a free one")
    UPDATE_CHECK_ENABLED: bool | None = Field(None, description=(
        "Ask GitHub's release page once a day whether a newer Mibo is out. Blank = true"))
    AGENT_RUNTIME_DIR: str | None = Field(None, description=(
        "Where everything the character remembers is written, under the home when relative. Blank = runtime"))

    # ---- memory -------------------------------------------------------------------------------------
    MEMORY_FILE: str | None = Field(None, description="The facts file under the runtime folder. Blank = memory.json")
    MEMORY_CALLS_PER_DAY: int | None = Field(None, description="Consolidation calls a day; 0 turns them off. Blank = 40")
    MEMORY_KEEP_RECENT: bool | None = Field(None, description="Keep each chat's recent messages for 72 hours. Blank = true")
    MEMORY_LOG: bool | None = Field(None, description=(
        "Keep each chat's record for as long as the chat is kept; false keeps none. Blank = true"))

    # ---- pictures -----------------------------------------------------------------------------------
    VISION_MODEL: str | None = Field(None, description=(
        "A model for pictures. Blank = pictures go to the reply model when it reads them"))
    VISION_API_KEY: str | None = Field(None, description="The vision endpoint's key; kept in the credential store")
    VISION_BASE_URL: str | None = Field(None, description="The vision model's endpoint; it has no default")
    VISION_MAX_IMAGE_BYTES: int | None = Field(None, description="The largest picture accepted, in bytes. Blank = 5000000")

    # ---- retrieval by meaning -----------------------------------------------------------------------
    EMBEDDING_MODEL: str | None = Field(None, description=(
        "An OpenAI-compatible /embeddings model; blank turns retrieval by meaning off"))
    EMBEDDING_BASE_URL: str | None = Field(None, description="Its endpoint. Blank = LLM_BASE_URL with LLM_API_KEY")
    EMBEDDING_API_KEY: str | None = Field(None, description="Its key; kept in the credential store")

    # ---- the message box's microphone ---------------------------------------------------------------
    SPEECH_RECOGNIZER: Literal["local", "provider", "off"] | None = Field(None, description=(
        "Where a recording is transcribed: local (faster-whisper, pip install \"mibo[voice]\"), provider (LLM_BASE_URL's "
        "/audio/transcriptions) or off. Blank = local once its model is downloaded, else the provider, else local"))
    TRANSCRIPTION_MODEL: str | None = Field(None, description=(
        "The provider's transcription model. Blank = the one data/speech.json names for its host"))


FIELDS = frozenset(Settings.model_fields)
#: Settings that are gone, the walks' ROAM_* among them: never reported as unknown, and dropped from the file on its
#: next write.
RETIRED = frozenset({"MEMORY_MAX_PER_CONVERSATION", "MEMORY_TIDY_EVERY", "MEMORY_EPISODES_MAX", "ROAM_ENABLED",
                     "ROAM_WALKS_A_DAY", "ROAM_AT", "ROAM_GAP_HOURS", "ROAM_PAGES_PER_WALK", "ROAM_SITE_PAGES_A_DAY"})
#: MEMORY_LOG's name while it was a number of days: 0 kept no record, any other number kept one.
OLD_LOG = "MEMORY_LOG_DAYS"
#: What a chat model is connected by. A key goes nowhere without the address and the model it was given for.
CONNECTED = ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")
#: What a key alone in a .env meant: the setup that wrote settings.json has always written all three.
KEY_ALONE = {"LLM_BASE_URL": "https://api.deepseek.com", "LLM_MODEL": "deepseek-flash"}
#: The settings that are keys: read back from the credential store with the rest.
KEYS = tuple(name for name in Settings.model_fields if SECRET.search(name))

#: Settings this process took from the home's settings rather than from the environment it started with.
FROM_SETTINGS: set[str] = set()
# (home, kind, name) already logged, so a poll does not log it again.
_told: set[tuple] = set()


def path(home) -> Path:
    return Path(home) / FILE


def values(home, *, keys: bool = True) -> dict[str, str]:
    """The home's settings as the environment spells them ("true", "3"), the keys too unless `keys` is False.
    A setting that does not fit its type, and a name the model does not know, are left out. Nothing at all while the
    file is `unread`."""
    home = Path(home)
    raw = _read(home)
    if raw is None:
        return {}
    if (home / OLD).is_file() or any(SECRET.search(name) for name in raw):
        with _lock(home):
            move_in(home)
        raw = _read(home) or raw
    invalid, unknown = _check(raw)
    _tell(home, invalid, unknown)
    out = {name: _text(value) for name, value in raw.items()
           if name in FIELDS and name not in invalid and value not in (None, "")}
    if keys:
        out.update((name, value) for name in KEYS if (value := secretstore.get(home, name)))
    return out


def connected(settings: dict) -> bool:
    """Whether the home's `settings` (values) connect a chat model."""
    return all(settings.get(name) for name in CONNECTED)


def problems(home) -> dict:
    """{"invalid": names whose value does not fit, "unknown": names the model does not know, "broken"}, for Settings."""
    invalid, unknown = _check(_read(Path(home)) or {})
    return {"invalid": invalid, "unknown": unknown, "broken": broken(home)}


def broken(home) -> dict | None:
    """Where the file does not read as a JSON object: {"line", "kept": whether the settings it last read whole as stand
    in for it}; None for one that does, that is not there or that another program holds."""
    try:
        raw = path(home).read_bytes()
    except OSError:
        return None
    try:
        line = 1
        if isinstance(json.loads(raw.decode("utf-8-sig")), dict):
            return None
    except UnicodeDecodeError as error:
        line += raw.count(b"\n", 0, error.start)
    except json.JSONDecodeError as error:
        line = error.lineno
    return {"line": line, "kept": bool(last_whole(path(home)))}


def unread(home) -> bool:
    """Whether another program has held the file since before it was first read here: no setting is known then."""
    return _read(Path(home)) is None


def write(home, changes: dict) -> None:
    """Merge `changes` into the home's settings: a key to the credential store, the rest to settings.json.
    A blank value removes the setting; one that does not fit its type is a ValueError naming it."""
    home = Path(home)
    if not path(home).exists():
        # The first settings make the folder a home: it is narrowed to its user then.
        secure_home(home)
    with _lock(home):
        move_in(home)
        raw = _read(home, set_aside=True)
        for name in RETIRED:
            raw.pop(name, None)
        for name, value in changes.items():
            value = "" if value is None else value
            if SECRET.search(name):
                secretstore.put(home, name, str(value))
                raw.pop(name, None)
            elif value == "":
                raw.pop(name, None)
            else:
                raw[name] = _stored(name, value)
        _save(home, raw)


def load(home) -> None:
    """Take the home's settings into this process's environment, where the character reads them. A variable
    the environment already held when the app started wins. Called again after a save, a setting the home
    no longer holds goes back to unset. PermissionError while the file is `unread`."""
    if unread(home):
        raise PermissionError(errno.EACCES, "in use", str(path(home)))
    saved = values(home)
    for name in FROM_SETTINGS - saved.keys():
        os.environ.pop(name, None)
        FROM_SETTINGS.discard(name)
    for name, value in saved.items():
        if name in os.environ and name not in FROM_SETTINGS:
            continue
        os.environ[name] = value
        FROM_SETTINGS.add(name)


def move_in(home: Path) -> None:
    """The .env left in `home` moved into settings.json, and any key in settings.json into the credential
    store; each read back before the .env is deleted. Called with the home's lock held."""
    old = home / OLD
    raw = _read(home, set_aside=True)
    moved, unplaced = _read_old(old) if old.is_file() else ({}, [])
    if not moved and not unplaced and not any(SECRET.search(name) for name in raw):
        old.unlink(missing_ok=True)
        return
    before = path(home).read_text(encoding="utf-8") if path(home).is_file() else None
    merged = _renamed({**raw, **{name: _fitting(name, value) for name, value in moved.items()}})
    if "LLM_API_KEY" in moved and not any(merged.get(name) for name in KEY_ALONE):
        merged.update(KEY_ALONE)
    secret = {name: str(value) for name, value in merged.items() if SECRET.search(name)}
    kept = {name: value for name, value in merged.items() if name not in secret}
    secretstore.put_many(home, secret)
    _save(home, kept)
    if _read(home) != kept or any(secretstore.get(home, name) != value for name, value in secret.items()):
        logger.error("[Agent] the settings did not read back from %s; %s stays as it was", FILE, OLD)
        if before is None:
            path(home).unlink(missing_ok=True)
        else:
            atomic_write_text(path(home), before)
        return
    if unplaced:
        atomic_write_text(home / (OLD + ".unmoved"), "".join(unplaced))
        logger.warning("[Agent] %d lines of %s could not be read; they are kept in %s.unmoved",
                       len(unplaced), OLD, OLD)
    if moved:
        keys = sum(1 for name in moved if name in secret)
        logger.info("[Agent] moved %s into %s: %d settings, %d keys to the %s", OLD, FILE, len(moved) - keys, keys,
                    "credential store" if secretstore.kept_in(home) == "store" else secretstore.FILE)
    # With the .env go its lock and the temporary copies an interrupted save left, which may hold a key.
    for leftover in (old, home / f".{OLD}.lock", home / f"{OLD}.tmp", *home.glob(f".{OLD}.*.tmp")):
        leftover.unlink(missing_ok=True)


def _read_old(old: Path) -> tuple[dict, list[str]]:
    """(the settings a .env holds, as the app read them, ${VAR} expanded; the lines it could not read)."""
    from dotenv import dotenv_values  # noqa: PLC0415 start
    from dotenv.parser import parse_stream  # noqa: PLC0415 start

    text = old.read_text(encoding="utf-8-sig")
    unplaced = [binding.original.string for binding in parse_stream(io.StringIO(text)) if binding.error]
    held = {name: value for name, value in dotenv_values(stream=io.StringIO(text)).items()
            if value and name != "AGENT_HOME"}
    return held, unplaced


def _lock(home: Path) -> FileLock:
    return FileLock(home / f".{FILE}.lock", timeout=10)


def _read(home: Path, *, set_aside: bool = False) -> dict | None:
    """settings.json's object; {} when there is none. One that is not a JSON object is logged and read as it last was
    whole, and with `set_aside` (before a write) kept beside as settings.json.unreadable. One another program holds is
    read as it was last (storage.read_text_known), None when it never was; with `set_aside` it raises."""
    try:
        text = (read_text_waiting if set_aside else read_text_known)(path(home), "utf-8-sig")
    except FileNotFoundError:
        return {}
    except PermissionError:
        if set_aside:
            raise
        return None
    except (OSError, ValueError):
        text = ""
    data = parsed(text)
    if data is not None:
        # A key typed into the file is moved out of it first (move_in).
        if not any(SECRET.search(name) for name in data):
            keep_whole(path(home), text)
        return _renamed(data)
    last = _renamed({name: value for name, value in (parsed(last_whole(path(home))) or {}).items()
                     if not SECRET.search(name)})
    if set_aside:
        path(home).replace(path(home).with_name(FILE + ".unreadable"))
        logger.warning("[Agent] %s was not a JSON object; it is kept as %s.unreadable", FILE, FILE)
        if last:
            _save(home, last)
    elif (home, "unreadable", FILE) not in _told:
        _told.add((home, "unreadable", FILE))
        logger.warning("[Agent] %s is not a JSON object; what it last held whole stands until it is fixed", FILE)
    return last


def _renamed(raw: dict) -> dict:
    """`raw` with OLD_LOG read as MEMORY_LOG, so a file from before reads as it did and takes the new name on its
    next write; MEMORY_LOG wins where both are set."""
    if OLD_LOG in raw:
        raw.setdefault("MEMORY_LOG", str(raw.pop(OLD_LOG)).strip() not in ("0", "0.0"))
    return raw


def _check(raw: dict) -> tuple[list[str], list[str]]:
    """(names whose value does not fit their type, names the model does not know)."""
    known = {name: value for name, value in raw.items() if name in FIELDS}
    try:
        Settings.model_validate(known)
        invalid: list[str] = []
    except ValidationError as error:
        invalid = sorted({str(problem["loc"][0]) for problem in error.errors()})
    return invalid, sorted(name for name in raw if name not in FIELDS | RETIRED)


def _tell(home: Path, invalid: list[str], unknown: list[str]) -> None:
    for kind, names in (("invalid", invalid), ("unknown", unknown)):
        for name in names:
            if (home, kind, name) not in _told:
                _told.add((home, kind, name))
                logger.warning("[Agent] %s: %s %s; it is kept in the file and changes nothing", FILE, name,
                               "does not fit its type" if kind == "invalid" else "is not a setting")


def _stored(name: str, value):
    """`value` as settings.json keeps it: true/false and numbers for those settings, a name it does not know
    as given. A ValueError when it does not fit."""
    if name not in FIELDS:
        return value
    try:
        checked = getattr(Settings.model_validate({name: value}), name)
    except ValidationError:
        raise ValueError(f"{name} does not take {value!r}") from None
    return int(checked) if isinstance(checked, float) and checked.is_integer() else checked


def _fitting(name: str, value: str):
    """A moved value as settings.json keeps it; one that does not fit is kept as written."""
    try:
        return _stored(name, value)
    except ValueError:
        return value


def _text(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _save(home: Path, raw: dict) -> None:
    text = json.dumps(raw, ensure_ascii=False, indent=2) + "\n"
    atomic_write_text(path(home), text)
    keep_whole(path(home), text)
