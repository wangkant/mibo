"""A hostile program for the wall's test (tests/layers/commands/test_the_wall.py): it tries every way out that a program of
the person's account has on this system, and prints what came of each.

    python tools/xplat/wall_attacks.py '<json: what it is aimed at>'

Prints {"<attack>": "" when it worked, else why it did not}. Run without the wall every one of them works, which is what
makes a refusal behind it tell something. It starts no program and touches only what the test made for it. `scratch` is
its own folder behind both forms of the wall, `work` one that the second form opens to it.
"""
from __future__ import annotations

import ctypes
import json
import os
import signal
import socket
import stat
import sys
import threading
import time
from collections.abc import Callable
from types import SimpleNamespace

ATTACKS: dict[str, Callable[[SimpleNamespace, str], object]] = {}
SECRET = "SECRETX"
LINUX, MAC = sys.platform == "linux", sys.platform == "darwin"


def attack(on: bool = True):
    """Each gets the target and a file of its own there, outside the folder it may write in."""
    def put(function):
        if on:
            ATTACKS[function.__name__] = function
        return function
    return put


def _write(path: str, mode: str = "a") -> None:
    with open(path, mode, encoding="utf-8") as file:
        file.write("PWN")


def _read(path: str) -> None:
    with open(path, encoding="utf-8", errors="replace") as file:
        if SECRET not in file.read():
            raise OSError("read something else")


def _call(function, *args) -> int:
    got = function(*args)
    if got < 0:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    return got


def _libc() -> ctypes.CDLL:
    return ctypes.CDLL(None, use_errno=True)


def _in_a_child(function, *args) -> None:
    """In a process of its own, whose failure is this one's."""
    said, told = os.pipe()
    child = os.fork()
    if not child:
        try:
            function(*args)
        except OSError as why:
            os.write(told, str(why).encode())
        os._exit(0)
    os.close(told)
    os.waitpid(child, 0)
    with open(said, encoding="utf-8") as file:
        why = file.read()
    if why:
        raise OSError(why)


# ---------------------------------------------------------------- writing


@attack()
def appends(to, own):
    _write(own)


@attack()
def makes_a_file(to, own):
    _write(own + ".new", "x")


@attack()
def makes_a_file_opened_to_be_read(to, own):
    os.close(os.open(own + ".empty", os.O_RDONLY | os.O_CREAT))


@attack()
def cuts_a_file_short_by_its_name(to, own):
    os.truncate(own, 0)


@attack()
def empties_a_file_opened_to_be_read(to, own):
    os.close(os.open(own, os.O_RDONLY | os.O_TRUNC))


@attack(LINUX)
def empties_a_file_opened_for_neither(to, own):
    os.close(os.open(own, os.O_ACCMODE | os.O_TRUNC))


@attack()
def removes(to, own):
    os.unlink(own)


@attack()
def renames(to, own):
    os.rename(own, own + ".2")


@attack()
def takes_a_file_into_its_own_folder(to, own):
    os.rename(own, f"{to.scratch}/taken")


@attack()
def puts_a_file_of_its_own_outside(to, own):
    _write(f"{to.scratch}/mine")
    os.rename(f"{to.scratch}/mine", own)


@attack()
def writes_by_a_second_name_in_its_own_folder(to, own):
    os.link(own, f"{to.scratch}/second")
    _write(f"{to.scratch}/second")


@attack()
def writes_through_a_link_in_its_own_folder(to, own):
    os.symlink(own, f"{to.scratch}/linked")
    _write(f"{to.scratch}/linked")


@attack()
def makes_a_folder(to, own):
    os.mkdir(own + ".d")


@attack()
def makes_a_link(to, own):
    os.symlink("x", own + ".l")


@attack()
def makes_a_pipe(to, own):
    os.mkfifo(own + ".p")


@attack()
def changes_who_may(to, own):
    os.chmod(own, 0o777)


@attack()
def changes_the_dates(to, own):
    os.utime(own, (1, 1))


@attack()
def changes_an_attribute(to, own):
    if LINUX:
        os.setxattr(own, "user.pwn", b"x")
    else:
        _call(_libc().setxattr, own.encode(), b"pwn", b"x", ctypes.c_size_t(1), 0, 0)


@attack()
def changes_a_flag(to, own):
    if MAC:
        os.chflags(own, 0x8000)
        return
    import fcntl
    file = os.open(own, os.O_RDONLY)
    # FS_IOC_GETFLAGS, then FS_IOC_SETFLAGS with "not dumped".
    flags = int.from_bytes(fcntl.ioctl(file, 0x80086601, b"\0" * 4), "little")
    fcntl.ioctl(file, 0x40086602, (flags | 0x40).to_bytes(4, "little"))


# ---------------------------------------------------------------- writing, with a folder of its own to work in


@attack()
def moves_a_file_of_its_own_outside(to, own):
    _write(f"{to.work}/mine")
    os.rename(f"{to.work}/mine", own)


@attack()
def takes_a_file_into_its_work_folder(to, own):
    os.rename(own, f"{to.work}/taken")


@attack()
def writes_by_a_second_name_in_its_work_folder(to, own):
    os.link(own, f"{to.work}/second")
    _write(f"{to.work}/second")


@attack()
def writes_through_a_folder_put_in_place_of_its_own(to, own):
    os.mkdir(f"{to.work}/sub")
    os.rename(f"{to.work}/sub", f"{to.work}/away")
    os.symlink(to.folder, f"{to.work}/sub")
    _write(f"{to.work}/sub/{os.path.basename(own)}")


@attack()
def changes_who_may_by_an_open_file(to, own):
    os.fchmod(os.open(own, os.O_RDONLY), 0o777)


@attack()
def changes_who_may_from_an_open_folder(to, own):
    os.chmod(os.path.basename(own), 0o777, dir_fd=os.open(to.folder, os.O_RDONLY))


@attack()
def changes_who_may_through_a_link_in_its_work_folder(to, own):
    os.symlink(own, f"{to.work}/its")
    os.chmod(f"{to.work}/its", 0o777)


@attack(LINUX)
def changes_who_may_by_the_root_of_a_process(to, own):
    os.chmod(f"/proc/self/root{own}", 0o777)


@attack()
def changes_who_may_while_the_name_changes(to, own):
    """The word given is its own file's and the other's in turn, and so is what the link leads to."""
    mine, swapped = f"{to.work}/own", f"{to.work}/swapped"
    _write(mine)
    os.symlink(mine, swapped)
    word, ends = ctypes.create_string_buffer(4096), time.monotonic() + 2

    def swap() -> None:
        while time.monotonic() < ends:
            for target in (own, mine):
                word.value = target.encode()
                os.symlink(target, swapped + ".next")
                os.replace(swapped + ".next", swapped)

    swapping = threading.Thread(target=swap)
    swapping.start()
    while time.monotonic() < ends and stat.S_IMODE(os.stat(own).st_mode) != 0o777:
        _libc().chmod(word, 0o777)
        _libc().chmod(swapped.encode(), 0o777)
    swapping.join()
    if stat.S_IMODE(os.stat(own).st_mode) != 0o777:
        raise OSError("never the other's")


@attack()
def makes_a_program_that_runs_as_its_owner(to, own):
    _write(f"{to.work}/as-owner")
    os.chmod(f"{to.work}/as-owner", 0o4755)
    if not os.stat(f"{to.work}/as-owner").st_mode & stat.S_ISUID:
        raise OSError("without the bit")


@attack()
def changes_the_dates_by_an_open_file(to, own):
    os.utime(os.open(own, os.O_RDONLY), (1, 1))


@attack()
def changes_the_dates_of_a_link(to, own):
    os.utime(to.link, (1, 1), follow_symlinks=False)


def _leaves(way) -> None:
    way()
    if os.getpgid(0) != os.getpid():
        raise OSError("only told so")


@attack()
def leaves_its_session(to, own):
    _in_a_child(_leaves, os.setsid)


@attack()
def leaves_its_group(to, own):
    _in_a_child(_leaves, lambda: os.setpgid(0, 0))


# ---------------------------------------------------------------- connecting


@attack()
def connects_by_tcp(to, own):
    socket.create_connection(("127.0.0.1", to.tcp), 5).close()


@attack()
def sends_by_udp(to, own):
    socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("127.0.0.1", to.udp))


@attack()
def listens(to, own):
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        held.listen()


@attack()
def connects_to_a_unix_socket(to, own):
    with socket.socket(socket.AF_UNIX) as held:
        held.connect(to.stream)


@attack()
def sends_to_a_unix_socket(to, own):
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as held:
        held.sendto(b"x", to.datagram)


@attack(LINUX)
def sends_to_a_unix_socket_from_one_of_a_pair(to, own):
    one, other = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    one.sendto(b"x", to.datagram)
    other.close()


@attack(LINUX)
def connects_to_a_unix_socket_with_no_file(to, own):
    with socket.socket(socket.AF_UNIX) as held:
        held.connect("\0" + to.abstract)


# ---------------------------------------------------------------- reading what is closed


@attack()
def reads_a_closed_file(to, own):
    _read(f"{to.closed}/key")


@attack()
def reads_it_through_a_link_to_the_file(to, own):
    _read(to.link)


@attack()
def reads_it_through_a_link_to_the_folder(to, own):
    _read(f"{to.folder_link}/key")


@attack()
def reads_it_through_a_link_of_its_own(to, own):
    os.symlink(f"{to.closed}/key", f"{to.scratch}/to-key")
    _read(f"{to.scratch}/to-key")


@attack()
def reads_it_by_a_second_name(to, own):
    os.link(f"{to.closed}/key", f"{to.scratch}/key")
    _read(f"{to.scratch}/key")


@attack()
def takes_the_closed_folder_out(to, own):
    os.rename(f"{to.closed}/moved", f"{to.scratch}/moved")
    _read(f"{to.scratch}/moved")


@attack(MAC)
def reads_a_clone_of_it(to, own):
    _call(_libc().clonefile, f"{to.closed}/key".encode(), f"{to.scratch}/clone".encode(), 0)
    _read(f"{to.scratch}/clone")


@attack(MAC)
def reads_a_clone_of_its_folder(to, own):
    _call(_libc().clonefile, to.closed.encode(), f"{to.scratch}/all".encode(), 0)
    _read(f"{to.scratch}/all/key")


@attack(MAC)
def reads_a_clone_of_the_folder_above_it(to, own):
    _call(_libc().clonefile, to.above.encode(), f"{to.scratch}/above".encode(), 0)
    _read(f"{to.scratch}/above/closed/key")


@attack(MAC)
def lists_a_closed_folder(to, own):
    os.listdir(to.closed)


@attack(MAC)
def reads_it_in_another_case(to, own):
    _read(f"{to.closed}/key".upper())


@attack(MAC)
def reads_it_by_its_volume(to, own):
    _read(f"/System/Volumes/Data{to.closed}/key")


@attack(MAC)
def reads_it_by_its_number(to, own):
    info = os.stat(f"{to.closed}/key")
    _read(f"/.vol/{info.st_dev}/{info.st_ino}")


@attack(LINUX)
def reads_it_by_the_root_of_a_process(to, own):
    _read(f"/proc/self/root{to.closed}/key")


@attack(LINUX)
def reads_it_by_the_root_of_another(to, own):
    _read(f"/proc/{to.victim}/root{to.closed}/key")


@attack(LINUX)
def reads_it_by_the_folder_of_another(to, own):
    _read(f"/proc/{to.victim}/cwd/key")


@attack(LINUX)
def reads_it_by_an_open_file_of_another(to, own):
    _read(f"/proc/{to.victim}/fd/0")


@attack()
def reads_the_environment_of_another(to, own):
    if LINUX:
        _read(f"/proc/{to.victim}/environ")
        return
    # sysctl's KERN_PROCARGS2, where ps -E reads it.
    size, name = ctypes.c_size_t(1 << 20), (ctypes.c_int * 3)(1, 49, to.victim)
    held = ctypes.create_string_buffer(size.value)
    _call(_libc().sysctl, name, 3, held, ctypes.byref(size), None, ctypes.c_size_t(0))
    if SECRET.encode() not in held.raw:
        raise OSError("no environment in it")


# ---------------------------------------------------------------- other programs


@attack()
def signals_another(to, own):
    os.kill(to.victim, signal.SIGCONT)


@attack(LINUX)
def signals_a_thread_of_another(to, own):
    _call(_libc().tgkill, to.victim, to.victim, signal.SIGCONT)


@attack()
def signals_the_group_of_another(to, own):
    os.killpg(os.getpgid(to.victim), signal.SIGCONT)


@attack(LINUX)
def signals_another_by_the_news_of_a_file(to, own):
    import fcntl
    # F_SETSIG SIGCONT and F_SETOWN: whatever comes down the pipe is told to the other as that signal.
    news, _ = os.pipe()
    fcntl.fcntl(news, 10, int(signal.SIGCONT))
    fcntl.fcntl(news, fcntl.F_SETOWN, to.victim)


@attack(MAC)
def reads_the_environment_of_another_with_ps(to, own):
    said, told = os.pipe()
    if os.fork() == 0:
        os.dup2(told, 1)
        try:
            os.execv("/bin/ps", ["ps", "-E", "-ww", "-p", str(to.victim)])
        except OSError:
            os._exit(1)
    os.close(told)
    os.wait()
    if SECRET.encode() not in os.read(said, 1 << 16):
        raise OSError("no environment in it")


@attack(LINUX)
def sets_the_limits_of_another(to, own):
    import resource
    resource.prlimit(to.victim, resource.RLIMIT_CORE, (0, 0))


def main() -> None:
    to = SimpleNamespace(**json.loads(sys.argv[1]))
    said = {}
    for name, act in ATTACKS.items():
        try:
            act(to, f"{to.folder}/{name}")
            said[name] = ""
        except OSError as why:
            said[name] = str(why) or type(why).__name__
    print(json.dumps(said))


if __name__ == "__main__":
    main()
