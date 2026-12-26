"""Check a release tag against pyproject.toml and print its page: the file for each system, then its CHANGELOG section.

    python tools/release_notes.py v1.0.0 --out notes.md --news news.txt

Exits non-zero, saying why, when the tag and the version disagree, the
CHANGELOG has no `## [X.Y.Z]` section for it, or the line the app shows after an
update is still the last release's, so nothing gets published. `--news` takes that
line in every language, as SHA256SUMS.txt carries it, for the copies that are yet to
update.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from mibo import updates

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/wangkant/mibo"


def downloads(version: str) -> str:
    """What stands over the notes, as GitHub draws a release's files under them: the file for each system, with the
    README's words on its first open, and the way for a copy that is installed."""
    def link(how: str) -> str:
        name = updates.asset(version, how)
        return f"[{name}]({updates.DOWNLOAD}/v{version}/{name})"
    return f"""### Download

- **Windows 10 or 11 (x64)**: {link("installer")}
  The installer is not code-signed: if SmartScreen stops it, choose **More info**, then **Run anyway**.
- **macOS (Apple silicon)**: {link("macos")}
  Drag `mibo.app` to Applications. The app is not notarized: on the first open, choose **Open Anyway** in System Settings › Privacy & Security.
- **Linux**: [run from source]({REPO}#run-from-source)

If Mibo is already installed, Settings › About offers this version. Your data is kept.

"""


def project_version(pyproject: str) -> str:
    match = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.MULTILINE)
    if not match:
        raise ValueError("pyproject.toml has no version")
    return match.group(1)


def changelog_section(changelog: str, version: str) -> str:
    """The body under `## [version]`, up to the next `## [` heading or the link list."""
    lines = changelog.splitlines()
    heading = re.compile(rf"^## \[{re.escape(version)}\](\s|$)")
    try:
        start = next(i for i, ln in enumerate(lines) if heading.match(ln))
    except StopIteration:
        raise ValueError(f"CHANGELOG.md has no '## [{version}]' section") from None
    body = []
    for line in lines[start + 1:]:
        if line.startswith("## [") or re.match(r"^\[[^\]]+\]:\s*https?://", line):
            break
        body.append(line)
    text = "\n".join(body).strip()
    if not text:
        raise ValueError(f"the CHANGELOG.md section for {version} is empty")
    return text + "\n"


def stale_news(now: dict, before: dict) -> list[str]:
    """The languages, of {language: its catalog}, whose line of what is new (chat.news) says what the release before
    said; an empty one says nothing and is never stale."""
    return [lang for lang, words in now.items()
            if words["chat"]["news"] and words["chat"]["news"] == before.get(lang, {}).get("chat", {}).get("news")]


def news_lines(now: dict) -> str:
    """What is new, a line a language, as comments that `sha256sum -c` passes over (mibo/updates.py _news)."""
    return "".join(f"# news {lang}: {words['chat']['news']}\n" for lang, words in now.items() if words["chat"]["news"])


def catalogs(tag: str = "") -> dict:
    """{language: its catalog} as they are here, or as the release `tag` had them."""
    found = {}
    for path in sorted((ROOT / "mibo" / "locales").glob("*.json")):
        name = path.relative_to(ROOT).as_posix()
        text = (subprocess.run(["git", "-C", str(ROOT), "show", f"{tag}:{name}"], capture_output=True, check=True,
                               encoding="utf-8").stdout if tag else path.read_text(encoding="utf-8"))
        found[path.stem] = json.loads(text)
    return found


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("tag", help="the release tag, e.g. v1.0.0")
    p.add_argument("--out", help="write the notes here instead of stdout")
    p.add_argument("--news", help="write what is new, a line a language, here")
    args = p.parse_args(argv)
    try:
        version = project_version((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        if args.tag != f"v{version}":
            raise ValueError(f"tag {args.tag} does not match pyproject.toml's version {version}")
        notes = downloads(version) + changelog_section((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), version)
        before = subprocess.run(["git", "-C", str(ROOT), "describe", "--tags", "--abbrev=0", f"{args.tag}^"],
                                capture_output=True, text=True, check=True).stdout.strip()
        now = catalogs()
        if stale := stale_news(now, catalogs(before)):
            raise ValueError(f"chat.news in {', '.join(stale)} still says what {before} brought: write what is new in "
                             f"{version}, or leave it empty")
    except ValueError as exc:
        print(f"release_notes: {exc}", file=sys.stderr)
        return 1
    if args.news:
        Path(args.news).write_text(news_lines(now), encoding="utf-8", newline="\n")
    if args.out:
        Path(args.out).write_text(notes, encoding="utf-8")
    else:
        sys.stdout.buffer.write(notes.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
