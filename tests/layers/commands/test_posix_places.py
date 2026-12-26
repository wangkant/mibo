"""The places rule on macOS and Linux (shell/posixplaces.py, joined in shell/grants.py). It was written for
Windows, where the profile and the other drives are open and the rest of the system drive is used by grant; off
Windows no path is under a Windows drive, so every place was open, to writes too, and nothing stood for AppData,
the system's own folders or Startup. Now: the profile, a mounted volume and the temporary folders are open; a
profile's Library is other programs' data; the system's trees are changed only on a yes each time and never
granted; launchd's, the desktop's, systemd's and cron's places run what is written there.

The path functions are pure and run on any system. The rule itself is read from the real `Grants` where the
system is not Windows."""
from __future__ import annotations

import os
import sys
import time

import pytest

from mibo.shell import grants as shell_grants
from mibo.shell import posixplaces, scratch
from mibo.shell.grants import DIRS_ENV, Grants, key_name, norm, parts_of

HOME = "/Users/lin"
TEMPS = ["/private/tmp", "/private/var/folders/ab/xyz/T"]
posix = pytest.mark.skipif(sys.platform == "win32", reason="the rule for macOS and Linux, read from the real paths")


def _parts(path: str) -> list[str]:
    return [p for p in path.lower().split("/") if p]


def test_the_profile_a_mounted_volume_and_the_temporary_folders_are_open_and_nothing_else():
    def is_open(path: str) -> bool:
        return posixplaces.open_place(path, HOME, TEMPS)

    assert is_open(HOME) and is_open(HOME + "/Documents/a.txt")
    assert is_open("/Volumes/Backup/a.txt") and is_open("/media/lin/usb/a.txt") and is_open("/mnt/data/a.txt")
    assert is_open("/run/media/lin/usb/a.txt")
    assert is_open("/private/tmp/a.txt") and is_open("/private/var/folders/ab/xyz/T/a.txt")
    # The folder the volumes are mounted in is no volume; another account, the system's trees, the caches beside
    # the temporary folder and a name that only begins like the profile are not open.
    for path in ("/Volumes", "/mnt", "/Users/other/a.txt", "/Users/linda/a.txt", "/etc/hosts", "/opt/tool/a.txt",
                 "/Applications/Notes.app", "/private/var/folders/ab/xyz/C/cache.db", "/run/user/1000/keyring/control",
                 "/", "/srv/www/index.html"):
        assert not is_open(path), path
    # By the paths as grants.norm gives them: on Linux another case is another folder, and is asked for; on macOS
    # every spelling is folded first, the volumes' folder too.
    assert not is_open("/users/lin/Documents/a.txt") and is_open("/volumes/backup/a.txt")


def test_the_systems_own_trees_are_the_systems_and_its_key_places_are_secrets():
    def system(path: str) -> bool:
        return posixplaces.system(path, HOME, TEMPS)

    for path in ("/etc/hosts", "/usr/local/bin/tool", "/Library/Preferences/x.plist", "/Applications/Notes.app/x",
                 "/opt/tool/a", "/var/log/system.log", "/private/etc/hosts", "/SYSTEM/Library/x"):
        assert system(path), path
    for path in (HOME + "/a.txt", "/private/tmp/a.txt", "/run/media/lin/usb/a.txt", "/Volumes/Backup/etc/hosts",
                 "/data/a.txt"):
        assert not system(path), path
    # A service account whose profile is inside one of those trees still has a profile.
    assert not posixplaces.system("/var/lib/svc/notes/a.txt", "/var/lib/svc", [])
    for path in ("/etc/shadow", "/etc/sudoers.d/90-x", "/etc/ssh/ssh_host_rsa_key", "/Library/Keychains/System.keychain",
                 "/private/etc/master.passwd", "/proc/1234/environ", "/ETC/SHADOW", "/var/lib/sss/db/cache_x.ldb",
                 "/var/lib/sss/keytabs/x", "/var/lib/sss/secrets/secrets.ldb"):
        assert posixplaces.secret(path), path
    # Where ls and whoami find the names of a company's accounts.
    assert not posixplaces.secret("/var/lib/sss/mc/passwd")
    assert not posixplaces.secret("/etc/hosts") and not posixplaces.secret(HOME + "/a.txt")


def test_a_profiles_library_is_other_programs_data_wherever_it_is_and_the_cloud_drives_in_it_are_theirs():
    def library(path: str) -> int:
        return posixplaces.library(_parts(path), _parts(HOME))

    assert library(HOME + "/Library/Application Support/Google/Chrome/Default/History") == 2
    assert library(HOME + "/Library") == 2 and library(HOME + "/Library/Keychains/login.keychain-db") == 2
    # Another account's, a backup's on another disk, and in another case.
    assert library("/Users/other/Library/Mail/V10/x.emlx") == 2
    assert library("/Volumes/Backup/Users/lin/Library/Messages/chat.db") == 4
    assert library("/users/lin/library/Safari/History.db") == 2
    # On Linux a snap's own files; the rest of a Linux profile's program data is in dot folders, closed already.
    assert posixplaces.library(_parts("/home/lin/snap/chromium/common/chromium/Default/History"), _parts("/home/lin")) == 2
    assert library("/home/other/snap/firefox/common/x") == 2
    # iCloud Drive and the other programs' cloud drives are files of theirs.
    assert library(HOME + "/Library/Mobile Documents/com~apple~CloudDocs/notes.txt") == -1
    assert library(HOME + "/Library/CloudStorage/OneDrive-Personal/a.docx") == -1
    # A folder that is only named so, and the system's own Library (the system's, by its tree).
    assert library(HOME + "/Documents/Library/a.txt") == -1 and library("/Library/Fonts/a.ttf") == -1
    assert library("/home/lin/Music/Library/a.mp3") == -1


def test_what_other_programs_keep_secret_is_told_from_the_rest_of_what_they_keep():
    def kept(path: str) -> bool:
        parts = _parts(path)
        return posixplaces.programs_secret(parts[posixplaces.library(parts, _parts(HOME)):])

    support = HOME + "/Library/Application Support"
    for path in (HOME + "/Library/Keychains/x", HOME + "/Library/Group Containers/x/y", support + "/Signal/config.json",
                 support + "/Google/Chrome/Default/Sessions/x", support + "/Microsoft/Teams/x",
                 "/home/lin/snap/slack/current/x", "/home/lin/snap/tool/12/.config/x"):
        assert kept(path), path
    for path in (HOME + "/Library/Caches/x", support + "/Microsoft/x", support + "/Signals/x", "/home/lin/snap/tool/12/x",
                 HOME + "/Library"):
        assert not kept(path), path
    # The folders above them, which the wall goes through to close them.
    for path, leads in ((HOME + "/Library", True), (support + "/Microsoft", True), (support + "/Signal", False),
                        (HOME + "/Library/Caches", False), (HOME + "/Documents", False)):
        assert posixplaces.leads_to_secrets(_parts(path), _parts(HOME)) is leads, path


def test_the_places_that_run_what_is_written_there_by_themselves():
    def runs(path: str) -> str:
        return posixplaces.runs_later(_parts(path))

    for path in (HOME + "/Library/LaunchAgents/com.x.plist", "/Library/LaunchDaemons/com.x.plist",
                 "/Library/StartupItems/x/x", "/home/lin/.config/autostart/x.desktop", "/etc/xdg/autostart/x.desktop",
                 "/home/lin/.config/systemd/user/x.service", "/etc/systemd/system/x.service",
                 "/home/lin/.local/share/systemd/user/x.timer", "/etc/crontab", "/etc/cron.d/x", "/etc/cron.daily/x",
                 "/var/spool/cron/crontabs/lin", "/etc/rc.local", "/etc/init.d/x"):
        assert "runs what is written there" in runs(path), path
    # A file or a folder that is only named like one of them.
    for path in (HOME + "/Documents/crontab", HOME + "/Documents/cron.d", HOME + "/notes/launchagents/a.txt",
                 "/Volumes/usb/a.txt", "/tmp/a.txt"):
        assert runs(path) == "", path


@posix
def test_what_starts_with_the_desktop_is_read_as_any_other_file_and_changed_as_what_runs_later(tmp_path, monkeypatch):
    """(2026-12-24: the list of what starts by itself was refused as other programs' private data, and so was taking an entry out.)"""
    home = tmp_path / "home"
    (home / ".config" / "autostart").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    blocked = Grants(tmp_path / "desk", tmp_path / "app").places.blocked
    entry = norm(str(home / ".config" / "autostart" / "tool.desktop"))
    assert blocked(entry, False) == blocked(os.path.dirname(entry), False) == blocked(entry, True, receives=False) == ""
    assert blocked(entry, True) == "system"
    for name in (".config/other/a", ".config/autostart/id_rsa", ".config"):
        assert blocked(norm(str(home / name)), False) == "secrets", name


def test_a_keychain_a_browsers_cookie_file_and_a_ticket_cache_are_key_files_by_name_on_any_system():
    """The name lists are one for every system (grants.SECRET_NAMES, SECRET_STARTS, SECRET_SUFFIXES): what is never
    read is also never named in a command's output."""
    from mibo.shell.grants import SECRET_NAMES, SECRET_STARTS, SECRET_SUFFIXES
    from mibo.shell.run import HIDDEN, hide_secret_names

    assert ".keychain-db" in SECRET_SUFFIXES and "krb5cc_" in SECRET_STARTS
    assert {"cookies.sqlite", "cookies.binarycookies"} <= set(SECRET_NAMES)
    listed = ["a.txt", "login.keychain-db", "cookies.sqlite", "Cookies.binarycookies", "krb5cc_1000", "notes.keychain-dbx"]
    assert hide_secret_names("\n".join(listed)).splitlines() == ["a.txt", HIDDEN, HIDDEN, HIDDEN, HIDDEN,
                                                                 "notes.keychain-dbx"]


def test_a_long_line_with_no_key_file_in_it_is_passed_over_at_once():
    from mibo.shell.output import HIDDEN, hide_secret_names

    lines = ["a," * 2000, "QUJD+/x" * 570, "a/" * 2000, "12.5,abc," * 440]
    began = time.monotonic()
    assert [hide_secret_names(line) for line in lines * 25] == lines * 25
    # Looked at character by character these take over ten seconds.
    assert time.monotonic() - began < 3
    assert hide_secret_names("a," * 1500 + " /home/me/ID_RSA").endswith(HIDDEN)


def test_off_windows_a_long_s_does_not_hide_a_key_file(monkeypatch):
    # macOS opens id_rsa by a name spelled with a long s.
    monkeypatch.setattr(shell_grants, "WINDOWS", False)
    assert key_name("id_r\u017fa") and parts_of("/Users/lin/.\u017f\u017fh/x")[-2:] == [".ssh", "x"]
    assert not key_name("notes.txt")
    monkeypatch.setattr(shell_grants, "WINDOWS", True)
    assert not key_name("id_r\u017fa") and parts_of("C:/a/ID_RSA. ") == ["c:", "a", "id_rsa"]


@pytest.fixture
def places(tmp_path, monkeypatch):
    """A stand-in profile with a folder beside it. The tests' own folder is inside a temporary folder, which is
    open, and on a Mac inside /private, the system's: neither is counted here, so the folder beside the profile is
    like any other on the disk."""
    profile, elsewhere = tmp_path / "profile", tmp_path / "elsewhere"
    profile.mkdir()
    elsewhere.mkdir()
    monkeypatch.setenv("HOME", str(profile))
    monkeypatch.setenv("USERPROFILE", str(profile))
    monkeypatch.setenv(DIRS_ENV, os.pathsep)
    monkeypatch.delenv("TMPDIR", raising=False)
    monkeypatch.setattr(posixplaces, "TEMPS", ())
    monkeypatch.setattr(posixplaces, "_SYSTEM_PLACES", tuple(p for p in posixplaces._SYSTEM_PLACES if p != "/private"))
    return profile, elsewhere


@posix
def test_off_windows_a_folder_outside_the_profile_is_closed_until_it_is_granted(places):
    profile, elsewhere = places
    grants = Grants(profile / "mibo" / "runtime" / "desktop", profile / "mibo")
    inside, outside = norm(profile / "Documents" / "a.txt"), norm(elsewhere / "a.txt")
    # Open to reads; with no folder granted, a change there is the reviewer's first.
    assert grants.open(inside) and not grants.open(inside, True) and grants.outside(inside)
    assert not grants.open(outside) and not grants.open(outside, True)
    assert not grants.open(norm("/etc/hosts")) and not grants.open(norm("/usr/share/dict/words"))
    assert grants.add(str(elsewhere)) == ""
    assert grants.open(outside) and grants.open(outside, True)
    # Taken back in Settings, it is closed again, the profile's own folder too.
    grants.remove(str(elsewhere))
    assert not grants.open(outside)


@posix
def test_off_windows_a_path_up_through_a_link_is_judged_where_it_opens(places):
    profile, elsewhere = places
    (elsewhere / "deep").mkdir()
    (elsewhere / "x.txt").write_text("x", encoding="utf-8")
    (profile / "x.txt").write_text("y", encoding="utf-8")
    (profile / "link").symlink_to(elsewhere / "deep", target_is_directory=True)
    through = f"{profile}/link/../x.txt"
    assert norm(through) == norm(elsewhere / "x.txt") and os.path.samefile(through, elsewhere / "x.txt")
    held = Grants(profile / "mibo" / "runtime" / "desktop", profile / "mibo")
    assert held.open(norm(profile / "x.txt")) and not held.open(norm(through))
    # A path with no link in it, one from the folder worked in and one that is not there are as they were.
    assert norm(f"{profile}/a/../x.txt") == norm(profile / "x.txt")
    assert norm("a/../b") == norm(os.path.join(os.getcwd(), "b"))


@posix
def test_off_windows_the_temporary_folders_are_open_as_windows_own_is(tmp_path, monkeypatch):
    profile = tmp_path / "profile"
    profile.mkdir()
    monkeypatch.setenv("HOME", str(profile))
    monkeypatch.setenv("USERPROFILE", str(profile))
    monkeypatch.setenv("TMPDIR", str(tmp_path / "t"))
    grants = Grants(profile / "mibo" / "runtime" / "desktop", profile / "mibo")
    # Open to reads, and a change there is the reviewer's first, as one in Windows' own is.
    for place in (norm(tmp_path / "t" / "a.txt"), norm("/tmp/a.txt")):
        assert grants.open(place) and not grants.open(place, True) and grants.outside(place), place
    # A file in the temporary folder is no drive's root and runs nothing.
    assert grants.places.blocked(norm("/tmp/a.txt"), True) == ""


@posix
def test_off_windows_library_is_other_programs_data_and_the_systems_trees_are_asked_every_time(places):
    profile, _elsewhere = places
    here = Grants(profile / "mibo" / "runtime" / "desktop", profile / "mibo").places
    blocked = here.blocked
    chrome = profile / "Library" / "Application Support" / "Google" / "Chrome"
    (chrome / "Default").mkdir(parents=True)
    (chrome / "Default" / "History").write_bytes(b"x")
    # Read: never. Changed: the person's yes each time. Looked at two levels down, whether a program is there.
    assert blocked(norm(chrome / "Default" / "History"), False) == "secrets"
    assert blocked(norm(chrome / "Default" / "Preferences"), True) == "system"
    assert blocked(norm(profile / "Library" / "Application Support" / "Google"), False, "look") == ""
    assert blocked(norm(chrome / "Default" / "History"), False, "look") == "secrets"
    # A keychain is a secret to a change too, and by its newer name.
    assert blocked(norm(profile / "Library" / "Keychains" / "login.keychain-db"), True) == "secrets"
    assert blocked(norm(profile / "Documents" / "old.keychain-db"), False) == "secrets"
    # What launchd runs at sign-in is a system step, in the profile's Library and anywhere else.
    assert blocked(norm(profile / "Library" / "LaunchAgents" / "com.x.plist"), True) == "system"
    assert "runs what is written there" in here.runs_later(
        norm(profile / "Documents" / "Library" / "LaunchAgents" / "com.x.plist"))
    # iCloud Drive is theirs.
    assert blocked(norm(profile / "Library" / "Mobile Documents" / "com~apple~CloudDocs" / "a.txt"), True) == ""
    # The system's own trees: read on a grant or a yes, changed only on a yes each time, never granted.
    # (/opt and /usr/share: real folders on both systems, and not where the tests' Python is.)
    assert blocked(norm("/opt/mibo-test/a.txt"), False) == "" and blocked(norm("/opt/mibo-test/a.txt"), True) == "system"
    assert here.grantable(norm("/usr/share")) == "system" and here.grantable(norm(profile)) == "wide"


@posix
def test_the_scratch_folders_are_one_accounts_alone_where_accounts_share_the_temporary_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(scratch, "BASE", tmp_path / "base")
    scratch.BASE.mkdir(mode=0o755)
    here = scratch.made(tmp_path / "home", "main")
    assert os.path.isdir(here) and scratch.BASE.stat().st_mode & 0o777 == 0o700
    # Another account's folder there, or a link of its, is neither worked in nor pruned.
    mine, theirs = os.getuid(), tmp_path / "Documents"
    (theirs / "old").mkdir(parents=True)
    monkeypatch.setattr(os, "getuid", lambda: mine + 1)
    assert scratch.made(tmp_path / "home", "main") == "" and scratch.prune(time.time() + 30 * 86400) == []
    monkeypatch.setattr(os, "getuid", lambda: mine)
    monkeypatch.setattr(scratch, "BASE", tmp_path / "link")
    scratch.BASE.symlink_to(tmp_path, target_is_directory=True)
    assert scratch.made(tmp_path / "home", "main") == "" and scratch.prune(time.time() + 30 * 86400) == []
    assert (theirs / "old").is_dir()
