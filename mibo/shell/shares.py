"""This computer named as another one: its own names, and its own drives and folders reached through a share."""
from __future__ import annotations

import ipaddress
import os
import re
import socket
import sys

from mibo.shell.pstables import LOOPBACK

_SHARE = re.compile(r"[\\/]{2}([^\\/?.][^\\/]*)[\\/]+([^\\/]+)(?:[\\/]+(.*))?$", re.DOTALL)
SHARES = r"SYSTEM\CurrentControlSet\Services\LanmanServer\Shares"


def local_host(host: str) -> bool:
    """A host name that is this computer: localhost in any spelling, a loopback address, its own name."""
    host = host.strip("[]").rstrip(".").lower()
    if host in LOOPBACK or host.endswith(".localhost") or host in ("", ".", "?", "wsl$", "wsl.localhost") or \
            host == os.environ.get("COMPUTERNAME", "").lower():
        return True
    try:
        address = ipaddress.ip_address(host)
        mapped = getattr(address, "ipv4_mapped", None)
        return address.is_loopback or address.is_unspecified or bool(mapped and mapped.is_loopback)
    except ValueError:
        pass
    if host.split() != [host]:
        # inet_aton reads "127.0.0.1 x" as 127.0.0.1; as a host's name it is another one.
        return False
    try:
        # The old numeric forms a URL may use: 2130706433, 0x7f.1, 127.1.
        return socket.inet_aton(host)[0] in (0, 127)
    except OSError:
        return False


def _shared(name: str) -> str:
    """The folder this computer shares under `name`, "" when it shares none so."""
    if re.fullmatch(r"[a-zA-Z]\$", name):
        return name[0] + ":\\"
    if name.lower() == "admin$":
        return os.environ.get("SYSTEMROOT") or r"C:\Windows"
    import winreg  # noqa: PLC0415 platform
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SHARES) as key:
            said = winreg.QueryValueEx(key, name)[0]
    except OSError:
        return ""
    return next((line[len("Path="):] for line in said if line.startswith("Path=")), "")


def own_place(path: str) -> str:
    """A path through one of this computer's own shares (\\\\localhost\\D$\\work) as the place itself (D:\\work); any other
    as it is."""
    found = _SHARE.match(path) if sys.platform == "win32" else None
    if not found or not local_host(found[1]):
        return path
    folder = _shared(found[2])
    return os.path.normpath(os.path.join(folder, (found[3] or "").lstrip("\\/"))) if folder else path
