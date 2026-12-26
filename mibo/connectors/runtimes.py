"""Node.js and uv for the MCP servers people start with npx or uvx, fetched on the person's press into the home.

The vendor's release, or a mirror's copy, is checked against the sha256 written here and unpacked under
home/runtime/bin/<name>; what the runtimes fetch in turn stays beside them, so removing the home removes all of it."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import logging
import os
import platform
import shutil
import stat
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

from mibo.store import situation
from mibo.web import ingestion, reach

logger = logging.getLogger("agent.tools")


def _node(file: str, sha256: str, size: int) -> list[tuple[str, str, int]]:
    return [(f"{base}/v26.15.1/{file}", sha256, size)
            for base in ("https://nodejs.org/dist", "https://registry.npmmirror.com/-/binary/node")]


def _uv(file: str, sha256: str, size: int, wheel: str, wheel_sha256: str, wheel_size: int) -> list[tuple[str, str, int]]:
    """GitHub's release archive, then the same release's wheel as PyPI publishes it, from PyPI and its mirrors."""
    return [(f"https://github.com/astral-sh/uv/releases/download/0.13.9/{file}", sha256, size)] + [
        (f"{base}/packages/{wheel}", wheel_sha256, wheel_size)
        for base in ("https://files.pythonhosted.org", "https://pypi.tuna.tsinghua.edu.cn",
                     "https://mirrors.aliyun.com/pypi")]


# name -> what the page calls it, the release, and per (system, machine) where its archive is, each with the
# sha256 and size in bytes its publisher gives.
RELEASES = {
    "node": {"title": "Node.js", "version": "26.15.1", "source": "nodejs.org", "builds": {
        ("windows", "x64"): _node("node-v26.15.1-win-x64.zip",
                            "d2547f11d5f9b9d227c73ae32ce7c47ea9acfdf1fe77421268909c5e0c37de1e", 41382715),
        ("windows", "arm64"): _node("node-v26.15.1-win-arm64.zip",
                            "41319cc1ed09ff2ec785fcc23343867d03e9479c5ebed3546a7fa50fb220729a", 36992411),
        ("darwin", "arm64"): _node("node-v26.15.1-darwin-arm64.tar.xz",
                            "6c0bb15defe2f5ce840456c1fbb47a9e53a5783ae6a6da0014b73bb81f0d2d20", 30760312),
        ("darwin", "x64"): _node("node-v26.15.1-darwin-x64.tar.xz",
                            "ebe87985d5839d0a8e44eadaab59b7beb8c06e5f76edd492c3f00c4859311fc9", 32852404),
        ("linux", "x64"): _node("node-v26.15.1-linux-x64.tar.xz",
                            "382e7f8a496c242fcfa2063d23d7904cb5b0629a6cb059e26548f047511e41ae", 34979808),
        ("linux", "arm64"): _node("node-v26.15.1-linux-arm64.tar.xz",
                            "47740c479c839dec174bfffccda8207540211c4d33031759fa168472f2fa6420", 33549536),
    }},
    "uv": {"title": "uv", "version": "0.13.9", "source": "github.com/astral-sh/uv", "builds": {
        ("windows", "x64"): _uv("uv-x86_64-pc-windows-msvc.zip",
                            "edd61f7f5728a56cc62455386661860bdfc7bab65872f39b0c25bdcc1d8e1beb", 15567875,
                            "dd/ef/ceeabf3631117f7354787d9fb1ffe943899e59ed4b887a696ed547e47e76/uv-0.13.9-py3-none-win_amd64.whl",
                            "6a44b2ed8111d2f60d2b92627c5dccda3f7ed7570b18ce115e569cd68c28246b", 15662317),
        ("windows", "arm64"): _uv("uv-aarch64-pc-windows-msvc.zip",
                            "72eed595983a4d7d22d79f21065b0f4479cc7e5c7a89104bb410c8f47559a878", 15747415,
                            "da/d1/d97a5db1f27e077e4d6329223f6b3f719c02c97e4092043f13e628558d05/uv-0.13.9-py3-none-win_arm64.whl",
                            "eeb92051c2123b9730c46b04cc843cfa4bc7d7b0aec56df431a2215ef4cb0273", 15841844),
        ("darwin", "arm64"): _uv("uv-aarch64-apple-darwin.tar.gz",
                            "5aeca67f2283f75235de40d0bd9c0a5bbc5fce23b6d48b3bf9fa1b2db08382ca", 14554974,
                            "f3/a7/a8d7b074798c7fb3b26b37584b8fe2e29df2ccdc24ce7902caab2a53edbf/uv-0.13.9-py3-none-macosx_11_0_arm64.whl",
                            "66c512266d633bef48384a1f53003f41f2a8e7b36fe6e7fbfd3e0fd52d96fa63", 14660755),
        ("darwin", "x64"): _uv("uv-x86_64-apple-darwin.tar.gz",
                            "617a3211261b0fc739562f0071aa34e9739797c510208ede8e2977c30903d041", 17362924,
                            "1e/db/08e9ef4879bd667e6d7b4705e594e5bd3e4585f10fc63cb16b9fa2fac63e/uv-0.13.9-py3-none-macosx_10_12_x86_64.whl",
                            "c16ed11e013557536b3e60065f1b912f6407bd6518e041b961e23ef9e6b4fbf5", 17529974),
        ("linux", "x64"): _uv("uv-x86_64-unknown-linux-gnu.tar.gz",
                            "a7fbaff2b9a271d85c1bdb540941090fd1ce011797b4abeb48e4dcd39c2471d5", 17068176,
                            "3d/aa/26d64642d808de4a652579ef950d7cd2d37f080a8babf9c67c6b75fc4c3f/uv-0.13.9-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl",
                            "d7f459fe4fd247d830351c75686d3996ace3c6f3f728eb0e85a30b7ada0cef19", 17606939),
        ("linux", "arm64"): _uv("uv-aarch64-unknown-linux-gnu.tar.gz",
                            "0797542018e541a9288855df555c8077eed06f7a47d206362030480e8ecc9f3d", 16120245,
                            "57/15/94b6cd62ac3ff6550288328e8035288875197cbc183f51554b266a69877b/uv-0.13.9-py3-none-manylinux_2_17_aarch64.manylinux2014_aarch64.musllinux_1_1_aarch64.whl",
                            "5435c5ce14a56431208ca0996416d310f1598e8c2c8ba707688985a16bb82dbe", 18026789),
    }},
}
# In a runtime's folder: the release it is, so that a later app knows it for an earlier one (`renew`).
MARK = ".mibo-release"
# The commands that need each runtime.
COMMANDS = {"npx": "node", "npm": "node", "node": "node", "uvx": "uv", "uv": "uv"}


def _machine() -> str:
    """The CPU architecture as the OS reports it. platform.machine() reads the PROCESSOR_ARCHITECTURE variable on
    Windows and is empty where that is missing, so Windows is then asked through IsWow64Process2, which names the
    native machine even for an emulated process."""
    machine = platform.machine().lower()
    if machine or sys.platform != "win32":
        return machine
    import ctypes  # noqa: PLC0415 platform
    from ctypes import wintypes  # noqa: PLC0415 platform
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.IsWow64Process2.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_ushort),
                                       ctypes.POINTER(ctypes.c_ushort)]
    process, native = ctypes.c_ushort(), ctypes.c_ushort()
    try:
        kernel.IsWow64Process2(kernel.GetCurrentProcess(), ctypes.byref(process), ctypes.byref(native))
    except (AttributeError, OSError):
        return ""
    # IMAGE_FILE_MACHINE_AMD64, _ARM64
    return {0x8664: "amd64", 0xAA64: "arm64"}.get(native.value, "")


def _build(name: str):
    system = {"win32": "windows", "darwin": "darwin"}.get(sys.platform, "linux")
    machine = _machine()
    machine = "arm64" if machine in ("arm64", "aarch64") else "x64" if machine in ("amd64", "x86_64") else machine
    return RELEASES[name]["builds"].get((system, machine))


def folder(home: Path, name: str) -> Path:
    return Path(home) / "runtime" / "bin" / name


def _path_dir(home: Path, name: str) -> Path:
    """The folder of a runtime that goes on PATH: Node's own programs are in bin/ outside Windows."""
    base = folder(home, name)
    return base / "bin" if name == "node" and os.name != "nt" else base


def ready(home: Path, name: str) -> bool:
    """Whether the runtime is unpacked: its program of the same name is in its folder."""
    return bool(shutil.which(name, path=str(_path_dir(home, name))))


def needed(command: str) -> str:
    """The runtime a bare command such as npx or uvx comes with, or ""."""
    path = Path(command)
    if path.parent.name:
        return ""
    return COMMANDS.get(path.stem.lower() if path.suffix.lower() in (".cmd", ".exe", "") else "", "")


def offer(name: str) -> dict | None:
    """What the page says before a download: the release, its size and where it comes from; None when there is
    no build for this computer."""
    build = _build(name)
    if build is None:
        return None
    release = RELEASES[name]
    return {"title": release["title"], "version": release["version"], "source": release["source"],
            "size": build[0][2]}


def env(home: Path, own: dict | None) -> dict:
    """A local server's own `env` with the runtimes Mibo fetched first on PATH and their downloads kept in the
    home; unchanged when there are none."""
    out = dict(own or {})
    have = [name for name in RELEASES if ready(home, name)]
    if not have:
        return out
    out["PATH"] = os.pathsep.join([str(_path_dir(home, name)) for name in have] + [out.get("PATH") or os.environ["PATH"]])
    cache = Path(home) / "runtime" / "cache"
    if "uv" in have:
        out.setdefault("UV_CACHE_DIR", str(cache / "uv"))
        out.setdefault("UV_TOOL_DIR", str(cache / "uv-tools"))
        out.setdefault("UV_PYTHON_INSTALL_DIR", str(cache / "python"))
    if "node" in have:
        out.setdefault("npm_config_cache", str(cache / "npm"))
    return out


async def reach_env(home: Path, command: str) -> dict:
    """Where npx or uvx fetch packages, and uv a Python, when the vendor's own host does not answer here: the
    well-known public mirrors (npmmirror; Tsinghua or Aliyun's PyPI; npmmirror's copy of the Python builds uv
    checks against the hashes it carries). {} for other commands, or where the vendors answer."""
    runtime, need, out = reach.runtime_of(home), needed(command), {}
    if need == "node" and not await reach.answers(runtime, "registry.npmjs.org") \
            and await reach.answers(runtime, "registry.npmmirror.com"):
        out["npm_config_registry"] = "https://registry.npmmirror.com"
    if need == "uv":
        if not all([await reach.answers(runtime, "pypi.org"), await reach.answers(runtime, "files.pythonhosted.org")]):
            index = await reach.first(runtime, ["pypi.tuna.tsinghua.edu.cn", "mirrors.aliyun.com"])
            if index:
                out["UV_DEFAULT_INDEX"] = {"pypi.tuna.tsinghua.edu.cn": "https://pypi.tuna.tsinghua.edu.cn/simple",
                                           "mirrors.aliyun.com": "https://mirrors.aliyun.com/pypi/simple"}[index]
        if not await reach.answers(runtime, "releases.astral.sh") \
                and await reach.answers(runtime, "registry.npmmirror.com"):
            out["UV_PYTHON_INSTALL_MIRROR"] = "https://registry.npmmirror.com/-/binary/python-build-standalone"
    return out


def _unpack_wheel(archive: zipfile.ZipFile, into: Path) -> None:
    # uv's wheel holds its programs as the wheel's scripts, and its licence texts in .dist-info/licenses/ (PEP 639),
    # kept beside the programs as the MIT licence asks of every copy.
    for info in archive.infolist():
        parts = PurePosixPath(info.filename).parts
        if parts[-2:-1] == ("scripts",):
            target = into / parts[-1]
            target.write_bytes(archive.read(info))
            target.chmod(0o755)
        elif parts[0].endswith(".dist-info") and parts[1:2] == ("licenses",) and not info.is_dir():
            target = into.joinpath(*parts[2:])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(info))


def _unpack_zip(archive: zipfile.ZipFile, into: Path) -> None:
    for info in archive.infolist():
        # The mode the archive keeps: programs carry their x bits, and a link would be written as a small file by a plain
        # extract.
        mode = info.external_attr >> 16
        target = into / info.filename
        if stat.S_ISLNK(mode):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.symlink_to(archive.read(info).decode())
            continue
        archive.extract(info, into)
        if mode & 0o111 and not info.is_dir():
            target.chmod(mode & 0o777)


def _unpack(data: bytes, url: str, into: Path) -> None:
    """The archive into `into`, without its one top folder when it has one."""
    if url.endswith(".whl"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            _unpack_wheel(archive, into)
        return
    if url.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            _unpack_zip(archive, into)
    else:
        # The archive is the one whose sha256 is written above, so its own paths are taken as they are.
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            archive.extractall(into)
    inside = list(into.iterdir())
    if len(inside) == 1 and inside[0].is_dir():
        top = inside[0]
        for item in list(top.iterdir()):
            item.rename(into / item.name)
        top.rmdir()


def _next(home: Path, name: str) -> Path:
    return folder(home, name).with_name(f".{name}-next")


async def renew(home: Path) -> None:
    """Each runtime of an earlier release is fetched as this app lists it now, for the next start: servers run from the one
    that is there. Nobody pressed for it, so not on a connection paid by the amount."""
    if situation.value(reach.runtime_of(home), "metered"):
        return
    for name, release in RELEASES.items():
        marks = [place / MARK for place in (folder(home, name), _next(home, name))]
        if ready(home, name) and not any(m.is_file() and m.read_text(encoding="utf-8") == release["version"] for m in marks):
            try:
                await install(home, name, _next(home, name))
            except ValueError as error:
                logger.info("[Tools] a newer %s was not fetched (%s)", name, error)


def settle(home: Path) -> None:
    """Before any server starts: what `renew` fetched takes the place of the release before it. One still held by a program
    that outlived the app stays until the next start."""
    for name in RELEASES:
        there, waiting = folder(home, name), _next(home, name)
        if waiting.is_dir():
            old = there.with_name(f".{name}-old")
            shutil.rmtree(old, ignore_errors=True)
            with contextlib.suppress(OSError):
                there.rename(old)
                try:
                    waiting.rename(there)
                except OSError:
                    old.rename(there)
            shutil.rmtree(old, ignore_errors=True)


async def install(home: Path, name: str, target: Path | None = None) -> None:
    """Fetches, checks and unpacks one runtime, in its place or in `target`; ValueError with the page's code when it could
    not."""
    where = {url: (sha256, size) for url, sha256, size in _build(name) or ()}
    got, wrong = None, False
    for url in await reach.order(reach.runtime_of(home), list(where)):
        sha256, size = where[url]
        got = await ingestion.safe_fetch_url(url, timeout=60, max_wire_bytes=size + 1024, max_decoded_bytes=size + 1024,
                                             headers={"User-Agent": "Mibo", "Accept-Encoding": "identity"}, max_redirects=5)
        if got is not None and hashlib.sha256(got.content).hexdigest() == sha256:
            break
        wrong, got = wrong or got is not None, None
    if got is None:
        raise ValueError("runtime_hash_mismatch" if wrong else "runtime_fetch_failed")
    target = target or folder(home, name)
    part = target.with_name(f".{name}-part")

    def write() -> None:
        shutil.rmtree(part, ignore_errors=True)
        part.mkdir(parents=True)
        _unpack(got.content, url, part)
        (part / MARK).write_text(RELEASES[name]["version"], encoding="utf-8")
        shutil.rmtree(target, ignore_errors=True)
        part.rename(target)

    try:
        await asyncio.to_thread(write)
    except OSError:
        raise ValueError("runtime_write_failed") from None
