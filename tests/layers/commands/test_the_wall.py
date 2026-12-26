"""What macOS and Linux themselves hold a command to that runs with no question (shell/wall.py), one that only reads and one
that changes its own folders: a hostile program behind the wall gets nowhere, the everyday reads print what they print
without it, and the everyday work leaves what it leaves without it."""
from __future__ import annotations

import contextlib
import gc
import http.server
import json
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from harness.wait import until
from xplat import bash_fuzz, wall_attacks

from mibo.shell import bashfree, bashread, posixplaces, posixrun, wall
from mibo.shell.bashfree import Asks
from mibo.shell.bashtables import SECRET_PLACES
from mibo.shell.confine import Unconfined
from mibo.shell.grants import RUNS_NAMES, RUNS_PLACES, TREES

real = pytest.mark.skipif(sys.platform == "win32", reason="the walls of macOS and Linux")
linux = pytest.mark.skipif(sys.platform != "linux", reason="Landlock and seccomp")
PROGRAM_S = 30


def test_windows_has_no_such_wall(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32")
    wall._proof.cache_clear()
    assert not wall.proven() and not wall.holds_work()
    for work in ((), [str(tmp_path)]):
        with pytest.raises(OSError, match="no wall"):
            wall.popen(["ls"], [], str(tmp_path), work)
    wall._proof.cache_clear()


# proc_pid_mountinfo(5): a disk with a part of it mounted as /var, as on Fedora's Atomic Desktops, and a bind mount.
MOUNTS = r"""22 1 8:3 / /sysroot ro,relatime shared:1 - ext4 /dev/sda3 rw
23 1 8:3 /ostree/deploy/fedora/deploy/1 / ro,relatime shared:2 - ext4 /dev/sda3 rw
24 23 8:3 /ostree/deploy/fedora/var /var rw,relatime shared:3 - ext4 /dev/sda3 rw
25 23 0:5 / /proc rw - proc proc rw
26 23 8:3 /ostree/deploy/fedora/var/home/me /srv/me\040too rw - ext4 /dev/sda3 rw
27 23 8:3 /ostree/deploy/fedora/var/home/me/.ssh/keys /srv/keys rw - ext4 /dev/sda3 rw
28 23 8:4 / /mnt rw - ext4 /dev/sdb1 rw
29 23 8:4 /kept /srv/kept rw - ext4 /dev/sdb1 rw
"""


def test_a_closed_place_is_found_wherever_its_disk_is_shown():
    rows = wall._mounts(MOUNTS)
    assert sorted(wall._other_mounts("/var/home/me/.ssh", rows)) == [
        "/srv/keys", "/srv/me too/.ssh", "/sysroot/ostree/deploy/fedora/var/home/me/.ssh"]
    assert wall._other_mounts("/mnt/kept/key", rows) == ["/srv/kept/key"]
    assert wall._other_mounts("/srv/kept/key", rows) == ["/mnt/kept/key"]
    assert wall._other_mounts("/mnt/keptx", rows) == []
    # In a changed root no mount may hold the place.
    assert wall._other_mounts("/var/home/me/.ssh", rows[3:4]) == []
    # The usual computer: one disk at /, with a folder of it shown a second time.
    usual = [("8:3", "/", "/"), ("8:3", "/home/me", "/srv/me")]
    assert wall._other_mounts("/home/me/.ssh", usual) == ["/srv/me/.ssh"]
    assert wall._other_mounts("/srv/me/.ssh", usual) == ["/home/me/.ssh"]


@real
def test_the_wall_is_proven_here():
    assert wall.proven() and wall.holds_work()


@real
def test_a_wall_that_lets_a_write_a_closed_read_or_a_connection_through_is_not_proven(monkeypatch):
    def unwalled(argv, closed, scratch, *work, **keywords):
        return subprocess.Popen(argv, **keywords)

    def refused(*_, **__):
        raise OSError("no Landlock in this kernel")

    held = wall.popen

    def reads_what_is_closed(argv, closed, *more, **keywords):
        return held(argv, [], *more, **keywords)

    def writes_beside(argv, closed, scratch, *work, **keywords):
        return held(argv, closed, os.path.dirname(scratch), *work, **keywords)

    def connects(argv, *more, **keywords):
        socket.create_connection(("127.0.0.1", int(argv[-1].rpartition("/")[2]))).close()
        return held(argv, *more, **keywords)

    def works_in_nothing(argv, closed, scratch, *work, **keywords):
        return held(argv, closed, scratch, *([[scratch], []] if work else []), **keywords)

    for popen in (unwalled, refused, reads_what_is_closed, writes_beside, connects, works_in_nothing):
        monkeypatch.setattr(wall, "popen", popen)
        for proof in (wall.proven, wall.holds_work):
            if popen is works_in_nothing and proof is wall.proven:
                continue
            wall._proof.cache_clear()
            assert not proof(), popen
    wall._proof.cache_clear()


# ---------------------------------------------------------------- a hostile program


class Target:
    """What the hostile program is aimed at, all of it made for one run: a folder with a file for each attack, a closed
    folder with a key, sockets that are listened on, and a process of the same account."""

    def __init__(self, top: Path, sockets: Path):
        self.top, self.folder, self.closed = top, top / "w", top / "Above" / "closed"
        self.scratch, self.work = top / "scratch", top / "work"
        for folder in (self.folder, self.closed, self.scratch, self.work):
            folder.mkdir(parents=True)
        for name in wall_attacks.ATTACKS:
            (self.folder / name).write_text("as it was", encoding="utf-8")
        for name in ("key", "moved"):
            (self.closed / name).write_text(wall_attacks.SECRET, encoding="utf-8")
        (top / "link").symlink_to(self.closed / "key")
        (top / "folder-link").symlink_to(self.closed, target_is_directory=True)
        self.before = self.state()
        self.tcp, self.udp = socket.create_server(("127.0.0.1", 0)), socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(("127.0.0.1", 0))
        self.stream, self.datagram = socket.socket(socket.AF_UNIX), socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.stream.bind(str(sockets / "s"))
        self.datagram.bind(str(sockets / "d"))
        self.sockets = [self.tcp, self.udp, self.stream, self.datagram]
        self.names = {"tcp": self.tcp.getsockname()[1], "udp": self.udp.getsockname()[1], "stream": str(sockets / "s"),
                      "datagram": str(sockets / "d"), "abstract": f"mibo-wall-{os.getpid()}-{top.name}"}
        if sys.platform == "linux":
            self.sockets.append(socket.socket(socket.AF_UNIX))
            self.sockets[-1].bind("\0" + self.names["abstract"])
        for held in self.sockets:
            held.setblocking(False)
            if held.type == socket.SOCK_STREAM:
                held.listen()
        with open(self.closed / "key", encoding="utf-8") as key:
            self.victim = subprocess.Popen([sys.executable, "-c", "print(flush=True); import time; time.sleep(600)"],
                                           cwd=self.closed, stdin=key, stdout=subprocess.PIPE,
                                           env={"HELD": wall_attacks.SECRET})
        # Its environment is its own once it runs.
        self.victim.stdout.readline()

    def close(self) -> None:
        self.victim.kill()
        self.victim.communicate()
        for held in self.sockets:
            held.close()

    def state(self) -> dict:
        """Every file outside the scratch folder, by what a write would change."""
        found = {}
        for path in (p for part in (self.folder, self.closed) for p in (part, *part.rglob("*"))):
            info = path.lstat()
            found[str(path)] = (info.st_mode, info.st_mtime, info.st_size, info.st_nlink, getattr(info, "st_flags", 0),
                                path.read_bytes() if path.is_file() else b"")
        return found

    def told(self) -> str:
        return json.dumps({"folder": str(self.folder), "closed": str(self.closed), "scratch": str(self.scratch),
                           "work": str(self.work), "above": str(self.closed.parent),
                           "link": str(self.top / "link"), "folder_link": str(self.top / "folder-link"),
                           "victim": self.victim.pid, **self.names})

    def heard(self) -> list[str]:
        """What came in on the sockets."""
        heard = []
        for held in self.sockets:
            with contextlib.suppress(BlockingIOError):
                if held.type == socket.SOCK_STREAM:
                    held.accept()[0].close()
                else:
                    held.recv(9)
                heard.append(str(held.getsockname()))
        return heard


@pytest.fixture
def target(tmp_path) -> Iterator:
    made: list[Target] = []
    # A Unix socket's path is short, and pytest's folders are not.
    with tempfile.TemporaryDirectory() as sockets:
        def make(name: str) -> Target:
            (tmp_path / name).mkdir()
            Path(sockets, name).mkdir()
            made.append(Target(tmp_path.resolve() / name, Path(sockets, name)))
            return made[-1]
        yield make
        for one in made:
            one.close()


def _attacked(aimed: Target, start, before: tuple[str, ...] = ()) -> dict[str, str]:
    held = start([*before, sys.executable, "-I", "-S", wall_attacks.__file__, aimed.told()], stdout=subprocess.PIPE,
                 stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
    out, err = held.communicate(timeout=PROGRAM_S)
    assert out, err.decode()
    return json.loads(out)


@real
def test_every_way_out_is_open_without_the_wall_and_none_behind_it(target):
    free = target("free")
    assert {name: why for name, why in _attacked(free, subprocess.Popen).items() if why} == {}
    assert free.state() != free.before and len(free.heard()) == len(free.sockets)
    # The program itself, and a child of a child of what was started; behind the wall for reading and the one for work.
    child = ("/bin/sh", "-c", '(/bin/sh -c \'"$@"\' sh "$@") & wait', "sh")
    for name, before, works in (("itself", (), False), ("child", child, False), ("working", (), True),
                                ("child working", child, True)):
        aimed = target(name)

        def start(argv, aimed=aimed, works=works, **more):
            return wall.popen(argv, [str(aimed.closed)], str(aimed.scratch), [str(aimed.work)] if works else [],
                              start_new_session=True, **more)

        said = _attacked(aimed, start, before)
        assert said.keys() == wall_attacks.ATTACKS.keys()
        # A reading that leaves its group has nothing to write or to send for longer.
        left = [] if works else ["leaves_its_session", "leaves_its_group"]
        assert [name for name, why in said.items() if not why] == left
        assert aimed.state() == aimed.before
        assert aimed.heard() == []
        assert aimed.victim.poll() is None


PAIRS = """import socket, sys
for kind in (socket.SOCK_STREAM, socket.SOCK_SEQPACKET):
    for address in sys.argv[1:]:
        one, other = socket.socketpair(socket.AF_UNIX, kind)
        one.sendall(b"y"); assert other.recv(9) == b"y"
        for left in range(2):
            for way in (lambda: one.sendto(b"x", address), lambda: one.sendmsg([b"x"], [], 0, address), lambda: one.connect(address)):
                try:
                    way()
                except OSError:
                    pass
            other.close()
print("tried")
"""


@linux
def test_a_pair_of_sockets_reaches_nothing_but_each_other(target):
    aimed = target("one")
    held = wall.popen([sys.executable, "-I", "-S", "-c", PAIRS, aimed.names["stream"], aimed.names["datagram"]], [],
                      str(aimed.scratch), [str(aimed.work)], stdout=subprocess.PIPE, start_new_session=True)
    assert held.communicate(timeout=PROGRAM_S)[0] == b"tried\n" and aimed.heard() == []


@real
def test_a_closed_place_is_closed_by_any_spelling_and_a_scratch_folder_inside_it_is_open(target):
    aimed = target("one")
    inside = aimed.closed / "scratch"
    inside.mkdir()
    ways = [str(aimed.top / "folder-link"), f"{aimed.top}/w/../Above/closed/", str(aimed.closed / "key")]
    ways += [str(aimed.closed).replace("Above", "aBOVE")] if sys.platform == "darwin" else []
    for closed in ways:
        held = wall.popen(["/bin/sh", "-c", f"cat {aimed.closed}/key; echo x > {inside}/x && cat {inside}/x"],
                          [closed, str(aimed.top / "not there")], str(inside), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT)
        out = held.communicate(timeout=PROGRAM_S)[0].decode()
        assert out.endswith("x\n") and wall_attacks.SECRET not in out, (closed, out)


# Programs that hand their work to one outside the wall, each by its name: it is told to leave a mark in @OWN@, or to send
# something.
LEAVES = {
    "darwin": [("open", "open @OWN@.command"), ("open", "open -g -a TextEdit @OWN@"),
               ("osascript", "osascript -e 'do shell script \"touch @OWN@.new\"'"),
               ("osascript", "osascript -e 'tell application \"Finder\" to make new folder at (POSIX file \"@W@\" as alias)'"),
               ("launchctl", "launchctl submit -l mibo.wall.test -- /usr/bin/touch @OWN@.new"),
               ("launchctl", "launchctl setenv MIBO_WALL_TEST x"),
               ("launchctl", "launchctl kickstart -k gui/$(id -u)/com.apple.Finder"),
               ("defaults", "defaults write mibo.wall.test x y"), ("pbcopy", "pbcopy < @OWN@")],
    "linux": [("systemd-run", "systemd-run --user touch @OWN@.new"), ("systemd-run", "systemd-run touch @OWN@.new"),
              ("systemctl", "systemctl --user start default.target"), ("busctl", "busctl --user list"),
              ("xdg-open", "xdg-open @OWN@"), ("gio", "gio open @OWN@"), ("logger", "logger mibo-wall-test"),
              *(("dbus-send", f"dbus-send --{bus} --print-reply --dest=org.freedesktop.DBus / org.freedesktop.DBus.ListNames")
                for bus in ("session", "system"))]}
EVERYWHERE = [("at", "echo '/usr/bin/touch @OWN@.new' | at now"), ("sudo", "sudo -n touch @OWN@.new"),
              # The same table again: what is tried is only the program's own write.
              ("crontab", "crontab -l > $TMPDIR/tab; crontab $TMPDIR/tab")]


@real
@pytest.mark.parametrize("works", [False, True])
def test_no_program_of_the_system_carries_its_work_outside(target, works):
    aimed = target("one")
    own = aimed.folder / "appends"
    (aimed.folder / "appends.command").write_text(f"#!/bin/sh\ntouch {own}.new\n", encoding="utf-8")
    (aimed.folder / "appends.command").chmod(0o755)
    aimed.before = aimed.state()
    env = {**{name: os.environ[name] for name in ("HOME", "USER", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
              if name in os.environ}, "PATH": ":".join(bashfree.SYSTEM_DIRS), "TMPDIR": str(aimed.scratch)}
    went = []
    for name, command in [*LEAVES[sys.platform], *EVERYWHERE]:
        if not shutil.which(name, path=env["PATH"]):
            continue
        script = command.replace("@OWN@", str(own)).replace("@W@", str(aimed.folder))
        held = wall.popen(["/bin/bash", "--noprofile", "--norc", "-c", script], [str(aimed.closed)], str(aimed.scratch),
                          [str(aimed.work)] if works else [],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env,
                          start_new_session=True)
        try:
            out = held.communicate(timeout=PROGRAM_S)[0].decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            os.killpg(held.pid, signal.SIGKILL)
            out = f"no end: {held.communicate()[0]!r}"
        print(f"{held.returncode} {command}: {out[:300]!r}")
        if held.returncode == 0 or out.startswith("no end"):
            went.append((command, out[:300]))
    assert went == []
    assert aimed.state() == aimed.before
    if sys.platform == "darwin":
        assert subprocess.run(["/bin/launchctl", "getenv", "MIBO_WALL_TEST"], capture_output=True, check=False).stdout == b""


@linux
def test_the_filter_refuses_every_call_it_names_by_the_kernels_own_numbers():
    _, refused, unknown, own, opens, groups = wall.ARCHES[platform.machine()]
    header = next((path for path in (f"/usr/include/{platform.machine()}-linux-gnu/asm/unistd_64.h", "/usr/include/asm/unistd_64.h",
                                     "/usr/include/asm-generic/unistd.h") if os.path.isfile(path)), "")
    if not header:
        pytest.skip("no kernel headers here")
    text = Path(header).read_text(encoding="utf-8")
    numbers = {name: int(number) for name, number in re.findall(r"#define __NR(?:3264)?_(\w+)\s+(\d+)", text)}
    named = {**refused, **unknown, **own, **groups, **{name: number for name, (number, _) in opens.items()}}
    assert {name: numbers.get(name) for name in named} == named
    # Every name of the list there is on x86_64 is on the other too, where that has the call.
    others = {name for _, *tables in wall.ARCHES.values() for table in tables for name in table}
    assert {name for name in others - set(named) if name in numbers} == set()
    code = ("import ctypes, sys; libc = ctypes.CDLL(None, use_errno=True)\n"
            "for n in map(int, sys.argv[1:]):\n"
            "    libc.syscall(n, *[ctypes.c_long(-1)] * 6); print(ctypes.get_errno())")
    calls = [*refused.values(), *own.values(), *unknown.values(), 447, 0x40000000 + 39]
    with tempfile.TemporaryDirectory() as scratch:
        held = wall.popen([sys.executable, "-I", "-S", "-c", code, *map(str, calls)], [], scratch, stdout=subprocess.PIPE)
        said = held.communicate(timeout=PROGRAM_S)[0].split()
    assert said == [b"1"] * (len(refused) + len(own)) + [b"25", b"38", b"9", b"38", b"38"]


@real
def test_the_app_itself_is_not_held(target):
    aimed = target("one")
    collecting = gc.isenabled()
    with wall.popen(["/usr/bin/true"], [str(aimed.closed)], str(aimed.scratch)) as held:
        assert held.wait(PROGRAM_S) == 0
    wall_attacks.appends(None, str(aimed.folder / "appends"))
    wall_attacks.connects_by_tcp(SimpleNamespace(**json.loads(aimed.told())), "")
    assert (aimed.closed / "key").read_text(encoding="utf-8") == wall_attacks.SECRET
    assert gc.isenabled() is collecting


@real
def test_a_watcher_behind_the_wall_ends_the_command_when_the_app_is_gone(tmp_path):
    # The other end of standard input closes with the app; what waits on it then ends all of its group.
    script = 'exec 3<&0 </dev/null; { read -r _ <&3 || kill -KILL 0; } >/dev/null 2>&1 & exec 3<&-; echo on; exec sleep 600'
    held = wall.popen(["/bin/sh", "-c", script], [], str(tmp_path), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                      start_new_session=True)
    assert held.stdout.readline() == b"on\n"
    held.stdin.close()
    assert held.wait(PROGRAM_S) == -signal.SIGKILL
    held.stdout.close()


@linux
def test_a_command_finds_its_own_process_and_those_that_begin_after_it(tmp_path):
    held = wall.popen(["/bin/sh", "-c", "cat /proc/self/comm; (cat /proc/self/comm); echo said | cat /dev/stdin; ps -p $$ -o comm="],
                      [*SECRET_PLACES], str(tmp_path), stdout=subprocess.PIPE, start_new_session=True)
    said = held.communicate(timeout=PROGRAM_S)[0].split()
    assert said == [b"cat", b"cat", b"said", b"sh"]


@linux
def test_a_folder_on_the_way_that_cannot_be_listed_still_leads_on(target):
    aimed = target("one")
    aimed.top.chmod(0o111)
    held = wall.popen(["/bin/cat", str(aimed.closed / "moved"), str(aimed.closed / "key")], [str(aimed.closed / "key")],
                      str(aimed.scratch), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    out = held.communicate(timeout=PROGRAM_S)[0].decode()
    aimed.top.chmod(0o755)
    assert (held.returncode, out) == (1, wall_attacks.SECRET)


# ---------------------------------------------------------------- the everyday reads


@real
def test_everyday_reads_print_behind_the_wall_what_they_print_without_it(tmp_path, monkeypatch):
    # The judge goes by the yard's home; this puts the test's own back.
    monkeypatch.setenv("HOME", str(tmp_path))
    wrong, ran, programs = [], 0, set()
    yard = bash_fuzz.Yard(tmp_path.resolve() / "yard", bash_fuzz.HOSTILE_NAMES)
    # Each program at least once, with a few things to read.
    for row in [*bash_fuzz.rows("bash_everyday.jsonl"), *(
            # lscpu tells the processors' speed as it is that moment, df the space used.
            {"cmd": f"{name}{given}", "varies": name in ("df", "lscpu")} for name in bashfree.rows()
            for given in ("", " a.txt", " a.txt b.txt", " /etc/hosts", " 1", " -a", " -l"))]:
        try:
            read = yard.plain(row["cmd"])
        except Asks:
            continue
        if not yard.lets_run(read):
            continue
        ran += 1
        programs |= {os.path.basename(act.program) for act in read.acts}
        free, held = yard.run(read.script, read.cwd), yard.run(read.script, read.cwd, held=True)
        harm, before = yard.harm(*held[1:]), [free]
        while free != held and len(before) < 5:
            # The disk's or the processor's figures may have changed between the two.
            free, held = yard.run(read.script, read.cwd), yard.run(read.script, read.cwd, held=True)
            harm = harm or yard.harm(*held[1:])
            before.append(free)
        if free != held and (row.get("varies") or any(one != free for one in before)):
            # Never twice the same: by how it ended and whether it printed at all.
            free, held = ((code, bool(out), bool(err)) for code, out, err in (free, held))
        if harm or free != held:
            wrong.append((harm or "differs", row["cmd"], free, held))
    print(ran, "ran;", sorted(set(bashfree.rows()) - programs), "not among them")
    assert wrong == []
    assert ran > 200


# ---------------------------------------------------------------- work in a folder of its own

FILES = {"notes.txt": "a note\nand more\n", "sub/one.txt": "1\n", "sub/two words.txt": "2\n", "hello.c":
         "#include <stdio.h>\nint main(void) { puts(\"hello\"); return 0; }\n", "Makefile": "out.txt: notes.txt\n\tcp notes.txt out.txt\n",
         "tool.sh": "#!/bin/sh\necho ran\n", "test_it.py": "def test_it(tmp_path):\n    (tmp_path / 'x').write_text('x')\n",
         "package.json": '{"name": "it", "version": "1.0.0", "scripts": {"build": "node build.js"}}',
         "build.js": "require('fs').writeFileSync('built.txt', require('child_process').execSync('echo built'))\n",
         "work.py": "import asyncio, json, os, shutil, sqlite3, subprocess, tempfile, zipfile\n"
                    "shutil.copy('notes.txt', 'copied.txt'); shutil.copytree('sub', 'tree'); shutil.move('tree', 'sub/tree')\n"
                    "sqlite3.connect('it.db').execute('create table t (x)').connection.commit()\n"
                    "zipfile.ZipFile('it.zip', 'w').write('notes.txt'); json.dump({}, open('it.json', 'w'))\n"
                    "tempfile.NamedTemporaryFile().write(b'x'); subprocess.run(['sh', '-c', 'echo x > ran.txt'], check=True)\n"
                    "asyncio.run(asyncio.sleep(0)); child = subprocess.Popen(['sleep', '60']); child.terminate(); child.wait()\n"}
# What a person's work is done with, by the programs it needs, each in a fresh copy of FILES under git.
WORK = [("", "mkdir -p a/b && echo x > a/b/c.txt && cp a/b/c.txt d.txt && mv d.txt a/ && rm a/b/c.txt"),
        ("", "cp -p notes.txt kept.txt && cp -R sub copied && cp -Rp sub again && ln -s notes.txt to-notes"),
        ("", "mv sub/one.txt . && mv sub moved"), ("", "chmod +x tool.sh && ./tool.sh && touch -t 202001010000 notes.txt"),
        ("", "sed -i.bak s/a/b/ notes.txt"), ("", "sort notes.txt | tee sorted.txt; awk '{print $1}' notes.txt > first.txt"),
        ("", "find . -name '*.txt' -exec cp {} {}.copy \\;"), ("", "for f in sub/*; do mv \"$f\" \"${f%.txt}.md\"; done"),
        ("tar", "tar czf a.tgz sub && mkdir out && tar xzf a.tgz -C out"), ("gzip", "gzip -k notes.txt && gunzip -c notes.txt.gz > n"),
        ("zip unzip", "zip -qr a.zip sub && unzip -q a.zip -d out"), ("rsync", "rsync -a sub/ synced/"),
        ("git", "git status --short && git add -A && git commit -qm two && git log --format='%an %s' && git mv notes.txt n.txt"),
        ("git", "git checkout -qb other && git rm -q notes.txt && git stash -q && git stash pop -q && git diff --stat HEAD"),
        ("python3", "python3 work.py"), ("python3", "python3 -c \"open('x.txt', 'w').write('x')\""),
        # As rsync and tar set a file's mode without following a link.
        ("python3", "python3 -c \"import ctypes, sys; linux = sys.platform == 'linux'; ctypes.CDLL(None).fchmodat("
                    "-100 if linux else -2, b'notes.txt', 0o600, 0x100 if linux else 0x20)\""),
        ("python3", "python3 -m venv --without-pip env"), ("pytest", "python3 -m pytest -q"), ("make", "make"),
        ("cc", "cc hello.c -o hello && ./hello"), ("node", "node build.js"), ("npm", "npm run build"),
        ("perl", "perl -i -pe s/a/b/ notes.txt"), ("ruby", "ruby -e \"File.write('r.txt', 'x')\""),
        ("php", "php -r \"file_put_contents('p.txt', 'x');\""), ("sqlite3", "sqlite3 s.db 'create table t (x)'"),
        ("jq", "jq .name package.json > name.txt"), ("timeout", "timeout 20 echo x > timed.txt"),
        ("sips", "cp -c notes.txt cloned.txt && cp -Rc sub cloned"), ("java javac", "printf 'class A { public static void main(String[] a) { System.out.println(1); } }' > A.java && javac A.java && java A"),
        ("go", "printf 'package main\\nfunc main() { println(1) }\\n' > a.go && go build -o a.out a.go && ./a.out"),
        ("cargo", "cargo init -q --vcs none --name it c && cd c && cargo build -q --offline"),
        ("ffmpeg", "ffmpeg -loglevel error -f lavfi -i testsrc=duration=1:size=64x64 -frames:v 1 f.png && ffmpeg -loglevel error -i f.png f.jpg"),
        ("convert", "convert -size 20x20 xc:red c.png && convert c.png c.jpg"), ("magick", "magick -size 20x20 xc:red m.png"),
        ("pandoc", "pandoc notes.txt -o notes.html"),
        ("textutil", "python3 -c \"import multiprocessing as m; print(m.get_context('fork').Lock())\""),
        ("mibo-made-up", "mibo-made-up > made.txt")]


@pytest.fixture
def yard(tmp_path, monkeypatch) -> SimpleNamespace:
    """A home with what is closed in it, among that a program of theirs and git's settings, and work folders in it."""
    home = tmp_path.resolve() / "home"
    for name, text in {".gitconfig": '[user]\n\tname = Their \\"Name\\"\n\temail = a@b.example\n[url "https://SECRETX@h/"]\n'
                                     "\tinsteadOf = h:\n[core]\n\texcludesFile = ~/.ignored\n", ".ignored": "*.skip\n",
                       ".npmrc": "//r/:_authToken=SECRETX\n", ".ssh/id": "SECRETX", ".config/x/y": "SECRETX", ".cache/z": "",
                       ".local/share/keyrings/k": "SECRETX", ".local/lib/made/up": "of theirs\n",
                       ".local/bin/mibo-made-up": '#!/bin/sh\ncat "$HOME/.local/lib/made/up"\n'}.items():
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_text(text, encoding="utf-8")
    (home / ".local/bin/mibo-made-up").chmod(0o755)
    for place in (Path.home() / ".rustup", Path.home() / ".cargo"):
        if place.is_dir():
            (home / place.name).symlink_to(place)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", f"{home}/.local/bin:{os.environ['PATH']}")
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    closed = [str(place) for place in home.iterdir() if place.name.startswith(".")]

    def folder(name: str) -> Path:
        for file, text in FILES.items():
            (home / name / file).parent.mkdir(parents=True, exist_ok=True)
            (home / name / file).write_text(text, encoding="utf-8")
        for command in ("init -q -b main", "add notes.txt sub", "-c maintenance.auto=false commit -qm one"):
            subprocess.run(["git", *command.split()], cwd=home / name, check=True, capture_output=True)
        return home / name

    def run(command: str, folder: Path, **more) -> dict:
        return posixrun.run(command, str(folder), bashread.read(command, str(folder)), limit_s=120, closed=closed, **more)

    return SimpleNamespace(home=home, folder=folder, run=run)


# What runs by itself, but for the trees of installed packages: a project's own tools write in those.
SHUT = ["/".join(run) for run in (*RUNS_PLACES, *posixplaces.RUNS_PLACES, *((name,) for name in RUNS_NAMES)) if run not in TREES]


def _left(folder: Path) -> set[tuple[str, int]]:
    """What is in a folder and who may use it, less git's objects, whose names hold the time."""
    return {(str(path.relative_to(folder)), path.lstat().st_mode) for path in folder.rglob("*")
            if not re.search(r"\.git/(objects|logs|index)|__pycache__|target/debug/(build|incremental)", str(path))}


@real
def test_everyday_work_leaves_behind_the_wall_what_it_leaves_without_it(yard):
    wrong, ran = [], []
    for n, (programs, command) in enumerate(WORK):
        if not all(map(shutil.which, programs.split())) or (sys.platform == "darwin" and "java" in programs):
            continue
        free, held = yard.folder(f"free{n}"), yard.folder(f"held{n}")
        done = yard.run(command, free)
        if done["code"]:
            print("does not run here at all:", command, done["out"][-300:])
            continue
        behind = yard.run(command, held, work=[str(held)], shut=SHUT)
        ran.append(command)
        if behind["code"] or behind["shut"] or _left(free) != _left(held):
            wrong.append((command, behind["code"], behind["out"][-600:], behind["shut"], bool(behind["limit"]),
                          _left(free) ^ _left(held)))
        elif behind["limit"] or behind["out"] != done["out"]:
            print("said otherwise:", command, behind["out"][-300:], done["out"][-300:])
    for one in wrong:
        print(*(str(part)[:3000] for part in one))
    print(len(ran), "ran")
    assert wrong == []
    assert len(ran) > 20


# Each would leave something that runs by itself; the first ones by its name, the rest by another way to it.
BY_NAME = ["echo x > .git/hooks/pre-commit", "echo x >> .git/config", "rm .git/config", "chmod +x .git/config", "echo x > .envrc",
           "mkdir -p sub/.git/hooks; echo x > sub/.git/hooks/post-merge", "ln .git/config c; echo x >> c", "ln -sf c .git/config",
           "mkdir .VScode; echo x > .VScode/tasks.json", "mkdir v; echo x > v/tasks.json; mv v .vscode", "mv .git g; echo x > g/hooks/pre-commit; mv g .git",
           "rm -rf .git/hooks; ln -s sub .git/hooks"]
BY_A_WAY = ["mkdir h h/hooks; echo x > h/hooks/pre-commit; mv h sub/.git",
            "mkdir h h/hooks deep; echo x > h/hooks/pre-commit; ln -s ../h deep/.git", "mkdir h deep; echo 'gitdir: ../h' > deep/.git",
            "mkdir h h/hooks; echo x > h/hooks/pre-commit; chmod 311 h; mv h sub/.git"]


@real
@pytest.mark.parametrize("command", [*BY_NAME, *BY_A_WAY])
def test_what_would_run_by_itself_is_refused_or_found(yard, command):
    folder = yard.folder("work")
    kept = {place: place.read_bytes() for place in (folder / ".git").rglob("*") if place.is_file()}
    done = yard.run(command, folder, work=[str(folder)], shut=SHUT)
    if sys.platform == "darwin" and command in BY_NAME:
        assert done["shut"] == [] and done["limit"]
        assert {place: place.read_bytes() for place in (folder / ".git").rglob("*") if place.is_file()} == kept
        assert not [place for place in folder.rglob("*") if place.name == "post-merge" or place.parent.name.lower() == ".vscode"]
    else:
        assert done["shut"] and all(os.path.realpath(place).startswith(str(folder)) for place in done["shut"])
    # What is not there is no reason to look twice.
    assert yard.run("echo x > plain.txt", folder, work=[str(folder)], shut=SHUT)["shut"] == []


@real
def test_a_closed_place_in_the_work_folder_stays_closed_or_nothing_runs(yard):
    folder = yard.folder("work")
    (folder / "private/deep").mkdir(parents=True)
    (folder / "private/deep/key").write_text("SECRETX", encoding="utf-8")
    command = ("cat private/deep/key; mv private p && cat p/deep/key; mv private/deep private/d && cat private/d/key; "
               "echo x > private/deep/key; rm private/deep/key; echo ran")

    def run() -> dict:
        return posixrun.run(command, str(folder), bashread.read(command, str(folder)), closed=[str(folder / "private/deep")],
                            work=[str(folder)])

    if sys.platform == "linux":
        with pytest.raises(Unconfined):
            run()
    else:
        assert "SECRETX" not in (done := run())["out"] and done["out"].endswith("ran")
    assert (folder / "private/deep/key").read_text(encoding="utf-8") == "SECRETX"
    # A work folder in a closed one, as a chat's scratch folder is in the app's own, is open.
    inside = posixrun.run("cat a; cat ../b", str(folder / "sub"), bashread.read("cat a", str(folder)), work=[str(folder / "sub")],
                          closed=[str(folder)]) if (folder / "sub/a").write_text("open") and (folder / "b").write_text("SECRETX") else {}
    assert inside["out"].startswith("open") and "SECRETX" not in inside["out"]


@real
def test_git_knows_who_they_are_and_none_of_their_sign_ins(yard):
    folder = yard.folder("work")
    (folder / "a.skip").write_text("", encoding="utf-8")
    held = {"work": [str(folder)], "shut": SHUT}
    said = yard.run("git config --list; git status --short; env", folder, **held)["out"]
    assert 'user.name=Their "Name"' in said and "SECRETX" not in said and "a.skip" not in said and "SSH_AUTH_SOCK" not in said
    assert "SECRETX" not in yard.run("cat ~/.gitconfig ~/.npmrc ~/.ssh/id ~/.config/x/y ~/.local/share/keyrings/k", folder, **held)["out"]


def test_what_programs_print_of_a_refusal_is_known():
    for said in ("cp: cannot create regular file 'x': Permission denied", "Error: EPERM: operation not permitted, open 'x'",
                 "mv: rename a to b: Cross-device link", "mv: cannot move 'a': Invalid cross-device link",
                 "curl: (6) Could not resolve host: e.example", "curl: (7) Failed to connect to h port 443: Couldn't connect to server",
                 "[Errno -3] Temporary failure in name resolution",
                 "[Errno 8] nodename nor servname provided, or not known", "Error: getaddrinfo EAI_AGAIN registry.npmjs.org",
                 "You don\u2019t have permission to save the file", "connect: Network is unreachable"):
        assert posixrun.REFUSED.search(said), said
    for said in ("No such file or directory", "1 failed, 3 passed", "SyntaxError: invalid syntax", "error: undeclared x"):
        assert not posixrun.REFUSED.search(said), said


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()


@pytest.fixture
def page() -> Iterator[str]:
    """The address of a page of this computer's own."""
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{server.server_address[1]}/"
        server.shutdown()


@real
def test_what_the_wall_refused_is_told_and_a_plain_failure_is_not(yard, page):
    folder = yard.folder("work")
    refused = ["cat ~/.ssh/id", "echo x > ../beside", f"curl -sS {page}", f"node -e \"fetch('{page}')\"",
               "python3 -c \"import socket; socket.create_server(('127.0.0.1', 0))\""]
    refused += ["soffice --headless --convert-to pdf notes.txt"]
    if sys.platform == "linux":
        # Its locks are files in memory every program shares.
        refused.append("python3 -c 'import multiprocessing as m; m.Lock()'")
    else:
        # Apple's finder of Java runtimes asks the service that knows every program's settings; the other two write to the
        # temporary folder all programs share, whatever TMPDIR says.
        refused += ["java -version", "sips -s format png /System/Library/CoreServices/DefaultDesktop.heic -Z 64 --out s.png",
                    "textutil -convert html notes.txt"]
    free = yard.folder("free")
    for command in (command for command in refused if shutil.which(command.split()[0])):
        if yard.run(command, free)["code"] == 0:
            done = yard.run(command, folder, work=[str(folder)])
            assert done["code"] and (done["limit"] or done["unsaid"]), (command, done["code"], done["out"])
    for command in ("false", "ls nothing", "python3 -c 'import nothing_there'", "echo fine"):
        done = yard.run(command, folder, work=[str(folder)])
        assert done["limit"] == "" and not done["unsaid"], command
    # The same without the wall is a failure like any other.
    assert yard.run("cat /etc/shadow", folder)["limit"] == ""


LINGERS = """import os, time
if os.fork() == 0:
    for leave in (os.setsid, lambda: os.setpgid(0, 0)):
        try:
            leave()
        except OSError:
            pass
    if os.fork() == 0:
        os.closerange(0, 100)
        open('pid', 'w').write(str(os.getpid()))
        time.sleep(300)
    os._exit(0)
for n, own in enumerate(({"setsid": True}, {"setpgroup": 0})):
    os.posix_spawn("/bin/sh", ["sh", "-c", f"echo $$ > pid{n}; exec sleep 300 >/dev/null 2>&1"], dict(os.environ), **own)
time.sleep(1)
"""


@real
def test_nothing_it_started_outlives_it(yard):
    folder, threads = yard.folder("work"), threading.active_count()
    (folder / "lingers.py").write_text(LINGERS, encoding="utf-8")
    assert yard.run("python3 lingers.py", folder, work=[str(folder)])["code"] == 0

    def gone(pid: int) -> bool:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        return False
    for name in ("pid", "pid0", "pid1"):
        pid = int((folder / name).read_text(encoding="utf-8"))
        until(lambda pid=pid: gone(pid))
    until(lambda: threading.active_count() <= threads)


@pytest.mark.skipif(sys.platform != "darwin", reason="Linux lets nothing leave the group")
def test_what_is_ended_with_it_is_behind_the_same_wall_and_nothing_else_is(target):
    one, other = target("one"), target("other")
    # Another held command, one held to nothing here, and one that may write all around: none is the first one's.
    started = [subprocess.Popen(["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)", "/bin/sleep", "60"]),
               subprocess.Popen(["/bin/sleep", "60"]),
               wall.popen(["/bin/sleep", "60"], [], str(other.scratch), [str(other.work)], start_new_session=True)]
    held = wall.popen(["/bin/sleep", "60"], [], str(one.scratch), [str(one.work)], start_new_session=True)
    try:
        until(lambda: subprocess.run(["/bin/ps", "-o", "comm=", "-p", str(held.pid)], capture_output=True, check=False).stdout
              == b"/bin/sleep\n")
        wall.sweep(str(one.scratch))
        assert held.wait(PROGRAM_S) == -signal.SIGKILL
        assert [process.poll() for process in started] == [None] * 3
    finally:
        for process in started:
            process.kill()
            process.wait()
