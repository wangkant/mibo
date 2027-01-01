"""The person's permissions for commands: the folder rows, the never list, the log.

Folder rows live in the rule table (deny beats ask beats allow); the log is shell-log.jsonl in the home, which no
command may touch. A fresh home grants the person's own folders; the rest of the profile and other drives are open to
reads, a change there going to the reviewer first; the system drive's other folders need a grant."""
from __future__ import annotations

import copy
import json
import os
import re
import stat
import sys
import threading
import time
from pathlib import Path

from mibo import guards
from mibo.home import PACKAGE_DIR
from mibo.safety.rules import SHELL, Rules, program_holds, strongest
from mibo.shell import answers, posixplaces, scratch, wall
from mibo.shell.bashtables import SECRET_PLACES
from mibo.shell.pstables import OPEN_RISKY
from mibo.shell.shares import own_place
from mibo.store.paths import spill_folder
from mibo.store.storage import atomic_write_text
from mibo.system.spelling import on_disk, one_path, online_only

WINDOWS = sys.platform == "win32"

# What runs when it is opened (and a .pth, which every start of its Python loads): a file of these replaced is a
# program changed.
RUNS_LATER = (*OPEN_RISKY, ".pth")
# Of what runs when it is opened, the code a reviewer reads whole: a change to one is the reviewer's, with its difference
# (read._new_runnable), and undo gives the file back.
READABLE_CODE = (".py", ".pyw", ".js", ".mjs", ".cjs", ".ps1", ".psm1", ".bat", ".cmd", ".sh", ".command", ".vbs")

# Where earlier versions kept the grants, read once into the rule table (safety/rules.py).
SETTINGS_FILE = SHELL
LOG_FILE = "shell-log.jsonl"
# The log file keeps this many commands; Settings shows the newest.
LOG_KEPT = 500

# File names that hold keys or passwords wherever they are.
SECRET_NAMES = (".env", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "wallet.dat", "credentials", ".git-credentials",
                ".netrc", "_netrc", ".npmrc", ".pypirc", "login data", "cookies", "key3.db", "key4.db", "logins.json",
                "local state", "web data", "state.vscdb", ".credentials.json", "credentials.json", ".vault-token",
                "cert9.db", "places.sqlite", "cookies.sqlite", "cookies.binarycookies")
# What such a file's name begins with. krb5cc_: a Kerberos ticket cache, by default /tmp/krb5cc_<uid> (MIT Kerberos,
# krb5.conf, default_ccache_name).
SECRET_STARTS = (".env", "id_rsa", "id_ed25519", "id_ecdsa", "krb5cc_")
# .keychain-db: a keychain's file since macOS 10.12 (login.keychain-db).
SECRET_SUFFIXES = (".pem", ".key", ".pfx", ".p12", ".ppk", ".kdbx", ".kdb", ".keychain", ".keychain-db", ".gpg",
                   ".asc", ".jks", ".keystore", ".ovpn", ".rdp", ".1pux", ".opvault", ".psafe3")
# Folders that hold keys, tokens and sign-ins wherever they are: under any root and at any depth (a backup of a
# profile, another drive, a WSL export, another user's profile), by their parts as `norm` folds them.
SECRET_DIRS = ((".ssh",), (".aws",), (".gnupg",), (".kube",), (".docker",), (".azure",), (".claude",), (".codex",),
               (".gcloud",), (".password-store",), (".terraform.d",), (".pki",), (".mozilla",), (".thunderbird",),
               (".config", "gcloud"), (".config", "gh"), (".local", "share", "keyrings"), ("user data",),
               ("appdata",))
# A user's folder in a profile tree ("Users\me", "home/me"): its dot children are its settings and keys.
PROFILE_TOPS = ("users", "home", "documents and settings")
# Program places by their parts, where Start's search finds programs: listed and looked at (a name, a size, dates)
# like any open place on any root; what is in their files is judged as any read. AppData's own folders are
# looked at two levels down (AppData\Local\Kingsoft\WPS Office: whether a program is there), no further.
FINDABLE = (("program files",), ("program files (x86)",), ("appdata", "roaming", "microsoft", "windows", "start menu"),
            ("programdata", "microsoft", "windows", "start menu"), ("appdata", "local", "programs"))
APPDATA_LOOK = 4
# What runs, or is loaded, by itself once written, without the person starting it: a write there is asked every
# time as a costly system step (cardwait.COSTLY), whatever folder it is in. By parts of the path: a package
# manager's or a program's own tree (TREES: what is taken out of one changes a program too), Git's hooks and
# settings, shell start-up folders, Startup, scheduled tasks.
TREES = (("site-packages",), ("dist-packages",), ("node_modules",), ("program files",), ("program files (x86)",),
         ("programdata",))
# Claude Code's protected paths that run or load code (code.claude.com/docs/en/permission-modes, "Protected paths",
# read 2026-12-07), and Codex's .agents (skills: learn.chatgpt.com/docs/build-skills) and .codex (project config:
# learn.chatgpt.com/docs/config-file/config-basic), both read 2026-12-07: asked every time here, where Claude Code's
# auto mode lets its classifier decide.
CODE_PROTECTED = ((".config", "git"), (".idea",), (".husky",), (".cargo",), (".devcontainer",), (".yarn",), (".mvn",),
                  (".agents",), (".codex",),
                  # Other agents' project settings, connector servers and rules, each tool's documented place.
                  (".claude",), (".cursor",), (".gemini",), (".windsurf",), (".continue",), (".roo",), (".kiro",),
                  (".amazonq",), (".zed",), (".clinerules",), (".github", "copilot-instructions.md"))
# lefthook's -local files are read beside the main one (lefthook.dev, Configuration) [own choice to add].
CODE_PROTECTED_NAMES = (".gitconfig", ".bash_aliases", ".bash_logout", ".zlogout", ".yarnrc", ".yarnrc.yml", ".pnp.cjs",
                        ".pnp.loader.mjs", ".pnpmfile.cjs", "bunfig.toml", ".bunfig.toml", ".bazelrc", ".bazelversion",
                        ".bazeliskrc", "lefthook.yml", "lefthook.yaml", ".lefthook.yml", ".lefthook.yaml",
                        "lefthook-local.yml", "lefthook-local.yaml", ".lefthook-local.yml", ".lefthook-local.yaml",
                        "gradle-wrapper.properties", "maven-wrapper.properties", ".devcontainer.json", ".ripgreprc",
                        "pyrightconfig.json", ".mcp.json", ".claude.json", "opencode.json", "agents.md", "claude.md",
                        "gemini.md", ".cursorrules", ".clinerules", ".windsurfrules",
                        # Their local overlays, read with them (shell/instructions.py, from dsh config.ts).
                        "agents.local.md", "claude.local.md")
RUNS_PLACES = (*TREES, ("profile.d",), (".git", "hooks"), (".git", "config"), (".git", "info", "attributes"),
               (".git", "config.worktree"), (".git", "modules"),
               ("start menu", "programs", "startup"), ("system32", "tasks"), ("windowspowershell",), (".vscode",),
               *CODE_PROTECTED)
# Files that run when a shell, PowerShell, Git, pip or a drive starts, and the code-loading tools' files above.
RUNS_NAMES = (".bashrc", ".bash_profile", ".bash_login", ".profile", ".zshrc", ".zprofile", ".zshenv", ".zlogin",
              ".cshrc", ".tcshrc", ".kshrc", ".inputrc", "profile.ps1", "microsoft.powershell_profile.ps1",
              "microsoft.vscode_powershell_profile.ps1", "autorun.inf", "desktop.ini", "sitecustomize.py",
              "usercustomize.py", ".gitattributes", ".gitmodules", "pip.ini", "pip.conf", ".envrc", ".npmrc",
              *CODE_PROTECTED_NAMES)
# A virtual environment's activation scripts (in its Scripts or bin folder), run each time it is activated.
ACTIVATE = ("activate", "activate.bat", "activate.ps1", "activate.fish", "activate.csh", "activate.nu",
            "activate_this.py")
# A project's own tool files, run by the tools that build and test it (npm, make, pip, pytest, pre-commit), and a
# new shortcut: never costly and never written by rule, they go to the reviewer on the person's words each time,
# and are asked after the turn read outside material (shell/panel.py).
PROJECT_FILES = ("package.json", "makefile", "gnumakefile", "pyproject.toml", "setup.py", "setup.cfg", "tox.ini",
                 "noxfile.py", "conftest.py", ".pre-commit-config.yaml")

# The places above by their names, wherever they stand, as the system's wall keeps a command from changing them (wall.popen);
# not what building and installing fill.
SHUT = tuple(dict.fromkeys("/".join(run) for run in (*RUNS_PLACES, *posixplaces.RUNS_PLACES, *((name,) for name in RUNS_NAMES))
                           if run not in TREES))

# What is never run, as Settings says it: the locales' `steps.never` keys; "downloaded" with Strict protection alone
# (acts.UNREAD_RUNS).
NEVER = ("admin", "security", "secrets", "hidden", "downloaded")

# The person's own folders, by Windows' own ids for them. They are granted from the start: reading, listing and
# making or changing a file there needs no grant (what the asking rule asks, it still asks), as a product asks
# nobody before saving the document they asked for in Documents or on the Desktop. Settings may set one to read only
# or take it back. Each is named in the interface's language by the locales (`steps.folders.<key>`).
KNOWN = (
    ("downloads", "{374DE290-123F-4565-9164-39C4925E467B}"),
    ("documents", "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"),
    ("desktop", "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"),
    ("pictures", "{33E28130-4E1E-4676-835A-98395C3BC3BB}"),
    ("music", "{4BD8D571-6D19-48D3-BE97-422220080E43}"),
    ("videos", "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}"),
)


def norm(path: str | Path) -> str:
    """A path as compared: absolute, links and junctions followed, `..` gone, one spelling for each file
    (spelling.one_path)."""
    path = str(path)
    answers.at(path)
    # Off Windows a `..` after a link goes where the link does, so the link is followed first.
    real = os.path.realpath(own_place(os.path.abspath(path)) if WINDOWS else path)
    if WINDOWS and own_place(real) != real:
        real = os.path.realpath(own_place(real))
    answers.at()
    return one_path(real)


def spelled(path: str) -> str:
    """A path that holds no link, as `norm` gives it, with nothing looked up."""
    return one_path(os.path.normpath(path))


def norms(paths: list[str]) -> list[str]:
    """`norm` of each; one that does not answer as it is spelled."""
    found = answers.answered(norm, paths)
    return [found.get(path) or spelled(path) for path in paths]


def _there(path: str) -> str:
    """A `norm`ed path to look at on the disk: a Mac volume that keeps case apart does not find it as folded."""
    return on_disk(path) if sys.platform == "darwin" else path


def _folded(name: str) -> str:
    """A name in lower case; off Windows as macOS compares names, where a long s opens id_rsa too."""
    return name.lower() if WINDOWS else name.casefold()


def parts_of(path: str) -> list[str]:
    """A `norm`ed path's folder and file names, lower case, with what Windows drops (trailing dots and spaces, a
    ::$DATA stream) dropped too."""
    return [p.split(":")[0].rstrip(". ") if i else p for i, p in enumerate(re.split(r"[\\/]+", _folded(path))) if p]


def link_names(path: str) -> list[str]:
    """Every other name of a file that has more than one (hard links), `norm`ed, as Windows lists them
    (FindFirstFileNameW): a secret reached by a second name is still the secret. [] for a file with one name."""
    try:
        if sys.platform != "win32" or os.stat(path).st_nlink < 2:
            return []
    except OSError:
        return []
    import ctypes  # noqa: PLC0415 platform
    from ctypes import wintypes  # noqa: PLC0415 platform
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.FindFirstFileNameW.restype = wintypes.HANDLE
    k32.FindFirstFileNameW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                       wintypes.LPWSTR]
    k32.FindNextFileNameW.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR]
    k32.FindClose.argtypes = [wintypes.HANDLE]
    drive, names = os.path.splitdrive(path)[0], []
    size = wintypes.DWORD(32768)
    buf = ctypes.create_unicode_buffer(size.value)
    handle = k32.FindFirstFileNameW(path, 0, ctypes.byref(size), buf)
    if handle in (None, wintypes.HANDLE(-1).value):
        return []
    try:
        while True:
            names.append(norm(drive + buf.value))
            size = wintypes.DWORD(32768)
            if not k32.FindNextFileNameW(handle, ctypes.byref(size), buf):
                break
    finally:
        k32.FindClose(handle)
    return [n for n in names if n != path]


# Windows' own stores of sign-ins and keys under AppData\Local and AppData\Roaming (DPAPI's Protect, Credential
# Manager's Credentials and Vault, CryptoAPI's keys and the user's certificates).
WINDOWS_SECRETS = tuple((where, ("microsoft", store)) for where in ("local", "roaming")
                        for store in ("credentials", "protect", "vault", "crypto", "systemcertificates"))


def appdata_secret(rest: list[str]) -> bool:
    """A place under AppData (`rest`: the parts after it) that is one of its named secret places: browsers' profiles,
    password managers, wallets and chat apps (guards.SECRETS), network tools' sign-ins (guards.KEYS_ROAMING) and
    Windows' own (WINDOWS_SECRETS)."""
    return any(rest[:1] == [where] and tuple(rest[1:1 + len(place)]) == place for where, place in _named_secrets())


def _named_secrets() -> list[tuple[str, tuple[str, ...]]]:
    from mibo.shell.guards import KEYS_ROAMING, SECRETS  # noqa: PLC0415 start
    return [*((where, tuple(parts_of(place))) for where, place in SECRETS),
            *(("roaming", tuple(parts_of(place))) for place in KEYS_ROAMING), *WINDOWS_SECRETS]


def _appdata_secrets(appdata: str) -> list[str]:
    """AppData's named secret places in full, there or not."""
    return [os.path.join(appdata, where, *place) for where, place in _named_secrets()]


def key_name(name: str) -> bool:
    """A lower-case file name that holds keys or passwords wherever it is."""
    name = _folded(name)
    return name in SECRET_NAMES or name.startswith(SECRET_STARTS) or name.endswith(SECRET_SUFFIXES)


def keynote(path: str) -> bool:
    """A Keynote presentation, which shares the key files' .key: a folder, or a file that begins as the zip archive
    it is, with no other mark of a key in its name. One kept online only is not opened to tell, and counts as a key."""
    stem, ext = os.path.splitext(os.path.basename(path).lower())
    if ext != ".key" or key_name(stem):
        return False
    try:
        info = os.stat(path)
        if stat.S_ISDIR(info.st_mode):
            return True
        if not stat.S_ISREG(info.st_mode) or online_only(info):
            return False
        with open(path, "rb") as f:
            return f.read(4) == b"PK\x03\x04"
    except OSError:
        return False


def key_file(path: str) -> bool:
    """A file whose name says it holds keys or passwords (`key_name`), and that is no presentation."""
    return key_name(os.path.basename(path).lower()) and not keynote(path)


def holds(parts: list[str], run: tuple) -> int:
    """Where `run` (a few names in a row) begins among `parts`, or -1."""
    return next((i for i in range(len(parts) - len(run) + 1) if tuple(parts[i:i + len(run)]) == run), -1)


def _program_folder(folder: str) -> bool:
    """A folder a program runs from: it holds a program or a library already."""
    try:
        return any(e.name.lower().endswith((".exe", ".dll")) for e in os.scandir(folder) if e.is_file())
    except OSError:
        return False


def git_credentials(path: str) -> bool:
    """A Git repository's settings that hold a sign-in: a password or token in a remote's address, or an
    Authorization header Git sends."""
    try:
        # Never a pipe, which an archive can hold and which waits for whoever writes to it.
        if not os.path.isfile(_there(path)):
            return False
        with open(_there(path), encoding="utf-8", errors="replace") as f:
            text = f.read(65536)
    except OSError:
        return False
    return bool(re.search(r"://[^/\s@:]+:[^/\s@]+@|extraheader\s*=.*authorization|\b(?:token|password)\s*=", text,
                          re.I))


def under(path: str, root: str) -> bool:
    """`path` is `root` or inside it; both already `norm`ed."""
    return path == root or path.startswith(root.rstrip("\\/") + os.sep)


# "desktop;documents;downloads;pictures;music;videos" in place of the person's own folders, for tests and the
# measuring scripts' scratch homes: one switch for every known folder the app reads (grants, Settings, backups).
DIRS_ENV = "MIBO_USER_DIRS"
DIRS = ("desktop", "documents", "downloads", "pictures", "music", "videos")


def stand_in(key: str) -> str | None:
    """The folder DIRS_ENV gives in place of the known folder `key` ("" when it gives none), or None when unset."""
    given = os.environ.get(DIRS_ENV, "").strip()
    return dict(zip(DIRS, given.split(os.pathsep))).get(key, "") if given else None


# Off Windows, the same six by DIRS key. macOS: the home's standard folders, as Foundation names them
# (FileManager.SearchPathDirectory: desktopDirectory, documentDirectory, downloadsDirectory, picturesDirectory,
# musicDirectory, moviesDirectory). Linux: the XDG user dirs (freedesktop.org, xdg-user-dirs), each named in
# $XDG_CONFIG_HOME/user-dirs.dirs, else by user-dirs.defaults (DESKTOP=Desktop, DOWNLOAD=Downloads, ...).
MAC = sys.platform == "darwin"
MAC_DIRS = {"desktop": "Desktop", "documents": "Documents", "downloads": "Downloads", "pictures": "Pictures",
            "music": "Music", "videos": "Movies"}
XDG_DIRS = {"desktop": ("DESKTOP", "Desktop"), "documents": ("DOCUMENTS", "Documents"),
            "downloads": ("DOWNLOAD", "Downloads"), "pictures": ("PICTURES", "Pictures"), "music": ("MUSIC", "Music"),
            "videos": ("VIDEOS", "Videos")}
# One line of user-dirs.dirs as xdg-user-dir-lookup.c reads it: XDG_<NAME>_DIR="$HOME/<path>" or "/<path>", a
# backslash taking the next character as it is.
XDG_LINE = re.compile(r'[ \t]*XDG_([A-Z_]+?)_DIR[ \t]*=[ \t]*"(\$HOME/|(?=/))((?:\\.|[^"\\])*)')


def user_dir(key: str) -> str:
    """One of the person's own folders off Windows, by DIRS key; "" for one the person turned off (an XDG dir set to
    the home folder itself, as xdg-user-dirs disables one)."""
    home = os.path.expanduser("~")
    if MAC:
        return os.path.join(home, MAC_DIRS[key])
    name, path = XDG_DIRS[key][0], os.path.join(home, XDG_DIRS[key][1])
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
    try:
        with open(os.path.join(config, "user-dirs.dirs"), encoding="utf-8", errors="surrogateescape") as f:
            for line in f:
                found = XDG_LINE.match(line)
                if found and found.group(1) == name:
                    value = re.sub(r"\\(.)", r"\1", found.group(3))
                    path = os.path.join(home, value) if found.group(2) else value
    except OSError:
        pass
    return "" if norm(path) == norm(home) else path


def known_folder(guid: str) -> str:
    """A known folder's real place (Downloads may be moved, Documents may be in OneDrive; off Windows `user_dir`), or
    its stand-in from DIRS_ENV; "" when none."""
    key = next((row[0] for row in KNOWN if row[1] == guid), "")
    given = stand_in(key) if key else None
    if given is not None:
        return given
    if not WINDOWS:
        return user_dir(key) if key else ""
    import ctypes  # noqa: PLC0415 platform
    from ctypes import wintypes  # noqa: PLC0415 platform

    class GUID(ctypes.Structure):
        _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]

    parts = guid.strip("{}").split("-")
    tail = bytes.fromhex(parts[3] + parts[4])
    folder = GUID(int(parts[0], 16), int(parts[1], 16), int(parts[2], 16), (ctypes.c_ubyte * 8)(*tail))
    out = ctypes.c_wchar_p()
    if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(folder), 0, None, ctypes.byref(out)) != 0:
        return ""
    try:
        return out.value or ""
    finally:
        ctypes.windll.ole32.CoTaskMemFree(out)


# The Public Desktop, which File Explorer shows as part of the person's own Desktop.
PUBLIC_DESKTOP = "{C4AA340D-F20F-4863-AFEF-F87EF2E6BA25}"


def own_folders() -> list[str]:
    """The person's own folders (KNOWN), and the Public Desktop beside their real Desktop (not beside a stand-in)."""
    mine = [row["path"] for row in known_folders()]
    public = known_folder(PUBLIC_DESKTOP) if stand_in("desktop") is None else ""
    return mine + ([public] if public and os.path.isdir(public) else [])


def known_folders() -> list[dict]:
    def there(row: tuple) -> str:
        path = known_folder(row[2])
        return path if path and os.path.isdir(path) else ""

    # By the stand-ins too: a folder that does not answer is what it last was under the same ones.
    found = answers.answered(there, [("known", os.environ.get(DIRS_ENV, ""), guid) for _, guid in KNOWN])
    rows = zip((key for key, _ in KNOWN), (found.get(("known", os.environ.get(DIRS_ENV, ""), guid)) for _, guid in KNOWN))
    return [{"key": key, "path": path} for key, path in rows if path]


def _entries(folder: str) -> list[tuple[str, str]]:
    """What a `norm`ed folder holds: each item's full path, and the place it is, `norm`ed; [] for one that cannot be listed.
    An item that is no link is not asked about itself: a network folder may no longer answer."""
    try:
        with os.scandir(_there(folder)) as entries:
            return [(entry.path, norm(entry.path) if entry.is_symlink() else one_path(os.path.join(folder, entry.name)))
                    for entry in entries]
    except OSError:
        return []


class Places:
    """The protected places of this computer and this app, worked out once."""

    def __init__(self, home: Path):
        env = os.environ
        profile = env.get("USERPROFILE") or str(Path.home())
        temp = env.get("TEMP") or env.get("TMP") or ""
        system_root = env.get("SystemRoot") or r"C:\Windows"
        self.home = norm(home)
        self.package = norm(PACKAGE_DIR)
        self.python = norm(sys.prefix)
        self.profile = norm(profile)
        self.appdata = norm(os.path.join(profile, "AppData" if WINDOWS else "Library"))
        self.temp = norm(temp) if temp else ""
        # Off Windows, the temporary folders: open like the profile, which holds Windows' own (posixplaces.TEMPS).
        self.temps = [] if WINDOWS else sorted({norm(p) for p in (*posixplaces.TEMPS, env.get("TMPDIR") or "") if p})
        self.windows = norm(system_root)
        self.programs = [norm(p) for p in {env.get("ProgramFiles"), env.get("ProgramFiles(x86)"), env.get("ProgramW6432"),
                                           env.get("ProgramData")} if p]
        # Where programs and their shortcuts are, as Start's search reads them: Program Files, the Start menu's
        # folders for the person and for everyone, and per-user installs. They hold no secrets: read and listed
        # like any open place, never written.
        menu = os.path.join("Microsoft", "Windows", "Start Menu")
        self.findable = [norm(p) for p in {env.get("ProgramFiles"), env.get("ProgramFiles(x86)"),
                                           env.get("ProgramW6432")} if p] + [
            norm(os.path.join(self.appdata, "Roaming", menu)),
            norm(os.path.join(env.get("ProgramData") or r"C:\ProgramData", menu)),
            norm(os.path.join(self.appdata, "Local", "Programs"))]
        # PowerShell's own profile and module folders: what is written there runs in the person's PowerShell.
        documents = known_folder(KNOWN[1][1]) or os.path.join(profile, "Documents")
        self.startup = norms([os.path.join(documents, d) for d in ("WindowsPowerShell", "PowerShell")])
        self.drive = norm((env.get("SystemDrive") or "C:") + "\\")
        # The skills' folder: read and run from (asking, as outside any granted folder), never written (skills/).
        self.skills = [norm(Path(home) / "skills")]
        # Tool results kept whole for the model to read back (engine/spill.py): its files are read, never written.
        self.spill = norm(spill_folder(home))
        # Copies of the files given to the person (shell/library.py), read back in a later chat once scratch is pruned, as
        # ChatGPT's Library keeps "a presentation you made in an earlier chat": read by the file tools alone
        # (`kept`), never written; a command that reads one is refused as touching the app's own.
        self.library = norm(Path(home) / "library" / "files")
        # The chats' scratch folders (scratch.py): what is in them is the model's own work, read and changed.
        self.scratch = norm(scratch.root(home))
        # The folders programs are looked up in: what is written there runs in place of a program of the same name.
        self.path_dirs = set(norms([p for p in env.get("PATH", "").split(os.pathsep) if p.strip()]))

    def blocked(self, path: str, write: bool, names: str = "", receives: bool = True, kept: bool = False) -> str:
        """Why a command may not touch this `norm`ed path: "app" or "secrets", never; "system", changed only on a yes
        each time; "" for none. Names alone are free in FINDABLE; `kept`: a file tool, which may read the library."""
        own = (*self.skills, self.spill, *([self.library] if kept else []))
        if not write and any(under(path, place) and path != place for place in own):
            return ""
        if any(under(path, own) for own in (self.home, self.package, self.python)):
            return "app"
        parts = parts_of(path)
        # A file's other names, wherever this one is: a second name never makes a secret readable.
        if any(self.secret(other, parts_of(other)) or under(other, self.home) for other in link_names(path)):
            return "secrets"
        if not WINDOWS and under(path, f"{self.profile}/.config/autostart") and not key_name(parts[-1]):
            # What starts with the desktop is no secret, though it is in a folder whose name begins with a dot.
            return "system" if write and self.runs_later(path, receives) else ""
        # The temporary folder is inside AppData and is no program's data: a place in it is judged by what follows it.
        if self.temp and under(path, self.temp):
            parts = parts[len(parts_of(self.temp)):]
        # Other programs' data: AppData by its name wherever it is; off Windows a profile's Library too.
        top = holds(parts, ("appdata",))
        if top < 0 and not WINDOWS:
            top = posixplaces.library(parts, parts_of(self.profile))
        if not write and names and not self.secret(path, parts, SECRET_DIRS[:-1]):
            if any(holds(parts, run) >= 0 for run in FINDABLE):
                return ""
            if names == "look" and top >= 0 and len(parts) - top <= APPDATA_LOOK and not os.path.isfile(_there(path)):
                return ""
        if write and top >= 0 and not any(holds(parts, d) >= 0 for d in SECRET_DIRS[:-1]) and (
                WINDOWS or not self.secret(path, parts, SECRET_DIRS[:-1])):
            return "system"
        # The lean set reads AppData but for its named secret places (design 3.4, L9; shell/older.py keeps it closed).
        opened = top >= 0 and not write and not guards.older("shell").appdata() and not (
            appdata_secret(parts[top + 1:]) if parts[top] == "appdata" else posixplaces.programs_secret(parts[top:]))
        if self.secret(path, parts, SECRET_DIRS[:-1] if opened else SECRET_DIRS) or (top >= 0 and not opened):
            return "secrets"
        if not WINDOWS and posixplaces.secret(path):
            return "secrets"
        if write and self.runs_later(path, receives):
            return "system"
        if not WINDOWS and write and posixplaces.system(path, self.profile, self.temps):
            return "system"
        return ""

    def secret(self, path: str, parts: list[str], dirs: tuple = SECRET_DIRS) -> bool:
        """A place that holds keys, tokens, sign-ins or other programs' data, on any root and at any depth."""
        name = parts[-1] if parts else ""
        if any(holds(parts, d) >= 0 for d in dirs) or under(path, os.path.join(self.windows, "system32", "config")):
            return True
        if under(path, self.profile) and path[len(self.profile):].lstrip("\\/").startswith("."):
            return True
        if any(parts[i] in PROFILE_TOPS and parts[i + 2].startswith(".") for i in range(len(parts) - 2)):
            return True
        if key_name(name) and not keynote(_there(path)):
            return True
        return len(parts) >= 2 and parts[-2:] == [".git", "config"] and git_credentials(path)

    def runs_later(self, path: str, receives: bool = True) -> str:
        """Why a file written at this `norm`ed path would run, or be loaded, without the person starting it
        (`by_itself`), or would replace a file that runs and that no reviewer can read, or stand beside a program. A file
        taken away (deleted, moved out: not `receives`) starts nothing: only a program's tree, Windows' folder and PATH
        count then. "" for anywhere else."""
        parts = parts_of(path)
        unc = path.startswith("\\\\")
        if not receives:
            tree = next((run for run in TREES if holds(parts[:-1], run) >= 0), None)
            if tree or (WINDOWS and not unc and len(parts) > 2 and parts[1] == "windows") or (
                    os.path.dirname(path) in self.path_dirs):
                return "it changes a program's or Windows' own files"
            return ""
        why, ext = self.by_itself(path), os.path.splitext(path)[1]
        if why or ext not in RUNS_LATER:
            return why
        if ext not in READABLE_CODE and parts[-1] not in PROJECT_FILES and os.path.isfile(_there(path)):
            return "it replaces a file that runs"
        if _program_folder(_there(os.path.dirname(path))):
            return "a program's own folder loads what is written beside it"
        return ""

    def by_itself(self, path: str, built: bool = True) -> str:
        """Why what is written at this `norm`ed path runs by itself: a program's or a package manager's own tree, a folder
        on PATH, Git's hooks, a tool's settings, a shell's or PowerShell's start-up file, Startup, a scheduled task, a
        drive's root; "" for anywhere else. With `built` false, not what building and installing fill: such a tree, a
        virtual environment's scripts."""
        parts, unc = parts_of(path), path.startswith("\\\\")
        hit = next((run for run in RUNS_PLACES if (built or run not in TREES)
                    and holds(parts[:-1] if len(run) == 1 else parts, run) >= 0), None)
        if hit:
            return f"{os.sep.join(hit)} runs or loads what is written there"
        if parts and parts[-1] in CODE_PROTECTED_NAMES:
            return f"{parts[-1]} is loaded by a tool that runs code"
        if parts and parts[-1] in RUNS_NAMES:
            return f"{parts[-1]} runs when a shell, PowerShell, Git, pip or a drive starts"
        if built and len(parts) > 2 and parts[-1] in ACTIVATE and parts[-2] in ("scripts", "bin"):
            return "a virtual environment runs it each time it is activated"
        if not WINDOWS:
            # No drive's root and no Windows folder here: launchd's, the desktop's, systemd's and cron's places.
            later = posixplaces.runs_later(parts)
            if later:
                return later
        elif len(parts) <= (3 if unc else 2):
            return "a drive's root runs what is written there when the drive is opened"
        elif not unc and parts[1] == "windows":
            return "Windows' own folder runs what is written there"
        if any(under(path, p) for p in self.startup) or os.path.dirname(path) in self.path_dirs:
            return "a folder on PATH or PowerShell's own profile runs what is written there"
        return ""

    def grantable(self, path: str) -> str:
        """Why this `norm`ed folder cannot be granted ("missing", "root", "app", "secrets", "system", "wide"), or ""."""
        if not os.path.isdir(_there(path)):
            return "missing"
        if under(path, self.scratch):
            return "app"
        if os.path.dirname(path.rstrip("\\/")) == path.rstrip("\\/") or len(path.rstrip("\\/")) <= (3 if WINDOWS else 0):
            return "root"
        why = self.blocked(path, True) or ("system" if any(under(path, p) for p in [self.windows, *self.programs])
                                           else "")
        if why:
            return why
        # A folder that holds the places above would hand them over with it.
        protected = [self.home, self.appdata, self.windows, *self.programs, self.package, self.python]
        if any(under(p, path) for p in protected) or under(self.profile, path):
            return "wide"
        return ""


class Grants:
    """The person's folder rows and their rows for programs run as commands, in the one rule table (safety/rules.py), and
    the log beside them in `desktop`."""

    def __init__(self, desktop: Path, home: Path):
        self.desktop = Path(desktop)
        self.places = Places(home)
        self.lock = threading.Lock()
        self.table = Rules(self.desktop)
        self._held: list[dict] | None = None

    def now(self) -> Grants:
        """These grants as they stand, every rule's folder looked up once: for a step that asks about many places."""
        held = copy.copy(self)
        held._held = self._folders()
        return held

    def _folders(self, rows: list[dict] | None = None) -> list[dict]:
        """The folder rows, and the person's own folders (own_folders) as Always allow rows where no row names that
        folder, as Windows grants these known folders read and write once the agent is allowed them. An allow row of a
        folder that can no longer be granted (Places.grantable) holds nothing. Each with its `place` (`norm`) and whether
        it is `there`; one that does not answer (answers.answered) holds by what it last was, or as it is spelled. `rows`:
        the table's folder rows as a change would leave them (panels/rules.py)."""
        if rows is None and self._held is not None:
            return self._held

        def item(row: dict) -> tuple:
            return self.places.home, row["decision"], row["key"]

        def look(asked: tuple) -> tuple[str, bool]:
            place = norm(asked[2])
            return place, not self.places.grantable(place) if asked[1] == "allow" else os.path.isdir(_there(place))

        rows = self.table.rows("folder") if rows is None else rows
        rows = rows + [{"kind": "folder", "key": place, "decision": "allow", "access": "change", "own": True}
                       for place in own_folders()]
        found = answers.answered(look, map(item, rows))
        out, named = [], set()
        for row in rows:
            place, there = found.get(item(row)) or (spelled(row["key"]), True)
            if (there or row["decision"] != "allow") and not (row.get("own") and place in named):
                out.append({**row, "place": place, "there": there, "answered": not answers.hangs(item(row))})
            if not row.get("own"):
                named.add(place)
        return out

    def decision(self, path: str, write: bool = False, rows: list[dict] | None = None) -> str:
        """What the rows say of a `norm`ed place: "deny", "ask" or "allow", the one that holds of the rows whose folder
        holds it (deny beats ask beats allow, rules.strongest). Among Always allow rows the innermost says what may be
        done there, and one to view only is an ask for a change, as a Read allow rule in Claude Code is no ask rule
        for Edit (code.claude.com/docs/en/permissions). "" when no row holds it. `rows`: the folder rows as `_folders`
        gave them a moment ago."""
        held = [row for row in (self._folders() if rows is None else rows) if under(path, row["place"])]
        said = strongest(row["decision"] for row in held)
        if said != "allow" or not write:
            return said
        inner = max(held, key=lambda row: len(row["place"]))
        return "ask" if inner.get("access") == "read" else "allow"

    def folders(self, held: bool = False, there: bool = False) -> list[str]:
        """Granted folders: the Always allow rows' and the person's own, those still grantable that no Ask every time
        or Never allow row holds; with `held`, those too; with `there`, only those that answered just now."""
        rows = self._folders()
        out, seen = [], set()
        for row in rows:
            if row["decision"] == "allow" and row["place"] not in seen and (row["answered"] or not there) and (
                    held or self.decision(row["place"], False, rows) == "allow"):
                seen.add(row["place"])
                out.append(row["key"])
        return out

    def read_only(self) -> set[str]:
        """The granted folders, `norm`ed, where files may be read but nothing made, moved or changed: the person's
        own among them when they set one so in Settings."""
        return {row["place"] for row in self._folders() if row["decision"] == "allow" and row.get("access") == "read"}

    def roots(self, write: bool = False) -> list[str]:
        """The granted folders, `norm`ed, that no Ask every time or Never allow row holds; with `write`, only those
        that may be changed."""
        rows = self._folders()
        granted = dict.fromkeys(row["place"] for row in rows if row["decision"] == "allow")
        return [root for root in granted if self.decision(root, write, rows) == "allow"]

    def held_back(self, path: str, write: bool) -> bool:
        """A `norm`ed place an Ask every time or Never allow row holds (a folder the person took back is asked for),
        or, for a change, one they set to view only: it stays as they set it, open places or not."""
        return self.decision(path, write) in ("ask", "deny")

    def denied(self, path: str) -> str:
        """The folder of a Never allow row that holds this `norm`ed place, or ""."""
        return next((row["key"] for row in self._folders() if row["decision"] == "deny" and under(path, row["place"])), "")

    def rows_inside(self, path: str) -> list[dict]:
        """The Ask every time and Never allow rows of folders that are inside this `norm`ed one."""
        return [row for row in self._folders() if row["decision"] != "allow" and row["place"] != path
                and under(row["place"], path) and row["there"]]

    def held_rows(self) -> list[dict]:
        """The Ask every time and Never allow rows."""
        return [row for row in self._folders() if row["decision"] != "allow"]

    def asked(self, path: str) -> str:
        """The folder of the Ask every time row that holds this `norm`ed place, the innermost, or "": a yes lets it through for
        that turn and keeps nothing."""
        return self.asked_row(path).get("key", "")

    def asked_row(self, path: str) -> dict:
        return max((row for row in self._folders() if row["decision"] == "ask" and under(path, row["place"])),
                   key=lambda row: len(row["place"]), default={})

    def open(self, path: str, write: bool = False, kept: bool = False) -> bool:
        """A `norm`ed place the character may use under the mode with no question first: one an Always allow row holds
        and no other row holds back (with `write`, granted to change: the person's own folders among them), and the
        app's own scratch; to read, also its kept results, the library's copies to a file tool (`kept`), and anywhere
        open by default that no row holds back (`_by_default`). What is protected (Places.blocked) is refused before
        this is asked; a change elsewhere open by default goes to the reviewer (`outside`)."""
        said = self.decision(path, write)
        if said == "allow":
            return True
        places = self.places
        if not write and any(under(path, own) and path != own
                             for own in (places.spill, *([places.library] if kept else []))):
            return True
        if under(path, places.scratch) and path != places.scratch:
            return True
        return not said and not write and self._by_default(path)

    def closed(self) -> list[str]:
        """What a command may not open while the system holds it (wall.py, winwall.py): what is refused in the person's home
        and in the app's own, less what is open inside that, the system's own places for keys, and the folders of Never
        allow rows. On Windows the guards keep the app's own (guards.py), and of AppData, where programs are too, its
        named secret places are closed."""
        places = self.places
        tools = [norm(os.path.join(places.profile, tool)) for tool in wall.TOOLS] if WINDOWS else []
        opened = (*places.temps, places.scratch, places.spill, *places.skills, *tools,
                  *(os.path.join(places.appdata, name) for name in posixplaces.OWN_IN_LIBRARY))

        def shut(folder: str) -> list[str]:
            found = []
            for entry, place in _entries(folder):
                if WINDOWS and place in (places.appdata, places.home, *tools):
                    continue
                shuts = places.blocked(place, False) in ("app", "secrets")
                if any(under(own, place) for own in opened) if shuts else posixplaces.leads_to_secrets(
                        parts_of(place), parts_of(places.profile)):
                    found += shut(place)
                elif shuts:
                    found.append(entry)
            return found

        # One that does not answer is not asked about once more: nothing in it can be read now.
        denied = [row["key"] for row in self._folders() if row["decision"] == "deny" and row["answered"]]
        kept = _appdata_secrets(places.appdata) if WINDOWS else [*shut(places.home), *SECRET_PLACES]
        return list(dict.fromkeys([*shut(places.profile), *kept, *denied]))

    def outside(self, path: str) -> bool:
        """A `norm`ed place open by default that no row holds and no folder grants to change: a write, an edit, a move
        into it or a delete there goes to the reviewer first, as Claude Code's auto mode approves file edits in the
        working directory alone and sends the rest to its classifier (code.claude.com/docs/en/permission-modes) and
        Codex asks to edit files outside the workspace (developers.openai.com/codex/agent-approvals-security)."""
        return not self.decision(path, True) and not self.open(path, True) and self._by_default(path)

    def theirs(self, path: str) -> bool:
        """A `norm`ed place that holds the person's own files and not a program's: as `_by_default`, less AppData."""
        return self._by_default(path) and not (WINDOWS and under(path, self.places.appdata))

    def _by_default(self, path: str) -> bool:
        """Open to read with no folder granted: anywhere in the person's profile or on a drive other than Windows'
        own."""
        places = self.places
        if not WINDOWS:
            # No path is under a Windows drive here, which left every place open: the profile, a mounted volume
            # (the other drives) and the temporary folders are.
            return posixplaces.open_place(path, places.profile, places.temps)
        if under(path, places.profile) or not under(path, places.drive):
            return True
        if guards.older("shell").drive_closed(path):
            return False
        # The lean set: the rest of Windows' drive too, but Windows', programs' and other people's own places.
        return not any(under(path, p) for p in (places.windows, *places.programs, os.path.dirname(places.profile)))

    def root_of(self, path: str) -> str:
        """The granted folder a `norm`ed path is in (the innermost), or ""."""
        hits = [r for r in self.roots() if under(path, r)]
        return max(hits, key=len) if hits else ""

    def folder_of(self, root: str) -> str:
        """A `norm`ed granted folder as the person chose it."""
        return next((row["key"] for row in self._folders() if row["decision"] == "allow" and row["place"] == root), root)

    def set_folder(self, folder: str, decision: str, read_only: bool = False, by: str = "settings") -> str:
        """A folder row: Always allow (to view only, or to change too), Ask every time or Never allow; the reason it
        cannot be kept, or "". Places.blocked is never grantable: an allow or ask row only for a folder `grantable`
        passes, a deny row for any folder there is but the app's own."""
        real = os.path.realpath(os.path.abspath(folder))
        why = self.places.grantable(norm(real))
        if why and (decision != "deny" or why in ("missing", "app")):
            return why
        self.table.put({"kind": "folder", "key": real, "decision": decision, "by": by,
                        **({"access": "read" if read_only else "change"} if decision == "allow" else {})})
        return ""

    def add(self, folder: str, read_only: bool = False, by: str = "settings") -> str:
        """Grants a folder, to view only or to change too; the reason it cannot be granted, or ""."""
        return self.set_folder(folder, "allow", read_only, by)

    def remove(self, folder: str) -> None:
        """Takes a folder back: it is asked for every time (an Ask every time row) until it is granted again, the
        person's own folders too, and the programs always allowed in it go. A Never allow row of it stays."""
        real = os.path.realpath(os.path.abspath(folder))
        if not any(row["decision"] == "deny" and row["place"] == norm(real) for row in self._folders()):
            self.table.put({"kind": "folder", "key": real, "decision": "ask", "by": "settings"})
        self.table.drop(lambda row: row["kind"] == "program" and bool(row.get("within"))
                        and norms([row["within"]]) == [norm(real)])

    def rules(self) -> list[dict]:
        """The person's always-allow rows for a program run in a granted folder ({id, program, shown, folder, at}),
        the ones whose folder no Ask every time or Never allow row holds."""
        roots = set(self.roots())
        rows = [row for row in self.table.rows("program") if row["decision"] == "allow" and row["match"] == "path"
                and row.get("within")]
        return [{"id": row["id"], "program": row["key"], "shown": row.get("shown") or os.path.basename(row["key"]),
                 "folder": row["within"], "root": root, "at": row["at"]}
                for row, root in zip(rows, norms([row["within"] for row in rows])) if root in roots]

    def allowed(self, program: str, root: str) -> bool:
        """`program` (a `norm`ed file) is always allowed in the `norm`ed granted folder `root`."""
        return any(one_path(r["program"]) == program and r["root"] == root for r in self.rules())

    def allow(self, program: str, shown: str, root: str, by: str = "question") -> None:
        """Keeps “Always allow for this program in this folder” as a row, which Settings lists and can take back."""
        self.table.put({"kind": "program", "match": "path", "key": program, "within": self.folder_of(root),
                        "shown": shown, "decision": "allow", "by": by})

    def forget(self, program: str, folder: str) -> None:
        self.table.drop(lambda row: row["kind"] == "program" and row["match"] == "path" and row["key"] == program
                        and norms([row.get("within") or ""]) == norms([folder]))

    def carry(self, moves: list[tuple[str, str, bool]]) -> None:
        """The Ask every time and Never allow rows of what one change moved (from, to, whether something stands at the first
        still), and of the folders in it, hold where it is now."""
        # A folder moved out of one that moved too is where its own move took it.
        moved = sorted(((norm(src), os.path.realpath(to), stays) for src, to, stays in moves), key=lambda move: -len(move[0]))

        def follow(rows: list[dict]) -> None:
            last = max((row["id"] for row in rows), default=0)
            for row in [row for row in rows if row["kind"] == "folder" and row["decision"] != "allow"]:
                for src, to, stays in moved:
                    if not under(spelled(row["key"]), src):
                        continue
                    # By its last names, as the disk spells them.
                    further = len(parts_of(spelled(row["key"]))) - len(parts_of(src))
                    names = os.path.normpath(row["key"]).split(os.sep)
                    key = os.path.join(to, *names[len(names) - further:])
                    if stays:
                        last += 1
                        rows.append({**row, "id": last, "key": key})
                    else:
                        row["key"] = key
                    break
        if any(row["decision"] != "allow" and under(spelled(row["key"]), src)
               for row in self.table.rows("folder") for src, _, _ in moved):
            self.table.change(follow)

    def program(self, exe: str, cwd: str, names: tuple[str, ...] = ()) -> str:
        """What the Ask every time and Never allow rows say of running the `norm`ed program `exe` in the `norm`ed
        folder `cwd` ("deny", "ask" or ""): a row of that program, or of a word in its name or file name, anywhere or
        in a folder that holds `cwd`. An Always allow row is `allowed`'s, in its own folder alone."""
        return strongest(row["decision"] for row in self.table.rows("program")
                         if row["decision"] != "allow" and program_holds(row, exe, names)
                         and (not row.get("within") or under(cwd, norms([row["within"]])[0])))

    def log(self, entry: dict) -> None:
        """One command, how it was sorted and decided and what came of it, appended to the log file."""
        path = self.desktop / LOG_FILE
        self.desktop.mkdir(parents=True, exist_ok=True)
        with self.lock:
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"at": time.time(), **entry}, ensure_ascii=False) + "\n")
            if path.stat().st_size > 2_000_000:
                lines = path.read_text(encoding="utf-8").splitlines()[-LOG_KEPT:]
                atomic_write_text(path, "\n".join(lines) + "\n")

    def log_rows(self, n: int = 40) -> list[dict]:
        try:
            lines = (self.desktop / LOG_FILE).read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        rows = []
        for line in reversed(lines[-n:]):
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
        return rows

    def clear_log(self) -> None:
        (self.desktop / LOG_FILE).unlink(missing_ok=True)


class Passed:
    """The grants with the folders the person let through for the rest of a turn on their yes, where an Ask every
    time row holds the folder: the yes keeps nothing and the row stays as it is ({`norm`ed folder: write})."""

    def __init__(self, grants: Grants, passes: dict[str, bool]):
        self.grants, self.passes = grants, passes

    def __getattr__(self, name: str):
        return getattr(self.grants, name)

    def now(self) -> Passed:
        return Passed(self.grants.now(), self.passes)

    def _passed(self, path: str, write: bool) -> str:
        """The folder let through that holds this place, "" when the place has a row of its own further in."""
        hits = [root for root, change in self.passes.items() if under(path, root) and (change or not write)]
        asked = self.grants.asked_row(path).get("place", "") if hits else ""
        return max((root for root in hits if under(root, asked)), key=len, default="")

    def open(self, path: str, write: bool = False, kept: bool = False) -> bool:
        return self.grants.open(path, write, kept) or bool(self._passed(path, write) and not self.grants.denied(path))

    def root_of(self, path: str) -> str:
        return self.grants.root_of(path) or self._passed(path, False)


def held_inside(grants: Grants | Passed, path: str, write: bool = False) -> list[dict]:
    """The rows of folders inside this `norm`ed one that keep out a step reaching down into them: the Never allow rows, and
    the Ask every time rows no yes of this turn let through."""
    return [row for row in grants.rows_inside(path) if row["decision"] == "deny" or not grants.open(row["place"], write)]
