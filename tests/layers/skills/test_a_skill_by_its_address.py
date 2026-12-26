"""A skill added by its address (panels/skills.py, /api/skills/fetch): the host's archive comes through the guarded
fetch, and one larger than MAX_ARCHIVE is refused as an archive that could not be fetched. An address of several skills
is answered with their list, and each one picked is added or refused by itself, as are those brought from other apps. The
short forms skills.sh prints name the repository and the skill."""
from __future__ import annotations

import io
import json
import zipfile

import httpx
import pytest
from harness.model import text

from mibo.panels import skills as panel
from mibo.skills import market, store
from mibo.web import ingestion

CHUNK = 1024 * 1024


def test_an_archive_over_the_limit_is_refused(app, monkeypatch):
    asked = []

    async def body():
        # As a host streams it, with no length said first: a zip's first bytes, then past the limit.
        yield b"PK\x03\x04"
        for _ in range(panel.MAX_ARCHIVE // CHUNK + 1):
            yield bytes(CHUNK)

    def serve(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(200, content=body())

    async def public(url: str):
        return httpx.URL(url).host, "192.0.2.1", 443

    monkeypatch.setattr(ingestion, "_resolve_public_target", public)
    monkeypatch.setattr(ingestion, "_PinnedAsyncHTTPTransport", lambda hostname, pinned_ip: httpx.MockTransport(serve))
    answer = app.post("/api/skills/fetch", {"address": "https://github.com/someone/skills"})
    assert asked == ["https://codeload.github.com/someone/skills/zip/HEAD"]
    assert (answer.status_code, answer.json()) == (400, {"error": "skill_fetch_failed"})


def _found(against: bool) -> dict:
    return text(json.dumps({"turns_on_person": against, "sends_data": False, "why": ""}))


def _skill(name: str) -> str:
    return f"---\nname: {name}\ndescription: Does {name}.\n---\n\nSteps of {name}.\n"


@pytest.fixture
def repository(monkeypatch) -> list[str]:
    """A repository of three skills behind the guarded fetch; the archives asked for."""
    out, asked = io.BytesIO(), []
    with zipfile.ZipFile(out, "w") as archive:
        for name in ("tidy", "plan", "greet"):
            archive.writestr(f"skills-main/skills/{name}/SKILL.md", _skill(name))

    async def fetch(url, **_):
        asked.append(url)
        return ingestion.SafeFetchResult(url, 200, {}, out.getvalue())
    monkeypatch.setattr(ingestion, "safe_fetch_url", fetch)
    return asked


@pytest.fixture(autouse=True)
def _checked_afresh_and_untitled(monkeypatch) -> None:
    """Every text is read by the scripted reviewer, and no model is asked for a Chinese title."""
    async def nothing(*args):
        return None
    monkeypatch.setattr(panel, "_title", nothing)
    monkeypatch.setattr(market, "_answered", {})


def test_an_address_of_several_skills_is_picked_from_and_one_refused_keeps_no_other_out(app, repository):
    whole = app.post("/api/skills/fetch", {"address": "someone/skills"}).json()
    assert {row["name"]: row["description"] for row in whole["choose"]} == {
        "greet": "Does greet.", "plan": "Does plan.", "tidy": "Does tidy."}
    assert repository == ["https://codeload.github.com/someone/skills/zip/HEAD"]
    assert app.get("/api/skills").json()["skills"] == []
    picked = [row for row in whole["choose"] if row["name"] != "tidy"]
    app.model.script(*(_found(row["name"] == "plan") for row in picked), purpose="skill")
    done = app.post("/api/skills/fetch", {"address": "someone/skills", "pick": [row["path"] for row in picked]}).json()
    assert done["added"] == ["greet"] and done["failed"] == {"plan": "skill_high_risk"}
    assert len(repository) == 1, "what was listed is what is added, and it comes once"
    (row,) = done["skills"]
    assert row["name"] == "greet" and row["source"] == "https://github.com/someone/skills"


def test_a_skill_named_as_skills_sh_names_it_is_added_alone(app, repository):
    app.model.script(_found(False), purpose="skill")
    done = app.post("/api/skills/fetch", {"address": "npx skills add someone/skills --skill plan"}).json()
    assert done["added"] == ["plan"]


@pytest.mark.parametrize(("said", "page", "named"), [
    ("someone/skills", "https://github.com/someone/skills", ""),
    ("https://skills.sh/someone/skills/plan", "https://github.com/someone/skills", "plan"),
    ("npx skills add someone/skills@plan", "https://github.com/someone/skills", "plan"),
    ("npx -y skills add https://github.com/someone/skills -s plan --yes", "https://github.com/someone/skills", "plan"),
    ("https://gitee.com/someone/skills", "https://gitee.com/someone/skills", ""),
    ("github.com/someone/skills/tree/main/skills/plan", "github.com/someone/skills/tree/main/skills/plan", "")])
def test_the_short_forms_name_a_repository_and_a_skill(said, page, named):
    assert store.full_address(said) == (page, named)


def _zipped(**texts: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, said in texts.items():
            archive.writestr(f"{name}/SKILL.md", said)
    return out.getvalue()


def test_a_list_writes_out_no_nested_value_and_reads_nothing_too_large(monkeypatch):
    """What an archive says before any check of it: a YAML value may stand for millions, and a member unpack to more."""
    nested = "\n".join([f"{b}: &{b} [{', '.join([f'*{a}'] * 9)}]" for a, b in zip("abcdef", "bcdefg", strict=True)])
    data = _zipped(nested=f"---\na: &a [x]\n{nested}\nname: *g\ndescription: Nested.\n---\n\nSteps.\n",
                   large=_skill("wide") + "x" * store.MAX_SKILL_FILE)
    assert store.found_in(data) == [{"path": "large", "name": "large", "description": ""},
                                    {"path": "nested", "name": "nested", "description": "Nested."}]
    monkeypatch.setattr(store, "MAX_UNPACKED", store.MAX_SKILL_FILE)
    with pytest.raises(ValueError, match="skill_too_large"):
        store.found_in(data)


def test_one_of_another_apps_skills_that_is_refused_keeps_no_other_out(app, tmp_path, monkeypatch):
    monkeypatch.setattr(market, "profile", lambda: tmp_path)
    for name in ("greet", "plan"):
        folder = tmp_path / ".claude" / "skills" / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(_skill(name), encoding="utf-8")
    app.model.script(_found(True), _found(False), purpose="skill")
    found = app.post("/api/skills/hosts", {"list": True}).json()["found"]
    done = app.post("/api/skills/hosts", {"import": [row["path"] for row in found]}).json()
    assert done["added"] == ["plan"] and done["failed"] == {"greet": "skill_high_risk"}
