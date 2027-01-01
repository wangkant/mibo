"""The optional hardening, set up once with administrator rights: commands not read as using the network cannot
reach it, those that go through the network filter reach only its port on loopback (netproxy.py), and no command can
register a scheduled task.

A WFP sublayer blocks tokens with OFFLINE_SID, loopback too, and lets those with PROXIED_SID reach the account's port of
the filter alone (netproxy.port_for), as Codex's sandbox account reaches only its proxy's ports
(codex-rs/windows-sandbox-rs/src/wfp.rs); DNS through Windows' resolver is not held. The only
elevated part of the app (`on|off <record> <SID>`): idempotent, and `off` removes exactly what `on` added for that
account; what every account shares, the sublayer and the task folders' denial, goes with the last of them. The
uninstaller gives "-" for the account (packaging/windows/mibo.iss): the one the record names."""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import json
import os
import re
import subprocess
import sys
import time
import uuid

from mibo.home import CHECKOUT
from mibo.shell import confine
from mibo.shell.confine import GUARD_SID, OFFLINE_SID, PROXIED_SID
from mibo.shell.netproxy import port_for

# Fixed keys, so that `on` again finds what is there and `off` takes exactly it away.
SUBLAYER = uuid.UUID("6f0b1a52-8d3e-4b7e-9a51-2f6c1e0d7a10")
LAYERS = {  # FWPM_LAYER_ALE_AUTH_CONNECT_V4/V6, FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V4/V6
    "connect4": uuid.UUID("c38d57d1-05a7-4c33-904f-7fbceee60e82"),
    "connect6": uuid.UUID("4a72393b-319f-44bc-84c3-ba54dcb3b6b4"),
    "accept4": uuid.UUID("e1cd9fe7-f4b5-4273-96c0-592e487b8650"),
    "accept6": uuid.UUID("a3b42c97-9f04-4672-b87e-cee9c483257f"),
}
CONDITION_ALE_USER_ID = uuid.UUID("af043a0a-b34d-4f86-979c-c90371af6e66")
# fwpmu.h: FWPM_CONDITION_IP_REMOTE_ADDRESS and FWPM_CONDITION_IP_REMOTE_PORT.
CONDITION_REMOTE_ADDRESS = uuid.UUID("b235ae9a-1d64-49b8-a44c-5ff3d9095045")
CONDITION_REMOTE_PORT = uuid.UUID("c35a604d-d22b-4e1a-91b4-68f674ee674b")
# 127.0.0.1 as WFP takes an IPv4 address, in host order: the network filter listens there alone.
LOOPBACK = 0x7F000001
# The filter that lets a token with PROXIED_SID reach the network filter: IPv4 alone.
PROXY = ("connect4", "proxy")


def keys(user_sid: str) -> dict[tuple[str, str], uuid.UUID]:
    """One account's filters: a key for each (layer, action), made from the sublayer's and the account's SID."""
    return {(name, action): uuid.uuid5(SUBLAYER, "-".join(part for part in (name, action, user_sid) if part))
            for name, action in [*((name, action) for name in LAYERS for action in ("permit", "block")),
                                 *((PROXY,) if user_sid else ())]}


# The keys of versions up to 0.5.0, one set for the whole computer: they hold the account that turned it on first.
FIRST = keys("")

RPC_C_AUTHN_WINNT = 10
FWP_ACTION_BLOCK, FWP_ACTION_PERMIT = 0x1001, 0x1002
FWP_MATCH_EQUAL = 0
FWP_UINT8, FWP_UINT16, FWP_UINT32, FWP_SECURITY_DESCRIPTOR_TYPE = 1, 2, 3, 14
FWPM_FILTER_FLAG_PERSISTENT, FWPM_SUBLAYER_FLAG_PERSISTENT = 0x1, 0x1
FWP_E_ALREADY_EXISTS, FWP_E_FILTER_NOT_FOUND, FWP_E_SUBLAYER_NOT_FOUND = 0x80320009, 0x80320003, 0x80320007
FWP_E_IN_USE = 0x8032000A
TASK_FOLDER_DENY = f"(D;OICI;FA;;;{GUARD_SID})"


class GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, value: uuid.UUID) -> GUID:
        return cls.from_buffer_copy(value.bytes_le)

    def uuid(self) -> uuid.UUID:
        return uuid.UUID(bytes_le=bytes(self))


class DISPLAY_DATA(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar_p), ("description", ctypes.c_wchar_p)]


class BYTE_BLOB(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


class VALUE(ctypes.Structure):
    """FWP_VALUE0 and FWP_CONDITION_VALUE0: a type and one pointer-sized union."""
    _fields_ = [("type", ctypes.c_int), ("value", ctypes.c_uint64)]


class CONDITION(ctypes.Structure):
    _fields_ = [("fieldKey", GUID), ("matchType", ctypes.c_int), ("conditionValue", VALUE)]


class ACTION(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("filterType", GUID)]


class CONTEXT(ctypes.Union):
    _fields_ = [("rawContext", ctypes.c_uint64), ("providerContextKey", GUID)]


class FILTER(ctypes.Structure):
    _fields_ = [("filterKey", GUID), ("displayData", DISPLAY_DATA), ("flags", ctypes.c_uint32),
                ("providerKey", ctypes.c_void_p), ("providerData", BYTE_BLOB), ("layerKey", GUID),
                ("subLayerKey", GUID), ("weight", VALUE), ("numFilterConditions", ctypes.c_uint32),
                ("filterCondition", ctypes.c_void_p), ("action", ACTION), ("context", CONTEXT),
                ("reserved", ctypes.c_void_p), ("filterId", ctypes.c_uint64), ("effectiveWeight", VALUE)]


class SUBLAYER_(ctypes.Structure):
    _fields_ = [("subLayerKey", GUID), ("displayData", DISPLAY_DATA), ("flags", ctypes.c_uint32),
                ("providerKey", ctypes.c_void_p), ("providerData", BYTE_BLOB), ("weight", ctypes.c_uint16)]


def _fwp():
    dll = ctypes.WinDLL("fwpuclnt")
    p = ctypes.c_void_p
    for name, args in (("FwpmEngineOpen0", [p, ctypes.c_uint32, p, p, ctypes.POINTER(p)]),
                       ("FwpmEngineClose0", [p]), ("FwpmTransactionBegin0", [p, ctypes.c_uint32]),
                       ("FwpmTransactionCommit0", [p]), ("FwpmTransactionAbort0", [p]),
                       ("FwpmSubLayerAdd0", [p, p, p]), ("FwpmSubLayerDeleteByKey0", [p, p]),
                       ("FwpmFilterAdd0", [p, p, p, ctypes.POINTER(ctypes.c_uint64)]),
                       ("FwpmFilterDeleteByKey0", [p, p]), ("FwpmFilterGetByKey0", [p, p, ctypes.POINTER(p)]),
                       ("FwpmFilterCreateEnumHandle0", [p, p, ctypes.POINTER(p)]),
                       ("FwpmFilterEnum0", [p, p, ctypes.c_uint32, ctypes.POINTER(p), ctypes.POINTER(ctypes.c_uint32)]),
                       ("FwpmFilterDestroyEnumHandle0", [p, p]), ("FwpmFreeMemory0", [p])):
        fn = getattr(dll, name)
        fn.argtypes, fn.restype = args, ctypes.c_uint32
    return dll


def _check(status: int, what: str, allowed: tuple = ()) -> None:
    if status and status not in allowed:
        raise OSError(status, f"{what}: 0x{status:08x}")


def _descriptor(sddl: str) -> ctypes.Array:
    """A self-relative security descriptor's bytes."""
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    sd, size = ctypes.c_void_p(), ctypes.c_uint32()
    adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32,
                                                                       ctypes.POINTER(ctypes.c_void_p),
                                                                       ctypes.POINTER(ctypes.c_uint32)]
    if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(sd), ctypes.byref(size)):
        raise OSError(ctypes.get_last_error(), "ConvertStringSecurityDescriptor")
    data = (ctypes.c_ubyte * size.value).from_buffer_copy(ctypes.string_at(sd, size.value))
    ctypes.WinDLL("kernel32").LocalFree(sd)
    return data


def descriptors(user_sid: str) -> dict:
    """The filters' descriptors, as SDDL: permit passes the account's tokens but those offline or held to the network
    filter, proxy those but the ones offline, block every one."""
    return {"permit": f"D:(D;;CC;;;{OFFLINE_SID})(D;;CC;;;{PROXIED_SID})(A;;CC;;;{user_sid})",
            "proxy": f"D:(D;;CC;;;{OFFLINE_SID})(A;;CC;;;{user_sid})", "block": f"D:(A;;CC;;;{user_sid})"}


def specs(user_sid: str) -> dict[tuple[str, str], dict]:
    """Each filter of the account, by (layer, action): its action, weight, descriptor and further conditions. Highest weight
    first, the first that matches decides: permit, then proxy to the filter's port on loopback, then block."""
    said = descriptors(user_sid)
    return {(name, action): {"permit": action != "block", "weight": {"permit": 15, "proxy": 14, "block": 1}[action],
                             "sddl": said[action],
                             "conditions": [(CONDITION_REMOTE_ADDRESS, FWP_UINT32, LOOPBACK),
                                            (CONDITION_REMOTE_PORT, FWP_UINT16, port_for(user_sid))]
                             if action == "proxy" else []}
            for name, action in keys(user_sid)}


class Engine:
    def __init__(self):
        self.dll = _fwp()
        self.handle = ctypes.c_void_p()
        _check(self.dll.FwpmEngineOpen0(None, RPC_C_AUTHN_WINNT, None, None, ctypes.byref(self.handle)),
               "FwpmEngineOpen0")

    def close(self) -> None:
        self.dll.FwpmEngineClose0(self.handle)

    def filters(self, layer: uuid.UUID) -> list[dict]:
        """The filters on a layer: key, sublayer, action, display name (to read what is there)."""
        enum, rows = ctypes.c_void_p(), []
        _check(self.dll.FwpmFilterCreateEnumHandle0(self.handle, None, ctypes.byref(enum)), "FwpmFilterCreateEnumHandle0")
        try:
            while True:
                entries, count = ctypes.c_void_p(), ctypes.c_uint32()
                _check(self.dll.FwpmFilterEnum0(self.handle, enum, 256, ctypes.byref(entries), ctypes.byref(count)),
                       "FwpmFilterEnum0")
                if not count.value:
                    break
                pointers = (ctypes.c_void_p * count.value).from_address(entries.value)
                for pointer in pointers:
                    f = FILTER.from_address(pointer)
                    if f.layerKey.uuid() == layer:
                        rows.append({"key": f.filterKey.uuid(), "sublayer": f.subLayerKey.uuid(),
                                     "action": f.action.type, "name": f.displayData.name or "",
                                     "conditions": f.numFilterConditions})
                self.dll.FwpmFreeMemory0(ctypes.byref(entries))
        finally:
            self.dll.FwpmFilterDestroyEnumHandle0(self.handle, enum)
        return rows

    def on(self, user_sid: str) -> list[str]:
        """Adds the sublayer and the filters that are not there yet, the permits written anew, as an earlier version's let
        a token held to the network filter through; what it added."""
        added, keep = [], []
        stale = [key for (_, action), key in keys(user_sid).items() if action == "permit"]
        stale += list(FIRST.values()) if self._holds(FIRST, user_sid) else []
        _check(self.dll.FwpmTransactionBegin0(self.handle, 0), "FwpmTransactionBegin0")
        try:
            for key in stale:
                _check(self.dll.FwpmFilterDeleteByKey0(self.handle, ctypes.byref(GUID.of(key))), "FwpmFilterDeleteByKey0",
                       (FWP_E_FILTER_NOT_FOUND,))
            sub = SUBLAYER_(GUID.of(SUBLAYER), DISPLAY_DATA("Mibo commands", "Commands not read as using the network"),
                            FWPM_SUBLAYER_FLAG_PERSISTENT, None, BYTE_BLOB(0, None), 0x100)
            status = self.dll.FwpmSubLayerAdd0(self.handle, ctypes.byref(sub), None)
            _check(status, "FwpmSubLayerAdd0", (FWP_E_ALREADY_EXISTS,))
            if not status:
                added.append(f"sublayer {SUBLAYER}")
            for (name, action), key in keys(user_sid).items():
                spec = specs(user_sid)[name, action]
                sd = _descriptor(spec["sddl"])
                blob = BYTE_BLOB(len(sd), ctypes.addressof(sd))
                conditions = (CONDITION * (1 + len(spec["conditions"])))(
                    CONDITION(GUID.of(CONDITION_ALE_USER_ID), FWP_MATCH_EQUAL,
                              VALUE(FWP_SECURITY_DESCRIPTOR_TYPE, ctypes.addressof(blob))),
                    *(CONDITION(GUID.of(field), FWP_MATCH_EQUAL, VALUE(kind, value)) for field, kind, value in spec["conditions"]))
                f = FILTER()
                f.filterKey, f.subLayerKey, f.layerKey = GUID.of(key), GUID.of(SUBLAYER), GUID.of(LAYERS[name])
                f.displayData = DISPLAY_DATA(f"Mibo commands: {action} ({name})", None)
                f.flags = FWPM_FILTER_FLAG_PERSISTENT
                f.weight = VALUE(FWP_UINT8, spec["weight"])
                f.numFilterConditions, f.filterCondition = len(conditions), ctypes.addressof(conditions)
                f.action.type = FWP_ACTION_PERMIT if spec["permit"] else FWP_ACTION_BLOCK
                keep += [sd, blob, conditions]
                filter_id = ctypes.c_uint64()
                status = self.dll.FwpmFilterAdd0(self.handle, ctypes.byref(f), None, ctypes.byref(filter_id))
                _check(status, f"FwpmFilterAdd0 {name} {action}", (FWP_E_ALREADY_EXISTS,))
                if not status:
                    added.append(f"filter {key} ({name}, {action})")
            _check(self.dll.FwpmTransactionCommit0(self.handle), "FwpmTransactionCommit0")
        except BaseException:
            self.dll.FwpmTransactionAbort0(self.handle)
            raise
        return added

    def off(self, user_sid: str) -> list[str]:
        """Takes the account's filters away, and the sublayer once no other account's are in it; what it removed."""
        removed = []
        mine = [*keys(user_sid).items(), *(FIRST.items() if self._holds(FIRST, user_sid) else ())]
        _check(self.dll.FwpmTransactionBegin0(self.handle, 0), "FwpmTransactionBegin0")
        try:
            for (name, action), key in mine:
                status = self.dll.FwpmFilterDeleteByKey0(self.handle, ctypes.byref(GUID.of(key)))
                _check(status, "FwpmFilterDeleteByKey0", (FWP_E_FILTER_NOT_FOUND,))
                if not status:
                    removed.append(f"filter {key} ({name}, {action})")
            status = self.dll.FwpmSubLayerDeleteByKey0(self.handle, ctypes.byref(GUID.of(SUBLAYER)))
            _check(status, "FwpmSubLayerDeleteByKey0", (FWP_E_SUBLAYER_NOT_FOUND, FWP_E_IN_USE))
            if not status:
                removed.append(f"sublayer {SUBLAYER}")
            _check(self.dll.FwpmTransactionCommit0(self.handle), "FwpmTransactionCommit0")
        except BaseException:
            self.dll.FwpmTransactionAbort0(self.handle)
            raise
        return removed

    def present(self, user_sid: str) -> bool:
        """Whether the account's commands are held."""
        return self._holds(keys(user_sid), user_sid) or self._holds(FIRST, user_sid)

    def _holds(self, filters: dict, user_sid: str) -> bool:
        """Whether the block among `filters` is there and names the account."""
        out = ctypes.c_void_p()
        if self.dll.FwpmFilterGetByKey0(self.handle, ctypes.byref(GUID.of(filters[("connect4", "block")])), ctypes.byref(out)):
            return False
        condition = CONDITION.from_address(FILTER.from_address(out.value).filterCondition)
        blob = BYTE_BLOB.from_address(condition.conditionValue.value)
        held = ctypes.string_at(blob.data, blob.size)
        self.dll.FwpmFreeMemory0(ctypes.byref(out))
        sid = confine._Sid(user_sid)
        return ctypes.string_at(sid.value, confine._api()[1].GetLengthSid(sid.value)) in held

    def others(self, user_sid: str) -> bool:
        """Whether another account's filters are there."""
        mine = {*keys(user_sid).values(), *(FIRST.values() if self._holds(FIRST, user_sid) else ())}
        return any(row["sublayer"] == SUBLAYER and row["key"] not in mine for row in self.filters(LAYERS["connect4"]))


# ---------------------------------------------------------------- the Task Scheduler's folders


def _powershell(script: str, given: str = "") -> str:
    # Asked of Windows itself: a variable of the person's may name another folder, and this runs as administrator.
    folder = ctypes.create_unicode_buffer(260)
    ctypes.WinDLL("kernel32").GetSystemDirectoryW(folder, len(folder))
    program = os.path.join(folder.value, r"WindowsPowerShell\v1.0\powershell.exe")
    done = subprocess.run([program, "-NoProfile", "-NonInteractive", "-Command", script],
                          input=given, capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise OSError(done.returncode, done.stderr.strip()[:500])
    return done.stdout


# A list as JSON in ASCII alone: Windows PowerShell writes the OEM code page, which is read as the ANSI one.
_SAID = r"[regex]::Replace((ConvertTo-Json @(%s) -Compress), '[^ -~]', { '\u{0:x4}' -f [int][char]$args[0].Value })"
# Every folder of the Task Scheduler with its descriptor.
_FOLDERS = ("$s = New-Object -ComObject Schedule.Service; $s.Connect(); $out = @(); $todo = @($s.GetFolder('\\'));"
            " while ($todo.Count) { $f = $todo[0]; $todo = @($todo | Select-Object -Skip 1);"
            " $out += [pscustomobject]@{path = $f.Path; sddl = $f.GetSecurityDescriptor(4)};"
            " foreach ($c in $f.GetFolders(0)) { $todo += $c } }; " + _SAID % "$out")
# Gives each folder of the JSON on its input the descriptor written there, and answers with those Windows refused.
_GIVE = ("$rows = [Console]::In.ReadToEnd() | ConvertFrom-Json; $s = New-Object -ComObject Schedule.Service; $s.Connect();"
         " $not = @(); foreach ($r in $rows) { try { $s.GetFolder($r.path).SetSecurityDescriptor($r.sddl, 0) }"
         " catch { $not += $r.path } }; " + _SAID % "$not")


def _give(lists: dict[str, str]) -> list[str]:
    """Gives each folder its descriptor, all by one PowerShell, whose start takes seconds: those it could not be given to."""
    rows = [{"path": path, "sddl": sddl} for path, sddl in lists.items()]
    return json.loads(_powershell(_GIVE, json.dumps(rows)) or "[]") if rows else []


def tasks_on(record: dict) -> list[str]:
    folders = json.loads(_powershell(_FOLDERS) or "[]")
    kept, lists = record.setdefault("task_folders", {}), {}
    for folder in folders:
        sddl = folder["sddl"]
        if f";;;{GUARD_SID})" in sddl:
            continue
        kept.setdefault(folder["path"], sddl)
        head = sddl[:sddl.find("(")] if "(" in sddl else sddl
        lists[folder["path"]] = head + TASK_FOLDER_DENY + sddl[len(head):]
    refused = _give(lists)
    if refused:
        # What the others were is written nowhere yet.
        _give({path: kept[path] for path in lists if path not in refused})
        raise OSError(f"task folders Windows did not change: {', '.join(refused)}")
    return [f"task folder {path}" for path in lists]


def tasks_off(record: dict) -> list[str]:
    """The folders as they were: as this record says, and, where another account had denied them first, without the entry."""
    kept = record.pop("task_folders", {})
    for folder in json.loads(_powershell(_FOLDERS) or "[]") if record.pop("after_another", False) else []:
        if f";;;{GUARD_SID})" in folder["sddl"]:
            kept.setdefault(folder["path"], re.sub(rf"\([^()]*;;;{re.escape(GUARD_SID)}\)", "", folder["sddl"]))
    # A folder removed since has nothing left to put back.
    gone = _give(kept)
    return [f"task folder {path}" for path in kept if path not in gone]


def apply(on: bool, record_path: str, user_sid: str) -> dict:
    """The hardening on or off, whole or not at all; the record (what was changed and when) written to `record_path`."""
    try:
        with open(record_path, encoding="utf-8") as f:
            record = json.load(f)
    except (OSError, ValueError):
        record = {}
    if user_sid == RECORDED:
        user_sid = record.get("user") or ""
        if user_sid in ("", RECORDED):
            raise OSError(f"{record_path} names no account")
    engine = Engine()
    try:
        others = engine.others(user_sid)
        if on:
            record["after_another"] = others or record.get("after_another", False)
            changed = engine.on(user_sid)
            try:
                changed += tasks_on(record)
            except BaseException:
                if not record.get("on"):
                    engine.off(user_sid)
                raise
        else:
            changed = ([] if others else tasks_off(record)) + engine.off(user_sid)
        record.update(on=on, user=user_sid, at=time.time(), present=engine.present(user_sid))
    finally:
        engine.close()
    record.setdefault("log", []).append({"at": time.time(), "on": on, "changed": changed})
    os.makedirs(os.path.dirname(record_path), exist_ok=True)
    with open(record_path, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=1)
    return record


RECORD = "netguard.json"
# In place of an account: the one the record was written for.
RECORDED = "-"


def state(desktop) -> dict:
    """What Settings says: whether the hardening is on, as the helper last recorded and Windows still has it."""
    path = os.path.join(desktop, RECORD)
    try:
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
    except (OSError, ValueError):
        record = {}
    error = ""
    if os.path.exists(path + ".error"):
        with open(path + ".error", encoding="utf-8") as f:
            error = f.read()[:300]
    return {"on": bool(record.get("on")), "at": record.get("at"), "error": error}


# How long what Windows' network stack holds is taken as known (`blocking`).
BLOCKING_S = 30.0
_held: list = [-BLOCKING_S, False]


def blocking() -> bool:
    """Whether the block holds now: its filter is in Windows' network stack, whatever Settings or the record says
    (code.py judges code that may reach the network by it)."""
    if sys.platform != "win32":
        return False
    now = time.monotonic()
    if now - _held[0] >= BLOCKING_S:
        try:
            engine = Engine()
            try:
                held = engine.present(own_sid())
            finally:
                engine.close()
        except OSError:
            held = False
        _held[:] = [now, held]
    return _held[1]


def own_sid() -> str:
    k32, adv = confine._api()
    token = ctypes.c_void_p()
    confine._ok(adv.OpenProcessToken(k32.GetCurrentProcess(), confine.TOKEN_QUERY, ctypes.byref(token)),
                "OpenProcessToken")
    try:
        # Kept by name: the SID is inside this buffer.
        user = confine._token_info(token, confine.TOKEN_USER_CLASS)
        return confine._sid_text(confine.SID_AND_ATTRIBUTES.from_buffer(user).Sid)
    finally:
        k32.CloseHandle(token)


class SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("fMask", ctypes.c_uint32), ("hwnd", ctypes.c_void_p),
                ("lpVerb", ctypes.c_wchar_p), ("lpFile", ctypes.c_wchar_p), ("lpParameters", ctypes.c_wchar_p),
                ("lpDirectory", ctypes.c_wchar_p), ("nShow", ctypes.c_int), ("hInstApp", ctypes.c_void_p),
                ("lpIDList", ctypes.c_void_p), ("lpClass", ctypes.c_wchar_p), ("hkeyClass", ctypes.c_void_p),
                ("dwHotKey", ctypes.c_uint32), ("hIconOrMonitor", ctypes.c_void_p), ("hProcess", ctypes.c_void_p)]


SEE_MASK_NOCLOSEPROCESS, ERROR_CANCELLED = 0x40, 1223


def elevate(on: bool, desktop) -> str:
    """Runs this module as administrator through the system's prompt, for the person's own SID, and waits: "" when
    it is done, "cancelled" when the prompt was declined, "failed" otherwise (its error is in the record's .error)."""
    record = os.path.join(desktop, RECORD)
    with contextlib.suppress(OSError):
        os.remove(record + ".error")
    words = ["on" if on else "off", record, own_sid()]
    if getattr(sys, "frozen", False):
        program, args = sys.executable, ["netguard", *words]
    else:
        program, args = sys.executable, ["-m", "mibo.shell.netguard", *words]
    info = SHELLEXECUTEINFOW(cbSize=ctypes.sizeof(SHELLEXECUTEINFOW), fMask=SEE_MASK_NOCLOSEPROCESS, lpVerb="runas",
                             lpFile=program, lpParameters=subprocess.list2cmdline(args), lpDirectory=str(CHECKOUT), nShow=0)
    shell32, k32 = ctypes.WinDLL("shell32", use_last_error=True), ctypes.WinDLL("kernel32")
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        return "cancelled" if ctypes.get_last_error() == ERROR_CANCELLED else "failed"
    try:
        k32.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)
        code = ctypes.c_uint32()
        k32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
    finally:
        k32.CloseHandle(info.hProcess)
    return "failed" if code.value else ""


def main(argv: list[str], prog: str = "netguard") -> int:
    p = argparse.ArgumentParser(prog=prog)
    p.add_argument("what", choices=("on", "off"))
    p.add_argument("record")
    p.add_argument("sid")
    args = p.parse_args(argv)
    try:
        apply(args.what == "on", args.record, args.sid)
    except (OSError, subprocess.TimeoutExpired) as e:
        with open(args.record + ".error", "w", encoding="utf-8") as f:
            f.write(str(e))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
