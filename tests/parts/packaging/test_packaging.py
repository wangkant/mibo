"""What an installed copy needs and how a release is made: one version, the shipped files, the seed
resolver, the command, and a release that only a tested commit on main can make."""
from __future__ import annotations

import hashlib
import importlib
import json
import re
import runpy
from pathlib import Path

import pytest
import yaml

import mibo
from mibo import cli, home
from mibo.store import paths

ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = ROOT / ".github" / "workflows"


def _pyproject() -> str:
    return (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def _list(name: str) -> list[str]:
    """The quoted entries of a one-line `name = [...]` list in pyproject.toml."""
    return re.findall(r'"([^"]+)"', re.search(rf"^{name} = \[(.*)\]$", _pyproject(), re.MULTILINE).group(1))


def _dependencies() -> list[str]:
    block = re.search(r"^dependencies = \[(.*?)^\]", _pyproject(), re.MULTILINE | re.DOTALL).group(1)
    return re.findall(r'^\s*"([^"]+)",', block, re.MULTILINE)


def test_one_version_for_the_package_and_the_metadata() -> None:
    declared = re.search(r'^version = "([^"]+)"', _pyproject(), re.MULTILINE).group(1)
    assert declared == mibo.__version__


def test_the_classifiers_match_the_release() -> None:
    text = _pyproject()
    # 0.x: not yet released, and said so.
    assert "Development Status :: 3 - Alpha" in text
    for minor in range(10, 15):
        assert f"Programming Language :: Python :: 3.{minor}" in text
    assert 'requires-python = ">=3.10"' in text


def test_the_dependencies_have_floors_and_stay_on_pydantic_2() -> None:
    requirements = _dependencies()
    assert any(re.fullmatch(r"pydantic>=2[.\d]*,<3", line) for line in requirements), requirements
    assert [line for line in requirements if ">=" not in line] == []


def test_the_office_libraries_are_required_and_the_installer_carries_their_templates() -> None:
    """Word, Excel and PowerPoint files are made by their libraries (shell/office/) and a PDF is read by pypdf;
    python-docx and python-pptx make every new document from the templates they ship, which the frozen app must
    hold."""
    names = {re.match(r"[A-Za-z0-9_.-]+", line).group(0).lower() for line in _dependencies()}
    assert {"python-docx", "openpyxl", "python-pptx", "pypdf"} <= names
    spec = (ROOT / "packaging" / "windows" / "mibo.spec").read_text(encoding="utf-8")
    assert 'collect_data_files("docx")' in spec and 'collect_data_files("pptx")' in spec


def test_the_window_toolkit_is_required_only_where_the_system_has_one() -> None:
    """Windows ships WebView2; macOS and Linux opt in with the `app` extra, so a server install never needs
    a GUI toolkit."""
    webview = [line for line in _dependencies() if line.startswith("pywebview")]
    assert len(webview) == 1 and webview[0].endswith("; sys_platform == 'win32'"), webview
    extra = _list("app")
    assert [spec.split(";")[1].strip() for spec in extra] == ["sys_platform != 'linux'", "sys_platform == 'linux'"]
    assert extra[1].startswith("pywebview[qt]>="), "pywebview alone brings Linux no toolkit"


def test_the_workflows_take_the_test_tools_from_the_dev_extra() -> None:
    """Their versions are written once, in pyproject.toml; the extra may gain tools."""
    tools = [re.match(r"[A-Za-z0-9_.-]+", spec).group(0) for spec in _list("dev")]
    assert {"pytest", "ruff", "playwright"} <= set(tools), tools
    # The `web` extra's playwright is the one the tests run with.
    assert [spec for spec in _list("dev") if spec.startswith("playwright")] == _list("web")
    for name in ("ci.yml", "release.yml"):
        text = (WORKFLOWS / name).read_text(encoding="utf-8")
        assert 'python -m pip install -e ".[dev]"' in text, name
        for tool in tools:
            assert not re.search(rf'["\s]{re.escape(tool)}\s*[<>=~!]', text), f"{name} writes a version for {tool}"


def test_the_wheel_bundles_the_shared_files_under_bundled() -> None:
    """hatchling maps data/ under mibo/_bundled, where home.resource() looks in an installed copy; CI installs
    the built wheel and reads it back."""
    text = _pyproject()
    assert '"data" = "mibo/_bundled/data"' in text
    wheel = re.search(r"^\[tool\.hatch\.build\.targets\.wheel\]\n(.*?)\n\n", text, re.MULTILINE | re.DOTALL).group(1)
    for included in ("mibo", "data"):
        assert f'"{included}"' in wheel, included


def test_each_file_notice_lists_with_a_sha256_is_that_release_byte_for_byte_and_its_licence_ships() -> None:
    """NOTICE gives a vendored file's path and then its sha256; the file in the checkout is that release unchanged.
    Every script under the page's vendor folder is listed so, and each licence beside them ships as a licence file."""
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    listed = {}
    for found in re.finditer(r"sha256\s+([0-9a-f]{64})", notice):
        path = re.findall(r"`(mibo/[^`]+)`", notice[:found.start()])[-1]
        listed[path] = found.group(1)
    for path, digest in listed.items():
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == digest, path
    vendor = ROOT / "mibo" / "static" / "welcome" / "vendor"
    shipped = {path.relative_to(ROOT).as_posix() for path in vendor.rglob("*") if path.is_file()}
    licences = {path for path in shipped if path.endswith("/LICENSE")}
    assert shipped - licences == {path for path in listed if path.startswith("mibo/static/welcome/vendor/")}
    assert licences == {f"mibo/static/welcome/vendor/{name}/LICENSE" for name in ("three", "three-vrm", "highlight",
                                                                                   "ansi_up")}
    assert all(f'"{path}"' in _pyproject() for path in licences)


def test_the_figures_carry_the_portraits_licence_and_notice_names_both_folders() -> None:
    """The welcome figures and the pet's sprites show the portraits' three characters: a licence file beside them,
    shipped, gives each the portraits' credit under CC BY-NC-SA 4.0, and NOTICE names both folders."""
    static = ROOT / "mibo" / "static"
    rows = {}
    for folder in ("characters", "welcome/figures"):
        text = (static / folder / "LICENSE.md").read_text(encoding="utf-8")
        assert "[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)" in text, folder
        assert f'"mibo/static/{folder}/LICENSE.md"' in _pyproject(), folder
        rows[folder] = {cells[0]: cells[1:] for cells in
                        ([cell.strip() for cell in line.strip("|").split("|")]
                         for line in text.splitlines() if line.startswith("| `"))}
    assert len(rows["characters"]) == 3
    for name, credit in rows["characters"].items():
        key = name.strip("`").removesuffix(".webp")
        drawn = sorted(file.name for file in (static / "welcome" / "figures").glob(f"{key}*.webp"))
        assert drawn == [f"{key}.pet.webp", f"{key}.webp"]
        assert rows["welcome/figures"][f"`{key}.webp`, `{key}.pet.webp`"] == credit, key
    notice = " ".join((ROOT / "NOTICE").read_text(encoding="utf-8").split())
    assert "`mibo/static/characters/` and the figures and pet sprites in `mibo/static/welcome/figures/`" in notice


def test_the_licence_expression_names_every_licence_in_the_wheel() -> None:
    """The wheel's License-Expression covers what it holds (core metadata: it "applies to the Distribution Archive
    containing" it), the Public Suffix List's MPL-2.0 and the page's vendored scripts among them; the Electron shell's
    package states Mibo's."""
    expression = re.search(r'^license = "([^"]+)"', _pyproject(), re.MULTILINE).group(1).split(" AND ")
    assert expression == ["Apache-2.0", "MIT", "BSD-2-Clause", "BSD-3-Clause", "CC-BY-NC-SA-4.0", "MPL-2.0"]
    # Each licence vendored for the page is named there by its SPDX id: MIT's grant, or BSD's third clause.
    for path in (ROOT / "mibo" / "static" / "welcome" / "vendor").glob("*/LICENSE"):
        text = path.read_text(encoding="utf-8")
        spdx = ("MIT" if "Permission is hereby granted, free of charge" in text
                else "BSD-3-Clause" if "Neither the name" in text else "")
        assert spdx in expression, path
    psl = (ROOT / "mibo" / "web" / "public_suffix_list.dat").read_text(encoding="utf-8")
    assert psl.startswith("// This Source Code Form is subject to the terms of the Mozilla Public\n// License, v. 2.0.")
    shell = json.loads((ROOT / "mibo" / "electron" / "package.json").read_text(encoding="utf-8"))
    assert shell["license"] == expression[0]


def test_notice_gives_each_mit_part_its_copyright_above_the_mit_text() -> None:
    """MIT asks for the copyright notice in every copy: each part NOTICE credits under it carries its copyright line
    and sits above the licence text, the provider marks' as their file's header gives it."""
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    parts, mit = notice.split("The MIT License, for the parts above that carry it:")
    entries = [" ".join(entry.split()) for entry in re.split(r"\n- ", parts)[1:]]
    assert all("Copyright (c)" in entry for entry in entries if "MIT License" in entry)
    assert "\n- " not in mit
    marks = (ROOT / "mibo" / "static" / "welcome" / "providermarks.js").read_text(encoding="utf-8")[:600]
    assert "Copyright (c) 2023 LobeHub" in marks
    assert any("providermarks.js" in entry and "Copyright (c) 2023 LobeHub" in entry for entry in entries)


def test_the_wheel_leaves_bytecode_caches_out() -> None:
    # hatchling skips what .gitignore ignores.
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "__pycache__/" in ignored and "*.pyc" in ignored


def test_resource_reads_the_checkout_here_and_the_bundle_when_installed(monkeypatch) -> None:
    assert home.is_checkout()
    assert home.resource("data", "x") == ROOT / "data" / "x"
    monkeypatch.setattr(home, "is_checkout", lambda path=home.CHECKOUT: False)
    assert home.resource("data", "x") == home.PACKAGE_DIR / "_bundled" / "data" / "x"


def test_a_folder_is_a_home_only_with_its_own_settings(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    assert not home.looks_like_home(tmp_path), "a stray data/ folder is not a home"
    (tmp_path / "settings.json").write_text("{}", encoding="utf-8")
    (tmp_path / "persona.txt").write_text("", encoding="utf-8")
    assert home.looks_like_home(tmp_path)
    assert home.looks_like_home(ROOT)


def test_seeds_prefer_the_home_then_fall_back_to_the_shipped_copy(monkeypatch, tmp_path: Path) -> None:
    """The files data/ ships today: the output filter by language, and the characters' folder."""
    shipped = tmp_path / "shipped"
    (shipped / "data" / "personas" / "en").mkdir(parents=True)
    (shipped / "data" / "output_filter.en.json").write_text("shipped", encoding="utf-8")
    (shipped / "data" / "output_filter.json").write_text("shipped", encoding="utf-8")
    (shipped / "data" / "personas" / "en" / "mibo.txt").write_text("", encoding="utf-8")
    own = tmp_path / "home"
    (own / "data").mkdir(parents=True)
    monkeypatch.setattr(paths, "ROOT", own)
    monkeypatch.setattr(paths, "resource", lambda *parts: shipped.joinpath(*parts))

    assert paths.seed_file("output_filter.en.json") == shipped / "data" / "output_filter.en.json"
    assert paths.seed_file("personas") == shipped / "data" / "personas"
    assert paths.resolve_seed_lang_file("output_filter", "json", "en") == shipped / "data" / "output_filter.en.json"
    # A language with no file of its own falls back to the unmarked one.
    assert paths.resolve_seed_lang_file("output_filter", "json", "zh") == shipped / "data" / "output_filter.json"

    (own / "data" / "output_filter.json").write_text("mine", encoding="utf-8")
    assert paths.resolve_seed_lang_file("output_filter", "json", "en") == own / "data" / "output_filter.json"
    (own / "data" / "output_filter.en.json").write_text("mine", encoding="utf-8")
    assert paths.seed_file("output_filter.en.json") == own / "data" / "output_filter.en.json"
    (own / "data" / "personas").mkdir()
    assert paths.seed_file("personas") == own / "data" / "personas"
    assert paths.resolve_seed_lang_file("missing", "json", "en") == own / "data" / "missing.json"


def test_the_cli_prints_its_version(capsys) -> None:
    with pytest.raises(SystemExit) as stop:
        cli.main(["--version"])
    assert stop.value.code == 0
    assert capsys.readouterr().out.strip() == f"mibo {mibo.__version__}"


def test_the_subcommands_this_package_serves_resolve() -> None:
    for name, (module, func, _help) in cli.COMMANDS.items():
        assert callable(getattr(importlib.import_module(module), func)), name


def test_release_notes_come_from_the_changelog_section_of_the_tag() -> None:
    notes = runpy.run_path(str(ROOT / "tools" / "release_notes.py"), run_name="notes_under_test")
    changelog = "\n".join([
        "# Changelog", "", "## [Unreleased]", "", "- next", "",
        "## [1.0.0] - 2026-10-10", "", "### Added", "", "- `mibo` command", "",
        "## [0.4.0] - 2026-09-24", "", "- earlier", "",
        "[1.0.0]: https://github.com/wangkant/mibo/releases/tag/v1.0.0", ""])
    assert notes["changelog_section"](changelog, "1.0.0") == "### Added\n\n- `mibo` command\n"
    with pytest.raises(ValueError, match=r"no '## .2.0.0.' section"):
        notes["changelog_section"](changelog, "2.0.0")
    assert notes["project_version"](_pyproject()) == mibo.__version__
    assert notes["main"](["v0.0.0-not-this"]) == 1


def test_a_release_is_made_only_from_a_tested_commit_on_main() -> None:
    text = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    jobs = yaml.safe_load(text)["jobs"]
    test = "\n".join(step.get("run", "") for step in jobs["build"]["steps"])
    assert "origin main" in test
    assert test.index("merge-base --is-ancestor") < test.index("python -m pytest") < test.index("python -m build")

    def waits_for(name: str) -> set[str]:
        needs = jobs[name].get("needs") or []
        direct = {needs} if isinstance(needs, str) else set(needs)
        return direct.union(*(waits_for(job) for job in direct))

    # Every other job waits for the tests, and the release waits for every app.
    assert [name for name in jobs if name != "build" and "build" not in waits_for(name)] == []
    assert set(jobs) - {"github-release"} <= waits_for("github-release")
    # Each app is started on its runner before anything is published.
    for app in ("windows-installer", "macos-app"):
        assert "welcome_smoke.py" in "\n".join(step.get("run", "") for step in jobs[app]["steps"])
    # PyPI gets the wheel from a tag only, after both apps, by trusted publishing: no token is named anywhere. The
    # secrets are the certificate that signs the macOS app and the key that signs SHA256SUMS.txt, each given to the
    # one step that signs with it.
    assert {"windows-installer", "macos-app"} <= waits_for("pypi")
    assert jobs["pypi"]["if"] == "startsWith(github.ref, 'refs/tags/v')" == jobs["github-release"]["if"]
    assert jobs["pypi"]["permissions"] == {"id-token": "write"}
    given = {(name, step.get("name"), secret) for name, job in jobs.items() for step in job["steps"]
             for secret in re.findall(r"secrets\.(\w+)", str(step))}
    assert given == {("macos-app", "Sign the app", "MACOS_SIGN_P12"), ("macos-app", "Sign the app", "MACOS_SIGN_PASSWORD"),
                     ("github-release", "Sign SHA256SUMS.txt", "RELEASE_SIGNING_KEY")}
    assert len(re.findall(r"secrets\.", text)) == len(given) and not re.search(r"twine upload|password:", text)
