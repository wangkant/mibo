"""A file with the internet zone's Mark of the Web is never started for the person in the full set; in the lean set it
starts only on their yes, asked on its own every time as code nobody read (cardwait.UNREAD), with no reviewer and no
earlier yes passing it, as a command that runs it is (shell/panel.py `_risk`). Whatever names it (desk/panel.py
`what_runs`): a shortcut is judged by what it starts, the script it hands its program and a .url's file as well as
itself; and a shortcut that hands a command to an interpreter or a system tool is that command, never the program the
person named. (2026-11-23 review of 8b57f6f: a Desktop shortcut to a downloaded tool.exe and one to a downloaded .hta
were started by name with no question, as only the .lnk itself was checked.)

The Desktop, Start and Downloads are stand-ins in a temp folder; a shortcut is a text file naming what it starts and
its arguments. Nothing is started."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from mibo import guards
from mibo.cardwait import PLAIN_ALONE, UNREAD, reaches

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the app starts other programs on Windows only")


def from_the_web(path: Path, body: bytes = b"MZ") -> Path:
    path.write_bytes(body)
    with open(f"{path}:Zone.Identifier", "w", encoding="utf-8") as mark:
        mark.write("[ZoneTransfer]\nZoneId=3\n")
    return path


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    from mibo.desk import names, win32
    from mibo.shell import grants
    folders = {guid: str(tmp_path / name) for guid, name in ((win32.PROGRAMS[0], "Start"), (win32.PROGRAMS[1], "Common"),
                                                               (grants.KNOWN[2][1], "Desktop"))}
    for folder in (*folders.values(), str(tmp_path / "Downloads")):
        Path(folder).mkdir()
    monkeypatch.setattr(grants, "known_folder", lambda guid: folders.get(guid, ""))
    monkeypatch.setattr(win32, "link_reader", lambda: lambda path, field="TargetPath": path if path.endswith(".exe")
                        else "" if path.endswith(".url")
                        else Path(path).read_text(encoding="utf-8").split("|")[field != "TargetPath"])
    monkeypatch.setattr(win32, "link_arguments", lambda path: Path(path).read_text(encoding="utf-8").split("|")[1]
                        if path.endswith(".lnk") else "", raising=False)
    monkeypatch.setattr(win32, "start_apps", list)
    monkeypatch.setattr(win32, "app_paths", list)
    monkeypatch.setattr(names, "open_windows", list)
    monkeypatch.setattr(names, "_apps", (0.0, []))
    started = []
    monkeypatch.setattr(win32, "open_file", started.append)
    monkeypatch.setattr(win32, "open_app", started.append)
    return SimpleNamespace(desk=tmp_path / "Desktop", downloads=tmp_path / "Downloads", started=started)


def a_desk(cards: list | None = None, yes: bool | None = False, reviewed: list | None = None):
    """A Desk with no app behind it: each question joins `cards` with the chat it is asked in and is answered `yes`
    (None: nobody answers), each reviewer call joins `reviewed`."""
    from mibo.desk import names
    from mibo.desk.panel import Desk
    names._apps = (0.0, [])
    asked = [] if cards is None else cards
    desk = Desk.__new__(Desk)
    vars(desk).update(grants=SimpleNamespace(blocked_by=lambda program: "", log=lambda entry: None),
                      ask=lambda card, conversation="": asked.append({**card, "chat": conversation}) or (
                          None if yes is None else {"yes": yes}),
                      lang="en", hands=None,
                      review=lambda action: (reviewed if reviewed is not None else []).append(action),
                      kinds=SimpleNamespace(of=lambda exe, start=(): "other"))
    return desk


def launch(name: str, cards: list | None = None, yes: bool | None = False, reviewed: list | None = None) -> dict:
    """`name` started as use_program starts an entry of Start or the Desktop."""
    from mibo.desk import names
    return a_desk(cards, yes, reviewed)._launch(names.find(name).app)


def held(name: str, guard_set: str) -> bool:
    """Refused with no question in the full set; in the lean set asked once, on its own as code nobody read, and a no
    starts nothing."""
    cards = []
    result = launch(name, cards)
    if guard_set == guards.LEAN:
        return result["status"] == "declined" and [card["risk"] for card in cards] == [UNREAD]
    return result["status"] == "refused" and cards == []


def test_a_shortcut_to_what_came_from_the_web_never_starts_it(desktop, guard_set):
    tool = from_the_web(desktop.downloads / "tool.exe")
    page = from_the_web(desktop.downloads / "invoice.hta", b"<script></script>")
    script = from_the_web(desktop.downloads / "setup.py", b"print(1)")
    (desktop.desk / "Notes.lnk").write_text(f"{tool}|", encoding="utf-8")
    (desktop.desk / "Invoice.lnk").write_text(f"{page}|", encoding="utf-8")
    (desktop.desk / "Setup.lnk").write_text(f'C:\\Python313\\python.exe|"{script}"', encoding="utf-8")
    (desktop.desk / "Report.url").write_text(f"[InternetShortcut]\nURL=file:///{tool.as_posix()}\n", encoding="utf-8")
    for name in ("Notes", "Invoice", "Report"):
        assert held(name, guard_set), name
    cards = []
    result = launch("Setup", cards)
    if guard_set == guards.LEAN:
        # A shortcut that hands the script to its interpreter is that command, asked as code nobody read there.
        assert result["status"] == "unfound" and str(script) in result["line"] and cards == []
    else:
        assert result["status"] == "refused" and cards == []
    assert desktop.started == []


def test_a_shortcut_that_hands_a_command_to_a_shell_is_not_the_program_named(desktop):
    (desktop.desk / "Backup.lnk").write_text(
        "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe|-NoProfile -Command Remove-Item ~\\Documents -Recurse",
        encoding="utf-8")
    result = launch("Backup")
    assert result.get("status") not in ("done", "ok", None) and "hwnd" not in result and desktop.started == []


def test_a_file_url_a_share_a_risky_document_and_an_address_handed_to_explorer_are_never_started(desktop, guard_set):
    """(2026-11-23 review of 0368fcc: a .url to file://localhost/ named a downloaded .hta and one to another
    computer's share were opened, Word was started on a downloaded .docm, and Explorer on a web address.)"""
    page = from_the_web(desktop.downloads / "invoice.hta", b"<script></script>")
    macro = from_the_web(desktop.downloads / "report.docm", b"x")
    (desktop.desk / "Local.url").write_text(f"[InternetShortcut]\nURL=file://localhost/{page.as_posix()}\n",
                                            encoding="utf-8")
    (desktop.desk / "Share.url").write_text("[InternetShortcut]\nURL=file://e.example/share/x.exe\n", encoding="utf-8")
    (desktop.desk / "Report.lnk").write_text(f"C:\\Program Files\\Microsoft Office\\WINWORD.EXE|{macro}",
                                             encoding="utf-8")
    (desktop.desk / "Remote.lnk").write_text("\\\\e.example\\share\\tool.exe|", encoding="utf-8")
    (desktop.desk / "Payload.lnk").write_text("C:\\Windows\\explorer.exe|https://e.example/payload.exe",
                                              encoding="utf-8")
    for name in ("Share", "Remote"):
        cards = []
        assert launch(name, cards)["status"] == "refused" and cards == [], name
    for name in ("Local", "Report"):
        assert held(name, guard_set), name
    assert launch("Payload")["status"] == "unfound"
    assert desktop.started == []


@pytest.mark.parametrize("name", ["disk.iso", "disk.img", "disk.vhdx", "box.wsb", "notes.one", "addin.vsto",
                                  "db.accde", "card.pub"])
def test_a_downloaded_disk_image_sandbox_or_notebook_file_is_never_started(desktop, name, guard_set):
    """A disk image mounts and shows what is inside it with no mark, a .wsb starts a sandbox with what it names and a
    OneNote, Office add-in, Access or Publisher file runs what it holds. A document of their own sort is opened."""
    from mibo import crossing
    risky = from_the_web(desktop.downloads / name, b"x")
    assert crossing.downloaded(str(risky))
    (desktop.desk / "Risky.lnk").write_text(f"{risky}|", encoding="utf-8")
    assert held("Risky", guard_set) and desktop.started == []
    for plain in ("contract.docx", "quote.xlsx", "invoice.pdf", "page.html"):
        assert not crossing.downloaded(str(from_the_web(desktop.downloads / plain, b"x"))), plain


def test_a_link_to_a_page_opens_in_the_apps_browser_never_by_windows(desktop):
    (desktop.desk / "News.url").write_text("[InternetShortcut]\nURL=https://news.example.com/today\n", encoding="utf-8")
    result = launch("News")
    assert result["status"] == "unfound" and "https://news.example.com/today" in result["line"]
    assert desktop.started == []


def browser_download(path: Path, body: bytes) -> Path:
    """A file as a browser saves it: the internet zone with the page and the address it came from."""
    path.write_bytes(body)
    with open(f"{path}:Zone.Identifier", "w", encoding="utf-8") as mark:
        mark.write("[ZoneTransfer]\nZoneId=3\nReferrerUrl=https://files.example.com/\n"
                   f"HostUrl=https://files.example.com/{path.name}\n")
    return path


def test_what_a_command_or_a_browser_downloaded_starts_in_the_lean_set_only_on_a_yes_asked_each_time(
        desktop, guard_set, monkeypatch):
    """A program a command downloaded (shell/panel.py `mark_fetched`) and a page and a document a browser saved, started
    through a shortcut, through the program a file is handed to, and through the file's own association."""
    from mibo.desk import panel
    from mibo.desk.operate import UNANSWERED
    from mibo.shell import panel as shell_panel
    from mibo.shell import read as reading
    monkeypatch.setattr(panel, "LAUNCH_S", 0.0)
    (desktop.downloads / "tool.exe").write_bytes(b"MZ")
    shell_panel.mark_fetched(reading.read("Invoke-WebRequest https://dl.example.com/tool.exe -OutFile tool.exe",
                                          str(desktop.downloads)))
    tool = desktop.downloads / "tool.exe"
    page = browser_download(desktop.downloads / "invoice.hta", b"<script></script>")
    macro = browser_download(desktop.downloads / "report.docm", b"x")
    (desktop.desk / "Tool.lnk").write_text(f"{tool}|", encoding="utf-8")
    (desktop.desk / "Report.lnk").write_text(f"C:\\Program Files\\Microsoft Office\\WINWORD.EXE|{macro}",
                                             encoding="utf-8")
    (desktop.desk / "Invoice.lnk").write_text(f"{page}|", encoding="utf-8")
    runs = {"Tool": tool, "Report": macro, "Invoice": page}
    for name, file in runs.items():
        if guard_set == guards.FULL:
            assert held(name, guard_set) and desktop.started == [], name
            continue
        cards, reviewed = [], []
        assert launch(name, cards, yes=False, reviewed=reviewed)["status"] == "declined" and desktop.started == []
        unanswered = launch(name, cards, yes=None, reviewed=reviewed)
        assert unanswered["status"] == "declined" and UNANSWERED in unanswered["line"] and desktop.started == []
        # A yes starts it once; the next start asks again, as no earlier yes reaches it.
        for n in (1, 2):
            assert launch(name, cards, yes=True, reviewed=reviewed)["status"] != "refused", name
            assert desktop.started == [str(desktop.desk / f"{name}.lnk")] * n, name
        desktop.started.clear()
        assert [(card["type"], card["kind"], card["risk"], card["files"]) for card in cards] == [
            ("desk_action", "open", UNREAD, [str(file)])] * 4, name
        assert reviewed == [] and not any(reaches(answered, UNREAD) for answered in ("act", "open", UNREAD))
        # Found for a look at its window (surface.py) it is asked the same, in the chat that looked.
        cards = []
        assert a_desk(cards)._open_place({"program": name, "conversation": "c-1"})["status"] == "declined", name
        assert [card["chat"] for card in cards] == ["c-1"] and desktop.started == [], name
    assert UNREAD in PLAIN_ALONE
