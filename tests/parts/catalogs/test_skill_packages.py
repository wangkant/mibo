"""Skills a publisher ships as one plugin are one package in the skill market: the builder reads the plugin
marketplace format as Claude Code reads it (tools/skillmarket/plugins.py), the app keeps a package only while it
groups two or more listed skills of its own source, a catalog with packages reads the same skills as one without
them, and installing a package installs each of its skills on its own (mibo/skills/market.py)."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from mibo.skills import market, store

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("skillmarket_plugins", ROOT / "tools" / "skillmarket" / "plugins.py")
plugins = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugins)

REPO, COMMIT = "someone/skills", "a" * 40
MARKET, PLUGIN = plugins.MARKETPLACE, plugins.PLUGIN_FILE


def _loaded(found: dict, folders: list[str]) -> dict[str, list[str]]:
    return {p["name"]: p["skills"] for p in plugins.plugins_of(found, REPO, COMMIT, folders)}


def test_a_plugin_loads_its_skills_folder_and_the_folders_its_skills_key_names() -> None:
    found = {MARKET: {"plugins": [{"name": "kit", "source": "./plugins/kit"}]},
             f"plugins/kit/{PLUGIN}": {"name": "kit", "skills": ["./extra", "./one"]}}
    folders = ["plugins/kit/skills/b", "plugins/kit/skills/a", "plugins/kit/extra/c", "plugins/kit/one",
               "plugins/kit/skills/deep/d", "plugins/other/skills/e"]
    # The default folder holds `<name>/SKILL.md` one level down; a named folder is a skill or holds skills.
    assert _loaded(found, folders) == {"kit": ["plugins/kit/skills/a", "plugins/kit/skills/b", "plugins/kit/extra/c",
                                               "plugins/kit/one"]}


def test_an_entry_at_the_marketplace_root_that_lists_skills_loads_only_those() -> None:
    found = {MARKET: {"plugins": [{"name": "docs", "source": "./", "strict": False, "skills": ["./skills/pdf"]},
                                  {"name": "all", "source": "./"}]}, PLUGIN: None}
    folders = ["skills/pdf", "skills/xlsx"]
    assert _loaded(found, folders) == {"docs": ["skills/pdf"], "all": ["skills/pdf", "skills/xlsx"]}


def test_a_repository_with_only_a_plugin_json_is_one_plugin_and_a_root_skill_is_its_only_skill() -> None:
    assert _loaded({MARKET: None, PLUGIN: {"name": "solo"}}, [""]) == {"solo": [""]}
    assert _loaded({MARKET: None, PLUGIN: None}, ["skills/a", "skills/b"]) == {}


def test_a_plugin_that_conflicts_climbs_out_or_lives_in_another_repository_loads_nothing_here() -> None:
    found = {MARKET: {"metadata": {"pluginRoot": "./plugins"}, "plugins": [
        {"name": "clash", "source": "./clash", "strict": False, "skills": ["./x"]},
        {"name": "climbs", "source": "./../elsewhere"},
        {"name": "theirs", "source": {"source": "github", "repo": "other/skills"}},
        {"name": "pinned-elsewhere", "source": {"source": "github", "repo": REPO, "sha": "b" * 40}},
        {"name": "same", "source": {"source": "url", "url": f"https://github.com/{REPO}.git"}},
        {"name": "bare", "source": "bare"},
        {"name": "bad name!", "source": "./"}]},
        f"clash/{PLUGIN}": {"name": "clash"}}
    folders = ["clash/skills/a", "clash/x", "skills/s", "plugins/bare/skills/t"]
    assert _loaded(found, folders) == {"same": ["skills/s"], "bare": ["plugins/bare/skills/t"]}
    assert plugins.manifest_paths(found[MARKET], REPO, COMMIT) == [PLUGIN, f"clash/{PLUGIN}", f"plugins/bare/{PLUGIN}"]


# ------------------------------------------------------------------- the app

def _files(name: str) -> dict[str, bytes]:
    return {"SKILL.md": f"---\nname: {name}\ndescription: Does {name}.\n---\n\nSteps.\n".encode()}


def _entry(name: str, repo: str = REPO, commit: str = COMMIT, spdx: str = "MIT", risk: str = "none") -> dict:
    listed = {path: hashlib.sha256(data).hexdigest() for path, data in _files(name).items()}
    return {"id": f"someone/{name}", "name": name, "title": {"zh": name, "en": name},
            "source": {"repo": repo, "path": f"skills/{name}", "commit": commit,
                       "url": f"https://github.com/{repo}/tree/{commit}/skills/{name}"},
            "licence": {"spdx": spdx, "installable": True}, "fit": "ready", "files": listed,
            "hash": market.listed_hash(listed), "scan": {"risk": risk, "notes": []}}


def _package(ident: str, skills: list[str], **changes) -> dict:
    raw = {"id": ident, "name": ident.split("/")[1], "title": {"zh": "整理工具", "en": "Tidy kit"},
           "about": {"zh": "整理笔记与邮件。", "en": "Tidies notes and mail."}, "publisher": "Someone",
           "source": {"repo": REPO, "path": "", "commit": COMMIT, "manifest": MARKET,
                      "url": f"https://github.com/{REPO}/tree/{COMMIT}"},
           "skills": skills, "held": 5}
    return {**raw, **changes}


def _live(home: Path, skills: list[dict], packages: list[dict] | None = None) -> None:
    """A refreshed catalog the app reads before the snapshot it ships; without `packages`, the shape before them."""
    kept = store._records_path(home).parent / "market" / "skills.json"
    kept.parent.mkdir(parents=True, exist_ok=True)
    data = {"version": market.VERSION, "built_at": "9999", "sources": [], "skills": skills}
    if packages is not None:
        data["packages"] = packages
    kept.write_text(json.dumps(data), encoding="utf-8")


def test_a_catalog_with_packages_reads_the_same_skills_as_one_without_them(tmp_path: Path) -> None:
    skills = [_entry("tidy-notes"), _entry("sort-mail"), _entry("plan-week")]
    _live(tmp_path, skills)
    before, came = market.catalog(tmp_path)
    assert came == "live" and before["packages"] == []
    _live(tmp_path, skills, [_package("someone/tidy-kit", ["someone/tidy-notes", "someone/sort-mail"])])
    after, _ = market.catalog(tmp_path)
    assert after["skills"] == before["skills"]
    assert [p["skills"] for p in after["packages"]] == [["someone/tidy-notes", "someone/sort-mail"]]
    # An entry read alone, as an app that never heard of packages reads each one, is the same.
    assert [market.entry(raw) for raw in skills] == after["skills"]


def test_a_package_is_kept_only_while_it_groups_two_listed_skills_of_its_own_source(tmp_path: Path) -> None:
    skills = [_entry("tidy-notes"), _entry("sort-mail"), _entry("plan-week"),
              _entry("far-away", repo="other/skills"), _entry("older", commit="c" * 40)]
    pair = ["someone/tidy-notes", "someone/sort-mail"]
    dropped = [
        _package("someone/one-left", ["someone/plan-week", "someone/gone"]),
        _package("someone/mixed", ["someone/plan-week", "someone/far-away", "someone/older"]),
        _package("someone/elsewhere", pair, source={**_package("x/y", [])["source"], "url": "https://evil.example/x"}),
        _package("someone/bad name", pair),
        _package("someone/tidy-notes", pair),
    ]
    _live(tmp_path, skills, [*dropped, _package("someone/tidy-kit", pair),
                             _package("someone/again", ["someone/tidy-notes", "someone/plan-week"])])
    data, _ = market.catalog(tmp_path)
    # A skill a second package claims stays with the first, which leaves the second one skill: no package.
    assert [p["id"] for p in data["packages"]] == ["someone/tidy-kit"]
    assert len(data["skills"]) == 5


async def _clean(system: str, messages: list[dict]) -> str:
    """A stand-in for the reviewer that finds nothing in a skill's text."""
    return json.dumps({"turns_on_person": False, "sends_data": False, "why": ""})


async def test_a_package_install_installs_each_skill_alone_and_names_the_one_that_failed(tmp_path, monkeypatch) -> None:
    # One skill with no licence stated and scanning low, one under another licence.
    skills = [_entry("tidy-notes"), _entry("sort-mail", spdx="NONE", risk="low"), _entry("plan-week", spdx="Apache-2.0")]
    _live(tmp_path, skills, [_package("someone/tidy-kit", [s["id"] for s in skills])])
    failing = {"someone/plan-week"}

    async def fetched(home, one):
        if one["id"] in failing:
            raise ValueError("market_fetch_failed")
        return _files(one["name"])

    monkeypatch.setattr(market, "fetch", fetched)
    monkeypatch.setattr(market, "_answered", {})
    pack = market.view(tmp_path)["packages"][0]
    assert (pack["state"], pack["installed"], pack["risk"], pack["licences"], pack["unlicensed"]) == \
        ("none", 0, "low", [("Apache-2.0", 1), ("MIT", 1), ("NONE", 1)], 1)
    # Without the person's word on the skill with no licence, that one is refused; the fetch fails for another.
    done = await market.install_package(tmp_path, "someone/tidy-kit", _clean)
    assert done == {"installed": ["someone/tidy-notes"],
                    "failed": {"someone/sort-mail": "market_unlicensed", "someone/plan-week": "market_fetch_failed"}}
    seen = market.view(tmp_path)
    assert (seen["packages"][0]["state"], seen["packages"][0]["installed"]) == ("partly", 1)
    assert {row["id"]: row["package"] for row in seen["skills"]}["someone/tidy-notes"] == "someone/tidy-kit"
    # Installing the rest takes only what is missing, each with its own checks.
    failing.clear()
    done = await market.install_package(tmp_path, "someone/tidy-kit", _clean, unlicensed_ok=True)
    assert done == {"installed": ["someone/sort-mail", "someone/plan-week"], "failed": {}}
    assert market.view(tmp_path)["packages"][0]["state"] == "installed"
    assert sorted(market.installed(tmp_path)) == ["someone/plan-week", "someone/sort-mail", "someone/tidy-notes"]
    # Removing stays per skill.
    market.remove(tmp_path, "someone/sort-mail")
    assert market.view(tmp_path)["packages"][0]["state"] == "partly"
    with pytest.raises(ValueError, match="market_gone"):
        await market.install_package(tmp_path, "someone/nothing", _clean)
