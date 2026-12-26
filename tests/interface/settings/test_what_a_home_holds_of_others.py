"""A backup takes, a restore writes and a reset deletes only what the app itself keeps in its home (panels/desk.py OWN).
The rest is not its own: a clone Mibo runs from is its home too, --home may name a folder that holds other files, and
Python, started in the home, would import code an archive put there."""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

import mibo
from mibo.connectors import mcp_tools
from mibo.panels import desk
from mibo.shell import netguard
from mibo.store import secretstore, settingsfile
from mibo.store.storage import atomic_write_text

THEIRS = ("pyproject.toml", "mibo/__init__.py", "data/market/notes.json", ".git/HEAD", ".venv/bin/python",
          "env/pyvenv.cfg", "work-of-mine.patch")


def _files(home: Path) -> set[str]:
    return {path.relative_to(home).as_posix() for path in home.rglob("*") if path.is_file()}


def _write(home: Path, *names: str) -> None:
    for name in names:
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_text("{}", encoding="utf-8")


def _start(home: Path, asked: dict) -> None:
    atomic_write_text(home.joinpath(*desk.PENDING), json.dumps(asked))
    desk.apply_pending(home)


def test_a_clone_mibo_runs_from_keeps_the_program_through_a_backup_a_restore_and_a_reset(tmp_path):
    home, kept = tmp_path / "mibo", ("persona.txt", "avatar.png", "mcp.json", "skills/notes/SKILL.md", "runtime/person.json")
    _write(home, *THEIRS, *kept)
    settingsfile.write(home, {"PERSONA_NAME": "Ann"})
    made = desk.write(home, tmp_path / "out", False)
    with zipfile.ZipFile(made) as archive:
        assert set(archive.namelist()) == {desk.MANIFEST, "settings.json", *kept}
    (home / "persona.txt").write_text("later", encoding="utf-8")
    _start(home, {"restore": str(made)})
    assert json.loads(home.joinpath(*desk.RESTORED).read_text(encoding="utf-8")) == {"error": ""}
    assert (home / "persona.txt").read_text(encoding="utf-8") == "{}" and set(THEIRS) <= _files(home)
    _start(home, {"reset": True})
    assert {name for name in _files(home) if not name.startswith("backups/")} == set(THEIRS)


def test_an_archive_puts_no_code_beside_the_homes_own_files(tmp_path):
    home, planted = tmp_path / "home", {"mibo/__main__.py", "httpx.py", "pyproject.toml"}
    _write(home, "persona.txt")
    with zipfile.ZipFile(tmp_path / "changed.zip", "w") as archive:
        archive.writestr(desk.MANIFEST, "{}")
        for name in ("persona.txt", *planted):
            archive.writestr(name, "theirs")
    _start(home, {"restore": str(tmp_path / "changed.zip")})
    assert (home / "persona.txt").read_text(encoding="utf-8") == "theirs" and not planted & _files(home)


def test_a_reset_keeps_the_record_of_the_limits_windows_still_holds(tmp_path):
    """Without it Settings would call them off, and the uninstaller would leave them (packaging/windows/mibo.iss)."""
    home, record = tmp_path / "home", f"runtime/desktop/{netguard.RECORD}"
    _write(home, "persona.txt", record)
    _start(home, {"reset": True})
    assert _files(home) == {record}


def test_what_the_settings_place_elsewhere_in_the_home_is_its_own_too(tmp_path):
    home = tmp_path / "home"
    _write(home, "state/person.json", "characters/ann.txt", "other/person.json")
    settingsfile.write(home, {"AGENT_RUNTIME_DIR": "state", "PERSONA_FILE": "characters/ann.txt"})
    assert {name for _, name in desk.members(home)} == {"settings.json", "state/person.json", "characters/ann.txt"}


def test_every_name_the_app_writes_at_the_top_of_a_home_is_one_of_its_own():
    """One added in the code and not in OWN would be missing from every backup and left behind by every reset."""
    package = Path(mibo.__file__).parent
    top = re.compile(r"(?:\bhome|Path\(home\)) / f?\"([^\"/]+)\"")
    named = {found for path in package.rglob("*.py") if path.name != "mcp_market.py"
             for found in top.findall(path.read_text(encoding="utf-8"))}
    assert {"persona.txt", "runtime", "skills", "library", "avatar.{kind}", ".{FILE}.lock"} <= named
    # Read there when the person put it there (store/paths.py), and never the program's own of a clone.
    named -= {"data"}
    named |= {settingsfile.FILE, settingsfile.OLD, secretstore.FILE, mcp_tools.CONFIG_FILE}
    written = {name.replace("{FILE}", settingsfile.FILE).replace("{OLD}", settingsfile.OLD) for name in named}
    assert [name for name in sorted(written) if not desk.OWN.fullmatch(name)] == []
