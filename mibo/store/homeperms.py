"""Who may open the home: its user alone."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path


def secure_home(home: Path) -> None:
    """Make `home` if missing and open it, and all it holds, to its user alone.
    Files the app writes without a mode (covers, logs, the page's token link)
    take it from here: on POSIX the umask leaves them readable to all, and on
    Windows a home outside the profile (D:\\...) inherits "Authenticated Users:
    Modify", where chmod does nothing. Cheap once done, so every start calls
    it, and homes made by earlier versions are narrowed too."""
    home.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(home, 0o700)
        return
    if _acl_protected(home):
        # Narrowed already, here or by its user; redoing it rewrites every file below.
        return
    whoami = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True,
                            errors="replace", stdin=subprocess.DEVNULL)
    sid = whoami.stdout.strip().rsplit(",", 1)[-1].strip('"')
    # What a profile folder grants: the user, SYSTEM and Administrators.
    grants = [f"*{who}:(OI)(CI)F" for who in (sid, "S-1-5-18", "S-1-5-32-544")]
    # A drive with no permissions to set (FAT, exFAT) refuses; nothing to narrow there.
    subprocess.run(["icacls", str(home), "/inheritance:r", "/grant:r", *grants],
                   capture_output=True, stdin=subprocess.DEVNULL)


def _acl_protected(path: Path) -> bool:
    """Whether `path` keeps its own permissions rather than its parent folder's."""
    import ctypes  # noqa: PLC0415 platform
    from ctypes import wintypes  # noqa: PLC0415 platform

    advapi = ctypes.WinDLL("advapi32")
    descriptor = ctypes.c_void_p()
    # SE_FILE_OBJECT, DACL_SECURITY_INFORMATION
    if advapi.GetNamedSecurityInfoW(str(path), 1, 4, None, None, None, None, ctypes.byref(descriptor)):
        return False
    control, revision = wintypes.WORD(), wintypes.DWORD()
    advapi.GetSecurityDescriptorControl(descriptor, ctypes.byref(control), ctypes.byref(revision))
    ctypes.WinDLL("kernel32").LocalFree(descriptor)
    return bool(control.value & 0x1000)  # SE_DACL_PROTECTED
