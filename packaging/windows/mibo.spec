# PyInstaller: mibo as one folder with a program and no console.
# build.ps1 runs it on Windows; the release workflow runs it on macOS too,
# where the folder becomes mibo.app. It freezes the installed copy
# (pip install ".[app,web]"), so mibo/_bundled is there.
import importlib.util
import json
import os
import re
import shutil
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

import mibo
from mibo.text import i18n

sys.path.insert(0, os.path.join(SPECPATH, "..", "..", "tools"))
import notices  # noqa: E402

MACOS = sys.platform == "darwin"
package = Path(mibo.__file__).resolve().parent
static = package / "static"

# Mibo's LICENSE and NOTICE and the licence texts of what the freeze takes in (tools/notices.py), as Python's
# installer puts its LICENSE.txt and VS Code its ThirdPartyNotices.txt beside the program: beside mibo.exe on
# Windows (copied after COLLECT), in the app's Resources on macOS, before BUNDLE signs it.
noticed = Path(workpath) / "notices"
noticed.mkdir(parents=True, exist_ok=True)
# A distribution with no licence text stops the freeze, as cargo-deny's licence check fails a build.
missing = notices.write(noticed)
if missing:
    raise SystemExit(f"no licence text for {', '.join(missing)}: add each as packaging/notices/<name>.txt")

# The package's own files (pages, locales, portraits); _bundled (the seed data) is
# added whole below.
datas = [d for d in collect_data_files("mibo") if "_bundled" not in Path(d[1]).parts]
for folder, dirs, files in os.walk(package / "_bundled"):
    dirs[:] = [d for d in dirs if d != "__pycache__"]
    for name in files:
        datas.append((os.path.join(folder, name), str(Path("mibo") / Path(folder).relative_to(package))))
# The time zone database zoneinfo reads on Windows, for scheduled tasks (engine/schedule.py).
datas += collect_data_files("tzdata")
# keyring finds the credential store through its own entry points (store/secretstore.py).
datas += copy_metadata("keyring")
# trafilatura reads its settings.cfg on import and jusText its stop-word lists (web/fetch.py).
datas += collect_data_files("trafilatura") + collect_data_files("justext")
# python-docx and python-pptx make every new document from the templates they ship (shell/office/).
datas += collect_data_files("docx") + collect_data_files("pptx")
# The languages the interface has, as Apple names them, and in each why Mibo asks: macOS shows it under its own question
# (Information Property List, NSDocumentsFolderUsageDescription and the others). AppKit draws its own part, the file
# dialogs among it, in the first of the person's languages that is here.
APPLE = {code: {"zh": "zh-Hans", "zh-TW": "zh-Hant"}.get(code, code) for code in i18n.CODES}
ASKS = {**dict.fromkeys((f"NS{place}UsageDescription" for place in (
    "DesktopFolder", "DocumentsFolder", "DownloadsFolder", "RemovableVolumes", "NetworkVolumes", "FileProviderDomain")), "folder"),
    "NSLocalNetworkUsageDescription": "network",
    # Asked before the message box's microphone records (voice.js); without it macOS ends an app that opens one.
    "NSMicrophoneUsageDescription": "microphone"}
if MACOS:
    datas += [(str(noticed / name), ".") for name in notices.WRITTEN]
    for code, apple in APPLE.items():
        spoken = Path(workpath) / "lproj" / f"{apple}.lproj" / "InfoPlist.strings"
        spoken.parent.mkdir(parents=True, exist_ok=True)
        spoken.write_text("".join(f'"{key}" = {json.dumps(i18n.t(f"macos.{why}", code), ensure_ascii=False)};\n'
                                  for key, why in ASKS.items()), encoding="utf-8")
        datas.append((str(spoken), spoken.parent.name))

# Imported by name: the commands, the panels, the chat languages;
# uvicorn's protocols, ddgs's engines and keyring's backends the same way.
hiddenimports = (collect_submodules("mibo") + collect_submodules("uvicorn")
                 + collect_submodules("ddgs") + collect_submodules("keyring.backends"))
if sys.platform == "win32":
    # comtypes writes a module for a system library the first time it is asked for (system/access.py): written here, since an
    # installed copy has nowhere to write one.
    import comtypes.client
    for library in ("UIAutomationCore.dll", "oleacc.dll"):
        comtypes.client.GetModule(library)
    hiddenimports += collect_submodules("comtypes.gen")

# A script of the model's runs on this Python (mibo/shell/workshop.py) and may import what the app itself does not: all of the
# standard library but its tests and windows, and all of the libraries the workshop names.
NOT_THERE = {"antigravity", "ensurepip", "idlelib", "lib2to3", "test", "this", "tkinter", "turtle", "turtledemo", "venv"}


# What draws in a window or a browser's page, and the libraries' own building: a script there only writes files.
NOT_DRAWN = ("matplotlib.sphinxext", "numpy.f2py", "matplotlib.backends.qt_compat", "matplotlib.backends.qt_editor", "matplotlib.backends._backend_gtk",
             "matplotlib.backends._backend_tk", "matplotlib.backends._tkagg",
             *(f"matplotlib.backends.backend_{name}" for name in (
                 "gtk3", "gtk3agg", "gtk3cairo", "gtk4", "gtk4agg", "gtk4cairo", "macosx", "nbagg", "qt", "qt5", "qt5agg", "qt5cairo",
                 "qtagg", "qtcairo", "tkagg", "tkcairo", "webagg", "webagg_core", "wx", "wxagg", "wxcairo")))
# Of matplotlib's data its examples, a window's buttons, and the metrics of fonts it brings no outlines of.
NOT_READ = re.compile(r"mpl-data[/\\](?:sample_data|images|fonts[/\\](?:afm|pdfcorefonts))[/\\]")


def of_scripts(name):
    return not {"test", "tests", "testing", "conftest"} & set(name.split(".")) and not name.startswith(NOT_DRAWN)


for name in sorted(sys.stdlib_module_names - NOT_THERE):
    if name.startswith("_") or importlib.util.find_spec(name) is None:
        continue
    hiddenimports.append(name)
    if importlib.util.find_spec(name).submodule_search_locations:
        hiddenimports += collect_submodules(name, filter=of_scripts, on_error="ignore")
for name in ("docx", "pptx", "openpyxl", "xlsxwriter", "PIL", "lxml", "pypdf", "fontTools", "matplotlib", "mpl_toolkits", "numpy"):
    hiddenimports += collect_submodules(name, filter=of_scripts, on_error="ignore")

a = Analysis(
    [os.path.join(SPECPATH, "entry.py")],
    datas=datas,
    hiddenimports=hiddenimports,
    # Test and build tools a dependency may name; nothing at run time imports them.
    excludes=["pytest", "tkinter", *NOT_DRAWN],
    hooksconfig={"matplotlib": {"backends": ["Agg", "PDF", "SVG"]}},
    noarchive=False,
)
a.datas = [kept for kept in a.datas if not NOT_READ.search(kept[0])]
pyz = PYZ(a.pure)
# Windows: the program draws at each monitor's own scale (per-monitor v2) from before Python
# starts, as mibo/window/native.py asks too; otherwise a monitor scaled unlike the main one shows it
# stretched and blurred. PyInstaller adds the rest it always puts in (common controls, asInvoker).
MANIFEST = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1">
    <application>
      <supportedOS Id="{e2011457-1546-43c5-a5fe-008deee3d3f0}"></supportedOS>
      <supportedOS Id="{35138b9a-5d96-4fbd-8e2d-a2440225f93a}"></supportedOS>
      <supportedOS Id="{4a2f28e3-53b9-4441-ba9c-d69d4a4a6e38}"></supportedOS>
      <supportedOS Id="{1f676c76-80e1-4239-95bb-83d0f6d0da78}"></supportedOS>
      <supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"></supportedOS>
    </application>
  </compatibility>
  <application xmlns="urn:schemas-microsoft-com:asm.v3">
    <windowsSettings>
      <longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware>
      <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware>
      <dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">PerMonitorV2</dpiAwareness>
    </windowsSettings>
  </application>
</assembly>
"""
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="mibo",
    console=False,
    icon=str(static / ("app-mac.png" if MACOS else "app.ico")),
    manifest=None if MACOS else MANIFEST,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="mibo", upx=False)

if MACOS:
    app = BUNDLE(
        coll,
        name="mibo.app",
        icon=str(static / "app-mac.png"),
        bundle_identifier="com.github.wangkant.mibo",
        info_plist={
            "CFBundleName": "Mibo",
            "CFBundleDisplayName": "Mibo",
            "CFBundleDevelopmentRegion": "en",
            "CFBundleLocalizations": list(APPLE.values()),
            **{key: i18n.t(f"macos.{why}", "en") for key, why in ASKS.items()},
            "CFBundleShortVersionString": mibo.__version__,
            "CFBundleVersion": mibo.__version__,
            "NSHighResolutionCapable": True,
        },
    )
else:
    for name in notices.WRITTEN:
        shutil.copy2(noticed / name, Path(DISTPATH) / "mibo" / name)
