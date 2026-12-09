"""The licence notices a frozen Mibo ships (tools/notices.py): its own LICENSE and NOTICE, and THIRD_PARTY_NOTICES.txt
with Python's licence and the licence texts of every distribution `pip install "mibo[app,web]"` brought, taken from
their own metadata, a text a wheel lacks added from packaging/notices/. Read from stand-in distributions in a
temporary folder; the last test reads this computer's installed ones."""
from __future__ import annotations

import sys
from pathlib import Path

import notices
import pytest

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
    found = [d.metadata["Name"] for d in notices.bundled("app[web]", path=[str(site[0])])]
    assert found[0] == "app" and sorted(found) == ["app", "core", "lib", "speed", "webkit"]
    assert sorted(d.metadata["Name"] for d in notices.bundled("app", path=[str(site[0])])) == ["app", "core", "lib",
                                                                                               "speed"]


def test_each_licence_text_is_written_once_under_its_distribution_and_its_own_go_beside_the_program(site, tmp_path):
    folder = tmp_path / "frozen"
    folder.mkdir()
    missing = notices.write(folder, "app[web]", [str(site[0])], python=site[2], added=site[1])
    assert sorted(p.name for p in folder.iterdir()) == sorted(notices.WRITTEN)
    # Its own root LICENSE and NOTICE, never a vendored file of the same name.
    assert (folder / "LICENSE.txt").read_text(encoding="utf-8") == "Apache License\n"
    assert (folder / "NOTICE.txt").read_text(encoding="utf-8") == "app\nCopyright\n"
    text = (folder / notices.THIRD_PARTY).read_text(encoding="utf-8")
    lines = text.splitlines()
    titles = [lines[n + 1] for n, line in enumerate(lines[:-1]) if line == notices.RULE and lines[n + 1]]
    assert titles[0].startswith("Python ") and "PSF LICENSE AGREEMENT" in text
    assert titles[1:] == ["core 1.0 (MIT)", "lib 1.0 (BSD License)", "speed 1.0 (MIT)", "webkit 1.0 (BSD-3-Clause)"]
    for shown in ("MIT License (core)\n", "BSD (lib)", "BSD (webkit)", "From its SDK:\n\nSDK licence"):
        assert text.count(shown) == 1, shown
    assert "not a licence" not in text and "Apache License" not in text and "\r" not in text
    assert missing == ["speed"]
    assert "speed 1.0 (MIT)\nhttps://pypi.org/project/speed/" in text


def test_the_freeze_writes_them_beside_the_program_and_inside_the_macos_app():
    spec = (ROOT / "packaging" / "windows" / "mibo.spec").read_text(encoding="utf-8")
    assert "notices.write(noticed)" in spec
    assert 'datas += [(str(noticed / name), ".") for name in notices.WRITTEN]' in spec
    assert 'shutil.copy2(noticed / name, Path(DISTPATH) / "mibo" / name)' in spec
    # The extras the notices follow are the ones the freeze installs.
    assert notices.FROZEN == "mibo[app,web]"
    assert '"$root[app,web]"' in (ROOT / "packaging" / "windows" / "build.ps1").read_text(encoding="utf-8")
    assert '".[app,web]"' in (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows installer's distributions, as installed here")
def test_every_distribution_the_windows_installer_carries_has_its_licence_text(tmp_path):
    assert notices.write(tmp_path) == [], "add each one's licence text from its source as packaging/notices/<name>.txt"
    assert "Copyright (C) Microsoft Corporation" in (tmp_path / notices.THIRD_PARTY).read_text(encoding="utf-8")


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
