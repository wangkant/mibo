"""The settings model (settingsfile.Settings) declares every setting the code reads, in every folder of the
package and the tools, and every setting a log line tells the person to change exists."""
from __future__ import annotations

import ast
import re
import warnings
from pathlib import Path

import pytest

from mibo.store.settingsfile import Settings

ROOT = Path(__file__).resolve().parents[3]
READERS = {"env_int", "env_float", "env_bool", "env_str", "env_csv"}

# Variables the system or another program owns, read but never a Mibo setting, and the one that names the home
# the settings file is in.
NOT_SETTINGS = {
    "AGENT_HOME",
    "PATH", "TEMP", "USERPROFILE", "COMPUTERNAME",
    # Windows' own folder, read to tell its programs from the person's (desk/names.py).
    "SYSTEMROOT",
    # The person's AppData folders, where shell/guards.py finds the places it closes to commands.
    "APPDATA", "LOCALAPPDATA",
    # Python's own search path, which the measuring scripts' scratch homes extend (tools/scratchhome.py).
    "PYTHONPATH",
    # The OpenAI SDK's own variable, read to know whose key OPENAI_API_KEY is (panels/detect.py).
    "OPENAI_BASE_URL",
    # A hosted runner's own scratch folder, where the sandbox suites keep their homes (tools/sandbox/_suite.py).
    "RUNNER_TEMP",
    # Set on a hosted runner alone, where the shortcut is pressed with real keys (tools/pill_check.py).
    "GITHUB_ACTIONS",
    # What the app tells a script in the workshop as it starts it (shell/workshop.py).
    "MIBO_BENCH_MARK", "MIBO_BENCH_SECONDS",
    # The freedesktop base folders: the Trash is in the data folder (shell/trash.py).
    "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_DATA_DIRS",
}
# Switches the measuring scripts and benches set, kept out of the settings model until the author
# decides otherwise.
SWITCHES = {
    "SHELL_OPEN_DRY",  # tools/measure/computer_tasks.py: report what would open, open nothing
    "TOOL_CALLS",  # =written: written tool calls for an endpoint whose own are poor
    "SANDBOX_MODEL_KEY", "SANDBOX_BUDGET",  # the sandbox workflow's real-model run and its spending cap
    "BENCH_DAY", "BENCH_WEB",  # tools/measure/offline.py: a benchmark's own day, and the bridge that holds its own web
}


def _sources() -> list[Path]:
    return sorted(path for folder in ("mibo", "tools") for path in (ROOT / folder).rglob("*.py")
                  if "__pycache__" not in path.parts)


def _tree(path: Path) -> ast.Module:
    # A source's own escape warnings are its business, not this scan's.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        warnings.simplefilter("ignore", DeprecationWarning)
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _reads_the_environment(call: ast.Call) -> bool:
    fn = call.func
    if isinstance(fn, ast.Name):
        return fn.id in READERS
    if not isinstance(fn, ast.Attribute):
        return False
    if fn.attr in READERS:
        return True
    if fn.attr == "getenv":
        return isinstance(fn.value, ast.Name) and fn.value.id == "os"
    return (fn.attr == "get" and isinstance(fn.value, ast.Attribute) and fn.value.attr == "environ"
            and isinstance(fn.value.value, ast.Name) and fn.value.value.id == "os")


@pytest.fixture(scope="module")
def scanned() -> tuple[dict[str, str], list[str]]:
    """One walk over the sources: each upper-case name the code reads from the environment, with the first place it
    does; and each name like a setting's in a log line under mibo/ that the settings model does not know, with its
    place. Each tree is read once for both and none is kept."""
    known = set(Settings.model_fields) | {"AGENT_HOME"}
    name = re.compile(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]*[A-Z0-9]\b")
    read: dict[str, str] = {}
    unknown: list[str] = []
    for path in _sources():
        where, logged = path.relative_to(ROOT).as_posix(), path.parts[len(ROOT.parts)] == "mibo"
        for node in ast.walk(_tree(path)):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            if (_reads_the_environment(node) and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str) and node.args[0].value.isupper()):
                read.setdefault(node.args[0].value, f"{where}:{node.lineno}")
            if (logged and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "logger"):
                unknown += [f"{where}:{node.lineno} {setting}" for part in ast.walk(node.args[0])
                            if isinstance(part, ast.Constant) and isinstance(part.value, str)
                            for setting in name.findall(part.value) if setting not in known]
    return read, unknown


def test_every_setting_the_code_reads_is_declared_and_described(scanned) -> None:
    read, _ = scanned
    documented = set(Settings.model_fields)
    assert len(read) > 30, "the scan found the settings at all"
    missing = sorted(f"{key} ({where})" for key, where in read.items()
                     if key not in documented | NOT_SETTINGS | SWITCHES)
    assert missing == [], "declare these on settingsfile.Settings"
    assert [name for name, field in Settings.model_fields.items() if not field.description] == []
    # The two lists only name what the code still reads.
    assert sorted((NOT_SETTINGS | SWITCHES) - set(read)) == []


def test_settings_named_in_log_messages_exist(scanned) -> None:
    """A log line that tells the person to change a setting names one the settings model knows."""
    _, unknown = scanned
    assert unknown == []
