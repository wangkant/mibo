"""The skill market's build (tools/skillmarket/build.py) takes a repository's root licence from GitHub's own detection
(Licensee, GET /repos/{owner}/{repo}/license), checks it against the archive it read and against the file's own
SPDX statement, still reads a skill folder's own licence file, and writes its notes in English. Every answer from
GitHub here is a recorded one: no test reaches the network."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

import pytest

from mibo.skills import market

ROOT = Path(__file__).resolve().parents[3]
TOOL = ROOT / "tools" / "skillmarket"
REPO, COMMIT, TODAY = "someone/skills", "c" * 40, "2026-12-07"
SKILL = b"---\nname: tidy-notes\ndescription: Tidies meeting notes into a short list of decisions.\n---\n" \
        b"Read the notes, then list each decision with its owner.\n"
MIT = b"MIT License\n\nCopyright (c) 2026 Someone\n\nPermission is hereby granted, free of charge, to any person " \
      b"obtaining a copy of this software, to deal in the Software without restriction. The above copyright notice " \
      b"and this permission notice shall be included in all copies or substantial portions of the Software.\n"


def _load():
    """build.py and check.py, loaded as they run (check imports build by name); the names they take leave
    sys.modules and sys.path again so no other test meets them."""
    path, loaded = list(sys.path), {}
    sys.path[:0] = [str(TOOL), str(ROOT / "tools")]
    try:
        for name in ("build", "check"):
            spec = importlib.util.spec_from_file_location(name, TOOL / f"{name}.py")
            loaded[name] = sys.modules[name] = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(loaded[name])
    finally:
        sys.path[:] = path
        for name in ("build", "check", "places", "plugins", "copy_check"):
            sys.modules.pop(name, None)
    return loaded["build"], loaded["check"]


build, check = _load()


def _answer(path: str, data: bytes, spdx: str) -> bytes:
    """GitHub's answer to GET /repos/{owner}/{repo}/license, the fields the build reads."""
    return json.dumps({"name": path, "path": path, "sha": build.blob_sha(data), "type": "file",
                       "license": {"key": spdx.lower(), "name": spdx, "spdx_id": spdx}}).encode()


def _net(tmp: Path, monkeypatch, answer: bytes | type | None, offline: bool = False):
    net = build.Net(tmp / "cache", TODAY, offline)
    asked = []

    def read(url, headers=None):
        asked.append(url)
        if answer is build.Limited:
            raise build.Limited(url)
        return answer

    monkeypatch.setattr(net, "read", read)
    net.asked = asked
    return net


def _kept(net, files: dict[str, bytes], roots: list[str]) -> None:
    """The cache as the build keeps a repository: its skill folders and licence files, and the folder dates."""
    kept = net.cache / "skills" / f"{REPO.replace('/', '__')}@{COMMIT}.zip"
    kept.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(kept, "w") as zf:
        for path, data in files.items():
            zf.writestr(path, data)
        zf.comment = json.dumps({"repo": REPO, "commit": COMMIT, "roots": roots}).encode()
    dates = net.cache / "dates" / f"{REPO.replace('/', '__')}@{COMMIT}.json"
    dates.parent.mkdir(parents=True, exist_ok=True)
    dates.write_text("{}", encoding="utf-8")


def _walk(tmp, monkeypatch, files, answer, roots=("skills/tidy-notes",), offline=False):
    net = _net(tmp, monkeypatch, answer, offline)
    _kept(net, {"skills/tidy-notes/SKILL.md": SKILL, **files}, list(roots))
    return net, build.walk_repo(net, {"repo": REPO}, COMMIT, tmp / "work")


def test_github_detection_agreeing_with_the_archive_governs_the_skill_below_it(tmp_path, monkeypatch) -> None:
    # The file's own words are not matched: GitHub's detection names the licence.
    plain = b"Use it as the MIT licence allows, under the terms at https://opensource.org/license/mit.\n" + MIT
    net, result = _walk(tmp_path, monkeypatch, {"LICENSE": plain}, _answer("LICENSE", plain, "MIT"))
    assert net.asked == [f"https://api.github.com/repos/{REPO}/license"]
    assert result["licence"] == {"path": "LICENSE", "spdx": "MIT", "sha": build.blob_sha(plain)}
    found = result["skills"][0]["licence"]
    assert found == {"spdx": "MIT", "file": "LICENSE"}
    assert build.licence_entry(found, REPO, COMMIT) == {
        "spdx": "MIT", "url": f"https://github.com/{REPO}/blob/{COMMIT}/LICENSE", "installable": True, "note": ""}
    # A licence file a skill folder holds still governs that skill.
    own = b"SPDX-License-Identifier: CC-BY-NC-4.0\n"
    _, result = _walk(tmp_path / "own", monkeypatch, {"LICENSE": MIT, "skills/tidy-notes/LICENSE.txt": own},
                      _answer("LICENSE", MIT, "MIT"))
    found = result["skills"][0]["licence"]
    assert found == {"spdx": "CC-BY-NC-4.0", "file": "skills/tidy-notes/LICENSE.txt"}
    assert build.licence_entry(found, REPO, COMMIT)["installable"] is False


def test_a_root_licence_that_states_another_licence_than_github_detects_stops_the_build(tmp_path, monkeypatch) -> None:
    stated = b"SPDX-License-Identifier: Apache-2.0\n\n" + MIT
    with pytest.raises(build.LicenceMismatch, match=r"states Apache-2\.0; GitHub detects MIT"):
        _walk(tmp_path, monkeypatch, {"LICENSE": stated}, _answer("LICENSE", stated, "MIT"))
    # The same licence in its "-only" form is no disagreement: Licensee reports one identifier per licence text.
    gpl = b"SPDX-License-Identifier: GPL-3.0-only\n"
    _, result = _walk(tmp_path / "gpl", monkeypatch, {"LICENSE": gpl}, _answer("LICENSE", gpl, "GPL-3.0"))
    assert result["skills"][0]["licence"]["spdx"] == "GPL-3.0"
    entry = build.licence_entry(result["skills"][0]["licence"], REPO, COMMIT)
    assert entry["installable"] is True and entry["note"] == build.SHARE_ALIKE_NOTE


def test_detection_of_another_version_or_of_no_file_the_archive_holds_stops_the_build(tmp_path, monkeypatch) -> None:
    with pytest.raises(build.LicenceMismatch, match="differs from the one at"):
        _walk(tmp_path, monkeypatch, {"LICENSE": MIT}, _answer("LICENSE", MIT + b"\nChanged later.\n", "MIT"))
    with pytest.raises(build.LicenceMismatch, match="GitHub detects no licence file, but the archive"):
        _walk(tmp_path / "none", monkeypatch, {"LICENSE": MIT}, None)
    with pytest.raises(build.LicenceMismatch, match="lacks LICENSE-MIT"):
        _walk(tmp_path / "lacks", monkeypatch, {}, _answer("LICENSE-MIT", MIT, "MIT"))


def test_a_file_github_does_not_recognise_is_custom_unless_it_states_an_spdx_licence(tmp_path, monkeypatch) -> None:
    terms = b"You may use this for your own projects only.\n"
    _, result = _walk(tmp_path, monkeypatch, {"LICENSE": terms}, _answer("LICENSE", terms, "NOASSERTION"))
    found = result["skills"][0]["licence"]
    assert found["spdx"] == "CUSTOM"
    assert build.licence_entry(found, REPO, COMMIT)["installable"] is False
    tagged = b"# SPDX-License-Identifier: MIT\n"
    _, result = _walk(tmp_path / "tagged", monkeypatch, {"LICENSE": tagged}, _answer("LICENSE", tagged, "NOASSERTION"))
    assert result["skills"][0]["licence"]["spdx"] == "MIT"


def test_no_licence_detected_and_none_in_the_archive_is_none_stated(tmp_path, monkeypatch) -> None:
    # The README is not read for a licence any more: GitHub's detection is the repository's.
    readme = b"# Skills\n\n## License\n\nMIT\n"
    _, result = _walk(tmp_path, monkeypatch, {"README.md": readme}, None)
    found = result["skills"][0]["licence"]
    assert found == {"spdx": "NONE", "file": ""}
    # The page says in the reader's language that no licence was stated; the catalog adds no note of its own.
    assert build.licence_entry(found, REPO, COMMIT) == {
        "spdx": "NONE", "url": f"https://github.com/{REPO}/tree/{COMMIT}", "installable": True, "note": ""}


def test_the_detection_is_kept_by_commit_and_offline_without_it_the_build_stops(tmp_path, monkeypatch) -> None:
    _walk(tmp_path, monkeypatch, {"LICENSE": MIT}, _answer("LICENSE", MIT, "MIT"))
    again = _net(tmp_path, monkeypatch, None, offline=True)
    assert build.walk_repo(again, {"repo": REPO}, COMMIT, tmp_path / "work")["licence"]["spdx"] == "MIT"
    assert again.asked == []
    with pytest.raises(SystemExit, match="not in the cache"):
        _walk(tmp_path / "offline", monkeypatch, {"LICENSE": MIT}, None, offline=True)
    with pytest.raises(SystemExit, match="API limit"):
        _walk(tmp_path / "limited", monkeypatch, {"LICENSE": MIT}, build.Limited)


def test_the_archive_keeps_the_root_file_github_detects_under_any_name(tmp_path, monkeypatch) -> None:
    net = _net(tmp_path, monkeypatch, None)
    top = f"skills-{COMMIT}/"

    def download(url, dest):
        assert url == f"https://codeload.github.com/{REPO}/zip/{COMMIT}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(dest, "w") as zf:
            for path, data in {"LICENSE-MIT": MIT, "NOTICE": b"x", "README.md": b"x",
                               "skills/tidy-notes/SKILL.md": SKILL}.items():
                zf.writestr(top + path, data)

    monkeypatch.setattr(net, "download", download)
    kept = tmp_path / "kept.zip"
    build.keep_skills(net, {"repo": REPO}, COMMIT, tmp_path / "work", kept, "LICENSE-MIT")
    with zipfile.ZipFile(kept) as zf:
        assert sorted(zf.namelist()) == ["LICENSE-MIT", "skills/tidy-notes/SKILL.md"]


def test_a_front_matter_field_in_spdx_form_is_read_as_spdx() -> None:
    def governs(field, files):
        return build.governing_licence({PurePosixPath(p) for p in files}, lambda p: files[str(p)],
                                       PurePosixPath("skills/a"), {"license": field}, None)
    assert governs("mit OR apache-2.0", {"skills/a/SKILL.md": ""}) == {
        "spdx": "MIT OR Apache-2.0", "file": "SKILL.md", "field": "mit OR apache-2.0"}
    # A field that only points at a bundled file leaves the file to govern.
    assert governs("Complete terms in LICENSE.txt", {"skills/a/SKILL.md": ""}) == {"spdx": "NONE", "file": ""}


@pytest.mark.parametrize(("spdx", "kind"), [
    ("MIT", "open"), ("MIT OR Apache-2.0", "open"), ("GPL-3.0-only", "share_alike"), ("GPL-3.0", "share_alike"),
    ("GPL-2.0-only WITH Classpath-exception-2.0", "share_alike"), ("CC-BY-NC-SA-4.0", "non_commercial"),
    ("MIT AND LicenseRef-Vendor", "custom"), ("EPL-2.0", "custom"), ("NONE", "none")])
def test_each_licence_kind_keeps_the_install_rule(spdx: str, kind: str) -> None:
    assert build.kind_of(spdx) == kind
    entry = build.licence_entry({"spdx": spdx, "file": "LICENSE"}, REPO, COMMIT)
    assert entry["installable"] is (kind in ("open", "share_alike", "none"))
    assert entry["spdx"] == (spdx if kind != "custom" else "CUSTOM")


def test_the_builder_and_the_checker_write_no_language_of_their_own_into_notes() -> None:
    cjk = re.compile(r"[　-鿿＀-￯]")
    assert not cjk.search((TOOL / "check.py").read_text(encoding="utf-8"))
    notes = [build.SHARE_ALIKE_NOTE, *build.FIT_NOTES.values()]
    notes += [build.licence_entry({"spdx": s, "file": ""}, REPO, COMMIT)["note"]
              for s in ("MIT", "GPL-3.0", "NONE", "CC-BY-NC-4.0", "LicenseRef-x")]
    assert not any(cjk.search(n) for n in notes)
    # The catalog's Chinese is still held to the spoken forms tools/copy_check.py finds in interface text.
    assert check.spoken("请看看这个技能") and not check.spoken("整理会议记录。")


def _catalog_case(tmp_path: Path, read_spdx: str) -> tuple[dict, Path]:
    files = {"SKILL.md": SKILL}
    listed = {"SKILL.md": hashlib.sha256(SKILL).hexdigest()}
    category = next(iter(check.PLACES))
    entry = {"id": "someone/tidy-notes", "name": "tidy-notes",
             "title": {"zh": "会议记录整理", "en": "Tidy notes"}, "about": {"zh": "整理会议记录。", "en": "Lists decisions."},
             "publisher": "Someone", "source": {"repo": REPO, "path": "", "commit": COMMIT,
                                                "url": f"https://github.com/{REPO}/tree/{COMMIT}"},
             "licence": build.licence_entry({"spdx": read_spdx, "file": "LICENSE"}, REPO, COMMIT),
             "category": category, "sub": (check.PLACES[category] or [""])[0], "tags": [],
             "needs": {"scripts": False, "runtimes": [], "tools": []}, "fit": "ready", "fit_note": "",
             "popularity": {"stars": None, "installs": None, "as_of": TODAY}, "hash": market.folder_hash(files),
             "files": listed, "scan": {"risk": "none", "notes": []}, "updated": ""}
    cache = tmp_path / "cache"
    cache.mkdir(parents=True)
    fact = {"path": "", "hash": entry["hash"], "description": "Tidies meeting notes.",
            "licence": {"spdx": read_spdx, "file": "LICENSE"}}
    detected = {"path": "LICENSE", "spdx": "MIT", "sha": build.blob_sha(MIT)}
    (cache / "facts.json").write_text(json.dumps([{"repo": REPO, "commit": COMMIT, "licence": detected,
                                                   "skills": [fact], "plugins": []}]), encoding="utf-8")
    return {"skills": [entry], "packages": []}, cache


def test_the_check_holds_a_root_licence_to_githubs_detection(tmp_path) -> None:
    catalog, cache = _catalog_case(tmp_path, "MIT")
    assert check.problems_offline(catalog, cache) == []
    catalog, cache = _catalog_case(tmp_path / "other", "Apache-2.0")
    assert check.problems_offline(catalog, cache) == [
        "someone/tidy-notes: licence Apache-2.0 is not GitHub's MIT for LICENSE"]


def test_a_skill_with_no_category_from_its_reading_waits_for_one(tmp_path, monkeypatch) -> None:
    here, out = tmp_path / "here", tmp_path / "out"
    here.mkdir()
    (here / "sources.json").write_text(json.dumps({"repos": [{"repo": REPO, "publisher": "Someone",
                                                              "kind": "community"}]}), encoding="utf-8")
    (here / "reviewed.json").write_text(json.dumps({"left_out": {}}), encoding="utf-8")
    digest = hashlib.sha256(b"Tidies meeting notes into a short list of decisions.").hexdigest()[:16]
    text = {"desc": digest, "title_zh": "会议记录整理", "about_zh": "将会议记录整理为决定清单。",
            "about_en": "Turns meeting notes into a list of decisions."}
    (here / "texts.json").write_text(json.dumps({"someone/tidy-notes": text}), encoding="utf-8")
    monkeypatch.setattr(build, "HERE", here)
    monkeypatch.setattr(build, "OUT", out)
    net = _net(tmp_path, monkeypatch, None)
    _kept(net, {"skills/tidy-notes/SKILL.md": SKILL, "LICENSE": MIT}, ["skills/tidy-notes"])
    heads = net.cache / "heads" / f"someone_skills@{TODAY}"
    heads.parent.mkdir(parents=True)
    heads.write_text(COMMIT)
    licences = net.cache / "licences" / f"{REPO.replace('/', '__')}@{COMMIT}.json"
    licences.parent.mkdir(parents=True)
    licences.write_text(json.dumps({"path": "LICENSE", "spdx": "MIT", "sha": build.blob_sha(MIT)}))
    args = ["--cache", str(net.cache), "--offline"]
    assert build.main(args) == 2
    assert list(json.loads((net.cache / "pending_texts.json").read_text(encoding="utf-8"))) == ["someone/tidy-notes"]
    (here / "texts.json").write_text(json.dumps({"someone/tidy-notes": {**text, "category": "productivity"}}),
                                     encoding="utf-8")
    assert build.main(args) == 0
    entry = json.loads((out / "skills.json").read_text(encoding="utf-8"))["skills"][0]
    assert entry["licence"] == {"spdx": "MIT", "url": f"https://github.com/{REPO}/blob/{COMMIT}/LICENSE",
                                "installable": True, "note": ""}
    assert entry["category"] in check.PLACES and entry["tags"] == []
