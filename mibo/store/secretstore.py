"""Secrets in the system's credential store through keyring, under a service name per home (Mibo/<hash of its path>).
Windows keeps at most 1280 characters an entry, so a longer value is kept in parts. Only where there is no store at
all (NoKeyringError) do they go to credentials.json in the home; a store that refuses (locked, prompt dismissed)
still raises and nothing goes to the file. A value read stays in memory until the app closes: macOS may ask the person
at every read. The entries follow a home whose folder was moved (`follow`)."""
from __future__ import annotations

import hashlib
import json
import secrets
import threading
from collections.abc import Iterable
from pathlib import Path

import keyring
from keyring.errors import KeyringError, NoKeyringError

from mibo.home import looks_like_home
from mibo.store.appfiles import json_to_change
from mibo.store.storage import atomic_write_text

#: Characters per entry, inside Windows' limit.
PART = 1200
# Starts the first entry of a value kept in parts: \x01<count>\x01<first part>.
_PARTS = "\x01"
#: The home's file of values on a system with no credential store.
FILE = "credentials.json"
#: Where the home names the folder its entries are kept under, with a mark the store holds too: only the home they were
#: made for has both, so a folder from elsewhere cannot name another home and be given its keys.
PLACE = "runtime/desktop/place.json"
MARK = "MIBO_HOME_MARK"
# {(service, name): value} as this process last read it, by one thread at a time so that the person is asked once.
_known: dict[tuple[str, str], str] = {}
_reading = threading.RLock()


def service(home) -> str:
    return _service_of(str(Path(home).resolve()))


def _service_of(path: str) -> str:
    return "Mibo/" + hashlib.sha256(path.lower().encode("utf-8")).hexdigest()[:12]


def follow(home, names: Iterable[str], alone: Iterable[str] = ()) -> None:
    """The entries `names` of a home that stood in another folder at its last start, brought to where it stands now;
    they stay under the old folder too while a home is still there, as after a copy, which gets none of those `alone`."""
    try:
        now, kept = Path(home).resolve(), json_to_change(Path(home) / PLACE)
    except PermissionError:
        return  # held by another program: brought at the next start
    before, mark = str(kept.get("home") or ""), str(kept.get("mark") or "")
    was = _service_of(before)
    # The same folder, or it renamed in its capitals alone, which leaves the entries where they are.
    if was == service(home):
        return
    try:
        if mark and _stored(was, MARK) == mark:
            moved = not looks_like_home(Path(before)) or Path(before).resolve() == now
            held = {name: value for name in (*names, *(alone if moved else ())) if (value := _stored(was, name))}
            put_many(home, held)
            if moved:
                for name in (*held, MARK):
                    _remove(was, name)
        else:
            mark = _stored(service(home), MARK) or secrets.token_hex(16)
        _keep(service(home), MARK, mark)
    except KeyringError as error:
        # With no store they are in the home's own file, which moved with it. One that refuses stops the start only of a
        # home that has entries to bring.
        if kept and not isinstance(error, NoKeyringError):
            raise
        return
    atomic_write_text(Path(home) / PLACE, json.dumps({"home": str(now), "mark": mark}))


def kept_in(home) -> str:
    """"store" where the system has a credential store, "file" where values go to credentials.json."""
    try:
        keyring.get_password(service(home), "")
    except NoKeyringError:
        return "file"
    return "store"


#: The stores the interface has a name for (locales: setup_device.stores).
NAMED = ("Windows", "macOS", "SecretService", "libsecret", "kwallet")


def store_name() -> str:
    """Which credential store keyring uses, as the interface names it: one of NAMED, else "other" (a chain of
    several, or one a plugin adds)."""
    name = type(keyring.get_keyring()).__module__.rsplit(".", 1)[-1]
    return name if name in NAMED else "other"


def get(home, name: str) -> str:
    """The value kept under `name`, or "" when there is none."""
    where = service(home)
    with _reading:
        if (where, name) not in _known:
            try:
                _known[where, name] = _stored(where, name)
            except NoKeyringError:
                return _held(home).get(name, "")
        return _known[where, name]


def _stored(where: str, name: str) -> str:
    first = keyring.get_password(where, name) or ""
    if not first.startswith(_PARTS):
        return first
    count, _, text = first[1:].partition(_PARTS)
    return text + "".join(keyring.get_password(where, f"{name}#{i}") or "" for i in range(1, int(count)))


def put(home, name: str, value: str) -> None:
    """Keeps `value` under `name`; an empty value removes it."""
    where = service(home)
    with _reading:
        # Read from the store again next: a move reads back what the store holds (settingsfile.move_in).
        _known.pop((where, name), None)
        try:
            _remove(where, name)
        except NoKeyringError:
            _hold(home, name, value)
            return
        if value:
            _keep(where, name, value)


def forget() -> None:
    """What was read is read from the store again (a test that changes the store behind this module)."""
    _known.clear()


def _keep(where: str, name: str, value: str) -> None:
    parts = [value[i:i + PART] for i in range(0, len(value), PART)]
    # The first, which counts them, last: cut short, the value reads as gone and can be written again.
    for i, part in enumerate(parts[1:], 1):
        keyring.set_password(where, f"{name}#{i}", part)
    keyring.set_password(where, name, value if len(parts) == 1 else f"{_PARTS}{len(parts)}{_PARTS}{parts[0]}")


def put_many(home, values: dict) -> None:
    for name, value in values.items():
        put(home, name, value)


def delete(home, name: str) -> None:
    put(home, name, "")


def _remove(where: str, name: str) -> None:
    first = keyring.get_password(where, name)
    if first is None:
        return
    count = int(first[1:].partition(_PARTS)[0]) if first.startswith(_PARTS) else 1
    for key in [name, *(f"{name}#{i}" for i in range(1, count))]:
        keyring.delete_password(where, key)


def _held(home) -> dict:
    try:
        return json.loads((Path(home) / FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _hold(home, name: str, value: str) -> None:
    """credentials.json with `name` set to `value` (removed when empty); gone once it holds nothing."""
    held = _held(home)
    held.pop(name, None)
    if value:
        held[name] = value
    path = Path(home) / FILE
    if held:
        atomic_write_text(path, json.dumps(held, ensure_ascii=False, indent=2) + "\n")
    else:
        path.unlink(missing_ok=True)
