"""How each way of running is updated (mibo/updates.py): which way this copy is, read from the copy itself; the
command for the ways the app does not update itself; what the installer is told (packaging/windows/mibo.iss);
what the start after an update says; and the release workflow that signs and tries the update."""
from __future__ import annotations

import base64
import json
import os
import re
import runpy
import shutil
import sys
import time
from pathlib import Path

import yaml

from mibo import cli, ed25519, home, updates
from mibo.app import welcome
from mibo.store import db

ROOT = Path(__file__).resolve().parents[3]
WINDOWS = ROOT / "packaging" / "windows"


def _frozen_at(monkeypatch, program: Path, platform: str) -> None:
    program.parent.mkdir(parents=True, exist_ok=True)
    program.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(program))
    monkeypatch.setattr(sys, "platform", platform)


def test_the_installers_copy_is_known_by_its_uninstaller_beside_the_program(monkeypatch, tmp_path):
    _frozen_at(monkeypatch, tmp_path / "Mibo" / "mibo.exe", "win32")
    assert updates.way() == "zip"
    (tmp_path / "Mibo" / "unins000.exe").write_bytes(b"")
    assert updates.way() == "zip", "the uninstaller's record comes with it"
    (tmp_path / "Mibo" / "unins000.dat").write_bytes(b"")
    assert updates.way() == "installer"
    assert updates.command("installer") == ""


def test_the_mac_app_is_known_by_its_bundle_and_any_other_frozen_copy_by_nothing(monkeypatch, tmp_path):
    _frozen_at(monkeypatch, tmp_path / "Applications" / "mibo.app" / "Contents" / "MacOS" / "mibo", "darwin")
    assert updates.way() == "macos"
    assert updates.asset("1.2.3", "macos") == "mibo-1.2.3-macos-arm64.dmg"
    _frozen_at(monkeypatch, tmp_path / "loose" / "mibo", "darwin")
    assert updates.way() == "other"
    _frozen_at(monkeypatch, tmp_path / "linux" / "mibo", "linux")
    assert updates.way() == "other"


def test_a_python_install_is_told_its_own_pip_and_a_checkout_its_git(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert updates.way() == ("checkout" if home.is_checkout() else "pip")
    assert updates.command("checkout") == f'git -C "{home.CHECKOUT}" pull'
    monkeypatch.setattr(sys, "executable", r"C:\Program Files\Python313\python.exe")
    assert updates.command("pip") == r'"C:\Program Files\Python313\python.exe" -m pip install -U mibo'
    monkeypatch.setattr(sys, "executable", "/usr/bin/python3")
    assert updates.command("pip") == "/usr/bin/python3 -m pip install -U mibo"
    monkeypatch.setattr(home, "is_checkout", lambda path=home.CHECKOUT: False)
    assert updates.way() == "pip"


def test_the_installer_is_told_to_open_the_app_again_on_its_home_and_to_wait_only_for_one_the_person_quit():
    """The switches updates.installer_command passes are the ones mibo.iss reads. The app that pressed the update stays open
    until the installer asks it to close; one the person quit is waited for."""
    script = (ROOT / "packaging" / "windows" / "mibo.iss").read_text(encoding="utf-8")
    command = updates.installer_command(Path("C:/x/mibo-9.9.9-setup.exe"), Path("C:/home"))
    assert "/RESTARTHOME=" in command and "{param:RESTARTHOME|}" in script and "/WAITPID=" not in command
    quit_first = updates.installer_command(Path("C:/x/mibo-9.9.9-setup.exe"), Path("C:/home"), opens=False)
    assert quit_first == command + f" /WAITPID={os.getpid()} /STAYCLOSED=1"
    assert "{param:WAITPID|0}" in script and "{param:STAYCLOSED|0}" in script
    assert "Check: Restarting" in script and "function PrepareToInstall" in script
    assert "procedure DeinitializeSetup;\nbegin\n  GoBack;" in script, "an update that did not install opens the old copy again"
    assert "PrivilegesRequired=lowest" in script and "/VERYSILENT" in command and "runas" not in command
    # An update that opens the app again shows its progress while it waits for the app and copies, whatever the command
    # line of the version that started it (2026-12-28: "restart好像很慢还是不行"); one left for the person's quit runs unseen.
    prepare = _script("function PrepareToInstall", "\nend;")
    assert prepare.index("if Restarting then\n  begin\n    WizardForm.Visible := True;") < prepare.index("Result :=")
    # Setup's own guard against junctions passes to the app it starts, which then cannot enter a home that is one
    # (WinError 448 on the installer's last page): it is off, and Setup asks not to be run as an administrator.
    assert "RedirectionGuard=no" in script and "function InitializeSetup" in script


def _script(start: str = "", end: str = "") -> str:
    """mibo.iss, or its part from `start` up to `end`."""
    text = (WINDOWS / "mibo.iss").read_text(encoding="utf-8")
    return text[text.index(start):text.index(end, text.index(start))] if start else text


def test_the_installer_keeps_the_version_before_until_the_new_one_is_whole():
    """The new one is copied beside it, and only then the two change places: an icon pressed meanwhile opened a program half
    there (2026-12-25), and Inno Setup's [InstallDelete] would leave no Mibo where a copy fails."""
    assert "[InstallDelete]" not in _script() and 'DestDir: "{app}\\new"' in _script("[Files]", "[Dirs]")
    prepare = _script("function PrepareToInstall", "\nend;")
    # A version set aside by an update cut off goes back only with nothing of it running.
    put_back = prepare.index("if FileExists(ExpandConstant('{app}\\mibo.exe.old')) then")
    assert put_back < prepare.index("WaitForStarter") < prepare.index("AppClosed(HomeNow)") < prepare.index("if not PutBack then")
    # What a cut-off update kept is deleted only once it is back in its place.
    assert prepare.index("if not PutBack then") < prepare.index("DelTree(")
    assert "GetSpaceOnDisk" in prepare and "SetAside" not in prepare, "nothing moves before the new one is copied"
    swap = _script("procedure SwapIn;", "\nend;")
    assert swap.index("AppClosed(HomeNow)") < swap.index("TextsIn") < swap.index("SetAside") < swap.index("MovedIn('_internal')") < swap.index("MovedIn('mibo.exe')")
    assert swap.index("GoBack") < swap.index("ExitProcess"), "what was there goes back and opens"
    assert "BeforeInstall: SwapIn" in _script("[Icons]", "[Run]").splitlines()[2]
    # What Setup copied elsewhere first it does not know to take away.
    assert all(f'"{{app}}\\{name}"' in _script("[UninstallDelete]", "[Icons]") for name in ("mibo.exe", "_internal", "*.txt"))
    done = _script("procedure CurStepChanged", "\nend;")
    assert "ssPostInstall" in done and done.index("DeleteFile") < done.index("DelTree")
    ended = _script("procedure GoBack", "\nend;")
    assert ended.index("PutBack") < ended.index("Exec(")
    # The room asked for is measured from what is packed.
    assert '"/DAppMegabytes=$megabytes"' in (WINDOWS / "build.ps1").read_text(encoding="utf-8")


def test_the_app_is_asked_to_close_only_once_the_new_version_is_unpacked():
    """Closed before the files were unpacked, nothing of Mibo was up for as long as that took (2026-12-28: "是更新完以后当前关闭了
    然后重启的这段时间很慢"); now the app stays open meanwhile and the gap is the swap and the new one's start."""
    prepare = _script("function PrepareToInstall", "\nend;")
    assert "WaitForSingleObject" not in prepare and prepare.count("AppClosed(") == 1
    # Asked first thing at the swap, which comes once every file is unpacked: it runs before the first icon is made.
    swap = _script("procedure SwapIn;", "\nend;")
    assert swap.index("WaitForStarter") < swap.index("Reopened := Reopened or AppRuns") < swap.index("AppClosed(HomeNow)")
    assert swap.index("AppClosed(HomeNow)") < swap.index("TextsIn") and "BeforeInstall: SwapIn" in _script("[Icons]", "[Run]")
    # 0.6.0 and earlier, and an update at the person's quit, end the app themselves: it is waited for there, once, before
    # an app open then is taken for one opened meanwhile.
    wait = _script("procedure WaitForStarter;", "\nend;")
    assert wait.index("if Waited or") < wait.index("WaitForSingleObject(Process, 60000)") < wait.index("Reopened := AppRuns")
    # An update that stopped with the app still open opens no second one; the app says it (updates._run). One whose app
    # closed, asked or by itself, opens it again though a copy of another home runs (tools/update_e2e.py _other_home).
    back = _script("procedure GoBack;", "\nend;")
    kept = "(AppRuns and not Asked and (StrToIntDef(ExpandConstant('{param:WAITPID|0}'), 0) <= 0)) then\n    Exit;"
    assert back.index("or Installed or\n    " + kept) < back.index("Exec(")
    closes = _script("function AppClosed", "\nend;")
    assert closes.index("Asked := True;") < closes.index("Exec(Asks")


def test_the_installer_and_the_uninstaller_close_the_open_app_themselves():
    script = _script()
    assert "'quit --home \"' + Home" in script and "quit" in cli.COMMANDS
    # 0.5.0 does not know the word: an icon pressed during the update from it kept it open and the update did not install.
    closed = _script("function AppClosed", "\nend;")
    assert closed.index("{app}\\new\\mibo.exe") < closed.index("Exec(Asks,")
    uninstall = _script("procedure CurUninstallStepChanged", "\nend;")
    # Inno Setup's step after the question whether to uninstall, before a file goes.
    assert uninstall.index("usAppMutexCheck") < uninstall.index("AppClosed(DataHome(''))") < uninstall.index("Abort")
    # Checked as Setup starts, it would stop an update whose app is still closing.
    assert "AppMutex=" not in script


def test_the_uninstaller_takes_the_limits_away_as_they_are_then_and_the_data_only_on_a_yes():
    """[UninstallRun]'s checks are answered as Setup installs, before the stronger limits can be on."""
    assert "\n[UninstallRun]" not in _script()
    own = _script("procedure RemoveOwn;", "\nend;")
    assert own.index("if HardeningOn then") < own.index("netguard off") < own.index("erase --yes")
    assert "guards remove" in own and {"netguard", "guards", "erase"} <= set(cli.COMMANDS)
    # Turned off again, the record still lists when they were on (netguard.apply).
    looked = re.search(r"Pos\(#10'(.+)', String", _script("function HardeningOn", "\nend;")).group(1)
    past = {"on": False, "log": [{"at": 1, "on": True}]}
    assert f"\n{looked}" not in json.dumps(past, indent=1) and f"\n{looked}" in json.dumps({**past, "on": True}, indent=1)
    asked = _script("function ToErase", "\nend;")
    assert "not UninstallSilent and" in asked and "MB_DEFBUTTON2) = IDYES" in asked


def test_an_update_the_power_cuts_off_goes_on_at_the_next_sign_in():
    aside = _script("function SetAside", "\nend;")
    assert aside.index("GoOnAtSignIn(True)") < aside.index("Moved('mibo.exe', False)")
    ended = _script("procedure GoBack", "\nend;")
    assert ended.index("PutBack") < ended.index("GoOnAtSignIn(False)")
    # Windows takes a RunOnce command of 260 characters at most (its documentation of the key).
    assert "Length(Command) <= 260" in _script("procedure GoOnAtSignIn", "\nend;")
    # Uninstalled before that sign-in, Mibo must not come back at it.
    assert "RegDeleteValue(HKCU, '{#RunOnce}', 'Mibo')" in _script("procedure CurUninstallStepChanged", "\nend;")


def test_the_installers_own_messages_are_in_every_language_of_the_app(monkeypatch, tmp_path):
    """The update shows the installer's progress in the app's language (/LANG): Inno Setup has a language of that name for
    each of mibo/locales, and each says every message of this setup's own."""
    script = _script()
    named = dict(re.findall(r'^Name: "(\w+)"; MessagesFile: "(.+)"$', script, re.MULTILINE))
    locales = {path.stem.replace("-", "") for path in (ROOT / "mibo" / "locales").glob("*.json")}
    assert set(named) == locales
    said = {lang: dict(re.findall(rf"^{lang}\.(\w+)=(.+)$", script, re.MULTILINE)) for lang in named}
    for lang, own in (("zh", "ChineseSimplified.isl"), ("zhTW", "ChineseTraditional.isl")):
        said[lang] = dict(re.findall(r"^(\w+)=(.+)$", (WINDOWS / own).read_text(encoding="utf-8-sig"), re.MULTILINE))
    assert set(re.findall(r"CustomMessage\('(\w+)'\)", script)) <= set(said["en"])
    for lang in named:
        for name, text in said["en"].items():
            assert sorted(re.findall(r"%\d", text)) == sorted(re.findall(r"%\d", said[lang][name])), (lang, name)
    # Inno Setup reads a script as UTF-8 only with its byte order mark.
    assert (WINDOWS / "mibo.iss").read_bytes().startswith(b"\xef\xbb\xbf")
    for lang in ("zh-TW", "pt-BR", "en"):
        monkeypatch.setenv("UI_LANG", lang)
        assert f" /LANG={lang.replace('-', '')} " in updates.installer_command(tmp_path / "setup.exe", tmp_path)


def _failed(home: Path, log: str | None) -> dict:
    folder = home / "runtime" / "updates"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "state.json").write_text(json.dumps({"pending": {"version": "99.0.0", "from": updates.__version__}}))
    if log is not None:
        (folder / "setup.log").write_text(log, encoding="utf-8-sig")
    updates.settle(home)
    return updates.outcome(home)


def test_an_update_that_did_not_install_says_why_from_the_installers_log(tmp_path):
    """The person was told only that it failed (2026-12-28: "更新失败了一次不知道为啥"); the installer logs why it stops."""
    stopped = "2026-12-28 10:00:01.000   Mibo update stopped: in_use\n2026-12-28 10:00:02.000   Deinitializing Setup.\n"
    assert _failed(tmp_path / "a", stopped)["why"] == "in_use"
    # Never begun, or ended halfway (a power cut, a program that ended it): nothing in it says that, so its end is looked for.
    assert _failed(tmp_path / "b", None)["why"] == "not_run"
    assert _failed(tmp_path / "c", "2026-12-28 10:00:01.000   Starting the installation process.\n")["why"] == "cut_off"
    # Ended by Inno Setup for a reason of its own.
    assert _failed(tmp_path / "d", "2026-12-28 10:00:02.000   Deinitializing Setup.\n")["why"] == ""
    ok = tmp_path / "f"
    (ok / "runtime" / "updates").mkdir(parents=True)
    (ok / "runtime" / "updates" / "state.json").write_text(json.dumps({"pending": {"version": updates.__version__, "from": "0.1.0"}}))
    updates.settle(ok)
    assert "why" not in updates.outcome(ok)


def test_each_reason_the_installer_gives_is_said_in_every_language():
    given = set(re.findall(r"Stopped\('(\w+)'\)", _script())) | {"not_run", "cut_off"}
    assert given == {"in_use", "held", "no_room", "not_run", "cut_off"}
    for path in (ROOT / "mibo" / "locales").glob("*.json"):
        words = json.loads(path.read_text(encoding="utf-8"))["setup_about"]
        assert set(words["failedWhy"]) == given, path.stem
        assert "{why}" in words["updateFailedBecause"] and "{current}" in words["updateFailedBecause"], path.stem
    # Each place it stops logs why before it ends.
    prepare = _script("function PrepareToInstall", "\nend;")
    assert prepare.index("Stopped('in_use')") < prepare.index("Stopped('held')") < prepare.index("Stopped('no_room')")
    swap = _script("procedure SwapIn;", "\nend;")
    assert swap.index("Stopped('in_use')") < swap.index("SuppressibleMsgBox") < swap.index("ExitProcess")


def test_the_releases_update_test_can_lower_this_version(tmp_path, monkeypatch):
    """tools/update_e2e.py changes a copy of these files by their text before the release tries the update on it."""
    for name in ("pyproject.toml", "mibo/__init__.py", "mibo/updates.py"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    monkeypatch.syspath_prepend(ROOT / "tools")
    tool = runpy.run_path(str(ROOT / "tools" / "update_e2e.py"))
    tool["lower"](tmp_path)
    text = (tmp_path / "mibo" / "updates.py").read_text(encoding="utf-8")
    reach = text[text.index("async def _reach"):]
    assert reach.index(f'if url.startswith("{tool["STANDIN"]}/")') < reach.index("urlsplit(url)")
    assert 'SIGNING_KEY = ""' in text and "github.com/wangkant/mibo/releases/download" not in text
    compile(text, "updates.py", "exec")


def test_the_start_after_an_update_says_what_became_of_it_once(tmp_path, monkeypatch):
    folder = tmp_path / "runtime" / "updates"
    folder.mkdir(parents=True)
    (folder / "state.json").write_text(json.dumps({"pending": {"version": updates.__version__, "from": "0.1.0"}}))
    (folder / "mibo-9.9.9-setup.exe").write_bytes(b"x")
    (folder / "setup.log").write_text("ok")
    (folder / "mibo-9.9.9-setup.exe.1a2b.part").write_bytes(b"x")
    updates.settle(tmp_path)
    found = updates.outcome(tmp_path)
    assert found.pop("at") and found == {"version": updates.__version__, "from": "0.1.0", "ok": True,
                                         "url": updates.RELEASE_URL.format(version=updates.__version__)}
    workspace = welcome.Workspace(tmp_path)
    try:
        assert workspace.summary()["updated"]["ok"] is True, "the chat says it in one line"
    finally:
        workspace.close()
    _gone_but_state(folder)
    updates.settle(tmp_path)
    assert updates.outcome(tmp_path)["ok"], "a start at sign-in shows no window: said until it is closed"
    monkeypatch.setattr(updates, "SAID_FOR_S", 0)
    updates.settle(tmp_path)
    assert updates.outcome(tmp_path) is None, "nor for ever"


def test_a_newer_version_installed_any_other_way_is_said_too(tmp_path, monkeypatch):
    """By hand, from the disk image or with pip nothing was recorded before; the last run's version is."""
    updates.settle(tmp_path)
    assert updates.outcome(tmp_path) is None, "a new home was not updated"
    updates.settle(tmp_path)
    assert updates.outcome(tmp_path) is None
    earlier = updates.__version__
    monkeypatch.setattr(updates, "__version__", "99.0.0")
    updates.settle(tmp_path)
    assert (updates.outcome(tmp_path)["from"], updates.outcome(tmp_path)["version"]) == (earlier, "99.0.0")
    updates.dismiss(tmp_path)
    updates.settle(tmp_path)
    assert updates.outcome(tmp_path) is None, "closed, it is not said again"
    monkeypatch.setattr(updates, "__version__", earlier)
    updates.settle(tmp_path)
    assert updates.outcome(tmp_path) is None, "an older version put back is no update"


def test_a_home_from_before_the_record_is_told_and_a_later_version_than_the_one_begun_is_no_failure(tmp_path):
    (tmp_path / "runtime").mkdir()
    (tmp_path / "runtime" / db.FILE).write_bytes(b"")
    updates.settle(tmp_path)
    assert updates.outcome(tmp_path)["ok"] and updates.outcome(tmp_path)["version"] == updates.__version__
    updates._save(tmp_path, pending={"version": "0.0.1", "from": "0.0.0"})
    updates.settle(tmp_path)
    assert updates.outcome(tmp_path)["version"] == updates.__version__ and updates.outcome(tmp_path)["ok"]


def test_an_update_that_did_not_install_keeps_its_log_and_says_this_version(tmp_path, monkeypatch):
    folder = tmp_path / "runtime" / "updates"
    folder.mkdir(parents=True)
    (folder / "state.json").write_text(json.dumps({"pending": {"version": "99.0.0", "from": updates.__version__}}))
    (folder / "setup.log").write_text("failed")
    (folder / "mibo-99.0.0-setup.exe").write_bytes(b"x")
    updates.settle(tmp_path)
    found = updates.outcome(tmp_path)
    assert found["ok"] is False and found["url"].endswith("/v99.0.0")
    _gone_but_state(folder, "setup.log")
    updates.dismiss(tmp_path)
    assert updates.outcome(tmp_path) is None


def _gone_but_state(folder: Path, *kept: str) -> None:
    deadline = time.monotonic() + 5
    while sorted(p.name for p in folder.iterdir()) != sorted({"state.json", *kept}):
        assert time.monotonic() < deadline, sorted(p.name for p in folder.iterdir())
        time.sleep(0.01)


def test_the_signature_check_is_rfc_8032s():
    # RFC 8032, 7.1, test 1: the empty message.
    public = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
    signature = bytes.fromhex("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e"
                              "39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
    assert ed25519.verify(public, b"", signature)
    assert not ed25519.verify(public, b"x", signature)
    assert not ed25519.verify(public, b"", signature[:32] + (int.from_bytes(signature[32:], "little")
                                                             + ed25519.L).to_bytes(32, "little"))
    assert not ed25519.verify(public[:31], b"", signature)
    assert updates.SIGNING_KEY == "" or len(base64.b64decode(updates.SIGNING_KEY)) == 32


def test_the_release_signs_its_checksums_and_tries_the_update_before_publishing():
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8"))
    windows = [step.get("run", "") for step in workflow["jobs"]["windows-installer"]["steps"]]
    assert any("tools/update_e2e.py run" in run for run in windows)
    for job in ("build", "windows-installer"):
        assert any("tools/upgrade_e2e.py" in step.get("run", "") for step in workflow["jobs"][job]["steps"]), job
    assert "windows-installer" in workflow["jobs"]["github-release"]["needs"]
    assert "windows-installer" in workflow["jobs"]["pypi"]["needs"]
    signing = [step for step in workflow["jobs"]["github-release"]["steps"] if step.get("name") == "Sign SHA256SUMS.txt"]
    assert signing and signing[0]["env"] == {"RELEASE_SIGNING_KEY": "${{ secrets.RELEASE_SIGNING_KEY }}"}
    assert "pkeyutl -verify" in signing[0]["run"] and "SHA256SUMS.txt.sig" in signing[0]["run"]
    # An installed copy takes no release without its signature, so none goes out without one.
    assert updates.SIGNING_KEY and "exit 0" not in signing[0]["run"]
