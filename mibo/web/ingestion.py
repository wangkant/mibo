"""Content understanding: the links and pictures in a message.

All network egress goes through the SSRF guard; third-party URLs are untrusted."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import functools
import hashlib
import io
import ipaddress
import logging
import re
import socket
import ssl
import time
import warnings
import zlib
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpcore
import httpx
from httpcore._backends.auto import AutoBackend

from mibo.store.config_env import env_int
from mibo.text.textproc import detect_image_mime
from mibo.web import bilibili
from mibo.web.bilibili import cap_cache, format_line

logger = logging.getLogger("agent")

# A reading of a picture takes this many tokens at most: a screenshot's or a receipt's text, whole.
VISION_READ_TOKENS = 1500
# A busy vision model or a dropped connection is asked again this many times, by the SDK (transport.client).
VISION_RETRIES = 2

MAX_URL_LENGTH = 4096
MAX_HTML_WIRE_BYTES = 128 * 1024
MAX_HTML_DECODED_BYTES = 128 * 1024
MAX_IMAGE_PIXELS = 16_000_000
MAX_IMAGE_DIMENSION = 8192

# Internal by definition (RFC 6761/2606), so rejected without a lookup.
_RESERVED_LOCAL_NAMES = frozenset({
    "localhost", "localhost.localdomain",
    "ip6-localhost", "ip6-loopback",
})


@dataclass(frozen=True)
class SafeFetchResult:
    """A bounded body plus the final URL after validated redirects."""

    url: str
    status_code: int
    headers: dict[str, str]
    content: bytes


def _ip_obj_is_internal(ip) -> bool:
    # A mapped address reaches the IPv4 host it names, so judge that host.
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    # `not is_global` catches CGNAT 100.64.0.0/10 (a cloud metadata range no
    # flag below covers); site-local fec0::/10 still reports is_global on 3.11.
    return (not ip.is_global or getattr(ip, "is_site_local", False)
            or ip.is_private or ip.is_loopback or ip.is_link_local
            or ip.is_reserved or ip.is_multicast or ip.is_unspecified)


def _is_internal_ip(value: str) -> bool:
    """Unparsable counts as internal: the SSRF guard fails closed."""
    try:
        ip = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return True
    return _ip_obj_is_internal(ip)


def internal_host(host: str) -> bool:
    """A host name or literal address that is this computer or its network, judged without a lookup."""
    host = (host or "").strip("[]").rstrip(".").lower()
    if not host or host in _RESERVED_LOCAL_NAMES or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    return _ip_obj_is_internal(ip)


def _url_for_log(url: str) -> str:
    """`scheme://host[:port]/…` of a fetched URL, for a log line: the path can
    carry a token (Telegram file URLs do)."""
    try:
        parts = urlsplit(str(url))
        scheme = parts.scheme.lower()
        if scheme and scheme not in ("http", "https"):
            # base64:// and file:// "hosts" are payload or path, not a host.
            return f"{scheme[:16]}://…"
        host = parts.hostname or ""
        port = parts.port
    except (TypeError, ValueError):
        return "<unparsable url>"
    if not scheme or not host:
        return "<unparsable url>"
    if ":" in host:
        host = f"[{host}]"
    return f"{scheme}://{host}{f':{port}' if port else ''}/…"


async def resolve_public_target(url: str) -> tuple[str, str, int] | None:
    """Resolve once and return (hostname, pinned public IP, port), or None.
    Fails closed unless every returned address is public."""
    try:
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        host = (parsed.hostname or "").strip("[]").rstrip(".")
        if scheme not in ("http", "https") or not host:
            return None
        port = parsed.port or (443 if scheme == "https" else 80)
    except (TypeError, ValueError):
        return None

    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        try:
            infos = await asyncio.to_thread(
                socket.getaddrinfo,
                host,
                port,
                type=socket.SOCK_STREAM,
            )
        except Exception:
            return None
        addresses: list[str] = []
        for info in infos:
            address = str(info[4][0]).split("%", 1)[0]
            if address not in addresses:
                addresses.append(address)
        if not addresses or any(_is_internal_ip(address) for address in addresses):
            return None
        return host, addresses[0], port
    else:
        address = str(literal)
        if _is_internal_ip(address):
            return None
        return host, address, port


# Floor tests patch this name, so the guarded fetch calls through it.
_resolve_public_target = resolve_public_target


class _PinnedNetworkBackend(httpcore.AsyncNetworkBackend):
    """Connect only to the address validated for one URL hop."""

    def __init__(self, hostname: str, pinned_ip: str) -> None:
        self.hostname = hostname.casefold().rstrip(".")
        self.pinned_ip = pinned_ip
        self._backend = AutoBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options=None,
    ):
        requested = str(host).casefold().rstrip(".")
        if requested != self.hostname:
            raise OSError("pinned transport refused an unexpected hostname")
        return await self._backend.connect_tcp(
            self.pinned_ip,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options=None,
    ):
        raise OSError("pinned HTTP transport does not permit Unix sockets")

    async def sleep(self, seconds: float) -> None:
        await self._backend.sleep(seconds)


@functools.lru_cache(maxsize=1)
def _default_ssl_context() -> ssl.SSLContext:
    """Shared: creating one loads the system's certificates, 10 ms a fetch."""
    return ssl.create_default_context()


class PinnedAsyncHTTPTransport(httpx.AsyncHTTPTransport):
    """httpx transport that pins TCP while retaining the original Host/SNI."""

    def __init__(self, hostname: str, pinned_ip: str) -> None:
        ssl_context = _default_ssl_context()
        backend = _PinnedNetworkBackend(hostname, pinned_ip)
        super().__init__(
            verify=ssl_context,
            trust_env=False,
            http1=True,
            http2=False,
        )
        # httpcore receives the original URL origin, so HTTP Host and TLS SNI
        # remain the hostname. Only connect_tcp is replaced with the pinned IP.
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl_context,
            max_connections=10,
            max_keepalive_connections=0,
            http1=True,
            http2=False,
            network_backend=backend,
        )
        self.pinned_ip = pinned_ip


# The update tests' harness patches this name, so the guarded fetch builds through it.
_PinnedAsyncHTTPTransport = PinnedAsyncHTTPTransport


def _decode_body(
    chunks: list[bytes],
    encoding: str,
    max_decoded_bytes: int,
) -> bytes | None:
    """Decode one bounded HTTP content-coding without unbounded allocation."""
    if encoding in ("", "identity"):
        body = b"".join(chunks)
        return body if len(body) <= max_decoded_bytes else None
    if encoding == "gzip":
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    elif encoding == "deflate":
        decoder = zlib.decompressobj()
    else:
        return None

    decoded = bytearray()
    try:
        for chunk in chunks:
            remaining = max_decoded_bytes - len(decoded)
            if remaining < 0:
                return None
            part = decoder.decompress(chunk, remaining + 1)
            decoded.extend(part)
            if len(decoded) > max_decoded_bytes or decoder.unconsumed_tail:
                return None
        remaining = max_decoded_bytes - len(decoded)
        decoded.extend(decoder.flush(remaining + 1))
    except zlib.error:
        return None
    if len(decoded) > max_decoded_bytes or not decoder.eof:
        return None
    return bytes(decoded)


def _type_allowed(response: httpx.Response, allowed_content_types: tuple[str, ...], require_content_type: bool) -> bool:
    """Whether the answer's content type is one asked for (a "text/" entry takes its subtypes)."""
    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if require_content_type and not content_type:
        return False
    return not allowed_content_types or any(
        content_type == allowed.rstrip("/") or content_type.startswith(allowed) for allowed in allowed_content_types)


async def _bounded_result(response: httpx.Response, current: str, max_wire_bytes: int,
                          max_decoded_bytes: int) -> SafeFetchResult | None:
    """The answer's body within both limits, on the wire and decoded; None past either."""
    length = response.headers.get("content-length", "")
    with contextlib.suppress(TypeError, ValueError):
        if length and int(length) > max_wire_bytes:
            return None
    chunks: list[bytes] = []
    wire_size = 0
    async for chunk in response.aiter_raw():
        wire_size += len(chunk)
        if wire_size > max_wire_bytes:
            return None
        chunks.append(chunk)
    encoding = response.headers.get("content-encoding", "").strip().lower()
    body = _decode_body(chunks, encoding, max_decoded_bytes)
    if body is None:
        return None
    return SafeFetchResult(
        url=str(getattr(response, "url", current) or current),
        status_code=response.status_code,
        headers={str(k): str(v) for k, v in response.headers.items()},
        content=body,
    )


# What may follow a redirect to another origin: Authorization, Cookie and any key header the caller set stay behind,
# as httpx drops Authorization (Client._redirect_headers), requests does (Session.rebuild_auth) and the Fetch
# standard does ("redirect" step: a cross-origin hop removes Authorization). Names are an allowlist, since a custom
# key header has no fixed name. A hop that leaves https is a different origin, so it carries none either.
_CROSS_ORIGIN_HEADERS = frozenset({"user-agent", "accept", "accept-language", "accept-encoding", "range"})


def _origin(url: httpx.URL) -> tuple[str, str, int | None]:
    return url.scheme, url.host, url.port


def _without_credentials(headers: dict) -> dict:
    return {k: v for k, v in headers.items() if k.lower() in _CROSS_ORIGIN_HEADERS}


async def safe_fetch_url(
    url: str,
    *,
    timeout: float,
    max_wire_bytes: int,
    max_decoded_bytes: int,
    headers: dict | None = None,
    allowed_content_types: tuple[str, ...] = (),
    require_content_type: bool = False,
    max_redirects: int = 5,
    client_factory=None,
) -> SafeFetchResult | None:
    """Fetch with address pinning, redirect checks, and strict body limits."""
    current = url
    request_headers = dict(headers or {})
    request_headers.setdefault("Accept-Encoding", "gzip, deflate")

    for _ in range(max_redirects + 1):
        if not current or len(current) > MAX_URL_LENGTH:
            return None
        try:
            resolved = await asyncio.wait_for(_resolve_public_target(current), timeout=timeout)
        except asyncio.TimeoutError:
            logger.warning("[Agent] DNS resolution timed out: %s", _url_for_log(current))
            return None
        if resolved is None:
            logger.warning("[Agent] refusing internal/unresolvable URL hop: %s", _url_for_log(current))
            return None
        hostname, pinned_ip, _port = resolved
        transport = _PinnedAsyncHTTPTransport(hostname, pinned_ip)
        factory = client_factory or httpx.AsyncClient
        try:
            client_cm = factory(timeout=timeout, transport=transport, follow_redirects=False, trust_env=False)
            async with client_cm as client, client.stream(
                    "GET", current, headers=request_headers, follow_redirects=False) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location", "")
                    if not location:
                        return None
                    following = httpx.URL(current).join(location)
                    if _origin(following) != _origin(httpx.URL(current)):
                        request_headers = _without_credentials(request_headers)
                    current = str(following)
                    continue
                if response.status_code == 304 and "If-None-Match" in request_headers:
                    # The page is as it was, and nothing of it is sent.
                    return SafeFetchResult(current, 304, {}, b"")
                if response.status_code != 200 or not _type_allowed(
                        response, allowed_content_types, require_content_type):
                    return None
                return await _bounded_result(response, current, max_wire_bytes, max_decoded_bytes)
        except Exception as e:
            logger.debug("[Agent] safe fetch failed (%s): %s", _url_for_log(current), e)
            return None
        finally:
            # A fake client factory may ignore the transport; closing twice is
            # safe for httpx and ensures the transport never leaks a pool.
            with contextlib.suppress(Exception):
                await transport.aclose()
    logger.warning("[Agent] redirect cap exceeded: %s", _url_for_log(url))
    return None


_URL_SKIP_EXT = (".zip", ".rar", ".7z", ".tar", ".gz", ".exe", ".msi", ".dmg",
                 ".apk", ".pdf", ".mp4", ".mp3", ".mov", ".avi", ".mkv",
                 ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")


def max_image_bytes() -> int:
    """The most bytes a picture decoded or passed on may hold, read when used: the home's settings reach the
    environment after this module is loaded."""
    return env_int("VISION_MAX_IMAGE_BYTES", 5_000_000, minimum=1)


def fetch_image_bytes(url: str) -> bytes | None:
    """The bytes of a picture the person attached, from its base64:// form; None when they are not a
    picture within max_image_bytes()."""
    most = max_image_bytes()
    encoded = url.removeprefix("base64://")
    if len(encoded) > ((most + 2) // 3) * 4 + 4:
        logger.warning("[Agent] base64 image exceeds size limit")
        return None
    try:
        data = base64.b64decode(encoded, validate=True)
    except Exception as e:
        logger.debug("[Agent] base64 image decode failed: %s", e)
        return None
    if len(data) > most or not detect_image_mime(data):
        return None
    return data


def _host_is_internal(url: str) -> bool:
    """Network-free SSRF pre-filter: an internal IP literal or reserved name.

    A fast reject, not the boundary (`resolve_public_target` pins each
    connection). It never resolves: getaddrinfo would block the event loop,
    and a name resolved here says nothing about the address connected later."""
    try:
        return internal_host(urlsplit(url).hostname or "")
    except Exception:
        return True


async def _safe_get(url: str, *, timeout: float,
                    headers: dict | None = None,
                    max_redirects: int = 5) -> httpx.Response | None:
    """GET with every redirect hop re-resolved, re-validated and pinned; None
    if a hop is internal or the redirect cap is exceeded."""
    result = await safe_fetch_url(
        url,
        timeout=timeout,
        max_wire_bytes=MAX_HTML_WIRE_BYTES,
        max_decoded_bytes=MAX_HTML_DECODED_BYTES,
        headers=headers,
        allowed_content_types=("text/html", "application/xhtml+xml"),
        require_content_type=True,
        max_redirects=max_redirects,
    )
    if result is None:
        return None
    request = httpx.Request("GET", result.url)
    # The body is already decoded, so drop the framing headers, or httpx
    # re-runs gzip over plaintext and every gzip-served link degrades.
    headers = {
        k: v for k, v in (result.headers or {}).items()
        if k.lower() not in ("content-encoding", "content-length",
                             "transfer-encoding")
    }
    return httpx.Response(
        result.status_code,
        headers=headers,
        content=result.content,
        request=request,
    )


def _should_skip_url(url: str) -> bool:
    u = url.lower()
    if any(u.split('?')[0].endswith(ext) for ext in _URL_SKIP_EXT):
        return True
    return _host_is_internal(url)


async def _fetch_oembed_youtube(url: str) -> str:
    """YouTube exposes a public oEmbed endpoint with no API key needed."""
    try:
        async with httpx.AsyncClient(timeout=5, follow_redirects=True, max_redirects=5) as c:
            r = await c.get(
                "https://www.youtube.com/oembed",
                params={"url": url, "format": "json"},
                headers={"User-Agent": "Mozilla/5.0"},
            )
            if r.status_code != 200:
                return ""
            data = r.json()
            title = (data.get("title") or "").strip()
            author = (data.get("author_name") or "").strip()
            if title:
                line = f'[YouTube] "{title}"'
                if author:
                    line += f" — {author}"
                return line
    except Exception as e:
        logger.debug("[Agent] youtube oembed failed (%s): %s", url, e)
    return ""


async def _fetch_og_meta(url: str) -> str:
    """`[site] "title" description` from the page's own head (web/fetch.head), or "" when it names neither."""
    from mibo.web import fetch  # noqa: PLC0415 cycle: web.fetch imports ingestion
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    # _safe_get: redirects re-checked per hop (SSRF via 302 blocked)
    r = await _safe_get(url, timeout=5, headers=headers)
    if r is None or r.status_code != 200:
        return ""
    facts = fetch.head(fetch.decoded(r.content, r.headers.get("content-type", "")), str(r.url))[0]
    title, desc = facts["title"][:80], " ".join(facts["description"].split())[:120]
    if not title and not desc:
        return ""
    return f"[{facts['site']}]" + (f' "{title}"' if title else "") + (f" {desc}" if desc else "")


def _url_cache_key(url: str) -> str:
    """Fixed-size key: URLs may contain credentials or megabytes of text."""
    return "url:" + hashlib.sha256(url.encode("utf-8", errors="replace")).hexdigest()


def _image_cache_key(url: str) -> str:
    """Caption-cache key, hashed: base64:// pseudo-URLs can be megabytes."""
    prefix = "b64:" if url.startswith("base64://") else "url:"
    return prefix + hashlib.sha256(
        url.encode("utf-8", errors="replace"),
    ).hexdigest()


def _gif_first_frame_png(gif_bytes: bytes) -> bytes:
    """A GIF's first frame as PNG, or b"" so the caller falls back to OCR."""
    most = max_image_bytes()

    class _BoundedBuffer(io.BytesIO):
        def write(self, data) -> int:
            if self.tell() + len(data) > most:
                raise ValueError("converted image exceeds byte limit")
            return super().write(data)

    im = None
    try:
        from PIL import Image  # noqa: PLC0415 heavy
        Image.MAX_IMAGE_PIXELS = min(
            Image.MAX_IMAGE_PIXELS or MAX_IMAGE_PIXELS,
            MAX_IMAGE_PIXELS,
        )
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            im = Image.open(io.BytesIO(gif_bytes), formats=("GIF",))
            width, height = im.size
            if (
                width <= 0
                or height <= 0
                or width > MAX_IMAGE_DIMENSION
                or height > MAX_IMAGE_DIMENSION
                or width * height > MAX_IMAGE_PIXELS
            ):
                return b""
            im.seek(0)
            out = _BoundedBuffer()
            converted = im.convert("RGB")
            try:
                converted.save(out, format="PNG")
            finally:
                if converted is not im:
                    converted.close()
            return out.getvalue()
    except Exception as e:
        logger.debug("[Agent] GIF→PNG failed: %s: %s", type(e).__name__, e)
        return b""

    finally:
        if im is not None:
            im.close()


def _vision_text(body: dict) -> str:
    return (body.get("choices") or [{}])[0].get("message", {}).get("content", "") or ""


class ContentIngestion:
    """What the links and pictures in the person's messages say, cached for the agent's life (agent.reading)."""

    #: Wall clock for describing one message's links, which run concurrently:
    #: a slow or tarpit host costs its own descriptor, never the turn.
    LINK_ENRICHMENT_BUDGET_SEC = 10.0

    # A picture the person sent in their own chat: the reply model answers from this alone.
    VISION_READ_PROMPT = (
        "Someone sent this picture to their assistant and will ask about it. The assistant "
        "cannot see it and answers from what you write.\n"
        "1. Copy all the text and numbers in it exactly as written, in reading order; a table row by row.\n"
        "2. Then say in a sentence or two what it shows (a screenshot of what, a photo of what).\n"
        "3. If you can't make it out, reply \"can't see\". Never invent anything."
    )

    def __init__(self, models, vision_model: str, vision_api_key: str, vision_base_url: str) -> None:
        self._models = models
        self._vision_model = vision_model
        self._vision_api_key = vision_api_key
        self._vision_base_url = vision_base_url
        self._image_captions: dict[str, str] = {}
        self._bili_info: dict[str, dict] = {}
        # url -> rendered descriptor, a bounded FIFO.
        self._url_info: dict[str, str] = {}
        self._wbi_keys: tuple[str, str] = ("", "")
        self._wbi_keys_ts: float = 0.0

    async def _describe_url(self, url: str) -> str:
        """A descriptor for one URL: Bilibili API, YouTube oEmbed, or the page's
        OG tags. Cached; "[link]" on failure, so the model knows a URL was there."""
        if not url or len(url) > MAX_URL_LENGTH or _should_skip_url(url):
            return ""
        cache_key = _url_cache_key(url)
        if cache_key in self._url_info:
            return self._url_info[cache_key]
        if len(self._url_info) >= 200:
            self._url_info.pop(next(iter(self._url_info)))

        result = ""
        host = url.split('//', 1)[-1].split('/', 1)[0].lower()
        if "bilibili.com" in host or "b23.tv" in host:
            info = await self._fetch_bili_info(url)
            if info:
                result = format_line(info)
        elif "youtube.com" in host or "youtu.be" in host:
            result = await _fetch_oembed_youtube(url)
        else:
            result = await _fetch_og_meta(url)

        if not result:
            result = "[link]"
        self._url_info[cache_key] = result
        return result

    async def describe_urls(self, urls: list[str]) -> list[str]:
        """One descriptor per URL, aligned with `urls` ("" for a failure or a
        link still loading at ``LINK_ENRICHMENT_BUDGET_SEC``). Concurrent, so a
        straggler costs only its own descriptor."""
        if not urls:
            return []
        tasks = [asyncio.ensure_future(self._describe_url(u)) for u in urls]
        try:
            done, _ = await asyncio.wait(
                tasks, timeout=self.LINK_ENRICHMENT_BUDGET_SEC)
        finally:
            stragglers = [t for t in tasks if not t.done()]
            for t in stragglers:
                t.cancel()
        if stragglers:
            await asyncio.gather(*stragglers, return_exceptions=True)
            logger.info("[Agent] link enrichment: %d of %d links over the %gs "
                        "budget", len(stragglers), len(urls),
                        self.LINK_ENRICHMENT_BUDGET_SEC)
        out: list[str] = []
        for task in tasks:
            desc = task.result() if task in done else ""
            out.append(desc if desc and desc != "[link]" else "")
        return out

    async def _fetch_bili_info(self, url: str) -> dict:
        """Bilibili title/uploader/desc (and AI summary) for a share URL, via
        b23.tv and the web view API; {} on any failure. `_describe_url` has checked the URL's length."""
        cache_key = _url_cache_key(url)
        if cache_key in self._bili_info:
            return self._bili_info[cache_key]
        real_url = url
        if "b23.tv" in url:
            # "contains b23.tv" is not "is a shortlink": never fetch internal hosts.
            if _host_is_internal(url):
                logger.warning("[Agent] refusing internal-address b23 url: %s", _url_for_log(url))
                self._bili_info[cache_key] = {}
                return {}
            # _safe_get re-checks every redirect hop.
            r = await _safe_get(url, timeout=5, headers=bilibili.HEADERS)
            if r is not None:
                real_url = str(r.url)
        m = re.search(r"BV[a-zA-Z0-9]{10}", real_url)
        if not m:
            self._bili_info[cache_key] = {}
            return {}
        bvid = m.group(0)
        info, cid, up_mid = await bilibili.view(bvid)
        if info and cid and up_mid:
            summary = await self._fetch_bili_summary(bvid, cid, up_mid)
            if summary:
                info["summary"] = summary
        self._bili_info[cache_key] = info
        cap_cache(self._bili_info)
        logger.info("[Agent] bili view -> %s", "read" if info else "not read")
        return info

    async def _fetch_wbi_keys(self) -> tuple[str, str]:
        """(img_key, sub_key) for WBI signing, cached 24h; ('', '') on failure."""
        now = time.time()
        if self._wbi_keys[0] and now - self._wbi_keys_ts < 86400:
            return self._wbi_keys
        keys = await bilibili.wbi_keys()
        if keys[0]:
            self._wbi_keys, self._wbi_keys_ts = keys, now
        return keys

    async def _fetch_bili_summary(self, bvid: str, cid: int, up_mid: int) -> str:
        """Bilibili AI summary via view/conclusion/get, or ""."""
        img_key, sub_key = await self._fetch_wbi_keys()
        if not img_key or not sub_key:
            return ""
        return await bilibili.summary(bvid, cid, up_mid, img_key, sub_key)

    def _accept_vision_caption(self, url: str, text: str) -> str:
        """The reading of a picture, kept whole as the model wrote it; "" for one too short to say anything."""
        text = (text or "").strip()
        if len(text) >= 4:
            self._image_captions[_image_cache_key(url)] = text
            cap_cache(self._image_captions)
            logger.info("[Agent] vision (%s) -> %d chars", _url_for_log(url), len(text))
            return text
        logger.info("[Agent] vision gave too little (%s, %d chars)", _url_for_log(url), len(text))
        return ""

    def vision_configured(self) -> bool:
        """Model, key and base URL all set, so no image is uploaded by default."""
        return bool(self._vision_model and self._vision_api_key and self._vision_base_url)

    @staticmethod
    async def vision_data_url(img_bytes: bytes, mime: str) -> str:
        """Base64 data URL for the vision endpoint (raw URLs trip some providers);
        a GIF goes as its first frame, decoded off the loop, or "" if that fails."""
        if mime == "image/gif":
            img_bytes = await asyncio.to_thread(_gif_first_frame_png, img_bytes)
            if not img_bytes:
                return ""
            mime = "image/png"
        return f"data:{mime};base64,{base64.b64encode(img_bytes).decode()}"

    async def _vision_post(self, url: str, data_url: str) -> dict | None:
        """Ask the vision model at `url` to read one picture; asked again (VISION_RETRIES) while it is busy or the
        connection fails. A 400 refusing a field is resent at once in the spelling the endpoint takes, which
        `ModelClient.post` remembers as it does for a reply. The answer's body; None when the endpoint refused the
        picture itself, since what it said without it is no reading of it."""
        payload = {
            "model": self._vision_model,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": self.VISION_READ_PROMPT},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            }],
            "max_tokens": VISION_READ_TOKENS,
            "temperature": 0.3,
        }
        self._models.thinking_off(payload, url)
        body = await self._models.post(url, self._vision_api_key, payload, timeout=30, retries=VISION_RETRIES)
        return body if isinstance(payload["messages"][0]["content"], list) else None

    async def _describe_image_vision(self, url: str) -> str | None:
        """A picture read out by the OpenAI-compatible vision endpoint. None means the call failed and may
        succeed later; "" means no usable reading."""
        import openai  # noqa: PLC0415 heavy

        try:
            endpoint = f"{self._vision_base_url}/chat/completions"
            if ("images", endpoint, self._vision_model) in self._models.quirks:
                # This model has said it takes no pictures.
                return ""
            img_bytes = fetch_image_bytes(url)
            if not img_bytes:
                return None
            if len(img_bytes) < 200:
                logger.debug("[Agent] vision: image too small (%d bytes), skipping", len(img_bytes))
                return ""
            mime = detect_image_mime(img_bytes)
            # Vision endpoints commonly reject these.
            if mime in ("image/heic", "image/avif"):
                logger.info("[Agent] vision: skip %s", mime)
                return ""
            data_url = await self.vision_data_url(img_bytes, mime)
            if not data_url:
                logger.info("[Agent] vision: skip GIF (first-frame extract failed)")
                return ""
            try:
                body = await self._vision_post(endpoint, data_url)
            except openai.APIError as e:
                logger.warning("[Agent] vision call failed: %s", e)
                return None
            if body is None:
                return None
            return self._accept_vision_caption(url, _vision_text(body))
        except Exception as e:
            logger.debug("[Agent] vision failed: %s: %s",
                         type(e).__name__, e)
            return None

    async def describe_image(self, url: str) -> str:
        """A picture in words, from the vision model; "" without one or when it could not tell."""
        if not url:
            return ""
        cache_key = _image_cache_key(url)
        if cache_key in self._image_captions:
            return self._image_captions[cache_key]
        if not self.vision_configured():
            return ""
        return await self._describe_image_vision(url) or ""
