"""Which programs the character may operate, decided here in code.

A program off the never list needs no grant; a row names it by what a title cannot fake (package family, path, signer
or hash). Nothing elevated is operated. A tier (full, click, view) comes from the category and is never raised.
Every action is logged, one line each."""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path

from mibo import guards
from mibo.desk.kind import Kinds, never_key
from mibo.safety.rules import DESK, Rules, program_holds, strongest
from mibo.store import storage
from mibo.system import win32

# Where earlier versions kept the grants and the never words, read once into the rule table (safety/rules.py); the kinds of
# programs read since (kind.py) are kept there too.
DESK_FILE = DESK
LOG_FILE = "desk-log.jsonl"
LOG_KEPT = 2000

# Executable names never operated (lower case), each with the key of its reason under desk.never.
NEVER_EXE = {
    # Shells and terminals.
    **dict.fromkeys((
        "cmd.exe", "powershell.exe", "powershell_ise.exe", "pwsh.exe", "windowsterminal.exe", "wt.exe",
        "openconsole.exe", "conhost.exe", "bash.exe", "wsl.exe", "wslhost.exe", "mintty.exe", "git-bash.exe",
        "putty.exe", "kitty.exe", "alacritty.exe", "wezterm-gui.exe", "hyper.exe", "conemu64.exe", "conemu.exe",
        "cmder.exe", "tabby.exe", "termius.exe", "mobaxterm.exe", "xshell.exe", "securecrt.exe"), "terminals"),
    # System and security settings, the registry, elevation, credential prompts.
    **dict.fromkeys((
        "control.exe", "mmc.exe", "regedit.exe", "regedt32.exe", "sechealthui.exe",
        "securityhealthsystray.exe", "msconfig.exe", "taskmgr.exe", "useraccountcontrolsettings.exe", "consent.exe",
        "credentialuibroker.exe", "logonui.exe", "lockapp.exe", "rundll32.exe", "dllhost.exe", "gpedit.exe",
        "secpol.exe", "wf.exe", "netplwiz.exe", "lusrmgr.exe", "sysdm.cpl", "optionalfeatures.exe", "msinfo32.exe",
        "perfmon.exe", "resmon.exe", "eventvwr.exe", "services.exe", "winver.exe", "bcdedit.exe", "diskmgmt.exe",
        "startmenuexperiencehost.exe", "searchhost.exe", "searchapp.exe", "shellexperiencehost.exe",
        "applicationframehost.exe", "textinputhost.exe", "explorer_run.exe", "pickerhost.exe", "chxsmartscreen.exe",
        "smartscreen.exe"), "system"),
    # Installers and stores.
    **dict.fromkeys((
        "msiexec.exe", "appinstaller.exe", "winstore.app.exe", "setup.exe", "install.exe", "uninstall.exe",
        "unins000.exe", "installer.exe", "update.exe", "wusa.exe", "dism.exe"), "installers"),
    # Password managers.
    **dict.fromkeys((
        "1password.exe", "keepass.exe", "keepassxc.exe", "bitwarden.exe", "dashlane.exe", "lastpass.exe",
        "enpass.exe", "roboform.exe", "nordpass.exe", "keeper.exe", "keeperpasswordmanager.exe", "proton pass.exe"),
        "passwords"),
    # Other agents.
    **dict.fromkeys((
        "claude.exe", "chatgpt.exe", "codex.exe", "cursor.exe", "windsurf.exe", "trae.exe", "copilot.exe"), "agents"),
    # This app, in any copy of it.
    "mibo.exe": "listed",
}
# Windows' question whether to run a file from the web (Microsoft Defender SmartScreen's "Windows protected your PC",
# drawn by CHXSmartScreen.exe as the runners showed): its answer is the person's alone, so a task it comes up in is
# handed to them (learn.microsoft.com/windows/security/operating-system-security/virus-and-threat-protection/
# microsoft-defender-smartscreen).
PROMPT_EXE = frozenset({"chxsmartscreen.exe", "smartscreen.exe"})
# The shell's own warning before it opens a file from the web, where SmartScreen does not ask (Attachment Manager): a
# dialog of this class that File Explorer raises just after a confirmed open of such a file.
WARNING_CLASS = "#32770"
# The kind a catalogued reason stands for, where the lean set operates such a program (kind.py's names).
CATALOGUE_KINDS = {"agents": "agent", "installers": "installer"}
# Window classes never read or touched, whatever process draws them.
NEVER_CLASS = {
    "ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "PseudoConsoleWindow", "mintty", "PuTTY",
    "VirtualConsoleClass", "Credential Dialog Xaml Host", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman",
    "WorkerW", "TaskManagerWindow", "RegEdit_RegEdit", "MMCMainFrame", "NotifyIconOverflowWindow",
    "Windows.UI.Core.CoreWindow:StartMenuExperienceHost", "$$$Secure UAP Dummy Window Class For Interim Dialog",
    "Shell_Flyout", "XamlExplorerHostIslandWindow", "TopLevelWindowForOverflowXamlIsland",
}
TIERS = ("full", "click", "view")
# How long a packaged app's frame may stand without the app's own window in it: about 2 s after Calculator started on
# windows-11-arm, where at 0 s the frame was ApplicationFrameHost's alone (runs 53083709651, 53085326496).
FRAME_WAIT_S = 3.0
# The tier of a program's category, the most it may do: web browsers look only, IDEs and editors with a terminal
# pane click only (Claude's computer use: "These tiers are fixed by app category and can't be changed").
VIEW_EXE = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "iexplore.exe",
            "360se.exe", "360chrome.exe", "qqbrowser.exe", "sogouexplorer.exe", "2345explorer.exe", "arc.exe",
            "chromium.exe", "maxthon.exe", "liebao.exe", "ucbrowser.exe", "quark.exe", "thorium.exe", "waterfox.exe"}
# Programs only looked at, read and scrolled, whose kind is no question for a model: Settings, whose pages a look reads
# (About) and whose every press may change this computer (Claude's computer use reads what it may not operate).
READ_EXE = {"systemsettings.exe"}
CLICK_EXE = {"code.exe", "code - insiders.exe", "vscodium.exe", "devenv.exe", "idea64.exe", "pycharm64.exe",
             "webstorm64.exe", "goland64.exe", "clion64.exe", "rider64.exe", "phpstorm64.exe", "rubymine64.exe",
             "datagrip64.exe", "studio64.exe", "sublime_text.exe", "zed.exe", "fleet.exe", "eclipse.exe",
             "spyder.exe", "rstudio.exe", "hbuilderx.exe", "cursor.exe", "windsurf.exe", "trae.exe"}
# Processes that draw many unrelated things (File Explorer is also the taskbar and the desktop): only these
# window classes are the program, and what they own; with the dialogs its file operations raise unowned
# (looking.RAISED).
SHARED = {"explorer.exe": {"CabinetWClass", "OperationStatusWindow", "NativeHWNDHost"}}
# Folders only an administrator or the system writes: a program's path there cannot be swapped by others.
PROTECTED = [os.environ.get(k, "") for k in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)")]


def protected(path: str) -> bool:
    low = path.lower()
    return "\\windowsapps\\" in low or any(p and low.startswith(p.lower() + "\\") for p in PROTECTED)


_facts: dict[tuple, dict] = {}


def identify(pid: int) -> dict:
    """A running program as grants name it: exe, name, signer, package, company, hash (unsigned, unprotected)."""
    exe = win32.exe_of(pid)
    if not exe:
        return {"exe": "", "name": "", "pid": pid}
    st = os.stat(exe)
    key = (exe.lower(), st.st_mtime_ns, st.st_size)
    if key not in _facts:
        facts = win32.file_facts(exe)
        signer = win32.signer(exe)
        digest = ""
        if not signer and not protected(exe):
            with open(exe, "rb") as f:
                digest = hashlib.sha256(f.read()).hexdigest()
        _facts[key] = {"exe": exe, "name": facts.get("FileDescription") or facts.get("ProductName")
                       or Path(exe).stem, "product": facts.get("ProductName", ""),
                       "company": facts.get("CompanyName", ""), "signer": signer,
                       "package": win32.package_of(exe), "hash": digest}
    return {**_facts[key], "pid": pid}


def program_pid(hwnd: int) -> int:
    """The process a top-level window is the program of: for the frame Windows draws round an app from a
    package (ApplicationFrameHost), the process of the app's own window. That window sits inside the frame
    while the app is drawn; while it is minimised, or not drawn yet, it stands apart under the same title."""
    if win32.class_of(hwnd) != "ApplicationFrameWindow":
        return win32.pid_of(hwnd)
    core = "Windows.UI.Core.CoreWindow"
    title = win32.title_of(hwnd)
    own = next((c for c in win32.child_windows(hwnd) if win32.class_of(c) == core), 0) or next(
        (h for h in win32.top_windows() if win32.class_of(h) == core and win32.title_of(h) == title), 0)
    return win32.pid_of(own or hwnd)


def drawn_pid(hwnd: int, wait: float = FRAME_WAIT_S) -> int:
    """`program_pid`, waited on for up to `wait` seconds while a packaged app's frame holds no window of the app yet, as just
    after it starts; then the frame's own process, which is never operated."""
    end = time.monotonic() + wait
    pid = program_pid(hwnd)
    while (win32.class_of(hwnd) == "ApplicationFrameWindow" and pid == win32.pid_of(hwnd) and time.monotonic() < end
           and win32.alive(hwnd)):
        time.sleep(0.1)
        pid = program_pid(hwnd)
    return pid


def never(program: dict, kinds: Kinds, hwnd: int = 0) -> tuple[str, str]:
    """(why this program, or this window of it, is never operated, the key of the reason under desk.never) as
    `sorted_out` gives them."""
    return sorted_out(program, kinds, hwnd)[:2]


def sorted_out(program: dict, kinds: Kinds, hwnd: int = 0) -> tuple[str, str, str]:
    """(why this program, or this window of it, is never operated, the key of the reason under desk.never); ("", "")
    when it may be operated. What code knows for certain comes first, with no model asked: a process with no file,
    one running as administrator, this app, an executable the catalogue names, a window class never read. Then the
    kind its file is read as (kind.py), with the names Start gives it (`program["start"]`), which refuses when no kind
    could be read; with the kind it was read as last ("" when none was)."""
    exe = program.get("exe", "")
    if not exe:
        return "a protected system process", "listed", ""
    if win32.elevated(program["pid"]):
        return "it runs as administrator", "listed", ""
    if program["pid"] in win32.own_tree():
        return "it is this app itself", "listed", ""
    base = Path(exe).name.lower()
    if never_now(NEVER_EXE.get(base, "")):
        return f"{base} is on the never list", NEVER_EXE[base], ""
    why = window_never(base, hwnd) if hwnd else ""
    if why:
        return why, "listed", ""
    if base in READ_EXE:
        return "", "", "other"
    from mibo.system import browser  # noqa: PLC0415 platform
    # What Windows itself names a browser is no question for a model.
    kind = "other" if hwnd and browser.is_browser(hwnd) else kind_of(program, kinds)
    key = never_key(kind)
    if not never_now(key):
        return "", "", kind
    if key == "unread":
        return ("what kind of program it is could not be read; it is read again the next time it is asked for", key,
                kind)
    return f"its file is read as a {kind.replace('_', ' ')} program, which is never operated", key, kind


def never_now(key: str) -> bool:
    """Whether a program whose reason under desk.never is `key` is never operated in the set under way
    (guards/local.py `desk_never`); "listed" always is, "" never."""
    return key == "listed" or key in guards.limits("local").desk_never


def kind_of(program: dict, kinds: Kinds) -> str:
    """A program's kind (kind.py): the catalogue's for a program it names, else the one its file is read as."""
    return CATALOGUE_KINDS.get(NEVER_EXE.get(Path(program.get("exe", "")).name.lower(), "")) or kinds.of(
        program["exe"], program.get("start", ()))


def prompt_up(before: set[int] | None = None, pids: frozenset[int] = frozenset()) -> int:
    """A window on the desktop now that asks the person whether to run a file: SmartScreen's (PROMPT_EXE, by the program
    inside its frame, `program_pid`), or, when `before` holds the windows before an open that `pids` did, a shell warning
    (WARNING_CLASS) one of them raised since; 0 when none shows."""
    exes: dict[int, str] = {}
    for hwnd in win32.top_windows():
        if not win32.shown(hwnd):
            continue
        if before is not None and hwnd not in before and win32.pid_of(hwnd) in pids and win32.class_of(hwnd) == WARNING_CLASS:
            return hwnd
        pid = program_pid(hwnd)
        if pid not in exes:
            exes[pid] = Path(win32.exe_of(pid)).name.lower()
        if exes[pid] in PROMPT_EXE:
            return hwnd
    return 0


def window_never(base: str, hwnd: int) -> str:
    """Why one window of a granted program (`base` its file name) is still never read; cheap, by class."""
    cls = win32.class_of(hwnd)
    if cls in NEVER_CLASS:
        return f"its window ({cls}) is on the never list"
    allowed = SHARED.get(base)
    if allowed is not None and cls not in allowed and win32.class_of(win32.root_owner(hwnd)) not in allowed:
        return f"that window of {base} is the taskbar, the desktop or a launcher, not the program"
    return ""


def default_tier(exe: str) -> str:
    base = Path(exe).name.lower()
    return "view" if base in VIEW_EXE or base in READ_EXE else "click" if base in CLICK_EXE else "full"


def ceiling(row: dict) -> str:
    """The tier of a kept row's category, by its executable or, with none kept, its key's (a path, or a package's
    "family!file")."""
    return default_tier(row.get("exe") or row["key"].rsplit("!", 1)[-1])


def capped(tier, most: str) -> str:
    """`tier` when it is one at or below `most`, else `most`."""
    return tier if tier in TIERS and TIERS.index(tier) >= TIERS.index(most) else most


def key_of(program: dict) -> str:
    """How a stored grant names a program."""
    if program.get("package"):
        return f"{program['package']}!{Path(program['exe']).name.lower()}"
    return os.path.normcase(os.path.abspath(program["exe"]))


class Grants:
    """The person's rows for programs' windows in the one rule table (safety/rules.py), and the log, in the desktop folder.
    A row names a program by `key_of` (kept with its signer or hash, which must still match) or by a word in its name
    or file name; Never allow keeps it from being operated, Ask every time asks before each act of it that goes
    further than the window, and Always allow lets it be operated at its tier, each act still judged by the gate and
    the reviewer as before."""

    def __init__(self, desktop: Path):
        self.desktop = Path(desktop)
        self.log_path = self.desktop / LOG_FILE
        self.lock = threading.Lock()
        self.table = Rules(self.desktop)

    def _kept(self, row: dict) -> bool:
        """An Always allow row of one program by `key_of`, outside any folder: the one that sets its tier."""
        return (row["kind"] == "program" and row["decision"] == "allow" and row["match"] in ("path", "package")
                and not row.get("within"))

    def all(self) -> list[dict]:
        """The kept programs: {id, key, name, exe, signer, hash, tier, since}."""
        return [{"id": row["id"], "key": row["key"], "name": row.get("shown", ""), "exe": row.get("exe", ""),
                 **{k: row[k] for k in ("signer", "hash", "tier", "since") if row.get(k)}}
                for row in self.table.rows("program") if self._kept(row)]

    def find(self, program: dict) -> dict | None:
        """The stored row this running program matches, or None; a signature or a hash that no longer matches is no
        row."""
        key = key_of(program)
        for g in self.all():
            if g["key"].lower() != key.lower():
                continue
            if g.get("signer") and g["signer"] != program.get("signer"):
                return None
            if g.get("hash") and g["hash"] != program.get("hash"):
                return None
            return g
        return None

    def tier(self, program: dict) -> str:
        """The tier of a running program: its stored row's when at or below its category's, else the category's."""
        found = self.find(program)
        return capped(found.get("tier") if found else None, default_tier(program.get("exe", "")))

    def narrowed(self, key: str) -> bool:
        """Whether the kept row `key` holds its program below its default tier, so taking it back lets it do more."""
        row = next((g for g in self.all() if g["key"] == key), None)
        return bool(row) and row.get("tier") in TIERS and (
            TIERS.index(row["tier"]) > TIERS.index(default_tier(row.get("exe", ""))))

    def set_tier(self, key: str, tier: str) -> bool:
        """The kept row `key` set to `tier`, at most its category's; False, and nothing changed, for one above it. The
        write also brings every kept row an earlier version raised down to its category's."""
        row = next((g for g in self.all() if g["key"] == key), None)
        if row is not None and capped(tier, ceiling(row)) != tier:
            return False

        def change(rows: list[dict]) -> None:
            for i, kept in enumerate(rows):
                if self._kept(kept):
                    most = ceiling(kept)
                    if kept["key"] == key:
                        rows[i] = {**kept, "tier": capped(tier, most)}
                    elif kept.get("tier") in TIERS and capped(kept["tier"], most) != kept["tier"]:
                        rows[i] = {**kept, "tier": most}
        self.table.change(change)
        self.log({"do": "tier", "line": f"{key}: {tier}"})
        return True

    def blocked(self) -> list[str]:
        """The person's own never words."""
        return [row["key"] for row in self.table.rows("program") if row["match"] == "name" and row["decision"] == "deny"]

    def block(self, word: str, on: bool) -> list[str]:
        """The person's own never list: a word that, in a program's name or file name, keeps it from being
        operated."""
        word = " ".join(word.split())[:60]
        if on and word:
            self.table.put({"kind": "program", "match": "name", "key": word, "decision": "deny", "by": "settings"})
        else:
            self.table.drop(lambda row: row["kind"] == "program" and row["match"] == "name"
                            and row["key"].lower() == word.lower())
        self.log({"do": "block" if on else "unblock", "line": word})
        return self.blocked()

    def decision(self, program: dict) -> tuple[str, str]:
        """What the rows say of this program, deny beats ask beats allow, and the row's word or key that says it:
        ("deny" | "ask" | "allow" | "", what)."""
        exe = program.get("exe", "")
        key = key_of(program) if exe else ""
        names = tuple(str(program.get(k) or "") for k in ("name", "product"))
        found = [row for row in self.table.rows("program")
                 if not row.get("within") and program_holds(row, exe, names, key)]
        said = strongest(row["decision"] for row in found)
        return said, next((row["key"] for row in found if row["decision"] == said), "")

    def blocked_by(self, program: dict) -> str:
        """The word or key of a Never allow row this program matches, or ""."""
        said, what = self.decision(program)
        return what if said == "deny" else ""

    def revoke(self, key: str) -> bool:
        """A kept program taken back; its Never allow and Ask every time rows are the rule table's to delete."""
        gone = self.table.drop(lambda row: self._kept(row) and row["key"] == key)
        if gone:
            self.log({"do": "revoke", "line": key})
        return bool(gone)

    def log(self, entry: dict) -> None:
        """One line of what was done: when, in which program and window, what, and how it went."""
        line = json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), **entry}, ensure_ascii=False)
        with self.lock:
            self.desktop.mkdir(parents=True, exist_ok=True)
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
            if self.log_path.stat().st_size > LOG_KEPT * 600:
                lines = self.log_path.read_text(encoding="utf-8").splitlines()[-LOG_KEPT:]
                storage.atomic_write_text(self.log_path, "\n".join(lines) + "\n")

    def recent(self, n: int = 200) -> list[dict]:
        try:
            lines = self.log_path.read_text(encoding="utf-8").splitlines()[-n:]
        except OSError:
            return []
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out
