"""The system's proxies as the app's HTTP clients take them, and the addresses no proxy has a say in."""
from __future__ import annotations

import re
import urllib.request
from urllib.parse import urlsplit

import httpx
import httpx2

# httpx knows one name for a SOCKS proxy. GNOME's settings write socks://; Windows' state no version, which urllib reads as
# SOCKS 4. [own choice] Read as SOCKS 5, which the programs that set them speak; a proxy that does not is not reached, and
# never passed by.
_SOCKS = re.compile(r"^socks4?a?://")


def found() -> dict[str, str]:
    """{scheme: address} of the system's proxies now (urllib.request.getproxies), a SOCKS one by the name httpx knows; one
    that stands alone, as macOS' settings give it, is for every address."""
    named = {scheme: _SOCKS.sub("socks5://", address) for scheme, address in urllib.request.getproxies().items()}
    if named.get("socks", "").startswith("socks5"):
        named.setdefault("all", named["socks"])
    return named


# Every client that is given no proxy of its own, the SDKs' too, looks them up by this name as it is made.
httpx._utils.getproxies = httpx2._utils.getproxies = found


def loopback(url: str) -> bool:
    """Whether `url` is on this computer, where no proxy leads."""
    return (urlsplit(url).hostname or "").lower() in ("localhost", "127.0.0.1", "::1")
