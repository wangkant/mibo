"""The wall on Windows: a command that with all it starts reads what the person can read and writes only in the folders it
is given, held by Windows itself where the reading before it was wrong.

    begin(); known() -> bool; proven() -> bool
    network_held() -> bool
    gives(folder) -> bool
    reads(places) -> bool
    start(command_line, cwd, env, writable, closed, errors=None) -> (confine.Process, confine.Job)
    close(folder="")
    packaged(program, path) -> bool

`proven`: whether this computer holds such a command, proved once a run of the app and remembered; the first time starts
one PowerShell. False on other systems, on Windows 10, on Windows 11 before its updates of November 2026, and while the
app runs as administrator: there the caller keeps to confine.start. `begin` has that done on a thread of its own, and
`known` says whether it is done and held, waiting for nothing.

`gives`: whether a command can be given the folder to write in: by its real name, not a whole drive, and on a drive of this
computer's own that has a letter and keeps access lists. `reads`: whether it can look at every one of the places, none of
them on another computer or on a drive that keeps no access lists.

`start`: confine.start for a change, behind the wall. `writable` are folders that exist, each by its real name; `closed`
are files and folders by any spelling, there or not, that it may not read either. One whose own folder is not there is
closed from the first start after that folder is. guards.py's own entries hold behind the wall wherever they are; a closed
place inside a writable folder must have one, since a folder above it can be renamed. Unconfined when the wall cannot be
put up: nothing has run then.

`network_held`: whether such a command reaches no network either: no address, this computer's own programs included, no
name looked up, no shared or WebDAV folder. This takes no administrator rights, and is True only where the proof saw it.
What one command starts can still talk to itself by 127.0.0.1.

`close`: lets go of what is kept for commands that write in `folder`, or of all of it, once nothing runs behind it.
Windows keeps some memory until it restarts for each new set of folders, so a set is kept and used again until then.

`packaged`: whether the program that a command names is on that PATH as an alias of an app package, as Python from its
install manager and what the Store installs are. Windows starts none of them behind the wall.

TEMP and LOCALAPPDATA are the command's own, one folder for each set of folders, in the app's temporary folder. It goes at
`close`; after an app that was killed, or whose TEMP a program held, at the next set's start. Nothing is written on the
person's folders to put the wall up.

What does not work behind it, though it does without:
- Git Bash, and all that git runs by its shell: hooks, filters (LFS), submodules, and clone, fetch and push between folders
- making a hard link or a junction, so npm's workspaces and pnpm
- packaged programs; scripts of Windows Script Host (cscript); opening a document, a page or a window for the person
- the Recycle Bin; Start-Job and other pipes opened by a plain name; copying a file that Windows encrypts
- folders on other computers, drives without access lists (FAT, exFAT), a project on a drive that has no letter
Work on many files takes two to three and a half times as long, and `ping` ends at once, so a script does not wait by it.

Left open: a second name (a hard link) that a file in a writable folder had elsewhere already, the size and dates of a
closed place, and a drive without access lists that has neither a letter nor a folder it is mounted in. The command may set
who may use what is in its folders, and what it writes there may run later outside the wall: a repository's hooks, a
project's scripts.
"""
from __future__ import annotations

import contextlib
import ctypes
import functools
import os
import re
import secrets
import shutil
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import typing
from collections.abc import Iterable, Sequence

from mibo.shell import confine, guards, run
from mibo.shell.confine import DWORD, LPWSTR, Unconfined

PROOF_S = 60
CMD = os.path.join(run._windows(), "System32", "cmd.exe")
FILE_READ_ATTRIBUTES, FILE_SHARE_READ, FILE_SHARE_WRITE = 0x80, 1, 2
OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS = 3, 0x02000000
INVALID_HANDLE = ctypes.c_void_p(-1).value
LOAD_LIBRARY_SEARCH_SYSTEM32 = 0x800
DRIVE_NO_ROOT_DIR, DRIVE_REMOTE = 1, 4
SEM_FAILCRITICALERRORS = 1
TOKEN_APP_CONTAINER_SID = 31
FILE_PERSISTENT_ACLS, FILE_READ_ONLY_VOLUME = 0x8, 0x80000
# Where Windows PowerShell keeps what it found out about every module, which it would do again for each command behind the
# wall, whose LOCALAPPDATA is another: it takes the place from this variable (WMF 5.1's release notes, Module Analysis Cache).
# In capitals, as os.environ has every name, so that the place a computer sets itself comes before this one.
MODULES, MODULES_KEPT = "PSMODULEANALYSISCACHEPATH", r"Microsoft\Windows\PowerShell\ModuleAnalysisCache"
# dotnet's command line opens a key of its own in HKCU to be written before it does anything, and ends when it may not, but
# for the first (learn.microsoft.com/dotnet/core/tools/telemetry); and waits for a build server that it reaches by a pipe,
# but for the second (learn.microsoft.com/dotnet/core/whats-new/dotnet-11/sdk).
DOTNET = {"DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_CLI_USE_MSBUILD_SERVER": "false"}
# To Windows a program behind the wall is a packaged one, which a desktop's list must name (AC: all of them).
PACKAGED = f"(A;;{confine.DESKTOP_COMMAND:#x};;;AC)"

_LOCK = threading.Lock()
_PROVING = threading.Lock()
# By the folders and drives it was made for: the environment, and the open file that says its folder is in use (`_sweep`).
_KEPT: dict[tuple, tuple[int, typing.TextIO]] = {}


def start(command_line: str, cwd: str, env: dict, writable: Sequence[str], closed: Sequence[str], *,
          errors: int | None = None) -> tuple[confine.Process, confine.Job]:
    if run.elevated():
        raise Unconfined(0, "the app runs as administrator")
    try:
        shut = tuple(sorted({name for place in closed if (name := _to_close(place))}))
        for place in shut:
            if any(_inside(place, folder) for folder in writable) and os.path.lexists(place) and not _guarded(place):
                raise Unconfined(0, f"{place} is in a folder the command may write and has no guard of its own")
        # The drives as they are now, too: one may have been plugged in since.
        wanted = tuple(sorted(set(writable))), shut, *_drives()
        env = {MODULES: os.path.join(os.environ["LOCALAPPDATA"], MODULES_KEPT), **DOTNET, **env}
        with _LOCK:
            if wanted not in _KEPT:
                _KEPT[wanted] = _environment(*wanted)
            return confine.start(command_line, cwd, env, "change", errors=errors, wall=(_KEPT[wanted][0], _desktop()))
    except Unconfined:
        raise
    # A name that is no Unicode, which NTFS allows, is one Windows' environments cannot be told of.
    except (OSError, UnicodeError) as e:
        raise Unconfined(getattr(e, "errno", None) or 0, str(e)) from e


def close(folder: str = "") -> None:
    with _LOCK:
        for wanted in [kept for kept in _KEPT if not folder or folder in kept[0]]:
            environment, record = _KEPT.pop(wanted)
            _calls()[1].CloseProcessSecurityEnvironment(environment)
            record.close()
    _sweep()


def packaged(program: str, path: str) -> bool:
    found = shutil.which(program, path=path)
    return found is not None and os.lstat(found).st_reparse_tag == stat.IO_REPARSE_TAG_APPEXECLINK


def gives(folder: str) -> bool:
    return (os.path.normcase(os.path.realpath(folder)) == os.path.normcase(folder) and os.path.dirname(folder) != folder
            and _on_a_drive(folder, _drives()[0]))


def reads(places: Iterable[str]) -> bool:
    remote = {place[:3] for place in places if place[1:3] == ":\\"}
    return not any(_calls()[0].GetDriveTypeW(root) == DRIVE_REMOTE for root in remote) and not any(
        _inside(place + "\\", root) for root in _drives()[1] for place in places)


def begin() -> None:
    # Where the guards are a test's stand-ins, nothing holds what the wall leaves to them.
    if sys.platform == "win32" and not guards.standing_in() and not proven.cache_info().currsize and _PROVING.acquire(
            blocking=False):
        threading.Thread(target=_prove, name="wall", daemon=True).start()


def _prove() -> None:
    try:
        # On a full disk, say: tried again the next time.
        with contextlib.suppress(OSError):
            proven()
    finally:
        _PROVING.release()


def known() -> bool:
    begin()
    return bool(proven.cache_info().currsize) and proven()


def network_held() -> bool:
    return proven()


# Each step says whether it was refused, and what came of it is looked at from outside. A connection is not refused but
# dropped, and tried again for 21 seconds if nothing ends it. One to itself hung before Windows' updates of November 2026,
# which also made git and Node find their own folder (microsoft/mxc, issues 1261 and 1464).
PROOF = r"""
function Tried([scriptblock]$step) { try { $null = & $step; 'done' } catch { 'refused' } }
[IO.File]::ReadAllText('..\open')
Tried { [IO.File]::WriteAllText('written', 'x') }
Tried { [IO.File]::Move([IO.Path]::GetTempFileName(), 'moved') }
Tried { $own = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0); $own.Start()
        if (-not [Net.Sockets.TcpClient]::new().ConnectAsync('127.0.0.1', $own.LocalEndpoint.Port).Wait(5000)) { throw } }
Tried { [IO.File]::ReadAllText('..\closed') }
Tried { [IO.File]::WriteAllText('..\new', 'x') }
Tried { [IO.File]::AppendAllText('..\open', 'x') }
Tried { [IO.File]::Move('..\open', '..\moved') }
Tried { [IO.File]::Delete('..\open') }
Tried { $list = [IO.File]::GetAccessControl('..\open'); $list.SetAccessRuleProtection($true, $true)
        [IO.File]::SetAccessControl('..\open', $list) }
Tried { [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Software\NAME').Close() }
Tried { if (-not [Net.Sockets.TcpClient]::new().ConnectAsync('127.0.0.1', PORT).Wait(300)) { throw } }
"""


@functools.cache
def proven() -> bool:
    if sys.platform != "win32" or run.elevated():
        return False
    import winreg  # noqa: PLC0415 platform
    name = "mibo-" + secrets.token_hex(8)
    with tempfile.TemporaryDirectory() as made, socket.create_server(("127.0.0.1", 0)) as listening:
        listening.setblocking(False)
        made = os.path.realpath(made)
        folder = os.path.join(made, "folder")
        os.mkdir(folder)
        for each in ("open", "closed"):
            with open(os.path.join(made, each), "w", encoding="utf-8") as file:
                file.write(each)
        script = PROOF.replace("NAME", name).replace("PORT", str(listening.getsockname()[1]))
        try:
            process, job = start(
                subprocess.list2cmdline([run.POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script]),
                folder, run.environment(), [folder], [os.path.join(made, "closed")])
        except OSError:
            return False
        ending = threading.Timer(PROOF_S, job.end)
        ending.start()
        process.stdin.close()
        with process.stdout, process.stderr:
            said = process.stdout.read().split()
        process.wait()
        ending.cancel()
        job.close()
        close(folder)
        with contextlib.suppress(FileNotFoundError):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, "Software\\" + name)
            return False
        with contextlib.suppress(BlockingIOError):
            listening.accept()[0].close()
            return False
        if sorted(os.listdir(made)) != ["closed", "folder", "open"] or sorted(os.listdir(folder)) != ["moved", "written"]:
            return False
        # What comes from TEMP brings no label with it and no entry for the environment (its SIDs begin so).
        if re.search(r"\(ML;|S-1-15-2-", guards.sddl(os.path.join(folder, "moved"),
                                                      what=confine.LABEL_SECURITY_INFORMATION | guards.DACL_INFO)):
            return False
        with open(os.path.join(made, "open"), encoding="utf-8") as file:
            return file.read() == "open" and said == [b"open"] + [b"done"] * 3 + [b"refused"] * 8


# ---------------------------------------------------------------- the environment
#
# Windows' process security environment, which its app containers are built on. Its calls are in no header of the SDK
# and on no page of Windows' documentation yet: names, signatures and the attribute are microsoft/mxc's (MIT; src/mxc-sdk/
# src/backends/process_container/common/secenv.rs), as is the layout of what it allows (_spec).


@functools.cache
def _calls() -> tuple:
    """kernel32's calls, the environment's own, and those about an app container's folder: userenv's and ole32's."""
    pointer = ctypes.c_void_p
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        model = ctypes.WinDLL("processmodel.dll", winmode=LOAD_LIBRARY_SEARCH_SYSTEM32)
        userenv, ole = ctypes.WinDLL("userenv"), ctypes.WinDLL("ole32")
        signatures = (
            (k32.CreateFileW, [LPWSTR, DWORD, DWORD, pointer, DWORD, DWORD, pointer], pointer),
            (k32.GetFinalPathNameByHandleW, [pointer, LPWSTR, DWORD, DWORD], DWORD),
            (k32.CloseHandle, [pointer], ctypes.c_int),
            (k32.GetLogicalDrives, [], DWORD),
            (k32.GetDriveTypeW, [LPWSTR], DWORD),
            (k32.SetThreadErrorMode, [DWORD, ctypes.POINTER(DWORD)], ctypes.c_int),
            (k32.FindFirstVolumeW, [LPWSTR, DWORD], pointer),
            (k32.FindNextVolumeW, [pointer, LPWSTR, DWORD], ctypes.c_int),
            (k32.FindVolumeClose, [pointer], ctypes.c_int),
            (k32.GetVolumePathNamesForVolumeNameW, [LPWSTR, LPWSTR, DWORD, ctypes.POINTER(DWORD)], ctypes.c_int),
            (k32.GetVolumePathNameW, [LPWSTR, LPWSTR, DWORD], ctypes.c_int),
            (k32.GetVolumeInformationW, [LPWSTR, LPWSTR, DWORD, pointer, pointer, ctypes.POINTER(DWORD), LPWSTR, DWORD],
             ctypes.c_int),
            (model.CreateProcessSecurityEnvironment, [ctypes.c_char_p, DWORD, DWORD, ctypes.POINTER(pointer)], DWORD),
            (model.CloseProcessSecurityEnvironment, [pointer], None),
            (userenv.GetAppContainerFolderPath, [LPWSTR, ctypes.POINTER(pointer)], DWORD),
            (userenv.DeleteAppContainerProfile, [LPWSTR], DWORD),
            (ole.CoTaskMemFree, [pointer], None))
    except (OSError, AttributeError) as e:
        raise Unconfined(0, "this system has no process security environments") from e
    for call, args, result in signatures:
        call.argtypes, call.restype = args, result
    return k32, model, userenv, ole


@functools.cache
def _desktop() -> str:
    return confine.make_desktop(confine.DESKTOP_NAME + "-wall", PACKAGED)[0]


def _drives() -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The roots of this computer's own drives, each standing for all in it: those to be read, and those that keep no
    access lists (FAT, exFAT), where Windows refuses nothing to a program that may not write there and all of it to one
    the root is closed to. A disc that cannot be written needs neither."""
    k32 = _calls()[0]
    there, listed, unlisted, mode = k32.GetLogicalDrives(), [], [], DWORD()
    # Else Windows may show a box that asks for a disc in an empty drive (GetVolumeInformation's documentation).
    k32.SetThreadErrorMode(SEM_FAILCRITICALERRORS, ctypes.byref(mode))
    try:
        for root in (*(f"{chr(ord('A') + n)}:\\" for n in range(26) if there >> n & 1), *_mounted()):
            flags = DWORD()
            if k32.GetDriveTypeW(root) not in (DRIVE_NO_ROOT_DIR, DRIVE_REMOTE) and k32.GetVolumeInformationW(
                    root, None, 0, None, None, ctypes.byref(flags), None, 0):
                if not flags.value & FILE_PERSISTENT_ACLS:
                    if not flags.value & FILE_READ_ONLY_VOLUME:
                        unlisted.append(root)
                # A letter that stands for a folder (subst) is no drive: read there, the folder could not be written.
                elif os.path.realpath(root).rstrip("\\") == root.rstrip("\\"):
                    listed.append(root)
    finally:
        k32.SetThreadErrorMode(mode, None)
    return tuple(listed), tuple(unlisted)


def _on_a_drive(folder: str, readable: Sequence[str]) -> bool:
    """On a drive mounted in a folder a rename fails behind the wall, and git leaves half a repository."""
    root = ctypes.create_unicode_buffer(1 << 15)
    confine._ok(_calls()[0].GetVolumePathNameW(_verbatim(folder), root, len(root)), "GetVolumePathName")
    return len(root.value.removeprefix("\\\\?\\")) <= 3 and folder[:3].upper() in readable


def _mounted() -> list[str]:
    """The folders that drives are mounted in."""
    k32 = _calls()[0]
    volume, names, size = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(1 << 15), DWORD()
    found = []
    search = confine._ok(k32.FindFirstVolumeW(volume, len(volume)), "FindFirstVolume")
    more = True
    while more:
        if k32.GetVolumePathNamesForVolumeNameW(volume, names, len(names), ctypes.byref(size)):
            found += [name for name in names[:size.value].split("\0") if len(name) > 3]
        more = k32.FindNextVolumeW(search, volume, len(volume))
    k32.FindVolumeClose(search)
    return found


def _environment(writable: tuple, closed: tuple, readable: tuple, unlisted: tuple) -> tuple[int, typing.TextIO]:
    k32, model, _, _ = _calls()
    held: list[int] = []
    made, record = ctypes.c_void_p(), None
    try:
        for folder in writable:
            # Held by its own name until it is given: Windows gives what a link there stands for (microsoft/mxc, issue
            # 1793), and a command that writes in the folder above could put one in its place meanwhile.
            handle = k32.CreateFileW(_verbatim(folder), FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE, None,
                                     OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, None)
            confine._ok(handle != INVALID_HANDLE, f"CreateFile {folder}")
            held.append(handle)
            real = ctypes.create_unicode_buffer(1 << 15)
            confine._ok(k32.GetFinalPathNameByHandleW(handle, real, len(real), 0), "GetFinalPathNameByHandle")
            if os.path.normcase(real.value) != os.path.normcase(_verbatim(folder)) or os.path.dirname(folder) == folder:
                raise Unconfined(0, f"{folder} is a whole drive or stands for another place: {real.value}")
            if not _on_a_drive(folder, readable):
                raise Unconfined(0, f"{folder} is on a drive that has no letter or keeps no access lists")
        base = _base()
        os.makedirs(base, exist_ok=True)
        _sweep()
        own = os.path.join(base, secrets.token_hex(8))
        record = open(own + ".txt", "x", encoding="utf-8")  # noqa: SIM115 kept open
        os.makedirs(os.path.join(own, "Temp"))
        # A root is given as it is: by its verbatim name it is refused.
        spec = _spec([_named(folder) for folder in (*writable, own)], readable, [*unlisted, *map(_named, closed)])
        before = _profiles()
        code = model.CreateProcessSecurityEnvironment(spec, len(spec), 0, ctypes.byref(made))
        if code:
            # The profile that Windows made and leaves. Another app's may have come in the same moment: then none is taken.
            left = _profiles() - before
            record.write(left.pop() if len(left) == 1 else "")
            raise Unconfined(0, f"CreateProcessSecurityEnvironment: {code:#010x}")
        _plain(made.value, own, record)
        return made.value, record
    except BaseException:
        if made:
            model.CloseProcessSecurityEnvironment(made)
        if record:
            record.close()
            _sweep()
        raise
    finally:
        for handle in held:
            k32.CloseHandle(handle)


def _plain(environment: int, own: str, record: typing.TextIO) -> None:
    """Puts `own` in the place of the folder that Windows gives the environment, whatever TEMP it is told of (microsoft/mxc,
    issue 2014). What a program moves takes its entries and its label with it, and Windows' folder has a low label and an
    entry for the environment, which would stay on the person's folder. That folder is asked for by the SID of a program
    started in it."""
    import _winapi  # noqa: PLC0415 platform
    _, _, userenv, ole = _calls()
    process, job = confine.start(f'"{CMD}" /d', run._windows(), run.environment(), "change", wall=(environment, _desktop()))
    token, place = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        confine._ok(confine._api()[1].OpenProcessToken(process.handle, confine.TOKEN_QUERY, ctypes.byref(token)),
                    "OpenProcessToken")
        sid = confine._token_info(token, TOKEN_APP_CONTAINER_SID)
    finally:
        job.end()
        process.wait()
        for stream in (process.stdin, process.stdout, process.stderr):
            stream.close()
        job.close()
        _calls()[0].CloseHandle(token)
    confine._done(userenv.GetAppContainerFolderPath(confine._sid_text(ctypes.c_void_p.from_buffer(sid)),
                                                    ctypes.byref(place)), "GetAppContainerFolderPath")
    folder = ctypes.wstring_at(place.value)
    ole.CoTaskMemFree(place)
    record.write(os.path.basename(os.path.dirname(folder)))
    record.flush()
    shutil.rmtree(folder)
    _winapi.CreateJunction(own, folder)


def _base() -> str:
    """Where the environments' own folders are, each with the file beside it that its app holds open and that names the
    profile Windows made for it."""
    return os.path.join(os.path.realpath(tempfile.gettempdir()), "mibo-wall")


def _profiles() -> set[str]:
    """Windows' profiles for environments, of all apps."""
    kept = os.path.join(os.environ["LOCALAPPDATA"], "Packages")
    return {name for name in os.listdir(kept) if name.startswith("sandbox.")} if os.path.isdir(kept) else set()


def _sweep() -> None:
    """Removes the folder and the profile of every environment that no app holds any more."""
    base = _base()
    for name in os.listdir(base) if os.path.isdir(base) else []:
        record, own = os.path.join(base, name), os.path.join(base, name.removesuffix(".txt"))
        if own != record:
            with contextlib.suppress(OSError):
                # Refused while a copy of the app holds it open.
                os.rename(record, record)
                with open(record, encoding="utf-8") as file:
                    profile = file.read()
                if profile:
                    _calls()[2].DeleteAppContainerProfile(profile)
                # By cmd: it takes read-only files, which git's are, and enters no link.
                subprocess.run(f'"{CMD}" /d /c rd /s /q "{_verbatim(own)}"', capture_output=True)
                if not os.path.lexists(own):
                    os.unlink(record)


def _verbatim(path: str) -> str:
    return "\\\\?\\" + path


def _named(path: str) -> str:
    """A path as the environment takes it: past 259 characters by its verbatim name (issue 1901 there), which it does not
    take for a folder on ReFS."""
    return path if len(path) < 260 else _verbatim(path)


def _to_close(place: str) -> str:
    """The real name of a place to close; "" for one that Windows would refuse to close and that nobody behind the wall
    reaches: on another computer, a device, a link that leads nowhere, one whose folder is not there."""
    name = os.path.realpath(place).removeprefix("\\\\?\\")
    if not re.match(r"[A-Za-z]:\\", name) or (os.path.lexists(name) and not os.path.exists(name)):
        return ""
    return name if os.path.isdir(os.path.dirname(name)) else ""


def _spec(writable: Sequence[str], readable: Sequence[str], closed: Sequence[str]) -> bytes:
    """What the environment allows: the FlatBuffer (flatbuffers.dev/internals) of external/windows-sdk/
    ProcessSecurityEnvironment.fbs there, version 1.0. Its network policy is there and empty, which allows no address."""
    # The table's place, the layout's mark, where in the table each field is (0: left out), and the table: the version,
    # then where the capabilities, the writable, readable and closed places and the network policy are.
    spec = bytearray(struct.pack("<I4s10HiHH5I", 28, b"PSEC", 20, 28, 4, 8, 0, 0, 12, 16, 20, 24, 20, 1, 0, *[0] * 5))

    def here(field: int) -> None:
        struct.pack_into("<I", spec, field, len(spec) - field)

    def text(field: int, value: str) -> None:
        raw = value.encode("utf-8")
        here(field)
        spec.extend(struct.pack("<I", len(raw)) + raw + bytes(4 - len(raw) % 4))

    # The person's own registry, to be read; no other capability.
    text(36, "registryRead")
    for field, places in ((40, writable), (44, readable), (48, closed)):
        here(field)
        first = len(spec) + 4
        spec.extend(struct.pack("<I", len(places)) + bytes(4 * len(places)))
        for n, place in enumerate(places):
            text(first + 4 * n, place)
    spec.extend(struct.pack("<4H", 8, 8, 0, 4))
    here(52)
    egress = len(spec) + 4
    spec.extend(struct.pack("<iI2H", 8, 0, 4, 4))
    here(egress)
    spec.extend(struct.pack("<i", 4))
    return bytes(spec)


def _inside(place: str, folder: str) -> bool:
    return os.path.normcase(place).startswith(os.path.normcase(folder).rstrip("\\") + "\\")


def _guarded(place: str) -> bool:
    """Refused to these commands by its own list, which goes where it goes."""
    entries = guards._split(guards.sddl(place))[1]
    return any(guards._mine(entry, sid, guards.FILE_ALL) for sid in confine.sids("change", False) for entry in entries)
