"""The project's GitHub releases as the app's update meets them (mibo/updates.py), served by the stand-in site:
a release's listing on api.github.com, its SHA256SUMS.txt (and a signature) and its files on github.com, each
file sent on by a redirect to GitHub's asset host. The app's own checks run whole: its https addresses, its hosts,
the public-address guard (the names answer with public addresses, harness.sites.PublicWeb) and the pinned
transport's place in it; only the bytes travel over the site on 127.0.0.1, at the same path. `hops` records every
request the app made, as (host, url); `launched` every program it started, with its command line, and nothing
starts for real: each runs until the test ends it (`installers`). The project's own site, the second way to a release, is asked only by a test that opens it
(`site_too`); a host in `away` answers nothing."""
from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import threading
import types

import httpx

from mibo import ed25519, updates
from mibo.web import ingestion

API_HOST, FILE_HOST, ASSET_HOST = "api.github.com", "github.com", "release-assets.githubusercontent.com"
SITE_HOST = "charune.com"
# A host outside the release answers publicly too, so only the update's own rules can keep it out.
ADDRESSES = {API_HOST: "140.82.112.5", FILE_HOST: "140.82.112.3", ASSET_HOST: "185.199.108.133", SITE_HOST: "104.21.14.10",
             "evil.example": "93.184.216.34"}
INSTALLER = b"MZ stand-in installer " + bytes(range(256)) * 64


def signature(secret: bytes, message: bytes) -> tuple[bytes, bytes]:
    """An Ed25519 key's public half, made from `secret`, and its signature of `message` (RFC 8032, 5.1.6)."""
    def encode(point) -> bytes:
        inverse = pow(point[2], ed25519.P - 2, ed25519.P)
        x, y = point[0] * inverse % ed25519.P, point[1] * inverse % ed25519.P
        return (y | (x & 1) << 255).to_bytes(32, "little")

    digest = hashlib.sha512(secret).digest()
    scalar = int.from_bytes(digest[:32], "little") & ((1 << 254) - 8) | (1 << 254)
    public = encode(ed25519._mul(scalar, ed25519.BASE))
    r = int.from_bytes(hashlib.sha512(digest[32:] + message).digest(), "little") % ed25519.L
    point = encode(ed25519._mul(r, ed25519.BASE))
    h = int.from_bytes(hashlib.sha512(point + public + message).digest(), "little") % ed25519.L
    return public, point + ((r + h * scalar) % ed25519.L).to_bytes(32, "little")


class Installer:
    """A program the app started, which runs until `end`."""

    def __init__(self) -> None:
        self.ended = threading.Event()

    def end(self) -> None:
        self.ended.set()

    def wait(self) -> int:
        self.ended.wait()
        return 0


class Releases:
    def __init__(self, monkeypatch, site, web) -> None:
        self.site = site
        # A build from before the project had a key, held to its checksum: a test of signatures sets its own key.
        monkeypatch.setattr(updates, "SIGNING_KEY", "")
        # No proxy of the computer the tests run on, and no waits before a download is tried again.
        monkeypatch.setattr(updates, "_proxy", lambda url: "")
        monkeypatch.setattr(updates, "AGAIN_S", (0, 0, 0, 0))
        self.hops: list[tuple[str, str]] = []
        self.away: set[str] = set()
        self._patch = monkeypatch
        self.launched: list = []
        self.installers: list[Installer] = []
        for host, address in ADDRESSES.items():
            web.name(host, address)
        releases = self

        class Forward(httpx.AsyncHTTPTransport):
            """The pinned transport's stand-in: the request goes to the site, at the address the app asked for."""

            def __init__(self, hostname: str, pinned_ip: str) -> None:
                super().__init__(trust_env=False)
                self.pinned_ip = pinned_ip

            async def handle_async_request(self, request):
                releases.hops.append((request.url.host, str(request.url)))
                if request.url.host in releases.away:
                    raise httpx.ConnectError("away")
                port = int(site.url.rsplit(":", 1)[1])
                request.url = request.url.copy_with(scheme="http", host="127.0.0.1", port=port)
                return await super().handle_async_request(request)

        monkeypatch.setattr(ingestion, "_PinnedAsyncHTTPTransport", Forward)

        def start(command, **named) -> Installer:
            self.launched.append(command)
            self.installers.append(Installer())
            return self.installers[-1]

        monkeypatch.setattr(updates, "subprocess", types.SimpleNamespace(
            Popen=start, DEVNULL=subprocess.DEVNULL,
            CREATE_NEW_PROCESS_GROUP=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            DETACHED_PROCESS=getattr(subprocess, "DETACHED_PROCESS", 0)))

    def publish(self, version: str, how: str = "installer", data: bytes = INSTALLER, *, sums: bytes | None = None,
                size: int | None = None, signature: bytes | None = None, served: bytes | None = None,
                redirect: str = "", tag: str = "") -> str:
        """Release `version` with `data` as this way's file: its listing, its SHA256SUMS.txt (`sums` in place of
        the true one) and, given, its signature. `size`: what the listing states; `served`: what the file's
        address sends instead of `data`; `redirect`: where github.com sends the file on to. The file's name."""
        name = updates.asset(version, how)
        sums = sums if sums is not None else f"{hashlib.sha256(data).hexdigest()}  {name}\n".encode()
        assets = [{"name": name, "size": len(data) if size is None else size},
                  {"name": updates.SUMS, "size": len(sums)}]
        base = f"/wangkant/mibo/releases/download/v{version}/"
        self.site.put(base + updates.SUMS, sums, "text/plain")
        if signature is not None:
            assets.append({"name": updates.SIGNATURE, "size": len(signature)})
            self.site.put(base + updates.SIGNATURE, signature, "application/octet-stream")
        stored = f"/github-production-release-asset/{version}/{name}"
        self.site.put(base + name, b"", "text/plain", status=302,
                      headers={"Location": redirect or f"https://{ASSET_HOST}{stored}"})
        self.site.put(stored, data if served is None else served, "application/octet-stream")
        self.site.put(f"/repos/wangkant/mibo/releases/tags/v{version}", json.dumps(
            {"tag_name": tag or f"v{version}", "draft": False, "prerelease": False, "assets": assets}),
            "application/json")
        return name

    def site_too(self, version: str, secret: bytes = b"k" * 32, *, how: str = "installer", data: bytes = INSTALLER,
                 news: dict[str, str] | None = None, tag: str = "") -> None:
        """Release `version`, signed by the key the app carries here unless `secret` is another's, on GitHub and on the
        project's site, whose listing names `tag`; and the app's daily check reaching both stand-ins."""
        name = updates.asset(version, how)
        sums = f"{hashlib.sha256(data).hexdigest()}  {name}\n".encode()
        sums += "".join(f"# news {lang}: {text}\n" for lang, text in (news or {}).items()).encode()
        signed = signature(secret, sums)[1]
        self._patch.setattr(updates, "SIGNING_KEY", base64.b64encode(signature(b"k" * 32, b"")[0]).decode())
        self.publish(version, how, data, sums=sums, signature=signed)
        listing = json.dumps({"tag_name": tag or f"v{version}", "draft": False, "prerelease": False, "assets": [
            {"name": file, "size": len(body)} for file, body in
            ((name, data), (updates.SUMS, sums), (updates.SIGNATURE, signed))]})
        self.site.put("/repos/wangkant/mibo/releases/latest", listing, "application/json")
        self.site.put("/mibo/releases/latest", listing, "application/json")
        for file, body in ((name, data), (updates.SUMS, sums), (updates.SIGNATURE, signed)):
            self.site.put(f"/mibo/releases/download/v{version}/{file}", body, "application/octet-stream")
        real = httpx.Client

        def get(url: str, **named) -> httpx.Response:
            host = httpx.URL(url).host
            self.hops.append((host, url))
            if host in self.away:
                raise httpx.ConnectError("away")
            with real(trust_env=False) as client:
                return client.get(self.site.url + httpx.URL(url).path, headers=named["headers"])

        self._patch.setattr(httpx, "get", get)

    def found(self, home, version: str) -> None:
        """The app's own last check saw `version` (updates.check's record)."""
        cache = home / "runtime" / "desktop" / "update.json"
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"checked": 1, "latest": version, "failed": False}), encoding="utf-8")
