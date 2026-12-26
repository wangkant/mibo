"""The Windows app updating itself, end to end, with real installers: for the release workflow's Windows runner.

    python tools/update_e2e.py lower <copy of the checkout>
    python tools/update_e2e.py run --old <lower setup.exe> --new dist/mibo-X.Y.Z-setup.exe --version X.Y.Z

`lower` changes a copy of the checkout in two ways before it is built: its version becomes 0.0.0, and its release
source (mibo/updates.py API, DOWNLOAD and _reach) becomes a stand-in at http://127.0.0.1:PORT. Nothing else in it
differs from the release. `run` installs that build into a scratch folder, serves a stand-in release offering the
new setup.exe with its real size and SHA-256 (the file reached through a redirect, as GitHub's is), starts the
installed app and presses its update as the page does (POST /api/runtime/check, then /api/runtime/update). With a
file of the program held, the version before must open again, whole; with none, the copy in the same folder must say
the new version, on the same home, with the start after the update reporting it. An update left for the person's quit
must leave the app closed, unless they opened it meanwhile. The installer and the uninstaller then run while the app is
open, and must close it themselves. An installer ended halfway must leave the version before whole, and the next one must
finish it; the app opened while an installer copies must be the version before, and the new one must come after it. The uninstaller must take the stronger limits away, keep the home, and with
/ERASEDATA=1 delete it with its entries in the credential store. The rules on the download itself (https, GitHub's hosts,
public addresses) are held by tests/floors/boundary/test_update_supply.py, not here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from package_smoke import _env

PORT = 47811
EACH_FILE = re.compile(r"   (?:-- File entry --|Dest filename: |Time stamp of |Installing the file\.|Successfully installed"
                       r"|(?:Creating|Deleting) (?:file|directory): |Dest file )")
STANDIN = f"http://127.0.0.1:{PORT}"


def _swap(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise SystemExit(f"{path}: expected one {old!r}")
    path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


def lower(copy: Path) -> None:
    version = re.search(r'^version = "(.+)"$', (copy / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
    _swap(copy / "pyproject.toml", f'version = "{version}"', 'version = "0.0.0"')
    _swap(copy / "mibo" / "__init__.py", f'__version__ = "{version}"', '__version__ = "0.0.0"')
    updates = copy / "mibo" / "updates.py"
    _swap(updates, 'API = "https://api.github.com/repos/wangkant/mibo"', f'API = "{STANDIN}/repos/wangkant/mibo"')
    _swap(updates, 'DOWNLOAD = "https://github.com/wangkant/mibo/releases/download"',
          f'DOWNLOAD = "{STANDIN}/wangkant/mibo/releases/download"')
    _swap(updates, "    parts = urlsplit(url)\n",
          f'    if url.startswith("{STANDIN}/"):\n        return httpx.AsyncHTTPTransport(trust_env=False)\n'
          "    parts = urlsplit(url)\n")
    # The stand-in cannot sign as the project does, so this copy holds its release to the checksum.
    text = updates.read_text(encoding="utf-8")
    updates.write_text(re.sub(r'^SIGNING_KEY = ".*"$', 'SIGNING_KEY = ""', text, count=1, flags=re.M), encoding="utf-8")
    print(f"lowered {version} -> 0.0.0, releases from {STANDIN}")


def _release(setup: Path, version: str) -> ThreadingHTTPServer:
    """The stand-in GitHub: the listing, SHA256SUMS.txt, and the installer behind a redirect."""
    name = f"mibo-{version}-setup.exe"
    data = setup.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    sums = f"{digest}  {name}\n".encode()
    listing = json.dumps({"tag_name": f"v{version}", "draft": False, "prerelease": False, "assets": [
        {"name": name, "size": len(data), "digest": f"sha256:{digest}"},
        {"name": "SHA256SUMS.txt", "size": len(sums)}]}).encode()
    files = {"/repos/wangkant/mibo/releases/latest": listing,
             f"/repos/wangkant/mibo/releases/tags/v{version}": listing,
             f"/wangkant/mibo/releases/download/v{version}/SHA256SUMS.txt": sums,
             "/release-asset/setup": data}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args) -> None:
            print("  stand-in:", format % args, flush=True)

        def do_GET(self) -> None:
            if self.path == f"/wangkant/mibo/releases/download/v{version}/{name}":
                self.send_response(302)
                self.send_header("Location", f"{STANDIN}/release-asset/setup")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = files.get(self.path)
            self.send_response(200 if body is not None else 404)
            self.send_header("Content-Length", str(len(body or b"")))
            self.end_headers()
            self.wfile.write(body or b"")

    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _page(url: str):
    parsed = urlsplit(url)
    base, token = f"{parsed.scheme}://{parsed.netloc}", parse_qs(parsed.fragment)["token"][0]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(path: str, payload: dict | None = None) -> dict:
        request = urllib.request.Request(base + path, data=None if payload is None else json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json", "X-Mibo-Setup-Token": token})
        with opener.open(request, timeout=60) as answer:
            return json.loads(answer.read())
    return call


def _said(program: Path) -> str:
    return subprocess.run([str(program), "--version"], capture_output=True, text=True, timeout=120,
                          env=_env()).stdout.strip()


def _until(what: str, check, within: float):
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        try:
            found = check()
        except OSError:
            found = None
        if found:
            return found
        time.sleep(1)
    raise SystemExit(f"FAILED: {what} within {within:.0f} s")


def _open(program: Path, home: Path, env: dict, log: Path) -> tuple[subprocess.Popen, str]:
    """The installed app started with no window, whose page may press the update, and its address."""
    with log.open("a", encoding="utf-8") as out:
        started = subprocess.Popen([str(program), "--home", str(home), "start", "--no-browser"], env=env,
                                   stdout=out, stderr=subprocess.STDOUT)
    return started, _until("the app's page", lambda: _address(home), 60)


def _address(home: Path, before: str = "") -> str:
    """The address of the app open on `home`, other than the one `before`."""
    url = json.loads((home / "runtime" / "desktop" / "welcome.json").read_text(encoding="utf-8")).get("url", "")
    return "" if url == before else url


def _closed(home: Path) -> bool:
    return not (home / "runtime" / "desktop" / "welcome.json").exists()


def _update(started: subprocess.Popen, url: str, home: Path, version: str, within: float) -> tuple[dict, str]:
    """The update pressed in the app at `url`: what the app the installer opened again says of itself, and its
    address."""
    page = _page(url)
    _until("the app answering", lambda: page("/api/runtime"), 30)
    seen = page("/api/runtime/check", {})
    if seen["how"] != "installer" or (seen["update"] or {}).get("version") != version:
        raise SystemExit(f"FAILED: the app did not find {version} as the installer's copy: {seen}")
    print("update started:", page("/api/runtime/update", {})["job"], flush=True)
    job = _until("the download and its check", lambda: (lambda j: j if j["state"] in ("installing", "failed")
                                                        else None)(page("/api/runtime")["job"]), 300)
    if job["state"] != "installing":
        raise SystemExit(f"FAILED: the update stopped: {job}")
    if started.wait(timeout=60) != 0:
        raise SystemExit("FAILED: the app did not close for the installer")
    print("app closed; installer running", flush=True)
    again = _until("the app opened again by the installer", lambda: _address(home, url), within)
    return _until("the app answering again", lambda: _page(again)("/api/runtime"), 60), again


def _show(log: Path) -> None:
    """The whole log, but for what the installer says of each file of the program it copied or took back."""
    print(f"--- {log}")
    try:
        text = log.read_text(encoding="utf-8-sig", errors="replace")
    except OSError as error:
        text = f"not read: {error}"
    for line in text.splitlines():
        if not EACH_FILE.search(line):
            print(line)


RUN_ONCE = r"Software\Microsoft\Windows\CurrentVersion\RunOnce"


def _next_sign_in() -> str:
    """The command Windows is to run at the next sign-in for Mibo; "" for none."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_ONCE) as key:
        try:
            return winreg.QueryValueEx(key, "Mibo")[0]
        except FileNotFoundError:
            return ""


def _copying(folder: Path) -> None:
    _until("files being copied", lambda: (folder / "new" / "_internal" / "mibo").is_dir(), 300)


def _left(folder: Path) -> list[Path]:
    """What an update leaves that did not end."""
    return [*folder.glob("*.old"), *folder.glob("is-*.tmp"), *folder.glob("new")]


def _cut_and_go_on(new: Path, folder: Path, env: dict, silent: list[str], version: str) -> None:
    """The installer ended as a power cut ends it, once files of the new version are being copied; then the next one."""
    cut = subprocess.Popen([str(new), *silent, f"/DIR={folder}"], env=env)
    _copying(folder)
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(cut.pid)], check=True, capture_output=True)
    if _said(folder / "mibo.exe") != f"mibo {version}" or list(folder.glob("*.old")) or _next_sign_in():
        raise SystemExit(f"FAILED: an installer ended halfway left {[path.name for path in folder.iterdir()]}")
    again = subprocess.run([str(new), *silent, f"/DIR={folder}"], env=env, timeout=900)
    if again.returncode or _next_sign_in() or _left(folder):
        raise SystemExit(f"FAILED: the installer after one cut off ended with {again.returncode} and left {_left(folder)}")


def _pressed_meanwhile(new: Path, folder: Path, home: Path, env: dict, silent: list[str], said: Path) -> None:
    """The icon pressed while the installer copies: the version that is there opens whole, is closed as the new one takes its
    place, and the new one opens."""
    program = folder / "mibo.exe"
    under_way = subprocess.Popen([str(new), *silent, f"/DIR={folder}", f"/RESTARTHOME={home}"], env=env)
    _copying(folder)
    _app, url = _open(program, home, env, said)
    if under_way.wait(timeout=900):
        raise SystemExit(f"FAILED: with the app opened meanwhile the installer ended with {under_way.returncode}")
    again = _until("the app opened again after one opened meanwhile", lambda: _address(home, url), 120)
    if _left(folder):
        raise SystemExit(f"FAILED: with the app opened meanwhile the installer left {_left(folder)}")
    _page(again)("/api/exit", {})
    _until("the app closing", lambda: _closed(home), 60)


def _at_quit(new: Path, folder: Path, home: Path, env: dict, silent: list[str], said: Path) -> None:
    """An update that waited until the person quit (updates.at_quit): it leaves the app closed, and opens it again where
    they had opened it meanwhile."""
    program = folder / "mibo.exe"
    ended = subprocess.Popen(["cmd", "/c", "exit"])
    ended.wait()
    for meanwhile in (False, True):
        url = _open(program, home, env, said)[1] if meanwhile else ""
        done = subprocess.run([str(new), *silent, f"/DIR={folder}", f"/WAITPID={ended.pid}", f"/RESTARTHOME={home}",
                               "/STAYCLOSED=1"], env=env, timeout=900)
        if done.returncode:
            raise SystemExit(f"FAILED: the installer at a quit ended with {done.returncode}")
        if meanwhile:
            again = _until("the app opened again after the update at a quit", lambda url=url: _address(home, url), 120)
            _page(again)("/api/exit", {})
            _until("the app closing", lambda: _closed(home), 60)
        else:
            time.sleep(20)
            if not _closed(home):
                raise SystemExit("FAILED: the update at a quit opened the app")


def _uninstall(folder: Path, env: dict, *more: str) -> None:
    """The uninstaller, which must leave neither the program's folder nor a link to it, nor what an update cut off just
    before had Windows run at the next sign-in, which would install Mibo again."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_ONCE) as key:
        winreg.SetValueEx(key, "Mibo", 0, winreg.REG_SZ, "setup.exe")
    subprocess.run([str(folder / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", *more], env=env,
                   timeout=300)
    menu = Path(env["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs")

    def left() -> list[str]:
        return [str(path) for place in (folder, menu / "Mibo.lnk", menu / "Startup" / "Mibo.lnk")
                for path in (place, *place.rglob("*")) if path.exists()]

    try:
        _until("the program and its links gone with the uninstaller", lambda: not left(), 180)
    except SystemExit as late:
        raise SystemExit(f"{late}: {left()[:20]}") from None
    if command := _next_sign_in():
        raise SystemExit(f"FAILED: uninstalled, Windows is still to run {command!r}")


def _limits(work: Path) -> tuple[int, int]:
    """What Windows itself holds of the stronger limits, whatever their record says: their filters in the network stack,
    and the entries that deny in the list of the Task Scheduler's first folder."""
    seen = work / "filters.xml"
    subprocess.run(["netsh", "wfp", "show", "filters", f"file={seen}"], capture_output=True, timeout=120, check=True)
    folder = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                             "$s = New-Object -ComObject Schedule.Service; $s.Connect();"
                             " $s.GetFolder('\\').GetSecurityDescriptor(4)"],
                            capture_output=True, text=True, timeout=120, check=True)
    return seen.read_bytes().count(b"<name>Mibo commands: "), folder.stdout.count("(D;")


def _harden(program: Path, home: Path, env: dict) -> None:
    """The stronger limits set up as Settings sets them up, on a runner whose account is an administrator."""
    record = home / "runtime" / "desktop" / "netguard.json"
    sid = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, check=True)
    subprocess.run([str(program), "netguard", "on", str(record), sid.stdout.strip().rsplit(",", 1)[-1].strip('"')],
                   env=env, timeout=120, check=True)
    if not json.loads(record.read_text(encoding="utf-8"))["present"]:
        raise SystemExit("FAILED: the stronger limits could not be set up here")


def _entries(home: Path) -> list[str]:
    """What this account's credential store holds for `home`, by name."""
    import keyring
    where = "Mibo/" + hashlib.sha256(str(home.resolve()).lower().encode()).hexdigest()[:12]
    return [name for name in ("MIBO_HOME_MARK", "LLM_API_KEY") if keyring.get_password(where, name)]


def run(old: Path, new: Path, version: str) -> int:
    work = Path(tempfile.mkdtemp(prefix="mibo-update-"))
    folder, home = work / "app", work / "home"
    program = folder / "mibo.exe"
    env = {**_env(), "AGENT_HOME": str(home)}
    silent = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    installed = subprocess.run([str(old), *silent, f"/DIR={folder}", f"/LOG={work / 'old-setup.log'}"], env=env,
                               timeout=900)
    if installed.returncode or _said(program) != "mibo 0.0.0" or not (folder / "unins000.exe").is_file():
        _show(work / "old-setup.log")
        raise SystemExit("FAILED: the lower build did not install as 0.0.0 with its uninstaller")
    server = _release(new, version)
    said = work / "app.log"
    started, url = _open(program, home, env, said)
    try:
        # Two updates that cannot finish: a library held as the installer begins, then a file held once the new
        # version is being copied. Each time the version before must open again, whole.
        for name in ("_internal/base_library.zip", "THIRD_PARTY_NOTICES.txt"):
            with (folder / name).open("rb"):
                seen, again = _update(started, url, home, version, 600)
            left = [path.name for path in folder.glob("*.old")]
            if seen["version"] != "0.0.0" or (seen["updated"] or {}).get("ok") is not False or left:
                raise SystemExit(f"FAILED: with {name} held: {seen['version']}, {seen['updated']}, left {left}")
            print(f"with {name} held, 0.0.0 stayed and opened again", flush=True)
            _page(again)("/api/exit", {})
            _until("the app closing", lambda: _closed(home), 60)
            started, url = _open(program, home, env, said)
        seen, again = _update(started, url, home, version, 600)
        if seen["version"] != version or not (seen["updated"] or {}).get("ok"):
            raise SystemExit(f"FAILED: the app came back as {seen['version']}: {seen['updated']}")
        # The installer and its log go once the installer has ended (updates.settle), and the version before with it.
        _until("the installer's files gone", lambda: sorted(
            path.name for path in (home / "runtime" / "updates").iterdir()) == ["state.json"], 120)
        _until("the version before gone", lambda: not list(folder.glob("*.old")), 120)
        # Run by hand over the open app, the installer closes it first.
        by_hand = subprocess.run([str(new), *silent, f"/DIR={folder}", f"/LOG={work / 'by-hand.log'}"], env=env,
                                 timeout=900)
        if by_hand.returncode or not _closed(home) or _said(program) != f"mibo {version}":
            raise SystemExit(f"FAILED: the installer over the open app ended with {by_hand.returncode}")
        _at_quit(new, folder, home, env, silent, said)
        _pressed_meanwhile(new, folder, home, env, silent, said)
        # What a power cut leaves halfway. An installer that cannot put it back loses nothing of it; the next one, itself
        # stopped by a held file, puts the program back whole.
        for path in (program, folder / "_internal"):
            _until(f"{path.name} set aside", lambda path=path: path.rename(f"{path}.old"), 60)
        (folder / "_internal").mkdir()
        (folder / "_internal" / "base_library.zip").write_bytes(b"cut off")
        for name in ("_internal/base_library.zip", "THIRD_PARTY_NOTICES.txt"):
            with (folder / name).open("rb"):
                cut = subprocess.run([str(new), *silent, f"/DIR={folder}", f"/LOG={work / 'cut-off.log'}"], env=env,
                                     timeout=900)
            if not cut.returncode or not any((folder / kept / "base_library.zip").stat().st_size > 100
                                             for kept in ("_internal", "_internal.old") if (folder / kept).is_dir()):
                raise SystemExit(f"FAILED: with {name} held, the installer ended with {cut.returncode} and kept nothing")
        if _said(program) != f"mibo {version}" or list(folder.glob("*.old")):
            raise SystemExit("FAILED: an update cut off was not put back whole")
        _cut_and_go_on(new, folder, env, silent, version)
        if _said(program) != f"mibo {version}":
            raise SystemExit("FAILED: the installer that went on did not install the program whole")
        without = _limits(work)
        _harden(program, home, env)
        if _limits(work) != (8, without[1] + 1) or without[0]:
            raise SystemExit(f"FAILED: Windows held {without} before the stronger limits and {_limits(work)} with them")
        started, url = _open(program, home, env, said)
        _uninstall(folder, env)
        if started.wait(timeout=60) != 0 or not (home / "runtime").is_dir() or not _entries(home):
            raise SystemExit("FAILED: the uninstaller did not close the app itself, or took its home")
        if _limits(work) != without:
            raise SystemExit(f"FAILED: uninstalled, Windows still holds the stronger limits: {_limits(work)}, not {without}")
        subprocess.run([str(new), *silent, f"/DIR={folder}"], env=env, timeout=900, check=True)
        _uninstall(folder, env, "/ERASEDATA=1")
        if home.exists() or _entries(home):
            raise SystemExit(f"FAILED: asked to delete the data, the uninstaller left {_entries(home)} and "
                             f"{[str(path) for path in home.rglob('*')][:20]}")
        print(f"PASS: 0.0.0 kept through two updates that failed, updated to {version} in the same folder on the same "
              "home, installed over while open, opened from its icon meanwhile, whole after a cut and finished by the next installer, "
              "uninstalled while open with its limits, and erased with its data when asked to")
        return 0
    finally:
        if started.poll() is None:
            started.kill()
        server.shutdown()
        for log in (said, home / "runtime" / "desktop" / "app.log", work / "by-hand.log", work / "cut-off.log",
                    home / "runtime" / "updates" / "setup.log"):
            if log.is_file():
                _show(log)


def main(argv: list[str] | None = None) -> int:
    # A runner's own code page cannot write every character of a log.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    steps = parser.add_subparsers(dest="step", required=True)
    steps.add_parser("lower").add_argument("copy", type=Path)
    running = steps.add_parser("run")
    running.add_argument("--old", type=Path, required=True)
    running.add_argument("--new", type=Path, required=True)
    running.add_argument("--version", required=True)
    args = parser.parse_args(argv)
    if args.step == "lower":
        lower(args.copy)
        return 0
    return run(args.old.resolve(), args.new.resolve(), args.version)


if __name__ == "__main__":
    sys.exit(main())
