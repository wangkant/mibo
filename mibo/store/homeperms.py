"""Who may open the home: its user alone."""
from __future__ import annotations

import os
from pathlib import Path

# What a profile folder grants, to all that is in it too: its user (%s), SYSTEM and Administrators; nothing from above.
_OWN = "D:P(A;OICI;FA;;;%s)(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"


def secure_home(home: Path) -> None:
    """Make `home` if missing and open it, and all it holds, to its user alone (chmod 700, or a Windows access list of its own).
    Files written without a mode inherit it; a Windows home outside the profile otherwise grants Authenticated Users."""
    home.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(home, 0o700)
        return
    if _acl_protected(home):
        # Narrowed already, here or by its user; redoing it rewrites every file below.
        return
    _narrow(home)


def _narrow(path: Path) -> None:
    """Gives `path` the access list _OWN; Windows carries it down to what is inside."""
    import ctypes  # noqa: PLC0415 platform
    from ctypes import wintypes  # noqa: PLC0415 platform

    advapi, kernel = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
    for call in (kernel.GetCurrentProcess, kernel.LocalFree):
        call.restype = ctypes.c_void_p
    token, size = wintypes.HANDLE(), wintypes.DWORD()
    # TOKEN_QUERY, then TokenUser: the first field of the answer is the user's SID.
    advapi.OpenProcessToken(ctypes.c_void_p(kernel.GetCurrentProcess()), 8, ctypes.byref(token))
    user = ctypes.create_string_buffer(256)
    advapi.GetTokenInformation(token, 1, user, len(user), ctypes.byref(size))
    kernel.CloseHandle(token)
    sid, wanted, dacl = wintypes.LPWSTR(), ctypes.c_void_p(), ctypes.c_void_p()
    advapi.ConvertSidToStringSidW(ctypes.c_void_p.from_buffer(user), ctypes.byref(sid))
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(_OWN % sid.value, 1, ctypes.byref(wanted), None)
    kernel.LocalFree(sid)
    there, defaulted = wintypes.BOOL(), wintypes.BOOL()
    advapi.GetSecurityDescriptorDacl(wanted, ctypes.byref(there), ctypes.byref(dacl), ctypes.byref(defaulted))
    # No list at all would open the home to everyone. A drive with no permissions to set (FAT, exFAT) refuses this;
    # nothing to narrow there.
    if dacl:
        # SE_FILE_OBJECT, DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION
        advapi.SetNamedSecurityInfoW(str(path), 1, 0x80000004, None, None, dacl, None)
    kernel.LocalFree(wanted)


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
