"""Writes what the skill market offers, data/market/skills.json, from the choice in chosen.json:

    python tools/skillmarket/choose.py

chosen.json names each skill by repository, folder and the commit it was read at, with its licence, group and words in
the interface's languages, and the MCP servers it brings as build.py found them (`servers`). Here its files are listed
and fetched at that commit, hashed and scanned as the app does before an install; its licence file must be the licence
named; and the app must accept the entry. A skill offered before and no longer chosen moves to `kept`, which the app
reads only for a person who has it installed.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from build import SCRIPT, Net, licence_entry, licence_of  # noqa: E402

from mibo.connectors import mcp_market  # noqa: E402
from mibo.skills import market  # noqa: E402

OUT = HERE.parents[1] / "data" / "market" / "skills.json"
API, RAW = "https://api.github.com/repos", "https://raw.githubusercontent.com"
# What the app needs of a skill it no longer offers: to name it, check it and update it.
KEPT = ("id", "name", "title", "about", "publisher", "source", "licence", "needs", "fit", "hash", "files", "scan", "updated")


def files_of(net: Net, one: dict, tree: list[dict]) -> dict[str, bytes]:
    """The skill's files at its commit, by their path inside its folder: those `files` names, else all."""
    inside = f"{one['path']}/" if one["path"] else ""
    names = one.get("files") or [row["path"][len(inside):] for row in tree
                                 if row["type"] == "blob" and row["path"].startswith(inside)]
    return {name: net.read(f"{RAW}/{one['repo']}/{one['commit']}/{quote(inside + name)}") for name in names}


def entry_of(net: Net, one: dict, tree: list[dict], stars: int, read: str) -> dict:
    repo, commit, path = one["repo"], one["commit"], one["path"]
    files = files_of(net, one, tree)
    licence = net.read(f"{RAW}/{repo}/{commit}/{quote(one['licence_file'])}").decode("utf-8")
    if licence_of(licence) != one["licence"]:
        raise SystemExit(f"{one['id']}: {one['licence_file']} is not {one['licence']}")
    changed = json.loads(net.read(f"{API}/{repo}/commits?per_page=1&sha={commit}&path={quote(path)}"))
    kinds = {SCRIPT[suffix] for file in files if (suffix := PurePosixPath(file).suffix.lower()) in SCRIPT}
    entry = {
        "id": one["id"], "name": one["id"].split("/")[1], "title": one["title"], "about": one["about"],
        "publisher": one["publisher"],
        "source": {"repo": repo, "path": path, "commit": commit,
                   "url": f"https://github.com/{repo}/tree/{commit}/{path}".rstrip("/")},
        "licence": licence_entry({"spdx": one["licence"], "file": one["licence_file"]}, repo, commit),
        "category": one["category"], "sub": "", "tags": one["tags"],
        "needs": {"scripts": bool(kinds), "runtimes": sorted(kinds), "tools": one["tools"]},
        "fit": "ready", "fit_note": "", "servers": one.get("servers", []),
        "popularity": {"stars": stars, "installs": None, "as_of": read},
        "hash": market.folder_hash(files), "files": {p: hashlib.sha256(files[p]).hexdigest() for p in sorted(files)},
        "scan": market.offline_scan(files), "updated": changed[0]["commit"]["committer"]["date"][:10]}
    if market.entry(entry) is None or market.can_install(market.entry(entry), False):
        raise SystemExit(f"{one['id']}: the app would not offer it")
    if len(mcp_market.brought(market.entry(entry))) != len(entry["servers"]):
        raise SystemExit(f"{one['id']}: the app would not read every MCP server it brings")
    return entry


def package_of(pack: dict, skills: dict[str, dict]) -> dict:
    source = skills[pack["skills"][0]]["source"]
    return {**{key: pack[key] for key in ("id", "name", "title", "about", "publisher", "skills", "held")},
            "source": {"repo": source["repo"], "path": pack["path"], "commit": source["commit"], "manifest": pack["manifest"],
                       "url": f"https://github.com/{source['repo']}/tree/{source['commit']}/{pack['path']}"}}


def kept_of(before: dict, chosen: set[str]) -> list[dict]:
    """The skills offered until now, or kept already, that are not chosen."""
    return [{key: one[key] for key in KEPT} for one in [*before["skills"], *before.get("kept", [])] if one["id"] not in chosen]


def main() -> None:
    chosen = json.loads((HERE / "chosen.json").read_text(encoding="utf-8"))
    before = json.loads(OUT.read_text(encoding="utf-8"))
    net, seen, skills = Net(HERE, chosen["read"], offline=False), {}, {}
    for one in chosen["skills"]:
        place = (one["repo"], one["commit"])
        if place not in seen:
            seen[place] = (json.loads(net.read(f"{API}/{place[0]}/git/trees/{place[1]}?recursive=1"))["tree"],
                           json.loads(net.read(f"{API}/{place[0]}"))["stargazers_count"])
        skills[one["id"]] = entry_of(net, one, *seen[place], chosen["read"])
        print(one["id"], len(skills[one["id"]]["files"]), "files,", skills[one["id"]]["scan"]["risk"], flush=True)
    catalog = {"version": market.VERSION, "built_at": chosen["read"], "sources": [], "skills": list(skills.values()),
               "packages": [package_of(pack, skills) for pack in chosen["packages"]], "kept": kept_of(before, set(skills))}
    OUT.write_text(json.dumps(catalog, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(skills)} offered, {len(catalog['kept'])} kept")


if __name__ == "__main__":
    main()
