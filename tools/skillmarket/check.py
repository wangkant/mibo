"""Checks the skills build.py found, <cache>/skills.json, against themselves and their sources:

    python tools/skillmarket/check.py --cache <the build's cache folder> [--sample 2]

Offline, every entry: the fixed shape, one entry per skill (ids, folders and hashes unique), sources only on public
https git hosts at a full commit, a licence marked installable only when it was read from a file or field and is
an open one (or none was stated), a licence read from the repository's root file the same as GitHub's detection the
build recorded, and no third-party text beyond the skill's name (the written titles and
sentences share no long run of words with the skill's own description). Every package: the fixed shape, two or more
listed skills from its own repository and commit, each in one package only, exactly the listed skills its plugin
holds as the build read it, and texts held to the same rules against the plugin's own description. Online, a sample
per repository: the source page opens at its commit, and the installer's own fetch (file by file, mirrors included)
brings the folder whole.
"""
from __future__ import annotations

import argparse
import asyncio
import difflib
import json
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from build import AGENT, kind_of, market  # noqa: E402
from copy_check import RULES  # noqa: E402
from places import layout  # noqa: E402

HOSTS = ("https://github.com/", "https://gitlab.com/", "https://codeberg.org/", "https://gitee.com/")
SHAPE = {"id", "name", "title", "about", "publisher", "source", "licence", "category", "sub", "tags", "needs", "fit",
         "fit_note", "servers", "popularity", "hash", "files", "scan", "updated"}
PACKAGE_SHAPE = {"id", "name", "title", "about", "publisher", "source", "skills", "held"}
PACKAGE_SOURCE = {"repo", "path", "commit", "manifest", "url"}
# Written text may share no longer run than this with the publisher's own description.
LONGEST_RUN = 60
PLACES = layout()


def problems_offline(catalog: dict, cache: Path) -> list[str]:
    out = []
    facts, detected = {}, {}
    for data in json.loads((cache / "facts.json").read_text(encoding="utf-8")):
        detected[(data["repo"], data["commit"])] = data["licence"]
        for s in data["skills"]:
            facts[(data["repo"], data["commit"], s["path"])] = s
    seen = defaultdict(set)
    for e in catalog["skills"]:
        sid = e.get("id", "?")
        if set(e) != SHAPE:
            out.append(f"{sid}: keys {sorted(set(e) ^ SHAPE)}")
            continue
        src = e["source"]
        for key, value in (("id", sid), ("folder", (src["repo"], src["path"])), ("hash", e["hash"])):
            if value in seen[key]:
                out.append(f"{sid}: duplicate {key}")
            seen[key].add(value)
        if not src["url"].startswith(HOSTS) or not re.fullmatch(r"[0-9a-f]{40}", src["commit"]) \
                or not re.fullmatch(r"[\w.-]+/[\w.-]+", src["repo"]) or ".." in src["path"]:
            out.append(f"{sid}: source not a public git host at a full commit")
        if e["category"] not in PLACES or e["sub"] not in (PLACES[e["category"]] or [""]):
            out.append(f"{sid}: place {e['category']}/{e['sub']}")
        if market.listed_hash(e["files"]) != e["hash"]:
            out.append(f"{sid}: file hashes do not make up the folder hash")
        if e["fit"] not in ("ready", "partial", "no") or (e["fit"] != "ready") != bool(e["fit_note"]):
            out.append(f"{sid}: fit")
        if e["scan"]["risk"] not in ("none", "low", "high"):
            out.append(f"{sid}: risk")
        out.extend(f"{sid}: missing {lang} text" for lang in ("zh", "en") if not e["title"][lang] or not e["about"][lang])
        out.extend(f"{sid}: spoken Chinese in {text!r}"
                   for text in (e["title"]["zh"], e["about"]["zh"], e["fit_note"], e["licence"]["note"])
                   if spoken(text))
        fact = facts.get((src["repo"], src["commit"], src["path"]))
        if not fact:
            out.append(f"{sid}: no build record at its commit")
            continue
        if fact["hash"] != e["hash"]:
            out.append(f"{sid}: hash differs from the build record")
        lic = e["licence"]
        read = fact["licence"]
        if lic["spdx"] != read["spdx"] and not (lic["spdx"] == "CUSTOM" and kind_of(read["spdx"]) == "custom"):
            out.append(f"{sid}: licence {lic['spdx']} is not the {read['spdx']} read")
        if lic["installable"] and not ((kind_of(read["spdx"]) in ("open", "share_alike") and read.get("file"))
                                       or read["spdx"] == "NONE"):
            out.append(f"{sid}: installable licence that was not read")
        github = detected[(src["repo"], src["commit"])]
        if github and read.get("file") == github["path"] and github["spdx"] != "NOASSERTION" \
                and read["spdx"] != github["spdx"]:
            out.append(f"{sid}: licence {read['spdx']} is not GitHub's {github['spdx']} for {github['path']}")
        # Third-party text: nothing written may share a long run with the skill's own description.
        out.extend(f"{sid}: about repeats {run} characters of the description"
                   for run in _runs(fact["description"], e))
    return out + problems_packages(catalog, cache)


def spoken(text: str) -> bool:
    """Whether a text holds one of the spoken forms tools/copy_check.py finds in interface text; the catalog's Chinese
    is interface text too."""
    return any(rule.search(text or "") for rule in RULES)


def _runs(desc: str, e: dict) -> list[int]:
    """The runs over LONGEST_RUN characters a written title or sentence shares with the publisher's description."""
    desc = desc.lower()
    out = []
    for text in (e["about"]["en"], e["title"]["en"]):
        m = difflib.SequenceMatcher(None, desc, text.lower(), autojunk=False)
        run = m.find_longest_match(0, len(desc), 0, len(text))
        if run.size > LONGEST_RUN:
            out.append(run.size)
    return out


def problems_packages(catalog: dict, cache: Path) -> list[str]:
    out = []
    plugins = {}
    for data in json.loads((cache / "facts.json").read_text(encoding="utf-8")):
        for p in data.get("plugins", []):
            plugins[(data["repo"], data["commit"], p["name"])] = p
    skills = {e["id"]: e for e in catalog["skills"]}
    by_folder = {(e["source"]["repo"], e["source"]["path"]): e["id"] for e in catalog["skills"]}
    packed: dict[str, str] = {}
    ids = set(skills)
    for p in catalog.get("packages", []):
        pid = p.get("id", "?")
        if set(p) != PACKAGE_SHAPE or set(p["source"]) != PACKAGE_SOURCE:
            out.append(f"{pid}: package keys {sorted(set(p) ^ PACKAGE_SHAPE)}")
            continue
        src = p["source"]
        if pid in ids:
            out.append(f"{pid}: package id taken")
        ids.add(pid)
        if not src["url"].startswith(HOSTS) or not re.fullmatch(r"[0-9a-f]{40}", src["commit"]) \
                or not re.fullmatch(r"[\w.-]+/[\w.-]+", src["repo"]) or ".." in src["path"].split("/"):
            out.append(f"{pid}: source not a public git host at a full commit")
        if len(p["skills"]) < 2:
            out.append(f"{pid}: fewer than two skills")
        for sid in p["skills"]:
            one = skills.get(sid)
            if not one or (one["source"]["repo"], one["source"]["commit"]) != (src["repo"], src["commit"]):
                out.append(f"{pid}: {sid} is not a listed skill of its repository at its commit")
            if sid in packed:
                out.append(f"{pid}: {sid} is also in {packed[sid]}")
            packed[sid] = pid
        out.extend(f"{pid}: missing {lang} text" for lang in ("zh", "en") if not p["title"][lang] or not p["about"][lang])
        out.extend(f"{pid}: spoken Chinese in {text!r}" for text in (p["title"]["zh"], p["about"]["zh"])
                   if spoken(text))
        plugin = plugins.get((src["repo"], src["commit"], p["name"]))
        if not plugin or plugin["root"] != src["path"]:
            out.append(f"{pid}: no plugin of that name at that folder in the build record")
            continue
        if p["held"] != len(plugin["skills"]):
            out.append(f"{pid}: held {p['held']}, the plugin holds {len(plugin['skills'])}")
        out.extend(f"{pid}: {sid} is not in the plugin" for sid in p["skills"]
                   if sid in skills and skills[sid]["source"]["path"] not in plugin["skills"])
        out.extend(f"{pid}: about repeats {run} characters of the plugin's description"
                   for run in _runs(plugin["description"], p))
    # Two or more listed skills of one plugin are never left outside a package.
    for (repo, _commit, name), plugin in plugins.items():
        loose = [f for f in plugin["skills"] if (repo, f) in by_folder and by_folder[(repo, f)] not in packed]
        if len(loose) >= 2:
            out.append(f"{repo}/{name}: {len(loose)} listed skills of the plugin outside any package")
    return out


def check_online(catalog: dict, per_repo: int) -> tuple[int, list[str]]:
    by_repo = defaultdict(list)
    for e in sorted(catalog["skills"], key=lambda e: e["hash"]):
        by_repo[(e["source"]["repo"], e["source"]["commit"])].append(e)
    checked, out = 0, []
    home = Path(tempfile.mkdtemp(prefix="skillmarket-check-"))
    for (repo, _commit), entries in sorted(by_repo.items()):
        sample = entries[:per_repo]
        for e in sample:
            # The installer's own path: each file from the first host that answers, checked against the entry.
            try:
                asyncio.run(market.fetch(home, market.entry(e)))
            except ValueError as err:
                out.append(f"{e['id']}: not fetched whole ({err})")
            try:
                page = urllib.request.urlopen(urllib.request.Request(e["source"]["url"], headers={
                    "User-Agent": AGENT}), timeout=60)
                if page.status != 200:
                    out.append(f"{e['id']}: source page {page.status}")
            except urllib.error.HTTPError as err:
                out.append(f"{e['id']}: source page {err.code}")
            checked += 1
            time.sleep(1)
        print(f"  {repo}: {len(sample)} checked", flush=True)
    return checked, out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--sample", type=int, default=2, help="entries fetched fresh per repository; 0 skips the network")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    catalog = json.loads((args.cache / "skills.json").read_text(encoding="utf-8"))
    skills = catalog["skills"]
    print(f"{len(skills)} entries from {len({e['source']['repo'] for e in skills})} repositories")
    for key in ("fit", "category"):
        print(f"  {key}:", dict(Counter(e[key] for e in skills).most_common()))
    print("  licence:", dict(Counter(e["licence"]["spdx"] for e in skills).most_common()))
    print("  installable:", dict(Counter(e["licence"]["installable"] for e in skills)))
    print("  risk:", dict(Counter(e["scan"]["risk"] for e in skills).most_common()))
    packages = catalog.get("packages", [])
    print(f"  packages: {len(packages)}, holding {sum(len(p['skills']) for p in packages)} skills")
    out = problems_offline(catalog, args.cache.resolve())
    if args.sample:
        checked, more = check_online(catalog, args.sample)
        print(f"  fetched fresh and hashed: {checked}")
        out += more
    for line in out:
        print("PROBLEM", line)
    print(f"{len(out)} problems")
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main())
