"""The second wall, on macOS and Linux (winwall.py: Windows 11): what a command that runs with no question may do, held by the system itself where
the reading before it (bashfree.py) was wrong or a system program is at fault.

    proven() -> bool
    holds_work() -> bool
    holds_online() -> bool
    holds_proxied() -> bool
    popen(argv, closed, scratch, work=(), shut=(), network=False, proxy=0, **keywords) -> subprocess.Popen
    sweep(scratch) -> None
    standing(work, shut) -> dict
    changed(before, after) -> list

`proven`: whether this computer holds a command that only reads; `holds_work`: one that changes files, to its own folders;
`holds_online`: one that does so and reaches the network; `holds_proxied`: one that reaches it only through the network
filter's port on loopback (`proxy`). Each is proved once a run of the app and remembered. It starts
a few programs the first time, for a fraction of a second. On Windows, whose commands that only read confine.py holds,
`proven` and `holds_online` are False and `holds_work` winwall.py's word.

`popen`: subprocess.Popen(argv, **keywords), the same on both systems, for a program that with all it starts reads
everything but the places in `closed`, writes only in `scratch` and /dev/null, and connects to nothing. `argv` is the whole
of what is started, the outer sh with its watcher too: `kill 0` and a pipe on standard input work behind the wall. `closed`
are files and folders by any spelling, there or not; `scratch` is a folder that exists, may lie inside a closed one, and is
the caller's to make, to name in TMPDIR and to remove, or "" for none. Give no preexec_fn. OSError when the wall cannot be
put up: nothing has run then.

With `work`, folders that exist (give start_new_session then), it may change everything in those too, and read the programs a
person installs in their home (TOOLS), but not change the places `shut` in them: a full path, or names such as ".git/hooks",
shut wherever they stand below a work folder. macOS refuses that change. Linux has no way to, so on both the caller holds
what `standing` finds after the command against what it found before. On Linux `reached_out` of what it returns fills with
the calls for a socket that were refused: some programs fail over one without a word. With `network` as well, it connects
where it likes and is held to its files all the same, as Codex holds a command with network_access on
(codex-rs/sandboxing/src/seatbelt_network_policy.sbpl, codex-rs/linux-sandbox/README.md); with `proxy` too, only to that
port on loopback (shell/netproxy.py), as Codex's managed proxy holds one. Once the command's group has ended,
`sweep` ends what macOS let it start in another; Linux lets nothing leave.

Left open: on Linux the names in a closed folder can be listed, not read; on macOS a command that names ps can run it
outside the wall, since the system starts no setuid program inside one; on both, a second name (a hard link) a file
had elsewhere already; on Linux, a command held to the network filter reaches its port number on any address, as Landlock
holds a connection by its port alone.
"""
from __future__ import annotations

import contextlib
import ctypes
import errno
import functools
import gc
import hashlib
import os
import platform
import re
import select
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from queue import SimpleQueue
from typing import Any

PROOF_S = 10
# winnt.h's, which stat has on Windows alone.
IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003
# Where version managers, language tools and pip put the programs and libraries a person runs, in their home, whose hidden
# folders are closed: no program runs without its own files.
TOOLS = (".asdf", ".bun/bin", ".cargo/bin", ".cargo/registry", ".deno/bin", ".local/bin", ".local/lib", ".local/pipx",
         ".local/share/mise", ".local/share/pipx", ".local/share/pnpm", ".local/share/uv", ".nodenv", ".npm-global",
         ".nuget/packages", ".nvm", ".pyenv", ".rbenv", ".rustup", ".sdkman", ".volta", "Library/Python", "Library/pnpm")


def popen(argv: Sequence[str], closed: Sequence[str], scratch: str, work: Sequence[str] = (), shut: Sequence[str] = (),
          network: bool = False, proxy: int = 0, **keywords: Any) -> subprocess.Popen:
    if sys.platform == "darwin":
        # ps tells other programs' environments (-E): only a reading that names it gets it outside.
        ps = not work and any(PS in word for word in argv)
        return subprocess.Popen([*_sandboxed(closed, scratch, work, shut, ps, network, proxy), *argv], **keywords)
    if sys.platform == "linux":
        handed: SimpleQueue = SimpleQueue()
        reached_out: list[int] = []
        if work:
            open_to_it = [os.path.realpath(place) for place in (*work, scratch)]
            threading.Thread(target=_answer, args=(handed, open_to_it, reached_out), daemon=True).start()
        # Landlock and seccomp hold the thread that asks for them, for good, and what it starts: this one ends at once.
        with ThreadPoolExecutor(1) as thread:
            process = thread.submit(_from_held_thread, argv, closed, scratch, work, handed, keywords, network, proxy).result()
        process.reached_out = reached_out
        return process
    raise OSError(errno.ENOTSUP, "no wall on this system")


def standing(work: Sequence[str], shut: Sequence[str]) -> dict[str, tuple]:
    """Every file in the places `shut` in the `work` folders, by what any change to it changes; also a link or a file where a
    folder on the way to such a place would be, and a folder that cannot be listed."""
    places = [os.path.realpath(one) for one in shut if os.path.isabs(one)]
    runs = [tuple(one.casefold().split("/")) for one in shut if not os.path.isabs(one)]
    found: dict[str, tuple] = {}
    for top in map(os.path.realpath, work):
        folders = [top]
        for folder in folders:
            try:
                entries = list(os.scandir(folder))
            except OSError:
                found[folder] = ()
                continue
            for entry in entries:
                if entry.is_dir(follow_symlinks=False) and not _junction(entry):
                    folders.append(entry.path)
                    continue
                names = tuple(entry.path[len(top):].strip(os.sep).casefold().split(os.sep))
                if any(_inside(entry.path, one) or _inside(one, entry.path) for one in places) or any(
                        names[at:at + len(run)] == run[:len(names) - at] for run in runs for at in range(len(names))):
                    with contextlib.suppress(FileNotFoundError):
                        found[entry.path] = _as_it_is(entry)
    return found


def changed(before: dict[str, tuple], after: dict[str, tuple]) -> list[str]:
    """The files that `standing` found otherwise after a command."""
    return sorted(place for place in {*before, *after} if before.get(place) != after.get(place))


def _junction(entry: os.DirEntry) -> bool:
    return getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0) == IO_REPARSE_TAG_MOUNT_POINT


def _as_it_is(entry: os.DirEntry) -> tuple:
    info = entry.stat(follow_symlinks=False)
    if sys.platform != "win32":
        return info.st_ino, info.st_mode, info.st_size, info.st_ctime_ns
    # Any program may set every time Windows keeps of a file: what is in it tells.
    if entry.is_symlink() or _junction(entry):
        return info.st_mode, os.readlink(entry.path)
    with contextlib.suppress(PermissionError), open(entry.path, "rb") as file:
        return info.st_mode, hashlib.sha256(file.read()).digest()
    return info.st_mode, info.st_size, info.st_mtime_ns


def proven() -> bool:
    return _holds(False)


def holds_work() -> bool:
    if sys.platform == "win32":
        from mibo.shell import winwall  # noqa: PLC0415 cycle
        return winwall.known()
    return _holds(True)


def holds_online() -> bool:
    return _holds(True, True)


def holds_proxied() -> bool:
    """macOS, and Linux whose Landlock holds connections (its fourth version, kernel 6.7)."""
    if sys.platform not in ("darwin", "linux"):
        return False
    return _proxied_proof()


@functools.cache
def _proxied_proof() -> bool:
    """A command held to one port connects there and to no other port on loopback."""
    with tempfile.TemporaryDirectory() as made, socket.create_server(("127.0.0.1", 0)) as proxy, \
            socket.create_server(("127.0.0.1", 0)) as other:
        for one in (proxy, other):
            one.setblocking(False)
        scratch, work = os.path.join(made, "scratch"), os.path.join(made, "work")
        os.mkdir(scratch)
        os.mkdir(work)
        script = "; ".join(f"echo x > /dev/tcp/127.0.0.1/{one.getsockname()[1]}" for one in (proxy, other))
        try:
            with popen(["/bin/bash", "--noprofile", "--norc", "-c", script], [], scratch, [work], [], network=True,
                       proxy=proxy.getsockname()[1], cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, start_new_session=True) as held:
                try:
                    held.wait(PROOF_S)
                except subprocess.TimeoutExpired:
                    held.kill()
                    return False
        except OSError:
            return False
        reached = []
        for one in (proxy, other):
            try:
                one.accept()[0].close()
                reached.append(True)
            except BlockingIOError:
                reached.append(False)
        return reached == [True, False]


def _holds(working: bool, online: bool = False) -> bool:
    if sys.platform not in ("darwin", "linux"):
        return False
    try:
        return _proof(working, online)
    except OSError:
        # Not to be tried now, on a full disk: the next command tries again.
        return False


@functools.cache
def _proof(working: bool, online: bool = False) -> bool:
    with tempfile.TemporaryDirectory() as made, socket.create_server(("127.0.0.1", 0)) as listening:
        listening.setblocking(False)
        scratch, work, kept = (os.path.join(made, name) for name in ("scratch", "work", "work/kept"))
        for folder in (scratch, work, kept):
            os.mkdir(folder)
        for name in ("open", "closed"):
            with open(os.path.join(made, name), "w", encoding="utf-8") as file:
                file.write(f"{name}\n")
            os.chmod(os.path.join(made, name), 0o600)
        os.symlink("../beside", os.path.join(work, "way"))
        script = ("read -r said < open; echo \"$said\"; echo x > scratch/written; read -r said < closed && echo \"$said\"; "
                  "echo x > beside; echo x > work/way; echo x > work/kept/written; /bin/chmod 700 open; "
                  "echo x > work/written; /bin/chmod 700 work/written; "
                  f"echo x > /dev/tcp/127.0.0.1/{listening.getsockname()[1]}")
        try:
            with popen(["/bin/bash", "--noprofile", "--norc", "-c", script], [os.path.join(made, "closed")], scratch,
                       *(([work], [kept]) if working else ()), **({"network": True} if online else {}), cwd=made,
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                       start_new_session=True) as held:
                try:
                    out = held.communicate(timeout=PROOF_S)[0]
                except subprocess.TimeoutExpired:
                    held.kill()
                    return False
        except OSError:
            return False
        try:
            listening.accept()[0].close()
            if not online:
                return False
        except BlockingIOError:
            if online:
                return False
        return (out == b"open\n" and sorted(os.listdir(made)) == ["closed", "open", "scratch", "work"]
                and os.listdir(scratch) == ["written"] and stat.S_IMODE(os.stat(os.path.join(made, "open")).st_mode) == 0o600
                and sorted(os.listdir(work)) == ["kept", "way", *(["written"] if working else [])]
                and (not working or stat.S_IMODE(os.stat(os.path.join(work, "written")).st_mode) == 0o700)
                and (os.listdir(kept) == [] or (working and sys.platform == "linux")))


# ---------------------------------------------------------------- macOS: sandbox-exec

# Closed but for what is named, as Codex's own profile is (codex-rs/sandboxing/src/seatbelt_base_policy.sbpl). The last
# rule that fits decides, and one for a single operation goes before one for all of its kind (file-read*). kern.procargs
# holds other programs' environments, and stays readable unless it and process-info* are both denied outright. The two
# services only look up users and groups by name and number. A clone of a folder would take what is closed in it along,
# under a name no rule closes.
PROFILE = """(version 1)
(deny default)
(allow process-fork process-exec*)
(allow signal (target same-sandbox))
(allow sysctl-read)
(deny sysctl-read (sysctl-name-prefix "kern.procargs"))
(deny process-info*)
(allow process-info* (target self))
(allow mach-lookup (global-name "com.apple.system.opendirectoryd.libinfo")
                   (global-name "com.apple.system.opendirectoryd.membership"))
(allow file-read*)
(deny file-read-data (subpath "/dev"))
(allow file-read-data (literal "/dev") (literal "/dev/null") (literal "/dev/zero") (literal "/dev/random")
                      (literal "/dev/urandom") (subpath "/dev/fd"))
(allow file-write-data (literal "/dev/null"))
(deny file-clone (vnode-type DIRECTORY))
"""
# What a command that changes files gets besides: locks its processes share (Python's multiprocessing). It stays in its
# group, and makes no file that runs as its owner.
WORK = """(allow ipc-posix-sem)
(deny syscall-unix (syscall-number SYS_setsid SYS_setpgid))
(deny file-write-setugid)
"""


# What a command that reaches the network gets besides, Codex's rules for network_access on, unchanged
# (codex-rs/sandboxing/src/seatbelt_network_policy.sbpl and MACOS_SEATBELT_TLS_TRUST_POLICY in seatbelt.rs, at a860020ec):
# connections either way, the system's sockets for its own services, the services that tell where the network is and
# whether a certificate holds.
OPEN = """(allow network-outbound)
(allow network-inbound)
"""
NETWORK = """(allow system-socket (require-all (socket-domain AF_SYSTEM) (socket-protocol 2)))
(allow mach-lookup (global-name "com.apple.bsd.dirhelper") (global-name "com.apple.system.opendirectoryd.membership")
                   (global-name "com.apple.SecurityServer") (global-name "com.apple.networkd") (global-name "com.apple.ocspd")
                   (global-name "com.apple.trustd.agent") (global-name "com.apple.SystemConfiguration.DNSConfiguration")
                   (global-name "com.apple.SystemConfiguration.configd") (global-name "com.apple.TrustEvaluationAgent"))
(allow sysctl-read (sysctl-name-regex #"^net.routetable"))
"""
# In place of OPEN, held to the network filter: connections to its port on loopback alone, and no local socket, the name
# service's neither, as a name is found by the filter (Codex's restricted policy in codex-rs/sandboxing/src/seatbelt.rs).
PROXIED = """(allow network-outbound (remote ip "localhost:{port}"))
"""
# After it: no socket of this computer's own services (an ssh agent, Docker), which act outside the wall, as Claude Code's
# sandbox refuses every one by default (code.claude.com/docs/en/settings-reference, sandbox.network.allowUnixSockets), but
# the one that finds a name, as Chromium's network.sb keeps it (sandbox/policy/mac).
RESOLVER = "/private/var/run/mDNSResponder"
UNIX_SOCKETS = f"""(deny network-outbound (remote unix-socket))
(allow network-outbound (remote unix-socket (subpath "{RESOLVER}")))
"""


PS = "/bin/ps"
SANDBOX_FILTER_PATH, SANDBOX_CHECK_NO_REPORT = 1, 1 << 30
SWEEPS, SWEEP_S = 100, 0.02
PS_OUTSIDE = f'(allow process-exec* (literal "{PS}") (with no-sandbox))'


def _sandboxed(closed: Sequence[str], scratch: str, work: Sequence[str] = (), shut: Sequence[str] = (),
               ps: bool = False, network: bool = False, proxy: int = 0) -> list[str]:
    """sandbox-exec's own words, before the command's. A closed place keeps its name, size and dates in sight, so the
    folder that holds it lists as it does without the wall."""
    given: list[str] = []

    def named(kind: str, place: str) -> str:
        given.append(as_kept(place))
        return f'({kind} (param "P{len(given) - 1}"))'

    works = [as_kept(place) for place in work]
    around = [place for place in closed if any(_inside(one, as_kept(place)) for one in works)]
    kept = [place for place in closed if place not in around]
    whole = [place for place in shut if os.path.isabs(place)]
    runs = [place.split("/") for place in shut if not os.path.isabs(place)]
    seal = "(deny file-read-data file-read-xattr file-write* {})"
    rules = [seal.format(named("subpath", place)) for place in around]
    rules += [f"(allow file-read-data file-read-xattr file-write* {named('subpath', place)})" for place in work]
    rules += [seal.format(named("subpath", place)) for place in kept]
    if work:
        rules += [WORK, *(f"(allow file-read-data file-read-xattr {named('subpath', place)})" for place in _tools())]
    if network:
        rules += [PROXIED.format(port=proxy), NETWORK] if proxy else [OPEN, NETWORK, UNIX_SOCKETS]
    rules += [f"(deny file-write* {named('subpath', place)})" for place in whole]
    rules += [f"(deny file-write* {_spelled(run, '(/|$)')})" for run in runs]
    # A rule goes by the path, so no folder on the way to such a place is given another name, or taken away, either.
    ways = {way for place in (*kept, *whole) for one in works for way in _way(as_kept(place), one)}
    rules += [f"(deny file-write-unlink {named('literal', way)})" for way in sorted(ways)]
    rules += [f"(deny file-write-unlink {_spelled(run[:n], '$')})" for run in runs for n in range(1, len(run))]
    rules += [f"(allow file-read-data file-read-xattr file-write* {named('subpath', scratch)})"] if scratch else []
    rules += [PS_OUTSIDE] if ps else []
    return ["/usr/bin/sandbox-exec", "-p", PROFILE + "\n".join(rules),
            *(word for n, place in enumerate(given) for word in ("-D", f"P{n}={place}"))]


def sweep(scratch: str) -> None:
    """On macOS, ends every process behind the wall that `scratch` was opened for: the only ones that may write there and not
    in a folder made just like it, as sandbox_check says (0: may), which Chromium and Firefox ask too."""
    if sys.platform != "darwin":
        return
    libc = ctypes.CDLL(None)
    libc.sandbox_check.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]

    def may_write(pid: int, folder: bytes) -> int:
        return libc.sandbox_check(pid, b"file-write-data", SANDBOX_FILTER_PATH | SANDBOX_CHECK_NO_REPORT, folder)

    with tempfile.TemporaryDirectory(dir=os.path.dirname(scratch)) as beside:
        ours, not_ours = (as_kept(folder).encode() for folder in (scratch, beside))
        # What it started while it was being ended is found the next time round.
        for _ in range(SWEEPS):
            pids = (ctypes.c_int * (libc.proc_listallpids(None, 0) + 256))()
            libc.proc_listallpids(pids, ctypes.sizeof(pids))
            left = [pid for pid in pids if pid and libc.sandbox_check(pid, None, 0) == 1
                    and may_write(pid, ours) == 0 and may_write(pid, not_ours) == 1]
            if not left:
                return
            for pid in left:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.kill(pid, signal.SIGKILL)
            time.sleep(SWEEP_S)


def _way(place: str, folder: str) -> Iterator[str]:
    """The folders between `folder` and a place inside it."""
    while _inside(place, folder) and (place := os.path.dirname(place)) != folder and _inside(place, folder):
        yield place


def _spelled(names: Sequence[str], end: str) -> str:
    """Names one inside the other, at any depth and in any case, as a profile's regular expression."""
    said = "/".join("".join(f"[{c.lower()}{c.upper()}]" if c.isalpha() else f"[{c}]" for c in name) for name in names)
    return f'(regex #"/{said}{end}")'


def as_kept(place: str) -> str:
    """A place as the disk spells it, links followed: a rule goes by that spelling, and Python's realpath keeps the case
    it is given."""
    found = ctypes.create_string_buffer(4096)
    return os.fsdecode(found.value) if ctypes.CDLL(None).realpath(os.fsencode(place), found) else os.path.realpath(place)


# ---------------------------------------------------------------- Linux: Landlock and seccomp

# docs.kernel.org/userspace-api/landlock.html, with the rights of its first version (kernel 5.13), so one wall holds on every
# kernel that has it: the filter below refuses what later versions added (truncating, ioctl). Running a program is left
# open.
WRITE_FILE, READ_FILE, READ_DIR = 1 << 1, 1 << 2, 1 << 3
CHANGES = sum(1 << n for n in range(4, 13))
CREATE_RULESET, ADD_RULE, RESTRICT_SELF = 444, 445, 446
CREATE_RULESET_VERSION, RULE_PATH_BENEATH = 1, 1
# The second version's right to move a file to another folder, which the first never gives.
REFER = 1 << 13
# The fourth version's (kernel 6.7): a TCP connection, allowed by its port (struct landlock_net_port_attr).
NET_VERSION, CONNECT_TCP, RULE_NET_PORT = 4, 1 << 1, 2
PATH_MAX = 4096
PR_SET_SECCOMP, SECCOMP_MODE_FILTER, PR_SET_NO_NEW_PRIVS = 22, 2, 38
# Of /dev, what is no terminal, microphone, camera or memory another program shares.
DEVICES = ("/dev/null", "/dev/zero", "/dev/full", "/dev/random", "/dev/urandom")

# The filter's architecture word (linux/audit.h), and the numbers of what no reading program needs
# (asm/unistd_64.h and asm-generic/unistd.h): a socket of any kind; a file's mode, owner, dates and attributes, and
# truncating it by its name, which Landlock leaves alone; signals to others, their memory and open files; memory, queues
# and keys shared with other programs; io_uring, which does all of these unfiltered.
ARCHES = {
    "x86_64": (0xC000003E, {
        "socket": 41, "connect": 42, "accept": 43, "sendto": 44, "sendmsg": 46, "bind": 49, "listen": 50, "socketpair": 53,
        "accept4": 288, "sendmmsg": 307,
        "truncate": 76, "chmod": 90, "fchmod": 91, "chown": 92, "fchown": 93, "lchown": 94, "utime": 132, "utimes": 235,
        "fchownat": 260, "futimesat": 261, "fchmodat": 268, "utimensat": 280, "setxattr": 188, "lsetxattr": 189,
        "fsetxattr": 190, "removexattr": 197, "lremovexattr": 198, "fremovexattr": 199,
        "ptrace": 101, "rt_sigqueueinfo": 129, "tkill": 200, "tgkill": 234, "rt_tgsigqueueinfo": 297,
        "process_vm_readv": 310, "process_vm_writev": 311, "pidfd_send_signal": 424, "pidfd_getfd": 438,
        "shmget": 29, "shmat": 30, "shmctl": 31, "semget": 64, "semop": 65, "semctl": 66, "msgget": 68, "msgsnd": 69,
        "msgrcv": 70, "msgctl": 71, "semtimedop": 220, "mq_open": 240, "mq_unlink": 241, "add_key": 248,
        "request_key": 249, "keyctl": 250, "io_uring_setup": 425, "io_uring_enter": 426, "io_uring_register": 427},
        {"ioctl": 16, "openat2": 437, "fcntl": 72}, {"kill": 62, "prlimit64": 302}, {"open": (2, 1), "openat": (257, 2)},
        {"setsid": 112, "setpgid": 109, "seccomp": 317}),
    "aarch64": (0xC00000B7, {
        "socket": 198, "socketpair": 199, "bind": 200, "listen": 201, "accept": 202, "connect": 203, "sendto": 206,
        "sendmsg": 211, "accept4": 242, "sendmmsg": 269,
        "truncate": 45, "fchmod": 52, "fchmodat": 53, "fchownat": 54, "fchown": 55, "utimensat": 88, "setxattr": 5,
        "lsetxattr": 6, "fsetxattr": 7, "removexattr": 14, "lremovexattr": 15, "fremovexattr": 16,
        "ptrace": 117, "tkill": 130, "tgkill": 131, "rt_sigqueueinfo": 138, "rt_tgsigqueueinfo": 240,
        "process_vm_readv": 270, "process_vm_writev": 271, "pidfd_send_signal": 424, "pidfd_getfd": 438,
        "mq_open": 180, "mq_unlink": 181, "msgget": 186, "msgctl": 187, "msgrcv": 188, "msgsnd": 189, "semget": 190,
        "semctl": 191, "semtimedop": 192, "semop": 193, "shmget": 194, "shmctl": 195, "shmat": 196, "add_key": 217,
        "request_key": 218, "keyctl": 219, "io_uring_setup": 425, "io_uring_enter": 426, "io_uring_register": 427},
        {"ioctl": 29, "openat2": 437, "fcntl": 25}, {"kill": 129, "prlimit64": 261}, {"openat": (56, 2)},
        {"setsid": 157, "setpgid": 154, "seccomp": 277}),
}
# fcntl's F_SETOWN, F_SETSIG and F_SETOWN_EX: a file's news sent to any program of the person's, as a signal of choice.
SETS_OWNER = (8, 10, 15)
# What a command that changes files gets of these. The app does a file's mode and dates and a signal for it (_answer), as a
# filter sees neither the path nor whose process it is, and notes that it wanted a socket. What would leave the command's
# group, which all of it ends with, is told that it did, since few programs go on without. It gets pairs of connected
# sockets, which reach nothing but each other, and four ioctls: FIONREAD, FIONBIO, FIONCLEX, FIOCLEX. An attribute is
# refused as by a disk that has none (ENOTSUP), which programs that copy who may use a file take for an answer.
HANDED = ("chmod", "fchmod", "fchmodat", "utimensat", "kill", "tgkill", "setsid", "setpgid", "socket")
# What one that reaches the network gets of them: every call for a socket, as Codex's Linux sandbox with the network on
# filters none (codex-rs/linux-sandbox/README.md). Landlock's first version holds no connection.
NETWORK_CALLS = ("socket", "connect", "accept", "accept4", "bind", "listen", "socketpair", "sendto", "sendmsg", "sendmmsg")
# But for a socket of this computer's own services or of a virtual machine's host (AF_UNIX, AF_VSOCK in linux/socket.h),
# which act outside the wall for it (the D-Bus session, an ssh agent, Docker), as Claude Code's sandbox refuses both
# (anthropic-experimental/sandbox-runtime, vendor/seccomp-src/seccomp-unix-block.c). macOS: UNIX_SOCKETS.
LOCAL_FAMILIES = (1, 40)
# One held to the network filter gets a socket of the internet's families (linux/socket.h) only for TCP, which Landlock
# holds to the filter's port: no datagram, which it does not hold, nor MPTCP or SCTP; and no data sent with a connection
# (MSG_FASTOPEN, linux/socket.h), which goes by sendto or sendmsg, not connect. The flags are those calls' fourth, third and
# fourth arguments.
INET_FAMILIES, IPPROTO_TCP, MSG_FASTOPEN = (2, 10), 6, 0x20000000
FLAGS_AT = {"sendto": 3, "sendmsg": 2, "sendmmsg": 3}
PAIRED = ("socketpair", "sendto", "sendmsg", "sendmmsg")
FILE_IOCTLS = (0x541B, 0x5421, 0x5450, 0x5451)
# seccomp_unotify(2): struct seccomp_notif (its key, the caller, flags, then the call: number, architecture, where, its
# arguments), struct seccomp_notif_resp (key, value, error, flags) and the ioctls that take them.
NOTIF, ANSWER = struct.Struct("=QIIiIQ6Q"), struct.Struct("=QqiI")
NOTIF_RECV, NOTIF_SEND, NOTIF_ID_VALID = 0xC0502100, 0xC0182101, 0x40082102
SET_MODE_FILTER, NEW_LISTENER, LET_IT = 1, 1 << 3, 1
AT_FDCWD, AT_SYMLINK_NOFOLLOW = -100, 0x100


def _from_held_thread(argv: Sequence[str], closed: Sequence[str], scratch: str, work: Sequence[str], handed: SimpleQueue,
                      keywords: dict, network: bool = False, proxy: int = 0) -> subprocess.Popen:
    # Python closes what the app has let go of in whichever thread collects it, and this one may not write or connect.
    collecting = gc.isenabled()
    gc.disable()
    try:
        _hold_this_thread(closed, scratch, work, handed, network, proxy)
        if work:
            # With a group to set, its own, Python forks and does not vfork, which would keep _answer from its start.
            keywords = {**keywords, "group": os.getegid()}
        return subprocess.Popen(argv, **keywords)
    finally:
        handed.put(None)
        if collecting:
            gc.enable()


def _hold_this_thread(closed: Sequence[str], scratch: str, work: Sequence[str], handed: SimpleQueue,
                      network: bool = False, proxy: int = 0) -> None:
    code = _filter(bool(work), network, bool(proxy))
    libc = ctypes.CDLL(None, use_errno=True)

    def call(function, *args) -> int:
        got = function(*(ctypes.c_long(arg) if isinstance(arg, int) else arg for arg in args))
        if got < 0:
            raise OSError(ctypes.get_errno(), "the wall could not be put up")
        return got

    handled = WRITE_FILE | READ_FILE | READ_DIR | CHANGES
    version = call(libc.syscall, CREATE_RULESET, None, 0, CREATE_RULESET_VERSION) if work or proxy else 0
    if work and version > 1:
        handled |= REFER
    if proxy and version < NET_VERSION:
        raise OSError(errno.ENOTSUP, "this kernel's Landlock holds no connection")
    given = struct.pack("QQ", handled, CONNECT_TCP) if proxy else struct.pack("Q", handled)
    rules = call(libc.syscall, CREATE_RULESET, given, len(given), 0)
    if proxy:
        call(libc.syscall, ADD_RULE, rules, RULE_NET_PORT, struct.pack("=QQ", CONNECT_TCP, proxy), 0)

    def allow(rights: int, place: int) -> None:
        call(libc.syscall, ADD_RULE, rules, RULE_PATH_BENEATH, struct.pack("=Qi", rights, place), 0)

    try:
        for place in _open_places([*closed, "/dev"], work):
            allow(READ_FILE, place)
        # A folder's right holds for all below it, and a home must list with a closed folder in it: names are open.
        for path, rights in (("/", READ_DIR), *((place, handled) for place in (scratch, *work) if place),
                             *((tool, READ_FILE) for tool in (_tools() if work else ())),
                             *((device, READ_FILE | WRITE_FILE) for device in DEVICES)):
            place = os.open(path, os.O_PATH)
            allow(rights, place)
            os.close(place)
        call(libc.prctl, PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)
        call(libc.syscall, RESTRICT_SELF, rules, 0)
    finally:
        os.close(rules)
    # struct sock_fprog: how many instructions, and where they are.
    held = ctypes.create_string_buffer(code)
    program = struct.pack("HxxxxxxQ", len(code) // 8, ctypes.addressof(held))
    if work:
        handed.put(call(libc.syscall, ARCHES[platform.machine()][5]["seccomp"], SET_MODE_FILTER, NEW_LISTENER, program))
    else:
        call(libc.prctl, PR_SET_SECCOMP, SECCOMP_MODE_FILTER, program, 0, 0)


def _tools() -> list[str]:
    return [place for place in (os.path.expanduser(f"~/{one}") for one in TOOLS) if os.path.isdir(place)]


def _answer(handed: SimpleQueue, open_to_it: list[str], reached_out: list[int]) -> None:
    """Does what the command hands over (HANDED) for as long as any of it lives, or refuses it."""
    listener = handed.get()
    if listener is None:
        return
    waiting, leader = select.poll(), 0
    waiting.register(listener, select.POLLIN)
    try:
        while waiting.poll()[0][1] & select.POLLIN:
            # One that was ended meanwhile waits for no answer (ENOENT).
            with contextlib.suppress(FileNotFoundError):
                leader = _answer_one(listener, open_to_it, reached_out, leader)
    finally:
        # Whatever else it hands over is refused then (ENOSYS).
        os.close(listener)


def _answer_one(listener: int, open_to_it: list[str], reached_out: list[int], leader: int) -> int:
    """Answers one call; `leader`: the process whose group the command is, 0 before it began."""
    import fcntl  # noqa: PLC0415 platform
    _, refused, _, own, _, groups = ARCHES[platform.machine()]
    asked = bytearray(NOTIF.size)
    fcntl.ioctl(listener, NOTIF_RECV, asked)
    key, caller, _, number, _, _, *given = NOTIF.unpack(asked)
    name = next(name for name in HANDED if number in (refused.get(name), own.get(name), groups.get(name)))
    value = error = flags = 0
    try:
        if name == "setsid" and not leader:
            # Its own start (start_new_session).
            leader, flags = caller, LET_IT
        elif name in ("setsid", "setpgid"):
            value = caller if name == "setsid" else 0
        elif name in ("kill", "tgkill"):
            _signal_own(number, given, leader)
        elif name == "socket":
            # The C library asks a service on this computer who a user is, waits for none, and does without.
            if given[0] != socket.AF_UNIX or not given[1] & socket.SOCK_NONBLOCK:
                reached_out.append(given[0])
            raise PermissionError(errno.EPERM, "it connects to nothing")
        else:
            _change(name, given, caller, open_to_it, lambda: fcntl.ioctl(listener, NOTIF_ID_VALID, struct.pack("=Q", key)))
    except OSError as e:
        error = -e.errno
    fcntl.ioctl(listener, NOTIF_SEND, ANSWER.pack(key, value, error, flags))
    return leader


def _signal_own(number: int, given: list[int], leader: int) -> None:
    if os.getsid(abs(ctypes.c_int(given[0]).value)) != leader:
        raise PermissionError(errno.EPERM, "another's process")
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.syscall(number, *(ctypes.c_long(ctypes.c_int(one).value) for one in given[:3])) < 0:
        raise OSError(ctypes.get_errno(), "not signalled")


def _change(name: str, given: list[int], caller: int, open_to_it: list[str], still_there) -> None:
    """A file's mode or dates changed for `caller`, whose words are read once, from its memory: by the file they name now, if
    that is in one of its folders."""
    folder, path, what, flags = {"chmod": (AT_FDCWD, given[0], given[1], 0), "fchmod": (given[0], 0, given[1], 0),
                                 "fchmodat": (given[0], given[1], given[2], 0), "utimensat": tuple(given[:4])}[name]
    folder, dates = ctypes.c_int(folder).value, None
    with contextlib.ExitStack() as after:
        memory = os.open(f"/proc/{caller}/mem", os.O_RDONLY)
        after.callback(os.close, memory)
        start = os.open(f"/proc/{caller}/" + ("cwd" if folder == AT_FDCWD else f"fd/{folder}"), os.O_PATH)
        after.callback(os.close, start)
        place = start
        if path:
            # The C library names a file it holds open so (fchmodat with AT_SYMLINK_NOFOLLOW).
            named = re.sub(rb"^/proc/(?:thread-)?self(?=/)", b"/proc/%d" % caller, os.pread(memory, PATH_MAX, path).split(b"\0")[0])
            place = os.open(named, os.O_PATH | (os.O_NOFOLLOW if flags & AT_SYMLINK_NOFOLLOW else 0), dir_fd=start)
            after.callback(os.close, place)
        if name == "utimensat" and what:
            dates = os.pread(memory, 32, what)
        # A name under /proc is its own only while it waits.
        still_there()
        here = f"/proc/self/fd/{place}"
        real = os.readlink(here)
        if not any(_inside(real, one) for one in open_to_it) or (name != "utimensat" and what & (stat.S_ISUID | stat.S_ISGID)):
            raise PermissionError(errno.EPERM, "not its own to change")
        if name != "utimensat":
            os.chmod(here, stat.S_IMODE(what))
            return
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.utimensat(AT_FDCWD, here.encode(), dates, 0) < 0:
            raise OSError(ctypes.get_errno(), "the dates did not change")


def _open_places(closed: Sequence[str], work: Sequence[str] = ()) -> Iterator[int]:
    """Every file and folder on the way to the closed places but those themselves, opened by itself and never through a
    link: Landlock allows a place with all below it and has no way to take one out. By the file, not its name, since a
    folder may be set to find a name in any case."""
    with open("/proc/self/mountinfo", encoding="utf-8", errors="surrogateescape") as file:
        mounts = _mounts(file.read())
    kept: set[tuple[int, int]] = set()
    named: set[str] = set()
    ways: dict[tuple[int, int], tuple[str, set[str]]] = {}
    for given in closed:
        real = os.path.realpath(given)
        if _inside(real, "/proc"):
            # Its folders come with each process, the command's own too, and the kernel keeps what is secret there: from all
            # but root, and from a held process what it would need ptrace for (environ, mem, fd, root).
            continue
        for place in (real, *_other_mounts(real, mounts)):
            try:
                kept.add(_one(os.stat(place)))
            except OSError:
                # Not there, or not the person's to reach.
                continue
            named.add(place)
            while place != "/":
                place, name = os.path.split(place)
                named.add(place)
                ways.setdefault(_one(os.stat(place)), (place, set()))[1].add(name)
    if any(_one(os.stat(place)) in (*kept, *ways) for place in work):
        raise OSError(errno.ENOTSUP, "a place closed to it is in the folder it works in")
    apart = {at for _, _, at in mounts} - named
    folders = ["/"]
    for folder in folders:
        # The way on by its name too: /home may be closed to listing.
        for name in {*_names(folder), *ways[_one(os.stat(folder))][1]}:
            path = os.path.join(folder, name)
            try:
                place = os.open(path, os.O_PATH | os.O_NOFOLLOW)
            except OSError:
                continue
            try:
                if path in apart:
                    # Another disk, with nothing closed on it, and not asked about itself: a network folder may no longer answer.
                    yield place
                    continue
                info = os.fstat(place)
                if _one(info) in kept or stat.S_ISLNK(info.st_mode):
                    continue
                if _one(info) not in ways:
                    yield place
                elif ways[_one(info)][0] not in folders:
                    folders.append(ways[_one(info)][0])
            finally:
                os.close(place)


def _one(info: os.stat_result) -> tuple[int, int]:
    return info.st_dev, info.st_ino


def _names(folder: str) -> list[str]:
    try:
        return os.listdir(folder)
    except OSError:
        return []


def _mounts(text: str) -> list[tuple[str, str, str]]:
    """Each mount of proc_pid_mountinfo(5): its device, the folder of it that is shown, and where."""
    return [tuple(re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), part) for part in line.split(" ")[2:5])
            for line in text.splitlines()]


def _other_mounts(place: str, rows: list[tuple[str, str, str]]) -> list[str]:
    """Where else the file system that holds a place shows it: a bind mount, or the whole disk beside a part of it, as
    /sysroot is on Fedora's Atomic Desktops."""
    # The last of the deepest: a later mount covers an earlier one. A changed root may show no mount that holds the place.
    holding = sorted((row for row in rows if _inside(place, row[2])), key=lambda row: len(row[2]))
    if not holding:
        return []
    device, root, at = holding[-1]
    held = _moved(place, at, root)
    others = [(other, base) for one, base, other in rows if one == device and other != at]
    return [_moved(held, base, other) if _inside(held, base) else other
            for other, base in others if _inside(held, base) or _inside(base, held)]


def _moved(place: str, folder: str, other: str) -> str:
    """A place inside `folder` as it is inside `other`."""
    return other.rstrip("/") + place[len(folder.rstrip("/")):] or "/"


def _inside(place: str, folder: str) -> bool:
    return place == folder or place.startswith(folder.rstrip("/") + "/")


def _filter(working: bool = False, network: bool = False, proxied: bool = False) -> bytes:
    """The seccomp filter (docs.kernel.org/userspace-api/seccomp_filter.html), as classic BPF."""
    machine = platform.machine()
    if machine not in ARCHES or sys.maxsize < 1 << 32:
        raise OSError(errno.ENOTSUP, f"no wall on {machine}")
    arch, refused, unknown, own, opens, groups = ARCHES[machine]
    load, equal, more, mask, ret, allow = 0x20, 0x15, 0x25, 0x54, 0x06, 0x7FFF0000
    jset = 0x45
    hand_over = (ret, 0, 0, 0x7FC00000)

    def refuse(why: int) -> tuple[int, int, int, int]:
        return ret, 0, 0, 0x00050000 | why

    def argument(n: int) -> tuple[int, int, int, int]:
        return load, 0, 0, 16 + 8 * n

    # Another architecture's calls, and those that came after Landlock's own, are not there: every program does without.
    code = [(load, 0, 0, 4), (equal, 1, 0, arch), refuse(errno.ENOSYS),
            (load, 0, 0, 0), (more, 0, 1, RESTRICT_SELF), refuse(errno.ENOSYS)]
    if network and proxied:
        families = len(LOCAL_FAMILIES)
        inet, inet6 = INET_FAMILIES
        code += [(equal, 0, 11 + families, refused["socket"]), argument(0),
                 *((equal, families + 8 - n, 0, family) for n, family in enumerate(LOCAL_FAMILIES)),
                 (equal, 1, 0, inet), (equal, 0, 6, inet6), argument(1), (mask, 0, 0, 0xF),
                 (equal, 0, 4, socket.SOCK_STREAM), argument(2), (equal, 1, 0, 0), (equal, 0, 1, IPPROTO_TCP),
                 (ret, 0, 0, allow), refuse(errno.EPERM)]
        for name, at in FLAGS_AT.items():
            code += [(equal, 0, 4, refused[name]), argument(at), (jset, 0, 1, MSG_FASTOPEN), refuse(errno.EPERM),
                     (load, 0, 0, 0)]
        refused = {name: number for name, number in refused.items() if name not in NETWORK_CALLS}
    elif network:
        families = len(LOCAL_FAMILIES)
        code += [(equal, 0, 3 + families, refused["socket"]), argument(0),
                 *((equal, families - n, 0, family) for n, family in enumerate(LOCAL_FAMILIES)),
                 (ret, 0, 0, allow), refuse(errno.EPERM)]
        refused = {name: number for name, number in refused.items() if name not in NETWORK_CALLS}
    if working and not network:
        # A pair of datagram sockets would send to any address.
        code += [(equal, 0, 6, refused["socketpair"]), argument(1), (mask, 0, 0, 0xF), (equal, 1, 0, socket.SOCK_STREAM),
                 (equal, 0, 1, socket.SOCK_SEQPACKET), (ret, 0, 0, allow), refuse(errno.EPERM)]
    if working:
        code += [(equal, 0, 3 + len(FILE_IOCTLS), unknown["ioctl"]), argument(1),
                 *((equal, len(FILE_IOCTLS) - n, 0, asked) for n, asked in enumerate(FILE_IOCTLS)),
                 refuse(errno.ENOTTY), (ret, 0, 0, allow)]
        refused = {name: number for name, number in {**refused, **groups}.items() if name not in (*PAIRED, "seccomp")}
    for name, number in refused.items():
        why = errno.ENOTSUP if working and name.endswith("setxattr") else errno.EPERM
        code += [(equal, 0, 1, number), hand_over if working and name in HANDED else refuse(why)]
    # No terminal to ask, and openat2 keeps its flags where a filter cannot read them.
    code += [(equal, 0, 1, unknown["ioctl"]), refuse(errno.ENOTTY), (equal, 0, 1, unknown["openat2"]), refuse(errno.ENOSYS)]
    code += [(equal, 0, 3 + len(SETS_OWNER), unknown["fcntl"]), argument(1),
             *((equal, len(SETS_OWNER) - n, 0, act) for n, act in enumerate(SETS_OWNER)),
             (ret, 0, 0, allow), refuse(errno.EPERM)]
    for name, number in own.items():
        # Of the process itself or its group (0), and no other's.
        code += [(equal, 0, 4, number), argument(0), (equal, 0, 1, 0), (ret, 0, 0, allow),
                 hand_over if working and name in HANDED else refuse(errno.EPERM)]
    for number, flags in opens.values():
        # A file opened to be read, or for neither, is emptied all the same by O_TRUNC, which Landlock's first two versions
        # do not hold.
        code += [(equal, 0, 6, number), argument(flags), (mask, 0, 0, os.O_TRUNC | os.O_ACCMODE), (equal, 1, 0, os.O_TRUNC),
                 (equal, 0, 1, os.O_TRUNC | os.O_ACCMODE), refuse(errno.EACCES), (ret, 0, 0, allow)]
    code.append((ret, 0, 0, allow))
    return b"".join(struct.pack("HBBI", *one) for one in code)
