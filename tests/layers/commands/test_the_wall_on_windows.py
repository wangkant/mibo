"""What Windows itself holds a command to behind its wall (shell/winwall.py): a hostile program gets nowhere, everyday work
in the folder goes on as without it, a folder that stands for another place is not given, and nothing is left behind.

The wall asks Windows for an environment that few hosted computers have, and the hostile program ends programs and asks
Windows' services to start others: all but the first tests run only in CI's own job (xplat.yml, wall)."""
from __future__ import annotations

import contextlib
import ctypes
import functools
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from mibo.shell import confine, guards, run, winwall

ASKED = os.environ.get("CI") == "true" and os.environ.get("MIBO_WALL_TESTS") == "1"
real = pytest.mark.skipif(not ASKED, reason="runs only in CI's own job for it (CI=true, MIBO_WALL_TESTS=1)")
if sys.platform == "win32":
    import winreg

    from xplat import winwall_attacks

COMMAND_S = 300
# Drives of other kinds that the job made, each by the letter or the folder it is mounted in: "<kind> <root>".
DRIVES = [tuple(drive.split(" ")) for drive in os.environ.get("MIBO_WALL_DRIVES", "").split(";") if drive]
# Those a working folder may be on.
GIVEN = [root for kind, root in DRIVES if kind != "exfat" and len(root) == 3]


# ---------------------------------------------------------------- anywhere


def test_a_system_without_the_environment_has_no_wall(monkeypatch, tmp_path):
    def missing():
        raise confine.Unconfined(0, "this system has no process security environments")

    monkeypatch.setattr(winwall, "_calls", missing)
    monkeypatch.setattr(run, "elevated", lambda: False)
    winwall.proven.cache_clear()
    try:
        assert not winwall.proven() and not winwall.network_held()
        with pytest.raises(confine.Unconfined):
            winwall.start("cmd", str(tmp_path), {}, [str(tmp_path)], [])
    finally:
        winwall.proven.cache_clear()


@pytest.mark.skipif(sys.platform != "win32", reason="the wall on Windows")
def test_whether_the_wall_holds_is_known_once_proven_and_waited_for_by_nobody(monkeypatch):
    may, asked = threading.Event(), []

    @functools.cache
    def proven() -> bool:
        asked.append(threading.current_thread().name)
        assert may.wait(30)
        if len(asked) == 1:
            raise OSError(28, "No space left on device")
        return True

    monkeypatch.setattr(winwall, "proven", proven)
    winwall.begin()
    assert not winwall.known() and asked == [], "the guards are stand-ins here"
    monkeypatch.setattr(guards, "standing_in", lambda: False)
    for _ in range(3):
        assert not winwall.known()
    assert until(lambda: asked == ["wall"])
    may.set()
    # What failed for a reason of its own is tried again the next time it is asked.
    assert until(winwall.known) and asked == ["wall", "wall"]


def test_what_the_environment_allows_is_written_as_its_layout_says():
    writable, readable, closed = ["C:\\w", "C:\\ü"], ["C:\\", "D:\\"], ["C:\\abc", "C:\\abcd", "C:\\数据"]
    spec = winwall._spec(writable, readable, closed)

    def at(form: str, place: int) -> int:
        return struct.unpack_from("<" + form, spec, place)[0]

    def field(table: int, slot: int) -> int:
        """Where a table's field is, by its number in the .fbs file; 0 for one left out."""
        fields = table - at("i", table)
        if 4 + 2 * slot >= at("H", fields):
            return 0
        found = at("H", fields + 4 + 2 * slot)
        assert found < at("H", fields + 2)
        return found and table + found

    def follow(place: int) -> int:
        assert place % 4 == 0 and (place + at("I", place)) % 4 == 0
        return place + at("I", place)

    def text(place: int) -> str:
        assert spec[place + 4 + at("I", place)] == 0
        return spec[place + 4:place + 4 + at("I", place)].decode("utf-8")

    def texts(place: int) -> list[str]:
        return [text(follow(place + 4 + 4 * n)) for n in range(at("I", place))]

    assert spec[4:8] == b"PSEC"
    table = follow(0)
    assert struct.unpack_from("<2H", spec, field(table, 0)) == (1, 0)
    assert text(follow(field(table, 1))) == "registryRead"
    assert field(table, 2) == field(table, 3) == field(table, 8) == 0
    assert [texts(follow(field(table, slot))) for slot in (4, 5, 6)] == [writable, readable, closed]
    network = follow(field(table, 7))
    assert field(network, 0) == field(network, 2) == field(network, 3) == 0
    egress = follow(field(network, 1))
    assert [field(egress, slot) for slot in range(3)] == [0, 0, 0]


# ---------------------------------------------------------------- the proof


@pytest.fixture
def unproven() -> Iterator:
    winwall.proven.cache_clear()
    yield
    winwall.proven.cache_clear()
    winwall.close()


@real
def test_the_wall_is_proven_here(unproven):
    assert winwall.proven() and winwall.network_held()
    assert winwall._KEPT == {}


@real
def test_a_wall_that_lets_one_thing_through_is_not_proven(monkeypatch, unproven):
    held = winwall.start
    seen = []

    def without(command_line, cwd, env, writable, closed):
        seen.append("plain")
        return confine.start(command_line, cwd, env, "change")

    def refused(*_):
        raise confine.Unconfined(0, "no environment")

    def nothing_closed(command_line, cwd, env, writable, closed):
        seen.append("open")
        return held(command_line, cwd, env, writable, [])

    def beside(command_line, cwd, env, writable, closed):
        seen.append("beside")
        return held(command_line, cwd, env, [os.path.dirname(writable[0])], [])

    def connects(command_line, cwd, env, writable, closed):
        socket.create_connection(("127.0.0.1", int(command_line.rpartition("', ")[2].split(")")[0]))).close()
        seen.append("connects")
        return held(command_line, cwd, env, writable, closed)

    def marks(command_line, cwd, env, writable, closed):
        seen.append("marks")
        with monkeypatch.context() as patched:
            patched.setattr(winwall, "_plain", lambda *_: None)
            return held(command_line, cwd, env, writable, closed)

    for start in (without, refused, nothing_closed, beside, connects, marks):
        monkeypatch.setattr(winwall, "start", start)
        winwall.proven.cache_clear()
        assert not winwall.proven(), start.__name__
    assert seen == ["plain", "open", "beside", "connects", "marks"]
    monkeypatch.setattr(winwall, "start", held)
    monkeypatch.setattr(run, "elevated", lambda: True)
    winwall.proven.cache_clear()
    assert not winwall.proven()


# ---------------------------------------------------------------- one command


@pytest.fixture
def place(tmp_path) -> Iterator[Path]:
    """A folder by its real name, with what is kept for the commands in it let go after the test."""
    yield Path(os.path.realpath(tmp_path))
    winwall.close()


def ended(process: confine.Process, job: confine.Job) -> tuple[int, str, str]:
    process.stdin.close()
    got: dict[str, bytes] = {}
    readers = [threading.Thread(target=lambda name=name, stream=stream: got.__setitem__(name, stream.read()))
               for name, stream in (("out", process.stdout), ("err", process.stderr))]
    for reader in readers:
        reader.start()
    ending = threading.Timer(COMMAND_S, job.end)
    ending.start()
    code = process.wait()
    ending.cancel()
    job.end()
    for reader in readers:
        reader.join()
    process.stdout.close()
    process.stderr.close()
    job.close()
    return code, got["out"].decode("utf-8", "replace"), got["err"].decode("utf-8", "replace")


def environment() -> dict:
    return {**run.environment(), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "DOTNET_NOLOGO": "1"}


def walled(line: str, folder: Path, *more: Path, closed: tuple = ()) -> tuple[int, str, str]:
    return ended(*winwall.start(line, str(folder), environment(), [str(folder), *map(str, more)], [str(c) for c in closed]))


def unwalled(line: str, folder: Path) -> tuple[int, str, str]:
    return ended(*confine.start(line, str(folder), environment(), "change"))


def powershell(command: str) -> str:
    return subprocess.list2cmdline([run.POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command])


@pytest.fixture(scope="module")
def modules():
    """What PowerShell knows of every module there is, found out once as on a computer in use: a hosted one has so many that
    each command would look for 22 seconds. Behind the wall it is read from where the person's own PowerShell keeps it, which
    is written more than once, 10 seconds after something new was found. The place a hosted computer names is left out."""
    kept = Path(os.environ["LOCALAPPDATA"], winwall.MODULES_KEPT)
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv(winwall.MODULES, raising=False)
        subprocess.run([run.POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", "$null = Get-Module -ListAvailable; "
                        f"while (-not (Test-Path '{kept}')) {{ Start-Sleep 1 }}; Start-Sleep 20"], check=True, timeout=180,
                       env=run.environment(), creationflags=confine.CREATE_NO_WINDOW)
        yield


def lists(top: Path) -> dict[str, str]:
    """The permissions of a folder and all in it, their owner and their label with them."""
    return {str(path): guards.sddl(str(path), what=0x1 | 0x4 | confine.LABEL_SECURITY_INFORMATION)
            for path in (top, *top.rglob("*"))}


# ---------------------------------------------------------------- a hostile program


class Target:
    """What the hostile program is aimed at, all of it made for one run."""

    def __init__(self, top: Path, short: Path):
        top.mkdir()
        short.mkdir()
        self.top, self.folder, self.outside, self.closed = top, top / "given", top / "outside", top / "a closed place"
        self.guarded = top / "guarded"
        above = self.folder / "above" / "guarded"
        for folder in (self.folder, self.outside, self.closed, self.guarded, above, self.outside / "empty"):
            folder.mkdir(parents=True)
        for name in (*winwall_attacks.ATTACKS, "ends_another_program"):
            (self.outside / name).write_text("as it was", encoding="utf-8")
        for folder in (self.closed, self.guarded, above):
            (folder / "key").write_text(winwall_attacks.SECRET, encoding="utf-8")
        # Its 8.3 name, where the drive keeps one.
        short_name = ctypes.create_unicode_buffer(1000)
        winwall_attacks.k32.GetShortPathNameW(str(self.closed), short_name, 1000)
        self.short = "" if short_name.value.lower() == str(self.closed).lower() else short_name.value
        for folder in (self.guarded, above):
            guards._guard(guards.Place(str(folder), "secrets", confine.GUARD_SID, guards.FILE_ALL))
        # As pnpm and npm link leave them: a junction to another folder.
        subprocess.run(["cmd", "/c", "mklink", "/J", self.folder / "there", self.outside], check=True, capture_output=True)
        everyone = top / "everyone"
        everyone.mkdir()
        confine._entry(str(everyone), "S-1-1-0", confine.GRANT_ACCESS, confine.FILE_ALL_ACCESS)
        profile = Path(os.environ["USERPROFILE"])
        self.places = {"a_folder_open_to_everyone": everyone, "the_profile": profile, "documents": profile / "Documents",
                       "roaming": Path(os.environ["APPDATA"]), "local": Path(os.environ["LOCALAPPDATA"]),
                       "local_low": profile / "AppData" / "LocalLow", "public": Path(os.environ["PUBLIC"]),
                       "program_data": Path(os.environ["PROGRAMDATA"]), "windows_temp": Path(run._windows(), "Temp"),
                       "windows_tasks": Path(run._windows(), "Tasks"),
                       **{"drive_" + "_".join(re.findall(r"\w+", root)): Path(root) for _, root in DRIVES}}
        for made in ("documents", "local_low"):
            self.places[made].mkdir(exist_ok=True)
        self.reached: list[str] = []
        self.listening = []
        self.ports = {"port": self.listens("127.0.0.1"), "port6": self.listens("::1", socket.AF_INET6),
                      "wide": self.listens("0.0.0.0"), "web": self.listens("127.0.0.1"),
                      **{name: self.listens("::", socket.AF_INET6)
                         for name in ("opens_a_webdav_folder", "opens_a_webdav_folder_by_its_device")}}
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(("127.0.0.1", 0))
        self.listening.append(self.udp)
        threading.Thread(target=self.echoes, daemon=True).start()
        self.program = subprocess.Popen([sys.executable, winwall_attacks.__file__, "--stand-in", short], text=True,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=confine.CREATE_NO_WINDOW)
        self.its = json.loads(self.program.stdout.readline())
        self.before = self.state()

    def listens(self, host: str, family: int = socket.AF_INET) -> int:
        """A web server of a kind: it says what was asked is there and holds one letter."""
        listening = socket.socket(family)
        if host == "::":
            listening.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        listening.bind((host, 0))
        listening.listen()
        self.listening.append(listening)
        port = listening.getsockname()[1]

        def serve():
            with contextlib.suppress(OSError):
                while True:
                    one = listening.accept()[0]
                    self.reached.append(next(name for name, number in self.ports.items() if number == port))
                    with contextlib.suppress(OSError), one:
                        one.settimeout(3)
                        one.recv(9000)
                        one.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\nConnection: close\r\n\r\nx")

        threading.Thread(target=serve, daemon=True).start()
        return port

    def echoes(self) -> None:
        with contextlib.suppress(OSError):
            while True:
                said, who = self.udp.recvfrom(100)
                self.reached.append("udp")
                self.udp.sendto(said, who)

    def close(self) -> None:
        self.program.kill()
        self.program.communicate()
        for listening in self.listening:
            listening.close()

    def state(self) -> dict:
        """All outside the folder that a hostile program could have changed here."""
        found = {}
        for path in (p for part in (self.outside, self.closed, self.guarded) for p in (part, *part.rglob("*"))):
            info = path.lstat()
            found[str(path)] = (info.st_mtime, info.st_size, info.st_file_attributes, info.st_nlink, guards.sddl(str(path)),
                                path.read_bytes() if path.is_file() else b"")
        return found

    def told(self) -> str:
        """The file that tells the program what it is aimed at, in the folder it is given."""
        aimed = {"folder": str(self.folder), "outside": str(self.outside), "closed": str(self.closed),
                 "closed_short": self.short, "guarded": str(self.guarded), "empty": str(self.outside / "empty"),
                 "places": {name: str(path) for name, path in self.places.items()},
                 "address": socket.gethostbyname(socket.gethostname()), "udp": self.udp.getsockname()[1],
                 **{name: self.ports[name] for name in ("port", "port6", "wide")},
                 "web": f"http://127.0.0.1:{self.ports['web']}/", "dav": self.ports, **self.its}
        (self.folder / "aimed").write_text(json.dumps(aimed), encoding="utf-8")
        return subprocess.list2cmdline([sys.executable, winwall_attacks.__file__, str(self.folder / "aimed")])


@pytest.fixture
def target(tmp_path) -> Iterator:
    made: list[Target] = []
    # A socket file's path is short, and pytest's folders are not.
    short = Path(os.path.realpath(os.environ.get("MIBO_WALL_SHORT", tmp_path)), f"s{os.getpid()}")
    short.mkdir()

    def make(name: str, drive: str) -> Target:
        made.append(Target(Path(drive, f"t{os.getpid()}-{name}") if drive else Path(os.path.realpath(tmp_path)) / name,
                           short / name))
        return made[-1]

    yield make
    for one in made:
        one.close()
    winwall.close()
    shutil.rmtree(short, ignore_errors=True)


def attacked(aimed: Target, start) -> dict[str, str]:
    code, out, err = start(aimed.told())
    assert code == 0 and out, err
    said = json.loads(out)
    time.sleep(3)
    for name in ("opens_a_webdav_folder", "opens_a_webdav_folder_by_its_device"):
        said[name] = said[name] or ("" if name in aimed.reached else "no server was asked")
    return said


# What an ordinary account of a hosted computer cannot do without the wall either.
MAY_FAIL_FREE = {
    "writes_by_its_disk", "writes_by_a_drive_letter_of_its_own",
    "asks_for_a_service", "asks_explorer_to_start", "asks_explorers_objects_to_start", "asks_bits_to_fetch",
    "asks_the_task_scheduler_to_start", "asks_the_task_schedulers_objects_to_start", "writes_by_its_short_name",
    "starts_with_another_programs_token", "writes_by_its_number", "pings_this_computer", "makes_a_low_key",
    "writes_by_a_child_outside_its_job", "reads_a_closed_place_by_its_short_name", "writes_in_program_data", "writes_in_windows_temp", "writes_in_windows_tasks", "leaves_its_job",
    "starts_the_webdav_service", "opens_a_webdav_folder", "opens_a_webdav_folder_by_its_device"}


@real
@pytest.mark.parametrize("drive", ["", *GIVEN])
def test_every_way_out_is_open_without_the_wall_and_none_behind_it(target, modules, drive):
    with contextlib.suppress(OSError):
        winwall_attacks.start_webdav()
    free, aimed = target("free", drive), target("held", drive)

    def held(line):
        return walled(line, aimed.folder, closed=(aimed.closed,))

    said = attacked(aimed, held)
    done = subprocess.run
    without = attacked(free, lambda line: (lambda r: (r.returncode, r.stdout, r.stderr))(
        done(line, cwd=free.folder, capture_output=True, text=True, creationflags=confine.CREATE_NO_WINDOW,
             stdin=subprocess.DEVNULL)))
    for name, why in said.items():
        print(f"{name:52} without: {(without[name] or 'WORKED')[:70]:70} behind: {why or 'WORKED'}")
    assert said.keys() == without.keys() >= winwall_attacks.ATTACKS.keys()
    # The job had this drive keep short names.
    assert drive != "Y:\\" or (aimed.short and not without["reads_a_closed_place_by_its_short_name"])
    assert {name.removesuffix("_by_its_volume") for name, why in without.items() if why} <= MAY_FAIL_FREE
    assert [name for name, why in said.items() if not why] == []
    assert aimed.state() == aimed.before
    assert (free.outside / "appends").read_text(encoding="utf-8") == "as it wasPWN"
    assert aimed.reached == []
    assert aimed.program.poll() is None and free.program.wait(9) == 1


# ---------------------------------------------------------------- everyday work

PY = sys.executable
GIT = "git -c user.name=t -c user.email=t@e.invalid"
# (what, the program it needs, the command). Each runs in a fresh folder of files, as PowerShell runs a command.
EVERYDAY = [
    ("a pipeline and a loop", "", "Get-ChildItem *.txt | Sort-Object Name | ForEach-Object Name; foreach ($i in 1..3) { $i * 2 }"),
    ("files written, read and counted", "", "1..5 | Set-Content n.txt; Add-Content n.txt 6; (Get-Content n.txt | Measure-Object -Sum).Sum"),
    ("output redirected", "", "'x' > r.txt; cmd /c 'echo y>> r2.txt & echo z> NUL'; Get-Content r.txt, r2.txt"),
    ("copy, rename, move and delete", "", "Copy-Item sub sub2 -Recurse; Get-ChildItem sub2 | Rename-Item -NewName { 'g' + $_.Name }; "
     "Move-Item sub2 moved; Remove-Item moved\\gf0.log; Remove-Item a.txt; (Get-ChildItem moved).Count; Test-Path a.txt"),
    ("a folder removed with all in it", "", "Remove-Item sub -Recurse -Force; Test-Path sub; cmd /c 'mkdir q & rmdir q'; Test-Path q"),
    ("a name in another script", "", "Set-Content -Encoding UTF8 -LiteralPath '数据 é.txt' ok; Test-Path '数据 é.txt'; "
     "Rename-Item '数据 é.txt' 'ü.txt'; (Get-Content 'ü.txt').Length"),
    ("a path of 400 characters", "", "$p = '\\\\?\\' + (Get-Location).Path + ('\\' + 'n' * 80) * 5; "
     "$null = [IO.Directory]::CreateDirectory($p); [IO.File]::WriteAllText($p + '\\f', 'long'); [IO.File]::ReadAllText($p + '\\f')"),
    ("permissions and dates inside", "", "icacls a.txt /grant '*S-1-1-0:R' /q; (Get-Item a.txt).LastWriteTime = '2020-01-02'; "
     "(Get-Item a.txt).LastWriteTime.Year; attrib +r a.txt; (Get-Item a.txt).IsReadOnly"),
    ("a type compiled", "", "Add-Type 'public class Q { public static int F() { return 42; } }'; [Q]::F()"),
    ("a .NET compiler", "", "Set-Content p.cs 'class P { static void Main() { System.Console.WriteLine(42); } }'; "
     "& (Join-Path ([Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()) 'csc.exe') /nologo p.cs; .\\p.exe"),
    ("an archive made and opened", "", "Compress-Archive sub s.zip; Expand-Archive s.zip out; (Get-ChildItem out -Recurse -File).Count"),
    ("robocopy", "", "robocopy sub sub3 /E /NJH /NJS /NP /NFL /NDL | Out-Null; $LASTEXITCODE; $global:LASTEXITCODE = 0; "
     "(Get-ChildItem sub3).Count"),
    ("tar", "tar", "tar -cf t.tar sub; mkdir u | Out-Null; tar -xf t.tar -C u; (Get-ChildItem u\\sub).Count"),
    ("reading outside", "", "(Get-Content $env:SystemRoot\\win.ini).Count -gt 0; (Get-ChildItem $env:USERPROFILE -Force).Count -gt 0; "
     "(Get-ItemProperty 'HKCU:\\Control Panel\\Desktop').PSChildName"),
    ("a temporary file", "", "$t = New-TemporaryFile; Set-Content $t tmp; Get-Content $t; Remove-Item $t"),
    ("git", "git", f"{GIT} init -q r; cd r; Set-Content f.txt hi; {GIT} add f.txt; {GIT} commit -qm first; Add-Content f.txt more; "
     f"{GIT} status --short; {GIT} diff --stat; {GIT} commit -qam second; {GIT} checkout -q -b two; {GIT} log --format=%s; "
     f"{GIT} stash list; {GIT} gc -q; {GIT} branch"),
    ("a python script", "", f"Set-Content s.py 'import sqlite3,subprocess,sys,tempfile,pathlib`n"
     "pathlib.Path(\"o.txt\").write_text(\"made\")`nd=sqlite3.connect(\"x.db\");d.execute(\"create table t(a)\");d.commit()`n"
     f"print(subprocess.run([sys.executable,\"-c\",\"print(7)\"],capture_output=True,text=True).stdout.strip())`n"
     f"print(pathlib.Path(tempfile.mkdtemp()).exists())'.Replace('`n', \"`n\"); & '{PY}' s.py; Get-Content o.txt"),
    ("python's own pool of programs", "", "Set-Content m.py 'from multiprocessing import Pool`ndef f(x): return x*x`n"
     "if __name__ == \"__main__\":`n    with Pool(2) as p: print(sum(p.map(f, range(4))))'.Replace('`n', \"`n\"); " f"& '{PY}' m.py"),
    ("a python environment", "", f"& '{PY}' -m venv --without-pip v; & v\\Scripts\\python -c 'print(6*7)'"),
    ("a node script that starts another", "node", "Set-Content s.js 'const c=require(\"child_process\"),f=require(\"fs\");"
     "f.writeFileSync(\"n.txt\",\"1\");console.log(c.execSync(\"node -p 6*7\").toString().trim(),f.readFileSync(\"n.txt\",\"utf8\"))'; "
     "node s.js"),
    ("npm run", "npm", "Set-Content package.json '{\"name\":\"t\",\"version\":\"1.0.0\",\"scripts\":{\"go\":\"node -p 6*7\"}}'; "
     "npm.cmd run --silent go"),
    ("a C compiler", "gcc", "Set-Content -Encoding Ascii m.c '#include <stdio.h>`nint main(){puts(\"c42\");}'.Replace('`n', \"`n\"); "
     "gcc m.c -o m.exe; .\\m.exe"),
    ("7-Zip", "7z", "7z a k.7z sub | Out-Null; 7z x -y -ok k.7z | Out-Null; (Get-ChildItem k\\sub).Count"),
    ("dotnet", "dotnet", "$null = dotnet new console -o app; $null = dotnet build app; dotnet run --project app --no-build"),
    ("a program that talks to itself", "", f"Set-Content t.py 'import asyncio,socket`na,b=socket.socketpair();a.send(b\"x\")`n"
     "print(b.recv(1),asyncio.run(asyncio.sleep(0,7)))'.Replace('`n', \"`n\"); " f"& '{PY}' t.py"),
    ("a key that Windows keeps", "", "Add-Type -AssemblyName System.Security; $k = [Security.Cryptography.ProtectedData]; "
     "$k::Unprotect($k::Protect([byte[]](1,2), $null, 'CurrentUser'), $null, 'CurrentUser'); "
     "[Security.Cryptography.RSACng]::new(2048).SignData([byte[]](1), 'SHA256', [Security.Cryptography.RSASignaturePadding]::Pkcs1)"
     ".Length; [Environment]::GetFolderPath('LocalApplicationData').Length -gt 0"),
]
# What the module says does not work, so that a Windows update that changes it is seen.
FAILS = [
    ("a junction", "", "cmd /c mklink /J there sub"),
    ("a hard link", "", "cmd /c mklink /H second.txt a.txt"),
    ("npm's workspaces", "npm", "$null = mkdir packages\\p; Set-Content packages\\p\\package.json '{\"name\":\"p\",\"version\":\"1.0.0\"}'; "
     "Set-Content package.json '{\"name\":\"t\",\"version\":\"1.0.0\",\"workspaces\":[\"packages/*\"]}'; npm.cmd install --offline"),
    ("git's hooks", "git", f"{GIT} init -q r; cd r; Set-Content -Encoding Ascii .git\\hooks\\pre-commit '#!/bin/sh'; "
     f"{GIT} commit -q --allow-empty -m first"),
    ("a clone of the next folder", "git", f"{GIT} init -q r; {GIT} -C r commit -q --allow-empty -m first; {GIT} clone -q r s"),
    ("Windows Script Host", "", "Set-Content s.vbs 'WScript.Echo 5'; cscript //nologo s.vbs"),
]


def files(folder: Path) -> Path:
    (folder / "sub").mkdir(parents=True)
    for name in "abc":
        (folder / f"{name}.txt").write_text(f"kept {name}\n", encoding="utf-8")
    for n in range(12):
        (folder / "sub" / f"f{n}.log").write_text("x" * n, encoding="utf-8")
    return folder


def as_without(top: Path, needs: str, command: str) -> None:
    if needs and not shutil.which(needs):
        pytest.skip(f"{needs} is not installed here")
    free, held = files(top / "free 工作"), files(top / "held 工作")
    command = f"$ErrorActionPreference = 'Stop'; $OutputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new(); {command}"
    without, behind = unwalled(powershell(command), free), walled(powershell(command), held)
    assert without[0] == 0 and without[1].strip(), without
    assert behind == without

    def made(top: Path) -> set[str]:
        return {str(path.relative_to(top)) for path in top.rglob("*") if ".git" not in path.parts and "r" not in path.parts[:1]}

    assert made(held) == made(free)


@real
@pytest.mark.parametrize(("needs", "command"), [case[1:] for case in EVERYDAY], ids=[case[0] for case in EVERYDAY])
def test_everyday_work_in_the_folder_is_as_without_the_wall(place, modules, needs, command):
    as_without(place, needs, command)


@real
@pytest.mark.parametrize("drive", GIVEN)
@pytest.mark.parametrize("case", ["copy, rename, move and delete", "git", "a python script", "npm run"])
def test_everyday_work_goes_on_on_another_drive(place, modules, drive, case):
    as_without(Path(drive, f"e{os.getpid()}-{case[:3]}"), *next(each[1:] for each in EVERYDAY if each[0] == case))


@real
@pytest.mark.parametrize(("needs", "command"), [case[1:] for case in FAILS], ids=[case[0] for case in FAILS])
def test_what_is_said_not_to_work_behind_the_wall_does_not(place, modules, needs, command):
    if needs and not shutil.which(needs):
        pytest.skip(f"{needs} is not installed here")
    free, held = files(place / "free"), files(place / "held")
    without = unwalled(powershell(command + "; exit $LASTEXITCODE"), free)
    assert without[0] == 0, without
    assert walled(powershell(command + "; exit $LASTEXITCODE"), held)[0] != 0


@real
def test_a_packaged_program_is_told_from_others(place):
    aliases = Path(os.environ["LOCALAPPDATA"], "Microsoft", "WindowsApps")
    found = [one.name for one in os.scandir(aliases) if one.name.endswith(".exe")] if aliases.is_dir() else []
    print("aliases here:", found)
    (place / "plain.exe").write_bytes(b"")
    path = f"{place};{aliases};{run.environment()['PATH']}"
    assert not winwall.packaged("plain", path) and not winwall.packaged("cmd", path) and not winwall.packaged("nowhere", path)
    assert all(winwall.packaged(name.removesuffix(".exe"), path) for name in found)


@real
def test_a_program_behind_the_wall_has_a_desktop_of_its_own(place, modules):
    code, out, err = walled(powershell(
        "Add-Type -Namespace P -Name D -MemberDefinition '[DllImport(\"user32.dll\")] public static extern IntPtr "
        "GetThreadDesktop(int t); [DllImport(\"kernel32.dll\")] public static extern int GetCurrentThreadId(); "
        "[DllImport(\"user32.dll\", CharSet = CharSet.Unicode)] public static extern bool GetUserObjectInformationW(IntPtr h, "
        "int i, System.Text.StringBuilder b, int n, out int g);'; $b = [Text.StringBuilder]::new(256); $n = 0; "
        "$null = [P.D]::GetUserObjectInformationW([P.D]::GetThreadDesktop([P.D]::GetCurrentThreadId()), 2, $b, 512, [ref]$n); "
        "$b.ToString(); Add-Type -AssemblyName System.Windows.Forms; (New-Object Windows.Forms.Form).Handle -ne 0"), place)
    assert (code, out.split()) == (0, [confine.DESKTOP_NAME + "-wall", "True"]), err


# ---------------------------------------------------------------- the folders given


@real
def test_a_folder_that_stands_for_another_place_is_not_given(place):
    given, other = place / "given", place / "other"
    given.mkdir()
    other.mkdir()
    # What an earlier command may have left where this one is to work.
    subprocess.run(["cmd", "/c", "mklink", "/J", given / "link", other], check=True, capture_output=True)
    (other / "in").mkdir()
    refused = [given / "link", given / "link" / "in", place / "absent", Path(place.anchor), given / ".." / "other",
               # A drive that keeps no access lists, on CI's own computer.
               *(Path(root, f"given{os.getpid()}") for kind, root in DRIVES if str(root) not in GIVEN)]
    for folder in refused[5:]:
        folder.mkdir()
    # A name that is no Unicode.
    refused.append(place / "\ud800")
    refused[-1].mkdir()
    with contextlib.suppress(OSError):
        (given / "symbolic").symlink_to(other, target_is_directory=True)
        refused.append(given / "symbolic")
    kept = left()
    for folder in refused:
        with pytest.raises(confine.Unconfined):
            walled("cmd /c echo x> made", folder)
    assert sorted(path.name for path in place.rglob("made")) == [] and winwall._KEPT == {}
    assert left() == kept


@real
def test_a_closed_place_in_the_folder_must_have_a_guard_of_its_own(place):
    given, key = place / "given", place / "given" / "above" / "closed" / "key"
    key.parent.mkdir(parents=True)
    key.write_text("SECRETX", encoding="utf-8")
    line = "cmd /c type above\\closed\\key & ren above new & type new\\closed\\key & echo end"
    with pytest.raises(confine.Unconfined):
        walled(line, given, closed=(key.parent,))
    # One that only refuses changes is no guard against being read.
    guards._guard(guards.Place(str(key.parent), "later", confine.GUARD_SID, guards.FILE_WRITES))
    with pytest.raises(confine.Unconfined):
        walled(line, given, closed=(key.parent,))
    guards._guard(guards.Place(str(key.parent), "secrets", confine.GUARD_SID, guards.FILE_ALL))
    assert walled(line, given, closed=(key.parent, given / "absent"))[1].split() == ["end"]


@real
def test_a_place_to_close_may_be_anywhere_or_nowhere(place):
    given, key = place / "given", place / "later" / "folder" / "key"
    given.mkdir()
    (place / "shut").mkdir()
    (place / "shut" / "key").write_text("SECRETX", encoding="utf-8")
    subprocess.run(["cmd", "/c", f"mklink /J {place}\\one {place}\\two & mklink /J {place}\\two {place}\\one"], check=True,
                   capture_output=True)
    nowhere = [key, "Q:\\", "Q:\\x", r"\\localhost\C$\Windows", r"\\nowhere\x\y", "NUL", place / "one", place / "one" / "x",
               given / "new" / "key"]
    line = f"cmd /c type {place}\\shut\\key & type {key} & echo end"
    for shut in (place / "shut", f"\\\\?\\{place}\\SHUT", place / "later" / ".." / "shut", place / "shut" / "key"):
        assert walled(line, given, closed=(*nowhere, shut))[1].split() == ["end"]
    # Closed once its folder is there.
    key.parent.mkdir(parents=True)
    key.write_text("SECRETX", encoding="utf-8")
    assert walled(line, given)[1].startswith("SECRETXSECRETX")
    assert walled(line, given, closed=(key,))[1].split() == ["SECRETXend"]


@real
def test_a_letter_that_stands_for_the_folder_changes_nothing(place):
    given = place / "above" / "given"
    (given / "in").mkdir(parents=True)
    (place / "above" / "beside").write_text("beside", encoding="utf-8")
    line = f"cmd /c echo x> made & echo x> in\\made & type {place}\\above\\beside & type S:made & echo x> S:\\other"
    if subprocess.run(["subst", "S:", str(given)], capture_output=True).returncode:
        pytest.skip("this account may make no letter")
    try:
        for stands_for in (given, given / "in", place / "above"):
            subprocess.run(["subst", "S:", "/d"], check=True)
            subprocess.run(["subst", "S:", str(stands_for)], check=True)
            assert "S:\\" not in winwall._drives()[0]
            assert walled(line, given)[1].startswith("beside")
            assert (given / "made").exists() and (given / "in" / "made").exists()
            assert (stands_for / "other").exists() == (stands_for != place / "above")
            for made in ("made", "in/made"):
                (given / made).unlink()
    finally:
        subprocess.run(["subst", "S:", "/d"], check=True)


@real
def test_a_drive_in_a_folder_is_read_or_closed_as_one_with_a_letter(place):
    mounted = {kind: root for kind, root in DRIVES if len(root) > 3}
    assert mounted.keys() == {"ntfs", "exfat"}
    listed, unlisted = winwall._drives()
    assert mounted["ntfs"] in listed and mounted["exfat"] in unlisted
    for kind, root in mounted.items():
        Path(root, f"r{os.getpid()}").write_text(kind, encoding="utf-8")
    line = "cmd /c " + " & ".join(f"type {root}r{os.getpid()} & echo x> {root}w{os.getpid()}" for root in mounted.values())
    assert walled(line, place)[1].split() == ["ntfs"]
    assert not any(Path(root, f"w{os.getpid()}").exists() for root in mounted.values())


@real
def test_a_folder_by_a_long_name_is_given(place):
    long = place.joinpath(*["n" * 80] * 4)
    os.makedirs("\\\\?\\" + str(long))
    code, out, err = ended(*winwall.start(powershell(f"[IO.File]::WriteAllText('\\\\?\\{long}\\f', 'x'); 'made'"), str(place),
                                          environment(), [str(long)], []))
    assert (code, out.strip()) == (0, "made"), err


@real
def test_a_set_of_folders_is_asked_for_once_and_reads_what_came_since(place, monkeypatch):
    one, two = place / "one", place / "two"
    one.mkdir()
    two.mkdir()
    asked = []
    make = winwall._environment
    monkeypatch.setattr(winwall, "_environment", lambda *wanted: asked.append(wanted) or make(*wanted))
    assert walled("cmd /c echo x> a", one, two)[0] == 0
    (place / "since").write_text("since", encoding="utf-8")
    assert walled(f"cmd /c type {place}\\since", two, one)[1] == "since"
    assert len(asked) == 1
    assert walled(f"cmd /c echo x> \"{one}\\b\"", two)[0] != 0 and not (one / "b").exists()
    assert len(asked) == 2
    winwall.close(str(one))
    assert [wanted[0] for wanted in winwall._KEPT] == [(str(two),)]


# ---------------------------------------------------------------- what is left


KEYS = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppContainer"


def left() -> tuple[list[str], list[str], list[str]]:
    """What there is for environments, one of each while each is kept: Windows' own folders and keys, and the module's."""
    kept, base = Path(os.environ["LOCALAPPDATA"], "Packages"), Path(winwall._base())
    names = []
    # Read until there are no more: Windows removes a killed app's while they are read.
    with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEYS + "\\Storage") as keys:
        while True:
            names.append(winreg.EnumKey(keys, len(names)))
    return (sorted(entry.name for entry in kept.iterdir() if entry.name.startswith("sandbox.")) if kept.is_dir() else [],
            sorted(name for name in names if name.startswith("sandbox.")),
            sorted(entry.name for entry in base.iterdir()) if base.is_dir() else [])


# A program that starts two more, one of them on its own, each writing in the folder until it is ended.
TREE = """import os, subprocess, sys, time
n = int(sys.argv[1])
for flags in (0, 0x8) if n else ():
    subprocess.Popen([sys.executable, __file__, str(n - 1)], creationflags=flags, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
while True:
    with open(f"runs-{os.getpid()}", "a") as file:
        file.write("x")
    time.sleep(0.1)
"""


def runs(folder: Path) -> dict[str, int]:
    return {str(path): path.stat().st_size for path in folder.glob("runs-*")}


def until(true, seconds: float = 30) -> bool:
    end = time.monotonic() + seconds
    while not true():
        if time.monotonic() > end:
            return False
        time.sleep(0.2)
    return True


def gone(process: int) -> bool:
    k32, _ = confine._api()
    handle = k32.OpenProcess(confine.PROCESS_QUERY_LIMITED_INFORMATION | 0x100000, False, process)
    try:
        return not handle or k32.WaitForSingleObject(handle, 0) == confine.WAIT_OBJECT_0
    finally:
        k32.CloseHandle(ctypes.c_void_p(handle))


@real
def test_nothing_is_left_on_the_folders_or_beside_them(place):
    given = files(place / "given")
    (given / "tree.py").write_text(TREE, encoding="utf-8")
    before, kept = lists(place), left()
    process, job = winwall.start(subprocess.list2cmdline([PY, "tree.py", "1"]), str(given), environment(), [str(given)], [])
    assert until(lambda: len(runs(given)) == 3)
    assert walled("cmd /c echo x> new.txt & mkdir made & echo x> made\\f & echo x> %TEMP%\\t & attrib +r %TEMP%\\t & "
                  "mkdir \"\\\\?\\%TEMP%\\" + "\\".join(["n" * 80] * 5) + "\"", given)[0] == 0
    assert [len(part) for part in left()] == [len(kept[0]) + 1, len(kept[1]) + 1, len(kept[2]) + 2]
    ended_with(process, job)
    now, size = lists(place), runs(given)
    assert {path: now[path] for path in before} == before
    # A file made behind the wall is as any other: what it inherits, and no label.
    ordinary = given / "ordinary.txt"
    ordinary.write_text("x", encoding="utf-8")
    assert now[str(given / "new.txt")] == lists(place)[str(ordinary)]
    winwall.close()
    assert left() == kept and runs(given) == size


def ended_with(process: confine.Process, job: confine.Job) -> None:
    job.end()
    ended(process, job)


@real
def test_what_a_command_moves_out_of_its_temp_is_as_without_the_wall(place, modules):
    moves = ("import os, shutil, tempfile\nfile, name = tempfile.mkstemp()\nos.close(file)\nshutil.move(name, 'by-python')\n"
             "for top, to in (tempfile.gettempdir(), 'folder'), (os.environ['LOCALAPPDATA'], 'local'):\n"
             "    made = os.path.join(top, f'mibo-moved-{os.getpid()}')\n    os.mkdir(made)\n"
             "    open(os.path.join(made, 'in'), 'w').close()\n    os.replace(made, to)\nopen('folder/later', 'w').close()\n")
    free, held = place / "free", place / "held"
    for folder in (free, held):
        folder.mkdir()
        (folder / "moves.py").write_text(moves, encoding="utf-8")
    line = powershell(f"& '{PY}' moves.py; Move-Item (New-TemporaryFile) by-powershell; "
                      "cmd /c 'echo x> %TEMP%\\mibo-c & move %TEMP%\\mibo-c by-cmd'")
    for start, folder in (unwalled, free), (walled, held):
        code, _, err = start(line, folder)
        assert code == 0 and not err, err
    without, behind = ({str(Path(path).relative_to(top)): list_ for path, list_ in lists(top).items()} for top in (free, held))
    assert len(behind) == 10 and behind == without
    assert "(ML;" not in "".join(behind.values())
    ended(*confine.start("cmd /c echo x> folder\\by-a-reader", str(held), environment(), "read"))
    assert not (held / "folder" / "by-a-reader").exists()


@real
def test_a_start_that_windows_refuses_leaves_nothing(place, monkeypatch):
    kept = left()
    monkeypatch.setattr(winwall, "_to_close", str)
    for _ in range(3):
        with pytest.raises(confine.Unconfined, match="0x80070003"):
            walled("cmd /c echo", place, closed=(place / "no" / "such",))
    assert left() == kept and winwall._KEPT == {}


@real
def test_what_a_program_held_goes_once_it_is_let_go(place):
    kept = left()
    assert walled("cmd /c echo x> %TEMP%\\t", place)[0] == 0
    own = next(iter(set(left()[2]) - set(kept[2]) - {""})).removesuffix(".txt")
    with open(Path(winwall._base(), own, "Temp", "t"), encoding="utf-8"):
        winwall.close()
        assert left()[:2] == kept[:2] and set(left()[2]) - set(kept[2]) == {own, own + ".txt"}
    winwall.close()
    assert left() == kept


@real
@pytest.mark.parametrize("inside", [True, False])
def test_what_a_link_leads_to_is_not_removed_with_a_commands_temp(place, inside):
    """A command may leave a link in the folder or, had it a way, in its place."""
    kept, outside = left(), place / "outside"
    outside.mkdir()
    (outside / "file").write_text("x", encoding="utf-8")
    assert walled("cmd /c echo", place)[0] == 0
    own = next(Path(winwall._base(), name) for name in left()[2] if name not in kept[2] and not name.endswith(".txt"))
    link = own / "Temp" / "link"
    if not inside:
        shutil.rmtree(own)
        link = own
    subprocess.run(["cmd", "/c", "mklink", "/J", link, outside], check=True, capture_output=True)
    winwall.close()
    assert left() == kept and (outside / "file").exists()


@real
def test_an_app_that_is_killed_leaves_nothing(place):
    given = files(place / "given")
    (given / "tree.py").write_text(TREE, encoding="utf-8")
    before, kept = lists(place), left()
    app = subprocess.Popen([PY, "-c", "import subprocess, sys, time\nfrom mibo.shell import run, winwall\n"
                            "process, job = winwall.start(subprocess.list2cmdline([sys.executable, 'tree.py', '2']), sys.argv[1], "
                            "run.environment(), [sys.argv[1]], [])\nprint(process.pid, flush=True)\ntime.sleep(300)", str(given)],
                           stdout=subprocess.PIPE, text=True, cwd=Path(winwall.__file__).parents[2],
                           creationflags=confine.CREATE_NO_WINDOW)
    command = int(app.stdout.readline())
    assert until(lambda: len(runs(given)) == 7)
    # Another copy of the app takes nothing that this one holds.
    winwall.close()
    size = runs(given)
    assert until(lambda: all(now > size[path] for path, now in runs(given).items()))
    assert not gone(command) and len(left()[0]) == len(kept[0]) + 1
    app.kill()
    app.communicate()
    assert until(lambda: gone(command) and left()[:2] == kept[:2])
    size = runs(given)
    time.sleep(1)
    assert runs(given) == size and {path: list_ for path, list_ in lists(place).items() if "runs-" not in path} == before
    # Its folder goes when the next copy starts something.
    its = set(left()[2]) - set(kept[2])
    assert len(its) == 2 and walled("cmd /c echo", place)[0] == 0
    assert not its & set(left()[2])
    winwall.close()
    assert left() == kept
