"""Take the README's pictures of the app into docs/readme, in English and Chinese.

    python tools/readme_pictures.py [--only hero,files,schedule] [--lang en,zh] [--out docs/readme]

    hero-<en|zh>.webp         the chat beside the built-in browser, stopped before a payment
    hero-<en|zh>-phone.webp   the same moment, the chat's column alone, for a screen too narrow for the window
    files-<en|zh>.webp        a folder sorted, its changes listed with their undo
    schedule-<en|zh>.webp     a daily summary created in the chat, and its first run

Every picture is the app's own page as it stands in this checkout, in a headless browser, set with round corners on a
pale ground: nothing in it is drawn by hand and no window opens. Each runs as a test under the suite's root conftest, so
it has a home and folders of its own in the temporary folder, no key and no network. The model is the tests' scripted one
(tests/harness/model.py), shown as my-model; what the app does with its answers (the steps, the approval, the changes,
the task) is the app's own work. The shop and the news are invented: the shop (tools/readme_scenes/shop.html) answers as
shop.example inside that browser alone, and the search and its pages' titles are given to the app in place of the web's.

On Windows a page in the built-in browser is a native view laid over the app's page, which a headless browser does not
have: the shop's page is taken by itself, at the size of the space the app keeps for it, and set into that space. Run it
on Windows: only there does the app have a built-in browser and draw the bar of its own window.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PICTURES = ("hero", "files", "schedule")
LANGS = ("en", "zh")
SCENES = ROOT / "tools" / "readme_scenes" / "scenes.py"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", default=",".join(PICTURES))
    parser.add_argument("--lang", default=",".join(LANGS))
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "readme")
    options = parser.parse_args()
    only, langs = options.only.split(","), options.lang.split(",")
    if set(only) - set(PICTURES) or set(langs) - set(LANGS):
        parser.error(f"--only takes {', '.join(PICTURES)}; --lang takes {', '.join(LANGS)}")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(str(ROOT / part) for part in ("", "tests")),
           "README_PICTURES": json.dumps({"out": str(options.out.resolve()), "cases": [
               [name, lang] for name in only for lang in langs]})}
    return subprocess.call([sys.executable, "-m", "pytest", str(SCENES), "-c",
                            str(ROOT / "pyproject.toml"), "--rootdir", str(ROOT), "-o", "addopts=",
                            "--import-mode=importlib", "-p", "conftest", "-p", "no:cacheprovider", "-q"],
                           cwd=ROOT, env=env)


if __name__ == "__main__":
    sys.exit(main())
