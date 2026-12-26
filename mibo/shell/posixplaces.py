"""Where things are on macOS and Linux, for the places rule (grants.py).

Off Windows no drive stands for "the system's", so each Windows place has its counterpart here. Pure functions over
paths already normed (grants.norm, which folds them on macOS) and lower-cased (grants.parts_of), so they are tested on
any system."""
from __future__ import annotations

from mibo.shell.bashtables import SECRET_PATTERNS, SECRET_PLACES, SYSTEM_PLACES

# Where volumes other than the system's own are mounted, the other drives of these systems: /Volumes (Apple, File
# System Programming Guide, "macOS Standard Directories"), /media and /mnt (Filesystem Hierarchy Standard 3.0, 3.11
# and 3.12), /run/media/<user> (where udisks2 mounts a removable disk). On macOS /Volumes also holds a link to the
# system's own volume, which grants.norm follows back to "/".
VOLUMES = ("/Volumes", "/media", "/mnt", "/run/media")
# The temporary folders, open like the profile, where Windows' is inside the profile already: /tmp and /var/tmp
# (FHS 3.0, 3.18 and 5.15), with $TMPDIR (grants.Places adds it; macOS gives each account its own). Codex's
# workspace-write sandbox leaves the same two writable (its exclude_slash_tmp and exclude_tmpdir_env_var settings
# take them away). The other temporary places of bashtables.TEMP_PLACES hold programs' caches and sockets
# (/var/folders beside $TMPDIR, /run/user, /dev/shm) and stay closed [own choice].
TEMPS = ("/tmp", "/var/tmp")
# Inside a profile's Library, the person's own files and not a program's data: iCloud Drive and the cloud drives
# of other programs, which Finder shows as places of theirs (Apple, File Provider: a domain's files are under
# ~/Library/CloudStorage; iCloud Drive's under ~/Library/Mobile Documents) [own choice to leave them open, as
# OneDrive's folder in a Windows profile is].
OWN_IN_LIBRARY = ("mobile documents", "cloudstorage")
# A profile's folders that are other programs' data: Library on a Mac; on Linux snap, where each snap keeps its own
# files (snapcraft.io, "Data locations": ~/snap/<name>/<revision> and ~/snap/<name>/common). The rest of a Linux
# profile's program data is in dot folders, which are closed already (grants.Places.secret).
DATA_TOPS = ("library", "snap")
# Inside those, what stays closed where the rest is open to reads (the lean set, as grants.appdata_secret on Windows):
# macOS' own stores of keys, accounts, cookies and messages, the browsers' profiles, password managers, wallets, chat
# programs and sign-ins, each where the program keeps them, with the folders of the App Store's programs, which macOS
# itself keeps other programs out of.
PROGRAM_SECRETS = (
    *(("library", name) for name in ("keychains", "accounts", "cookies", "httpstorages", "webkit", "safari", "messages",
                                     "identityservices", "containers", "group containers", "ethereum")),
    *(("library", "application support", name) for name in (
        "com.apple.tcc", "google", "microsoft edge", "microsoft edge beta", "microsoft edge dev",
        "microsoft edge canary", "bravesoftware", "vivaldi", "chromium", "yandex", "arc", "firefox", "librewolf", "waterfox",
        "com.operasoftware.opera", "com.operasoftware.operagx", "1password", "bitwarden", "keepassxc", "bitcoin", "exodus",
        "atomic", "ledger live", "telegram desktop", "discord", "signal", "slack", "whatsapp", "claude", "ngrok",
        "filezilla")),
    ("library", "application support", "microsoft", "teams"),
    *(("snap", name) for name in (
        "chromium", "firefox", "brave", "opera", "vivaldi", "thunderbird", "1password", "bitwarden", "keepassxc",
        "bitcoin-core", "telegram-desktop", "discord", "signal-desktop", "slack", "whatsapp-for-linux")))
# What runs by itself once written, beside grants.RUNS_PLACES: launchd's jobs (Apple, "Creating Launch Daemons and
# Agents": ~/Library/LaunchAgents, /Library/LaunchAgents, /Library/LaunchDaemons; StartupItems is the older
# form), the desktop's autostart entries (freedesktop.org, Desktop Application Autostart Specification:
# $XDG_CONFIG_HOME/autostart and $XDG_CONFIG_DIRS/autostart), systemd's units (systemd.unit(5), the unit load
# path: .../systemd/system and .../systemd/user) and cron's tables (cron(8) and crontab(5): /etc/crontab,
# /etc/cron.d, the cron.hourly to cron.monthly folders, /var/spool/cron), with the older /etc/rc.local and init.d.
# A run of one name is a folder; a longer one may end in the file itself.
RUNS_PLACES = (("library", "launchagents"), ("library", "launchdaemons"), ("library", "startupitems"),
               (".config", "autostart"), ("xdg", "autostart"), ("systemd", "system"), ("systemd", "user"),
               ("etc", "crontab"), ("cron.d",), ("cron.hourly",), ("cron.daily",), ("cron.weekly",),
               ("cron.monthly",), ("spool", "cron"), ("etc", "rc.local"), ("init.d",))

# What a command that only reads may read of the system with no question, for nobody put it there but the system and its
# packages, less /usr/local (hier(7) of macOS and Linux), with the files that say what computer this is.
SYSTEM_OWN = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/system/library")
SYSTEM_FACTS = tuple(f"{etc}/{name}" for etc in ("/etc", "/private/etc") for name in (
    "os-release", "lsb-release", "debian_version", "redhat-release", "hosts", "hostname", "timezone", "paths")) + tuple(
    f"/proc/{name}" for name in ("cpuinfo", "meminfo", "version", "loadavg", "uptime", "swaps", "partitions"))
# Where it may list the names besides: the installed programs, and the system's settings and logs.
SYSTEM_NAMES = ("/etc", "/private/etc", "/opt", "/usr/local", "/applications", "/system/applications", "/library", "/snap",
                "/nix", "/boot", "/sys", "/var/log", "/private/var/log")

_SECRET_PLACES = tuple(p.lower() for p in SECRET_PLACES)
_SYSTEM_PLACES = tuple(p.lower() for p in SYSTEM_PLACES)


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def _holds(parts: list[str], run: tuple) -> int:
    return next((i for i in range(len(parts) - len(run) + 1) if tuple(parts[i:i + len(run)]) == run), -1)


def mounted(path: str) -> bool:
    """Inside a volume mounted beside the system's own."""
    return any(path.startswith((top + "/", top.lower() + "/")) for top in VOLUMES)


def open_place(path: str, profile: str, temps: list[str]) -> bool:
    """A place used with no folder granted first: the person's profile, a mounted volume, a temporary folder. By the
    paths as grants.norm gives them: on macOS every spelling of the profile is the profile, on Linux another case is
    another folder."""
    return _under(path, profile) or mounted(path) or any(_under(path, t) for t in temps)


def secret(path: str) -> bool:
    """One of the systems' own places for keys and passwords (bashtables.SECRET_PLACES), in any case."""
    low = path.lower()
    return any(_under(low, p) for p in _SECRET_PLACES) or bool(SECRET_PATTERNS.match(path))


def system(path: str, profile: str, temps: list[str]) -> bool:
    """One of the system's own trees (bashtables.SYSTEM_PLACES), in any case: changed only on the person's yes each
    time and never granted, as Windows' and the programs' folders are. The temporary folders, the mounted volumes
    and a profile that is inside one of them (a service account's) are not the system's."""
    if open_place(path, profile, temps):
        return False
    low = path.lower()
    return any(_under(low, p) for p in _SYSTEM_PLACES)


def told(path: str, names: str) -> bool:
    """A place of the system's own that a command may read, or list (`names`, read._names), with no question when it only
    reads."""
    low = path.lower()
    if names and (any(_under(low, p) for p in SYSTEM_NAMES) or (low == "/" and names == "shallow")):
        return True
    return low in SYSTEM_FACTS or (any(_under(low, p) for p in SYSTEM_OWN) and not _under(low, "/usr/local"))


def library(parts: list[str], profile: list[str]) -> int:
    """Where a profile's Library (or snap, DATA_TOPS) begins among a path's names, or -1: other programs' data, as
    AppData is on Windows (Apple, File System Programming Guide, "The Library Directory Stores App-Specific
    Files"). The profile's own, and any Users/<name>/Library or home/<name>/snap wherever it is (another account,
    a backup, another disk). What is the person's own inside it (OWN_IN_LIBRARY) is not."""
    n = len(profile)
    at = n if parts[:n] == profile and len(parts) > n and parts[n] in DATA_TOPS else next(
        (i + 2 for i in range(len(parts) - 2) if parts[i] in ("users", "home") and parts[i + 2] in DATA_TOPS), -1)
    if at >= 0 and len(parts) > at + 1 and parts[at + 1] in OWN_IN_LIBRARY:
        return -1
    return at


def programs_secret(parts: list[str]) -> bool:
    """One of PROGRAM_SECRETS, by the names from Library or snap on; a snap's own dot folders are what a home's are."""
    return any(tuple(parts[:len(run)]) == run for run in PROGRAM_SECRETS) or (
        parts[0] == "snap" and len(parts) > 3 and parts[3].startswith("."))


def leads_to_secrets(parts: list[str], profile: list[str]) -> bool:
    """A folder of the profile's Library or snap that holds one of PROGRAM_SECRETS."""
    at = library(parts, profile)
    here = tuple(parts[at:])
    return at >= 0 and any(run != here and run[:len(here)] == here for run in PROGRAM_SECRETS)


def runs_later(parts: list[str]) -> str:
    """Why a file written at the place of these names would run without the person starting it, or ""."""
    hit = next((run for run in RUNS_PLACES if _holds(parts[:-1] if len(run) == 1 else parts, run) >= 0), None)
    return f"{'/'.join(hit)} runs what is written there when they sign in, at start-up or on a schedule" if hit else ""
