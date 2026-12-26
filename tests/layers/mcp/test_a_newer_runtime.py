"""Node.js and uv, fetched into the home on the person's press for the servers that need them (connectors/runtimes.py):
one from an earlier release is fetched again as this app lists it, beside the one the servers run from, and takes its
place at the next start, before any server starts."""
from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from mibo.connectors import runtimes
from mibo.web import ingestion


def _archive(words: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name in ("uv", "uv.exe"):
            info = zipfile.ZipInfo(f"uv-release/{name}")
            info.external_attr = 0o755 << 16
            archive.writestr(info, words)
    return out.getvalue()


@pytest.fixture
def release(monkeypatch):
    """The release the app lists and its host gives: release(version, words); `asked` how often it was fetched."""
    asked: list[str] = []

    def lists(version: str, given: str = "") -> None:
        data = _archive(given or version)
        monkeypatch.setattr(runtimes, "_build", lambda name: [("https://host.example/uv.zip", hashlib.sha256(
            _archive(version)).hexdigest(), len(data))] if name == "uv" else None)
        monkeypatch.setitem(runtimes.RELEASES["uv"], "version", version)

        async def fetch(url, **_):
            asked.append(version)
            return SimpleNamespace(content=data)
        monkeypatch.setattr(ingestion, "safe_fetch_url", fetch)

    async def order(runtime, urls):
        return urls
    monkeypatch.setattr(runtimes.reach, "order", order)
    lists.asked = asked
    return lists


def _runs(home: Path) -> str:
    return (runtimes.folder(home, "uv") / "uv").read_text(encoding="utf-8")


async def test_an_earlier_release_gives_way_at_the_next_start_and_only_then(tmp_path, release):
    release("1.0.0")
    # Nothing the person never fetched is fetched for them.
    await runtimes.renew(tmp_path)
    assert release.asked == []
    await runtimes.install(tmp_path, "uv")
    await runtimes.renew(tmp_path)
    assert release.asked == ["1.0.0"] and _runs(tmp_path) == "1.0.0"
    release("2.0.0")
    await runtimes.renew(tmp_path)
    assert _runs(tmp_path) == "1.0.0"
    runtimes.settle(tmp_path)
    assert _runs(tmp_path) == "2.0.0" and runtimes.ready(tmp_path, "uv")
    await runtimes.renew(tmp_path)
    runtimes.settle(tmp_path)
    assert release.asked == ["1.0.0", "2.0.0"]
    assert [path.name for path in runtimes.folder(tmp_path, "uv").parent.iterdir()] == ["uv"]


async def test_nothing_is_renewed_over_a_connection_paid_by_the_amount(tmp_path, release, monkeypatch):
    release("1.0.0")
    await runtimes.install(tmp_path, "uv")
    release("2.0.0")
    monkeypatch.setattr(runtimes.situation, "value", lambda runtime, name: name == "metered")
    await runtimes.renew(tmp_path)
    assert release.asked == ["1.0.0"]


async def test_one_that_cannot_be_fetched_or_put_in_place_leaves_the_one_there(tmp_path, release, monkeypatch):
    release("1.0.0")
    await runtimes.install(tmp_path, "uv")
    # Not the file its publisher signed for.
    release("2.0.0", given="something else")
    await runtimes.renew(tmp_path)
    runtimes.settle(tmp_path)
    assert _runs(tmp_path) == "1.0.0"
    release("2.0.0")
    await runtimes.renew(tmp_path)
    real = Path.rename

    def held(path, target):
        if path.name == ".uv-next":
            raise PermissionError(13, "in use")
        return real(path, target)
    monkeypatch.setattr(Path, "rename", held)
    runtimes.settle(tmp_path)
    assert _runs(tmp_path) == "1.0.0"
    # What waits already is not fetched again at every start until it can go in.
    asked = list(release.asked)
    await runtimes.renew(tmp_path)
    assert release.asked == asked
    monkeypatch.setattr(Path, "rename", real)
    runtimes.settle(tmp_path)
    assert _runs(tmp_path) == "2.0.0"
