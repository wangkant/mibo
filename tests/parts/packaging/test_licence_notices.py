"""The licence notices a frozen Mibo ships (tools/notices.py, read by mibo/notices.py): its own LICENSE and NOTICE, and
THIRD_PARTY_NOTICES.txt with Python's licence and the licence texts of every distribution `pip install "mibo[app,web]"`
brought, taken from their own metadata, a text a wheel lacks added from packaging/notices/; the gate that lets each
distribution ship only under an allowed licence and with its text, as cargo-deny's licence check does; and uv's
licences kept beside the programs when it comes as a wheel. Read from stand-in distributions in a temporary folder;
the Windows tests read this computer's installed ones."""
from __future__ import annotations

import hashlib
import io
import re
import shutil
import sys
import zipfile
from importlib import metadata
from pathlib import Path

import notices
import pytest

from mibo import notices as reading
from mibo.connectors import runtimes

ROOT = Path(__file__).resolve().parents[3]


def _distribution(site: Path, name: str, *fields: str, files: dict[str, str] | None = None) -> None:
    """A distribution as pip leaves it: METADATA and RECORD in its .dist-info, its files where RECORD names them."""
    info = site / f"{name}-1.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text("\n".join(["Metadata-Version: 2.4", f"Name: {name}", "Version: 1.0", *fields])
                                   + "\n", encoding="utf-8")
    record = [f"{info.name}/METADATA,,"]
    for path, text in (files or {}).items():
        (site / path).parent.mkdir(parents=True, exist_ok=True)
        (site / path).write_text(text, encoding="utf-8")
        record.append(f"{path},,")
    (info / "RECORD").write_text("\n".join(record) + "\n", encoding="utf-8")


@pytest.fixture
def site(tmp_path):
    """An app with an extra, a marker that never holds, a test-only extra and a dependency asked with its own extra;
    licence files named by its metadata (in licenses/, and beside METADATA as before metadata 2.4), found by their
    names, added from the repository, and none at all."""
    site = tmp_path / "site"
    info = "app-1.0.dist-info"
    _distribution(site, "app", "License-Expression: Apache-2.0", "License-File: LICENSE", "License-File: NOTICE",
                  "License-File: app/vendor/LICENSE", "Requires-Dist: core>=1", "Requires-Dist: lib[fast]",
                  'Requires-Dist: webkit; extra == "web"', 'Requires-Dist: never; sys_platform == "none"',
                  'Requires-Dist: tester; extra == "dev"',
                  files={f"{info}/licenses/LICENSE": "Apache License\n", f"{info}/licenses/NOTICE": "app\nCopyright\n",
                         f"{info}/licenses/app/vendor/LICENSE": "MIT License (vendored)\n"})
    _distribution(site, "core", "License-Expression: MIT", "License-File: LICENSE.txt",
                  files={"core-1.0.dist-info/LICENSE.txt": "MIT License (core)\r\n"})
    _distribution(site, "lib", "Classifier: License :: OSI Approved :: BSD License", 'Requires-Dist: speed; extra == "fast"',
                  files={"lib/COPYING": "BSD (lib)\n", "lib/license.py": "TEXT = 'not a licence'\n"})
    _distribution(site, "speed", "License: MIT", files={"speed/__init__.py": ""})
    _distribution(site, "webkit", "License-Expression: BSD-3-Clause", "License-File: LICENSE",
                  files={"webkit-1.0.dist-info/licenses/LICENSE": "BSD (webkit)\n"})
    for name in ("never", "tester"):
        _distribution(site, name, "License-Expression: MIT")
    added = tmp_path / "added"
    added.mkdir()
    (added / "webkit.txt").write_text("From its SDK:\n\nSDK licence\n", encoding="utf-8")
    python = tmp_path / "PYTHON-LICENSE.txt"
    python.write_text("PSF LICENSE AGREEMENT\n", encoding="utf-8")
    return site, added, python


def test_the_distributions_are_those_the_install_brought_with_its_extras(site):
    found = [d.metadata["Name"] for d in reading.bundled("app[web]", path=[str(site[0])])]
    assert found[0] == "app" and sorted(found) == ["app", "core", "lib", "speed", "webkit"]
    assert sorted(d.metadata["Name"] for d in reading.bundled("app", path=[str(site[0])])) == ["app", "core", "lib",
                                                                                                "speed"]


def test_a_pip_copy_installed_without_an_extra_is_read_for_what_it_has(site):
    shutil.rmtree(site[0] / "webkit-1.0.dist-info")
    with pytest.raises(metadata.PackageNotFoundError):
        reading.bundled("app[web]", path=[str(site[0])])
    found = reading.bundled("app[web]", [str(site[0])], present=True)
    assert sorted(d.metadata["Name"] for d in found) == ["app", "core", "lib", "speed"]


def test_each_licence_text_is_written_once_under_its_distribution_and_its_own_go_beside_the_program(site, tmp_path):
    folder = tmp_path / "frozen"
    folder.mkdir()
    missing = notices.write(folder, "app[web]", [str(site[0])], python=site[2], notes=site[1])
    assert sorted(p.name for p in folder.iterdir()) == sorted(notices.WRITTEN)
    # Its own root LICENSE and NOTICE, never a vendored file of the same name.
    assert (folder / "LICENSE.txt").read_text(encoding="utf-8") == "Apache License\n"
    assert (folder / "NOTICE.txt").read_text(encoding="utf-8") == "app\nCopyright\n"
    text = (folder / reading.THIRD_PARTY).read_text(encoding="utf-8")
    lines = text.splitlines()
    titles = [lines[n + 1] for n, line in enumerate(lines[:-1]) if line == reading.RULE and lines[n + 1]]
    assert titles[0].startswith("Python ") and "PSF LICENSE AGREEMENT" in text
    assert titles[1:] == ["core 1.0 (MIT)", "lib 1.0 (BSD License)", "speed 1.0 (MIT)", "webkit 1.0 (BSD-3-Clause)"]
    for shown in ("MIT License (core)\n", "BSD (lib)", "BSD (webkit)", "From its SDK:\n\nSDK licence"):
        assert text.count(shown) == 1, shown
    assert "not a licence" not in text and "Apache License" not in text and "\r" not in text
    assert missing == ["speed"]
    assert "speed 1.0 (MIT)\nhttps://pypi.org/project/speed/" in text


def test_a_python_that_kept_no_licence_file_is_pointed_to_its_licence_page(site, monkeypatch):
    # The freeze stops instead: a frozen Mibo carries Python, so it carries its licence.
    monkeypatch.setattr(reading, "python_licence", lambda: None)
    monkeypatch.setattr(notices, "python_licence", lambda: None)
    text, _ = reading.third_party("app", [str(site[0])])
    assert f"{reading.RULE}\nPython " in text and f"(PSF-2.0)\n{reading.PYTHON}\n" in text
    assert reading.ELSEWHERE in text.split("core 1.0")[0]
    with pytest.raises(SystemExit):
        notices.write(site[1], "app", [str(site[0])])


def test_the_freeze_writes_them_beside_the_program_and_inside_the_macos_app():
    spec = (ROOT / "packaging" / "windows" / "mibo.spec").read_text(encoding="utf-8")
    assert "notices.write(noticed)" in spec
    assert 'datas += [(str(noticed / name), ".") for name in notices.WRITTEN]' in spec
    assert 'shutil.copy2(noticed / name, Path(DISTPATH) / "mibo" / name)' in spec
    # The extras the notices follow are the ones the freeze installs.
    assert reading.FROZEN == "mibo[app,web]"
    assert '"$root[app,web]"' in (ROOT / "packaging" / "windows" / "build.ps1").read_text(encoding="utf-8")
    assert '".[app,web]"' in (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------------------- the gate

@pytest.fixture
def gated(tmp_path):
    """An app whose dependencies state their licence each way a distribution does, and one that carries no text."""
    site = tmp_path / "site"
    kinds = {
        "expressed": ["License-Expression: Apache-2.0 OR GPL-3.0-only"],
        "classified": ["Classifier: License :: OSI Approved", "Classifier: License :: OSI Approved :: MIT License"],
        "fielded": ["License: bsd-3-clause"],
        "copyleft": ["License-Expression: MIT AND GPL-3.0-only"],
        "excepted": ["License-Expression: Apache-2.0 WITH LLVM-exception"],
        "ambiguous": ["Classifier: License :: OSI Approved :: BSD License", "License: BSD 3-Clause License"],
        "clarified": ["Classifier: License :: OSI Approved :: BSD License"],
        "textless": ["License-Expression: MIT"],
    }
    _distribution(site, "app", "License-Expression: Apache-2.0", *(f"Requires-Dist: {name}" for name in kinds))
    for name, fields in kinds.items():
        files = {} if name == "textless" else {f"{name}-1.0.dist-info/licenses/LICENSE": f"{name}'s licence\n"}
        _distribution(site, name, *fields, *(["License-File: LICENSE"] if files else []), files=files)
    return [str(site)]


def test_each_distribution_ships_only_under_an_allowed_licence_and_with_its_text(gated, tmp_path, monkeypatch):
    digest = hashlib.sha256(b"clarified's licence").hexdigest()
    monkeypatch.setattr(notices, "CLARIFIED", {"clarified": ("BSD-3-Clause", digest)})
    found = notices.check("app", gated, notes=tmp_path)
    assert [line.split(":")[0] for line in found] == ["ambiguous 1.0", "copyleft 1.0", "excepted 1.0", "textless 1.0"]
    # An ambiguous classifier is not read as one licence (PEP 639), nor is License when it is no SPDX expression.
    assert "License :: OSI Approved :: BSD License" in found[0] and "'BSD 3-Clause License'" in found[0]
    assert "is not met by the allowed licences" in found[1] and "LLVM-exception" in found[2]
    assert "packaging/notices/textless.txt" in found[3]
    # A text added for a distribution whose wheel has none lets it through.
    (tmp_path / "textless.txt").write_text("MIT License\n", encoding="utf-8")
    assert not [line for line in notices.check("app", gated, notes=tmp_path) if line.startswith("textless")]


def test_a_clarified_licence_holds_only_while_its_text_is_the_one_read(gated, tmp_path, monkeypatch):
    monkeypatch.setattr(notices, "CLARIFIED", {"clarified": ("BSD-3-Clause", "0" * 64)})
    found = [line for line in notices.check("app", gated, notes=tmp_path) if line.startswith("clarified")]
    now = hashlib.sha256(b"clarified's licence").hexdigest()
    assert found == [f"clarified 1.0: its licence text changed since it was read as BSD-3-Clause; read it again and "
                     f"write its sha256 {now} in CLARIFIED"]


@pytest.mark.parametrize(("expression", "met"), [
    ("MIT", True), ("Apache-2.0 AND CNRI-Python", True), ("GPL-3.0-only OR MIT", True),
    ("MIT AND (GPL-3.0-only OR BSD-2-Clause)", True), ("MIT AND GPL-3.0-only", False),
    ("GPL-3.0-only OR LGPL-2.1-only AND MIT", False), ("(GPL-3.0-only OR LGPL-2.1-only) AND MIT", False),
    ("Apache-2.0 WITH LLVM-exception", False), ("LicenseRef-Proprietary", False),
])
def test_an_expression_is_met_as_cargo_deny_reads_it(expression, met):
    assert notices.met(expression) is met


def test_the_command_checks_or_writes_and_says_what_fails(monkeypatch, capsys):
    with pytest.raises(SystemExit):
        notices.main([])
    monkeypatch.setattr(notices, "check", lambda: ["x 1.0: GPL-3.0-only is not met by the allowed licences"])
    assert notices.main(["--check"]) == 1
    assert "x 1.0: GPL-3.0-only" in capsys.readouterr().err


def test_ci_and_the_release_run_the_gate():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "run: python tools/notices.py --check" in ci
    # On what each installer freezes: the Windows build's own venv, and the macOS app's.
    assert "packaging/windows/.venv/Scripts/python.exe tools/notices.py --check" in release
    assert '"$RUNNER_TEMP/appenv/bin/python" tools/notices.py --check' in release


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows installer's distributions, as installed here")
def test_every_distribution_the_windows_installer_carries_has_its_licence_text(tmp_path):
    assert notices.write(tmp_path) == [], "add each one's licence text from its source as packaging/notices/<name>.txt"
    text = (tmp_path / reading.THIRD_PARTY).read_text(encoding="utf-8")
    assert "Copyright (C) Microsoft Corporation" in text and "GNU LESSER GENERAL PUBLIC LICENSE" in text


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows installer's distributions, as installed here")
def test_every_distribution_the_windows_installer_carries_passes_the_gate():
    assert notices.check() == []


@pytest.mark.skipif(sys.platform != "win32", reason="pywebview carries the WebView2 SDK on Windows")
def test_the_webview2_notice_names_the_sdk_version_pywebview_carries():
    # A pywebview that bumps its WebView2 files must bring the notice for that SDK version.
    import ctypes

    import webview
    dll = str(Path(webview.__file__).parent / "lib" / "Microsoft.Web.WebView2.Core.dll")
    version = ctypes.WinDLL("version")
    size = version.GetFileVersionInfoSizeW(dll, None)
    data = ctypes.create_string_buffer(size)
    assert version.GetFileVersionInfoW(dll, 0, size, data)
    fixed, length = ctypes.c_void_p(), ctypes.c_uint()
    assert version.VerQueryValueW(data, "\\", ctypes.byref(fixed), ctypes.byref(length))
    info = ctypes.cast(fixed, ctypes.POINTER(ctypes.c_uint32 * 13)).contents  # VS_FIXEDFILEINFO
    high, low = info[2], info[3]
    sdk = f"{high >> 16}.{high & 0xFFFF}.{low >> 16}.{low & 0xFFFF}"
    assert sdk in (ROOT / "packaging" / "notices" / "pywebview.txt").read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform != "win32", reason="the lxml wheel the Windows installer carries")
def test_the_lxml_notice_names_the_gnu_libiconv_its_windows_wheel_links_in():
    # A libiconv of another version comes from another source, which the written offer must name.
    from lxml import etree
    linked = ".".join(map(str, etree.ICONV_COMPILED_VERSION))
    text = (ROOT / "packaging" / "notices" / "lxml.txt").read_text(encoding="utf-8")
    assert re.search(rf"links GNU libiconv {re.escape(linked)}\s", text)
    assert "GNU LESSER GENERAL PUBLIC LICENSE\n                       Version 2.1, February 1999" in text


def test_uv_from_its_wheel_keeps_its_licences_beside_its_programs(tmp_path):
    made = io.BytesIO()
    with zipfile.ZipFile(made, "w") as wheel:
        wheel.writestr("uv/__init__.py", "")
        wheel.writestr("uv-0.13.9.data/scripts/uv.exe", "program")
        wheel.writestr("uv-0.13.9.dist-info/METADATA", "License-File: LICENSE-MIT\n")
        wheel.writestr("uv-0.13.9.dist-info/licenses/LICENSE-MIT", "MIT License\n")
        wheel.writestr("uv-0.13.9.dist-info/licenses/LICENSE-APACHE", "Apache License\n")
    runtimes._unpack(made.getvalue(), "https://files.pythonhosted.org/packages/uv-0.13.9-py3-none-win_amd64.whl",
                     tmp_path)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["LICENSE-APACHE", "LICENSE-MIT", "uv.exe"]
    assert (tmp_path / "LICENSE-MIT").read_text(encoding="utf-8") == "MIT License\n"
