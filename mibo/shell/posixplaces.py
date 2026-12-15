"""Where things are on macOS and Linux, for the places rule (grants.py).

The rule was written for Windows: the profile and the other drives are open, the rest of the system drive is used
by grant, AppData is other programs' data, Windows' and the programs' own folders are the system's. Off Windows
there is no drive to stand for "the system's", so each of those has its counterpart here, by the systems' own
layouts. Pure functions over a path already made absolute with its links followed (grants.norm) and its names in
lower case (grants.parts_of), so they are tested on any system.
"""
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

_SECRET_PLACES = tuple(p.lower() for p in SECRET_PLACES)
_SYSTEM_PLACES = tuple(p.lower() for p in SYSTEM_PLACES)


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def _holds(parts: list[str], run: tuple) -> int:
    return next((i for i in range(len(parts) - len(run) + 1) if tuple(parts[i:i + len(run)]) == run), -1)


def mounted(path: str) -> bool:
    """Inside a volume mounted beside the system's own."""
    return any(path.startswith(top + "/") for top in VOLUMES)


def open_place(path: str, profile: str, temps: list[str]) -> bool:
    """A place used with no folder granted first: the person's profile, a mounted volume, a temporary folder.
    By the path as it is written: one in another case is not the profile (on a Mac it may be, and is then asked
    for, which is the safe side)."""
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


def runs_later(parts: list[str]) -> str:
    """Why a file written at the place of these names would run without the person starting it, or ""."""
    hit = next((run for run in RUNS_PLACES if _holds(parts[:-1] if len(run) == 1 else parts, run) >= 0), None)
    return f"{'/'.join(hit)} runs what is written there when they sign in, at start-up or on a schedule" if hit else ""
