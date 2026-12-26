"""The second way to a release (mibo/updates.py MIRROR): the project's own site is asked where GitHub does not answer or
is slow, going on from the bytes already there, and is believed only with the release's signature: it can offer no
unsigned version and no older one, and a file it changed never runs."""
from __future__ import annotations

import asyncio
import io
import time
import types

import httpx
import pytest
from harness.releases import API_HOST, ASSET_HOST, FILE_HOST, INSTALLER, SITE_HOST, Releases
from harness.wait import until

from mibo import updates

NEW = "99.0.0"
NEWS = {"en": "Replies are faster.", "zh": "回复更快。"}  # copy: voice


@pytest.fixture
def releases(monkeypatch, site, web):
    monkeypatch.setattr(updates, "way", lambda: "installer")
    monkeypatch.setattr(updates, "_room", lambda home, size, how: 500)
    monkeypatch.setenv("UPDATE_CHECK_ENABLED", "true")
    yield Releases(monkeypatch, site, web)
    updates._jobs.clear()


def _update(home) -> dict:
    updates.start(home, leave=lambda: None)
    until(lambda: updates.job(home)["state"] not in ("downloading", "verifying"))
    return updates.job(home)


def _hosts(releases) -> list[str]:
    return [host for host, _url in releases.hops]


def test_where_github_does_not_answer_the_site_tells_of_the_version_and_hands_it_on(releases, tmp_path):
    releases.site_too(NEW, news=NEWS)
    releases.away = {API_HOST, FILE_HOST, ASSET_HOST}
    assert updates.check(tmp_path) == NEW
    told = updates.sign(tmp_path, "zh")
    assert (told["version"], told["news"], told["show"]) == (NEW, NEWS["zh"], True)
    assert updates.sign(tmp_path, "fr")["news"] == NEWS["en"]
    # What answered with the version is asked for its papers, GitHub not once more.
    assert _hosts(releases) == [API_HOST, SITE_HOST, SITE_HOST, SITE_HOST]
    releases.hops.clear()
    assert _update(tmp_path)["state"] == "installing" and len(releases.launched) == 1
    # GitHub is asked first, once: what answered goes first from then on.
    assert _hosts(releases) == [API_HOST, SITE_HOST, SITE_HOST, SITE_HOST, SITE_HOST]
    assert (tmp_path / "runtime" / "updates" / f"mibo-{NEW}-setup.exe").read_bytes() == INSTALLER


def test_while_github_answers_the_site_is_never_asked(releases, tmp_path):
    releases.site_too(NEW, news=NEWS)
    assert updates.check(tmp_path) == NEW and updates.sign(tmp_path, "en")["news"] == NEWS["en"]
    assert _update(tmp_path)["state"] == "installing"
    assert SITE_HOST not in _hosts(releases)
    # The news once read is kept with the version, and only the listing is asked for again.
    releases.hops.clear()
    assert updates.check(tmp_path) == NEW and _hosts(releases) == [API_HOST]


def test_the_api_alone_out_of_reach_leaves_the_files_to_github(releases, tmp_path):
    releases.site_too(NEW)
    releases.found(tmp_path, NEW)
    releases.away = {API_HOST}
    assert _update(tmp_path)["state"] == "installing"
    assert _hosts(releases)[:2] == [API_HOST, SITE_HOST]


@pytest.mark.parametrize("change", ["other-key", "relabelled", "no-routes"])
def test_the_site_can_offer_nothing_that_is_not_a_signed_release_of_that_version(releases, tmp_path, site, change):
    """Another key's signature; the files of an older signed release under a newer version's name; and a site without
    these routes, which sends to its front page."""
    if change == "other-key":
        releases.site_too(NEW, secret=b"o" * 32)
    elif change == "relabelled":
        releases.site_too("0.0.9", tag=f"v{NEW}")
        for name in (updates.SUMS, updates.SIGNATURE):
            site.written[f"/mibo/releases/download/v{NEW}/{name}"] = site.written[
                f"/mibo/releases/download/v0.0.9/{name}"]
    else:
        releases.site_too(NEW)
        site.put("/mibo/releases/latest", "<!doctype html><title>Mibo</title>")
    releases.away = {API_HOST, FILE_HOST, ASSET_HOST}
    assert updates.check(tmp_path) == "" and updates.notice(tmp_path) is None
    assert updates._read(tmp_path)["failed"] is True
    releases.found(tmp_path, NEW)
    job = _update(tmp_path)
    assert (job["state"], releases.launched) == ("failed", [])


def test_an_older_answer_of_the_sites_takes_back_nothing_and_offers_nothing(releases, tmp_path):
    releases.site_too("0.0.9")
    releases.away = {API_HOST}
    assert updates.check(tmp_path) == "0.0.9" and updates.notice(tmp_path) is None
    releases.found(tmp_path, NEW)
    assert updates.check(tmp_path) == NEW and updates.notice(tmp_path)["version"] == NEW


def test_a_file_the_site_changed_never_runs(releases, tmp_path, site):
    releases.site_too(NEW)
    releases.found(tmp_path, NEW)
    site.put(f"/mibo/releases/download/v{NEW}/mibo-{NEW}-setup.exe", INSTALLER[:-1] + b"!", "application/octet-stream")
    releases.away = {FILE_HOST}
    assert _update(tmp_path)["error"] == "update_mismatch" and releases.launched == []


def test_the_site_hands_on_nothing_but_the_releases_and_sends_nowhere_else(releases, tmp_path, site):
    releases.site_too(NEW)
    releases.found(tmp_path, NEW)
    releases.away = {FILE_HOST}
    for target in ("https://charune.com/other.exe", "https://evil.example/x.exe", f"http://{SITE_HOST}/mibo/releases/x"):
        site.put(f"/mibo/releases/download/v{NEW}/mibo-{NEW}-setup.exe", b"", status=302, headers={"Location": target})
        assert _update(tmp_path)["state"] == "failed"
        assert target not in [url for _host, url in releases.hops]
        updates._jobs.clear()
    assert releases.launched == []


def test_a_build_without_the_key_asks_github_alone(releases, tmp_path, monkeypatch):
    releases.site_too(NEW)
    monkeypatch.setattr(updates, "SIGNING_KEY", "")
    releases.found(tmp_path, NEW)
    releases.away = {API_HOST}
    assert updates.check(tmp_path) == NEW and _update(tmp_path)["error"] == "update_unreachable"
    assert set(_hosts(releases)) == {API_HOST}


FAST, SLOWER, SLOWEST = updates.SLOW * 4, updates.SLOW // 2, updates.SLOW // 5


@pytest.mark.parametrize("github, by_site, order", [
    (FAST, FAST, [FILE_HOST]), (SLOWER, FAST, [FILE_HOST, SITE_HOST]), (SLOWEST, SLOWER, [FILE_HOST, SITE_HOST]),
    (SLOWER, SLOWEST, [FILE_HOST, SITE_HOST, FILE_HOST])],
    ids=["fast", "slow", "both-slow-the-site-faster", "both-slow-github-faster"])
def test_a_slow_download_goes_on_by_the_other_way_and_ends_on_the_faster(monkeypatch, github, by_site, order):
    """Each way at a pace of its own, by a clock that only what comes in moves."""
    data = bytes(range(256)) * (updates.SLOW * 60 // 256)
    paces, clock, asked = {FILE_HOST: github, SITE_HOST: by_site}, [0.0], []

    async def fetch(url, hosts, cap, out, seen):
        host, begin = httpx.URL(url).host, out.tell()
        asked.append((host, begin))
        for at in range(begin, len(data), 65536):
            out.write(data[at:at + 65536])
            clock[0] += 65536 / paces[host]
            seen(out.tell())
        return out.tell()

    monkeypatch.setattr(updates, "_fetch", fetch)
    monkeypatch.setattr(updates, "time", types.SimpleNamespace(monotonic=lambda: clock[0]))
    out = io.BytesIO()
    ways = [updates.GITHUB, updates.MIRROR]
    assert asyncio.run(updates._fetch_on(ways, NEW, "file", len(data), out, lambda done: None)) == len(data)
    assert out.getvalue() == data and [host for host, _at in asked] == order
    begins = [at for _host, at in asked]
    assert begins == sorted(set(begins)), "each goes on from the bytes already there"


def test_a_way_that_breaks_again_and_again_is_slow_however_fast_it_begins(monkeypatch):
    data = bytes(updates.SLOW * 60)
    clock, asked = [0.0], []

    async def fetch(url, hosts, cap, out, seen):
        host, piece = httpx.URL(url).host, 65536
        asked.append(host)
        while out.tell() < len(data):
            out.write(data[out.tell():out.tell() + piece])
            clock[0] += piece / FAST
            seen(out.tell())
            if host == FILE_HOST:
                clock[0] += 4
                raise httpx.ReadError("broken")
        return out.tell()

    monkeypatch.setattr(updates, "_fetch", fetch)
    monkeypatch.setattr(updates, "AGAIN_S", (0,))
    monkeypatch.setattr(updates, "time", types.SimpleNamespace(monotonic=lambda: clock[0]))
    out, ways = io.BytesIO(), [updates.GITHUB, updates.MIRROR]
    assert asyncio.run(updates._fetch_on(ways, NEW, "file", len(data), out, lambda done: None)) == len(data)
    assert asked == [FILE_HOST] * 4 + [SITE_HOST] and len(out.getvalue()) == len(data)


def test_later_is_quiet_for_days(releases, tmp_path, monkeypatch):
    releases.found(tmp_path, NEW)
    assert updates.sign(tmp_path, "en")["show"] is True
    updates.later(tmp_path)
    assert updates.sign(tmp_path, "en")["show"] is False
    releases.found(tmp_path, "99.0.1")
    assert updates.sign(tmp_path, "en")["show"] is False, "quiet, whatever comes out meanwhile"
    now = time.time()
    monkeypatch.setattr(updates.time, "time", lambda: now + updates.LATER_S + 1)
    assert updates.sign(tmp_path, "en")["show"] is True
    releases.found(tmp_path, NEW)
    # Settings still has it, whatever was put off; and one begun there is said on the main screen again, to its end.
    assert updates.notice(tmp_path, always=True)["version"] == NEW
    updates.later(tmp_path)
    releases.away = {API_HOST}
    assert _update(tmp_path)["state"] == "failed" and updates.sign(tmp_path, "en")["show"] is True
