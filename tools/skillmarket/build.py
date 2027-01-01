"""Finds public skills to choose the market's from, and writes them to <folder>/skills.json:

    python tools/skillmarket/build.py --cache <folder>

What the market offers is chosen by reading them (chosen.json, choose.py). It walks the public repositories in
sources.json, finds every skill (a folder holding SKILL.md), and records facts about it: its front matter, the licence
that governs it, the files beside it, the commit it was read at and the last commit that touched it, its popularity
where a public count exists, a category, what it needs, how well it fits Mibo, and what a safety scan of its files
found. Skills their publisher ships as one plugin are grouped into a package. The catalog points at skills; no skill's
text or files are written into it, only the title and one sentence about each skill and package, written for the
catalog (texts.json beside this file). Every download is kept under --cache, so a second run asks the network only for
what changed; --offline rebuilds from the cache alone.

Each repository costs one `git ls-remote`, one archive at its commit (codeload.github.com, not the rate-limited
API), one blobless clone for folder dates (deleted after), one GitHub API call for its licence (kept by commit) and
one for stars, one skills.sh page for install counts, and its plugin manifests from raw.githubusercontent.com at the
commit.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from packaging.licenses import InvalidLicenseExpression, canonicalize_license_expression

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import servers  # noqa: E402
from places import place  # noqa: E402
from plugins import MARKETPLACE, json_object, manifest_paths, plugins_of  # noqa: E402

from mibo.skills import market  # noqa: E402
from mibo.skills.store import (  # noqa: E402
    MAX_MEMBER,
    MAX_MEMBERS,
    MAX_UNPACKED,
    NAME,
    SKILL_FILE,
    _front,
    _member_path,
)

HERE = Path(__file__).resolve().parent
AGENT = "skill-catalog-builder (+https://github.com/wangkant/mibo)"
# Folders that hold a project's tests or examples, never skills offered to people.
NOT_SKILLS = re.compile(r"(^|/)(node_modules|tests?|__tests__|fixtures|snapshots|testdata|evals?|\.git)(/|$)")
OPENAI_YAML = "agents/openai.yaml"
TEXT = {".md", ".txt", ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".sh", ".bash", ".zsh", ".ps1",
        ".psm1", ".bat", ".cmd", ".rb", ".pl", ".php", ".go", ".json", ".yaml", ".yml", ".toml", ".html", ".htm",
        ".css", ".xml", ".csv", ".ini", ".cfg", ".sql", ".r", ".lua", ".swift", ".kt", ".java", ".rs", ".mdx", ""}
SCRIPT = {".py": "python", ".js": "node", ".mjs": "node", ".cjs": "node", ".ts": "node", ".tsx": "node",
          ".sh": "bash", ".bash": "bash", ".zsh": "bash", ".ps1": "powershell", ".psm1": "powershell",
          ".bat": "cmd", ".cmd": "cmd", ".rb": "ruby", ".pl": "perl", ".php": "php", ".go": "go", ".r": "r",
          ".lua": "lua", ".swift": "swift", ".java": "java", ".kt": "kotlin", ".rs": "rust"}


def log(*parts) -> None:
    print(*parts, flush=True)


# ---------------------------------------------------------------- the network, cached

class Limited(Exception):
    """GitHub's API refused for its hourly limit."""


class Net:
    def __init__(self, cache: Path, today: str, offline: bool):
        self.cache, self.today, self.offline = cache, today, offline
        self.api_left = 60

    def _path(self, kind: str, key: str) -> Path:
        safe = re.sub(r"[^\w.@-]+", "_", key)[:120]
        return self.cache / kind / safe

    def get(self, url: str, kind: str, key: str, daily: bool = True, headers: dict | None = None) -> bytes | None:
        """The body at url, from the cache when fetched today (or ever, when not daily); None on 404."""
        path = self._path(kind, key + (f"@{self.today}" if daily else ""))
        if path.exists():
            data = path.read_bytes()
            return None if data == b"\0404" else data
        if self.offline:
            older = sorted(path.parent.glob(re.sub(r"@\d{4}-\d\d-\d\d$", "", path.name) + "@*")) if daily else []
            return older[-1].read_bytes() if older else None
        try:
            data = self.read(url, headers)
        except Limited:
            log("  GitHub API limit reached; stars left empty for", url)
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\0404" if data is None else data)
        return data

    def read(self, url: str, headers: dict | None = None) -> bytes | None:
        """The body at url from the network; None on 404, Limited when GitHub's API limit is reached."""
        req = urllib.request.Request(url, headers={"User-Agent": AGENT, **(headers or {})})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    data = r.read()
                    if "api.github.com" in url:
                        self.api_left = int(r.headers.get("X-RateLimit-Remaining", self.api_left))
                break
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    data = None
                    break
                if e.code in (403, 429) and "api.github.com" in url:
                    raise Limited(url) from e
                if attempt == 2:
                    raise
            except (urllib.error.URLError, TimeoutError):
                if attempt == 2:
                    raise
            time.sleep(3 * (attempt + 1))
        time.sleep(0.5)
        return data

    def download(self, url: str, dest: Path) -> None:
        req = urllib.request.Request(url, headers={"User-Agent": AGENT})
        dest.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=600) as r, open(dest, "wb") as out:
                    shutil.copyfileobj(r, out, 1 << 20)
                return
            except (urllib.error.URLError, TimeoutError):
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))


def git(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", check=True, timeout=1800).stdout


def head_commit(net: Net, repo: str) -> str:
    path = net._path("heads", f"{repo}@{net.today}")
    if path.exists() or net.offline:
        found = path if path.exists() else max(path.parent.glob(path.name.split("@")[0] + "@*"))
        return found.read_text().strip()
    sha = git("ls-remote", f"https://github.com/{repo}", "HEAD").split()[0]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(sha)
    return sha


# ---------------------------------------------------------------- licences

class LicenceMismatch(SystemExit):
    """GitHub's detection and the archive read disagree; the build stops rather than guess."""


def repo_licence(net: Net, repo: str, commit: str) -> dict | None:
    """GitHub's own detection (Licensee) of the repository's licence file on its default branch, the branch whose
    head `commit` is: {"path", "spdx", "sha"} ("NOASSERTION" when a file was found but not recognised), or None when
    GitHub detects no licence file. Kept in the cache by commit."""
    kept = net.cache / "licences" / f"{repo.replace('/', '__')}@{commit}.json"
    if kept.exists():
        return json.loads(kept.read_text(encoding="utf-8"))
    if net.offline:
        raise SystemExit(f"{repo}: GitHub's licence detection at {commit[:10]} is not in the cache; build online once")
    try:
        data = net.read(f"https://api.github.com/repos/{repo}/license", {"Accept": "application/vnd.github+json"})
    except Limited:
        raise SystemExit("GitHub's API limit was reached while reading licences; run again after it resets "
                         "(what was read is kept)") from None
    found = None
    if data is not None:
        answer = json.loads(data)
        found = {"path": answer["path"], "spdx": answer["license"]["spdx_id"], "sha": answer["sha"]}
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(json.dumps(found), encoding="utf-8")
    return found


def blob_sha(data: bytes) -> str:
    """Git's object id of a file's bytes, the `sha` GitHub reports for the licence file."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def stated_spdx(text: str) -> str:
    """The SPDX expression a text states in SPDX's own form (an SPDX-License-Identifier line, or the whole text being
    one expression), canonical by the SPDX list `packaging` carries; "" when it states none."""
    m = re.search(r"SPDX-License-Identifier:\s*(.+)", text)
    said = m.group(1) if m else " ".join(text.split())
    # A tag inside a comment ends before the comment's closing mark.
    said = re.sub(r"\s*(\*/|-->)\s*$", "", said.strip())
    if not said or len(said) > 200:
        return ""
    try:
        return canonicalize_license_expression(said)
    except InvalidLicenseExpression:
        return ""


def _has(text: str, *phrases: str) -> bool:
    flat = " ".join(text.split()).lower()
    return all(" ".join(p.split()).lower() in flat for p in phrases)


def licence_of(text: str) -> str:
    """The SPDX identifier a licence text is: the one it states in SPDX's form, else read from the public licences'
    own wording; CUSTOM when it is none of them. Used for a skill's own folder, a folder between it and the root, and
    its front matter; the repository's root licence is GitHub's detection (repo_licence)."""
    stated = stated_spdx(text)
    if stated:
        return stated
    t = text
    if _has(t, "permission is hereby granted, free of charge"):
        return "MIT" if _has(t, "shall be included in all copies") else "MIT-0"
    if _has(t, "apache license") and _has(t, "version 2.0"):
        return "Apache-2.0"
    if _has(t, "redistribution and use in source and binary forms"):
        return "BSD-3-Clause" if _has(t, "neither the name") else "BSD-2-Clause"
    if _has(t, "permission to use, copy, modify, and/or distribute this software for any purpose"):
        return "ISC" if _has(t, "provided that the above copyright notice") else "0BSD"
    if _has(t, "this is free and unencumbered software released into the public domain"):
        return "Unlicense"
    if _has(t, "gnu affero general public license"):
        return "AGPL-3.0"
    if _has(t, "gnu lesser general public license"):
        return "LGPL-3.0" if _has(t, "version 3") else "LGPL-2.1"
    if _has(t, "gnu general public license"):
        return "GPL-3.0" if _has(t, "version 3") else "GPL-2.0"
    if _has(t, "mozilla public license") and _has(t, "2.0"):
        return "MPL-2.0"
    if _has(t, "boost software license"):
        return "BSL-1.0"
    if _has(t, "cc0 1.0") or _has(t, "creative commons zero"):
        return "CC0-1.0"
    if _has(t, "noncommercial") or _has(t, "non-commercial") or re.search(r"\bBY[- ]NC\b", t, re.I):
        return "CC-BY-NC-4.0" if re.search(r"creative commons|\bCC[- ]BY", t, re.I) else "CUSTOM"
    if _has(t, "attribution-sharealike 4.0") or _has(t, "cc by-sa 4.0") or _has(t, "cc-by-sa-4.0"):
        return "CC-BY-SA-4.0"
    if _has(t, "attribution 4.0 international") or _has(t, "cc by 4.0") or _has(t, "cc-by-4.0"):
        return "CC-BY-4.0"
    # A short file or field that only names its licence.
    short = " ".join(t.split())
    if len(short) < 400:
        for spdx, pattern in (("MIT", r"\bMIT\b"), ("Apache-2.0", r"\bApache[- ]?(License,? )?(Version )?2(\.0)?\b"),
                              ("BSD-3-Clause", r"\bBSD[- ]3"), ("CC-BY-4.0", r"\bCC[- ]BY[- ]4"),
                              ("CC0-1.0", r"\bCC0\b"), ("ISC", r"^ISC\b")):
            if re.search(pattern, short, re.I) and not re.search(r"propriet|all rights reserved", short, re.I):
                return spdx
    return "CUSTOM"


# SPDX identifiers, both the current ones and the deprecated short forms GitHub still reports (GPL-3.0).
OPEN = {"MIT", "MIT-0", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "0BSD", "Unlicense", "CC0-1.0",
        "CC-BY-4.0", "BSL-1.0", "Zlib"}
SHARE_ALIKE = {"CC-BY-SA-4.0", "MPL-2.0"} | {f"{base}{end}" for base in ("GPL-2.0", "GPL-3.0", "AGPL-3.0", "LGPL-2.1",
                                                                           "LGPL-3.0")
                                                for end in ("", "-only", "-or-later", "+")}
LICENCE_FILE = re.compile(r"^(licen[cs]e|copying|unlicense)(\.(md|txt|rst))?$", re.I)


def kind_of(spdx: str) -> str:
    """"open", "share_alike", "non_commercial", "none" or "custom" for an SPDX expression. [own choice] Every licence
    an expression names must allow it, whichever operator joins them; an exception after WITH only adds permission."""
    if spdx == "NONE":
        return "none"
    words = re.split(r"[()\s]+", spdx)
    ids = [w for n, w in enumerate(words) if w and w not in ("AND", "OR", "WITH") and (n == 0 or words[n - 1] != "WITH")]
    if ids and all(i in OPEN for i in ids):
        return "open"
    if ids and all(i in OPEN | SHARE_ALIKE for i in ids):
        return "share_alike"
    return "non_commercial" if any(i.startswith("CC-BY-NC") for i in ids) else "custom"


def _same(stated: str, detected: str) -> bool:
    # Licensee reports one identifier per licence text, so "-only" and "-or-later" are the same text to it.
    def bare(s: str) -> str:
        return re.sub(r"(-only|-or-later|\+)$", "", s)
    return bare(stated) == bare(detected)


def root_licence(text: str, detected: dict) -> str:
    """The repository's root licence: GitHub's detection, or, when GitHub found the file but recognised no licence in
    it, the expression the file states in SPDX's form, else CUSTOM. [own choice] A file that states a licence other
    than the one GitHub detects stops the build."""
    stated = stated_spdx(text)
    if detected["spdx"] == "NOASSERTION":
        return stated or "CUSTOM"
    if stated and not _same(stated, detected["spdx"]):
        raise LicenceMismatch(f"{detected['path']} states {stated}; GitHub detects {detected['spdx']}")
    return detected["spdx"]


def governing_licence(names: set[PurePosixPath], read, root: PurePosixPath, front: dict,
                      detected: dict | None) -> dict:
    """The licence that governs a skill: a licence file in its own folder, else its front matter's license field,
    else the nearest licence file above it, else none. read(path) gives a file; `detected` is repo_licence's answer,
    whose file is the root's licence file."""
    repo_file = PurePosixPath(detected["path"]) if detected else None

    def nearest(start: PurePosixPath, stop_at_own: bool):
        folder = start
        while True:
            if repo_file and repo_file.parent == folder:
                return repo_file
            for p in sorted(names):
                if p.parent == folder and LICENCE_FILE.match(p.name):
                    return p
            if stop_at_own or not folder.parts:
                return None
            folder = folder.parent

    def spdx_in(path: PurePosixPath) -> str:
        return root_licence(read(path), detected) if path == repo_file else licence_of(read(path))

    field = front.get("license")
    field = " ".join(field.split()) if isinstance(field, str) else ""
    own = nearest(root, True)
    if own:
        return {"spdx": spdx_in(own), "file": str(own)}
    if field and re.search(r"propriet", field, re.I):
        return {"spdx": "CUSTOM", "file": "SKILL.md", "field": field}
    named = licence_of(field) if field and (stated_spdx(field) or not re.search(
        r"licen[cs]e\.(txt|md)|see |terms", field, re.I)) else ""
    above = nearest(root.parent, False) if root.parts else None
    governs = spdx_in(above) if above else ""
    # A field and a file above that disagree on whether it is open: the narrower one governs. A field that names
    # no licence ("Unknown", a link) is not a disagreement.
    if kind_of(named) == "non_commercial" or (named == "CUSTOM" and re.search(r"commercial|\bNC\b", field, re.I)):
        return {"spdx": named, "file": "SKILL.md", "field": field}
    if named and named != "CUSTOM" and above and kind_of(governs) in ("non_commercial", "custom"):
        return {"spdx": governs, "file": str(above)}
    if named and named != "CUSTOM":
        return {"spdx": named, "file": "SKILL.md", "field": field}
    if above:
        return {"spdx": governs, "file": str(above)}
    return {"spdx": "NONE", "file": ""}


SHARE_ALIKE_NOTE = "An open licence allowing use and redistribution; changed copies must keep the same licence."


def licence_entry(found: dict, repo: str, commit: str) -> dict:
    """The catalog's licence fact. A note only says what the page's own words do not: the page states, in the
    reader's language, that no licence was stated or that a licence keeps a skill from being installed."""
    spdx = found["spdx"]
    file = found.get("file") or ""
    url = f"https://github.com/{repo}/blob/{commit}/{file}" if file and file != "SKILL.md" else \
        f"https://github.com/{repo}/tree/{commit}"
    kind = kind_of(spdx)
    return {"spdx": spdx if kind != "custom" else "CUSTOM", "url": url,
            "installable": kind in ("open", "share_alike", "none"),
            "note": SHARE_ALIKE_NOTE if kind == "share_alike" else ""}


# ---------------------------------------------------------------- reading one repository

def walk_repo(net: Net, src: dict, commit: str, work: Path) -> dict:
    """Every skill in the repository at commit, with its facts. The cache keeps only the skills' folders and the
    licence files above them, so a change to these rules never needs the network again."""
    repo = src["repo"]
    detected = repo_licence(net, repo, commit)
    kept = net.cache / "skills" / f"{repo.replace('/', '__')}@{commit}.zip"
    if not kept.exists():
        keep_skills(net, src, commit, work, kept, detected["path"] if detected else "")
    zf = zipfile.ZipFile(kept)
    infos = {PurePosixPath(i.filename): i for i in zf.infolist() if not i.is_dir()}
    names = set(infos)
    check_detection(repo, commit, detected, {p: zf.read(i) for p, i in infos.items() if not p.parent.parts}, kept)
    latest = servers.latest_from(lambda url: net.get(url, "latest", url))
    left_out = [PurePosixPath(x.strip("/")) for x in src.get("exclude", [])]
    roots = [PurePosixPath(r) for r in json.loads(zf.comment.decode("utf-8"))["roots"]]
    roots = [r for r in roots if not any(_under(r, x) for x in left_out)]
    skills = []
    for root in roots:
        members = {p: infos[p] for p in sorted(names) if _under(p, root)}
        files = {str(p.relative_to(root)): zf.read(i) for p, i in members.items()
                 if not stat.S_ISLNK(i.external_attr >> 16)}
        unusable = []
        if any(not _member_path(i)[1] for i in members.values()):
            unusable.append("archive_member_refused")
        if len(members) > MAX_MEMBERS or sum(i.file_size for i in members.values()) > MAX_UNPACKED \
                or any(i.file_size > MAX_MEMBER for i in members.values()):
            unusable.append("too_large")
        raw = files.get(SKILL_FILE, b"")
        try:
            front, body = _front(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            front, body = {}, ""
            unusable.append(str(e) if isinstance(e, ValueError) else "not_text")
        name = front.get("name").strip() if isinstance(front.get("name"), str) else ""
        description = " ".join(front["description"].split()) if isinstance(front.get("description"), str) else ""
        if not name or len(name) > 64 or not NAME.match(name):
            unusable.append("bad_name")
        if not description:
            unusable.append("no_description")
        if not body:
            unusable.append("no_body")
        texts, scripts = {}, set()
        for path, data in files.items():
            suffix = PurePosixPath(path).suffix.lower()
            if suffix in SCRIPT or data[:2] == b"#!":
                scripts.add(path)
            if suffix in TEXT and len(data) <= 2_000_000:
                texts[path] = data.decode("utf-8", "replace")
        licence = governing_licence(names, lambda p: zf.read(infos[p]).decode("utf-8", "replace"), root, front,
                                    detected)
        skills.append({
            "path": str(root) if root.parts else "",
            "name": name, "description": description[:1024],
            "hash": market.folder_hash(files),
            "files": {p: hashlib.sha256(d).hexdigest() for p, d in sorted(files.items())},
            "body_hash": hashlib.sha256(" ".join(body.split()).encode()).hexdigest(),
            "scripts": sorted(scripts),
            "runtimes": sorted({SCRIPT.get(PurePosixPath(p).suffix.lower(), "") for p in scripts} - {""}),
            "signals": signals(name, description, body, texts),
            "licence": licence,
            # The market's own scan, the one it runs again on what arrives before installing.
            "scan": market.offline_scan(files),
            "unusable": unusable,
            # Codex's agents/openai.yaml; a plugin's servers are added in plugin_servers.
            "servers": servers.from_openai_yaml(repo, texts[OPENAI_YAML], latest) if OPENAI_YAML in texts else [],
        })
    zf.close()
    dates = folder_dates(net, repo, commit, [s["path"] for s in skills], work)
    for s in skills:
        s["updated"] = dates.get(s["path"], "")
    return {"repo": repo, "commit": commit, "licence": detected, "skills": skills}


def check_detection(repo: str, commit: str, detected: dict | None, at_root: dict[PurePosixPath, bytes],
                    kept: Path) -> None:
    """GitHub's detection reads the default branch; it is taken for `commit` only when the licence file it read is
    the archive's, byte for byte, and when the archive holds no licence file GitHub did not detect."""
    if detected is None:
        loose = sorted(str(p) for p in at_root if LICENCE_FILE.match(p.name))
        if loose:
            raise LicenceMismatch(f"{repo}: GitHub detects no licence file, but the archive at {commit[:10]} holds "
                                  f"{', '.join(loose)}")
        return
    path = PurePosixPath(detected["path"])
    if path not in at_root:
        raise LicenceMismatch(f"{repo}: the kept archive lacks {path}, the licence file GitHub detects; delete {kept} "
                              f"and run again")
    if blob_sha(at_root[path]) != detected["sha"]:
        raise LicenceMismatch(f"{repo}: {path} on the default branch differs from the one at {commit[:10]}")


def keep_skills(net: Net, src: dict, commit: str, work: Path, kept: Path, licence_path: str) -> None:
    """Downloads the repository's archive at commit and keeps, in a small zip, the skill folders found in it, the
    licence files above them and `licence_path`, the root licence file GitHub detects under whatever name."""
    repo = src["repo"]
    archive = work / f"{repo.replace('/', '__')}.zip"
    log("  archive", repo, commit[:10])
    net.download(f"https://codeload.github.com/{repo}/zip/{commit}", archive)
    with zipfile.ZipFile(archive) as zf:
        comment = zf.comment.decode("ascii", "ignore")
        if comment and comment != commit:
            raise SystemExit(f"{repo}: archive is at {comment}, not {commit}")
        infos: dict[PurePosixPath, zipfile.ZipInfo] = {}
        for info in zf.infolist():
            if not info.is_dir():
                infos[PurePosixPath(*PurePosixPath(info.filename.replace("\\", "/")).parts[1:])] = info
        prefixes = [PurePosixPath(p.strip("/")) for p in src.get("paths", [])]
        holders = sorted({p.parent for p in infos if p.name == SKILL_FILE}, key=lambda p: (len(p.parts), str(p)))
        roots: list[PurePosixPath] = []
        for r in holders:
            if NOT_SKILLS.search(str(r)) or (prefixes and not any(_under(r, x) for x in prefixes)):
                continue
            if not any(_under(r, c) for c in roots):
                roots.append(r)
        above = {r.parents[i] for r in roots for i in range(len(r.parts))} | {PurePosixPath()}
        wanted = [p for p in infos if any(_under(p, r) for r in roots)
                  or (p.parent in above and LICENCE_FILE.match(p.name)) or str(p) == licence_path]
        kept.parent.mkdir(parents=True, exist_ok=True)
        part = kept.with_suffix(".part")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as out:
            for p in wanted:
                info = infos[p]
                copy = zipfile.ZipInfo(str(p), info.date_time)
                copy.external_attr = info.external_attr
                out.writestr(copy, zf.read(info), zipfile.ZIP_DEFLATED)
            out.comment = json.dumps({"repo": repo, "commit": commit, "roots": [str(r) for r in roots]}).encode()
    part.replace(kept)
    archive.unlink()


def _under(path: PurePosixPath, root: PurePosixPath) -> bool:
    return not root.parts or path.parts[:len(root.parts)] == root.parts


def folder_dates(net: Net, repo: str, commit: str, paths: list[str], work: Path) -> dict:
    """The date of the last commit touching each folder, from a blobless clone that is removed afterwards."""
    kept = net.cache / "dates" / f"{repo.replace('/', '__')}@{commit}.json"
    if kept.exists():
        return json.loads(kept.read_text(encoding="utf-8"))
    if not paths:
        return {}
    # A short name: Windows refuses paths past 260 characters, and git's pack files are long.
    clone = work / ("c" + hashlib.sha256(repo.encode()).hexdigest()[:8])
    if clone.exists():
        shutil.rmtree(clone, onerror=_force)
    log("  history", repo)
    try:
        git("clone", "--bare", "--filter=blob:none", "--single-branch", "--quiet", f"https://github.com/{repo}",
            str(clone))
        # One pass over the history, newest first: a folder's date is that of the first commit touching it.
        spec = paths if sum(len(p) + 3 for p in paths) < 20000 and all(paths) else []
        history = git("log", "--format=%x00%cs", "--name-only", "--no-renames", commit, "--", *spec, cwd=clone)
        out, left = {}, {p: (p + "/" if p else "") for p in paths}
        for chunk in history.split("\0")[1:]:
            lines = chunk.strip("\n").split("\n")
            for name in lines[1:]:
                for p, prefix in list(left.items()):
                    if name.startswith(prefix):
                        out[p] = lines[0]
                        del left[p]
            if not left:
                break
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(json.dumps(out), encoding="utf-8")
        return out
    except subprocess.CalledProcessError as e:
        log("  history failed for", repo, e.stderr[-300:])
        return {}
    finally:
        shutil.rmtree(clone, onerror=_force)


def _force(func, path, _):
    Path(path).chmod(stat.S_IWRITE)
    func(path)


# ---------------------------------------------------------------- what a skill needs and how it fits

TOOL_SIGNS = {
    "web_search": r"\bweb ?search\b|\bsearch the web\b|\bWebSearch\b|搜索网页|联网搜索",
    "web_fetch": r"\bWebFetch\b|\bfetch (the )?(url|page|web ?page)\b|抓取网页",
    "browser": r"\bbrowser\b|\bplaywright\b|\bpuppeteer\b|\bchrome\b|\bCDP\b|浏览器",
    "shell": r"\bBash\b|\bterminal\b|\bcommand line\b|\bshell command|命令行|终端",
    "mcp": r"\bMCP\b|\bmcp__|model context protocol",
    "subagents": r"\bsub-?agents?\b|\bTask tool\b|子代理",
    "gh": r"`gh |\bgh (pr|issue|api|repo)\b",
    "git": r"`git |\bgit (commit|diff|log|status|checkout|branch|worktree)\b",
    "node": r"\bnpx\b|\bnpm (install|run|i)\b|\bnode \S+\.m?js\b|\bpnpm\b|\bbun\b",
    "python": r"\bpython3? \S+\.py\b|\bpip install\b|\buv (run|pip)\b|\buvx\b",
    "ffmpeg": r"\bffmpeg\b",
    "pandoc": r"\bpandoc\b",
    "libreoffice": r"\blibreoffice\b|\bsoffice\b",
    "docker": r"\bdocker\b",
    "image_generation": r"\b(image generation|generate (an )?images?|nano.?banana|gpt-image|dall-?e|imagen|seedream|"
                        r"midjourney|flux)\b|生图|生成图片",
    "api_key": r"\b[A-Z][A-Z0-9_]{2,}_(API_KEY|TOKEN|SECRET)\b|\bAPI key\b|API ?密钥",
}
TOOL_C = {k: re.compile(v, re.I if k not in ("shell", "api_key") else 0) for k, v in TOOL_SIGNS.items()}
CODING = re.compile(r"\b(codebase|pull requests?|PRs?\b|commits?\b|refactor\w*|unit tests?|TDD|test-driven|lint\w*|"
                    r"type ?script|react|next\.js|frontend|backend|api routes?|deploy\w*|repository|repo\b|"
                    r"debug\w*|stack trace|component|monorepo|ci\b|build errors?|migrations?|kubernetes|terraform|"
                    r"sdk|framework|compiler|code review|source code|implement\w*|programming|developer)", re.I)
HOST_ONLY = re.compile(r"\b(claude code|codex( cli)?|cursor|gemini cli|github copilot|claude\.ai|slash commands?|"
                       r"CLAUDE\.md|AGENTS\.md|sub-?agents?|/plugin)\b", re.I)


def signals(name: str, description: str, body: str, texts: dict[str, str]) -> dict:
    """What a skill relies on (from all its prose) and what it is for (from its name and description)."""
    blob = body + "\n" + "\n".join(v for k, v in texts.items() if k.endswith(".md"))[:200_000]
    purpose = name.replace("-", " ") + " " + description
    per = max(1.0, len(body) / 3000)
    return {
        "tools": sorted(k for k, rule in TOOL_C.items() if rule.search(blob)),
        "coding": len(CODING.findall(purpose)),
        "coding_body": round(len(CODING.findall(body)) / per, 1),
        "host": len(HOST_ONLY.findall(purpose)),
        "host_body": len(HOST_ONLY.findall(body)),
    }


# Written for the entries the market leaves out (fit other than "ready"); the page shows no listed entry's.
FIT_NOTES = {
    "product": "Made for {product}; it needs that product's account or environment.",
    "cli": "Needs the {product} command-line tool installed and set up.",
    "coding": "A coding agent's workflow; of limited use in Mibo.",
    "host": "Relies on another agent host's features (plugins, subagents or slash commands); Mibo can use only part "
            "of it.",
    "mcp": "Needs an MCP server; until Mibo is connected to it, only the written guidance applies.",
    "api_key": "Needs an API key for a third-party service.",
    "image_generation": "Needs an image generation service, which Mibo does not provide.",
    "subagents": "Relies on subagents working in parallel; Mibo does part of it in sequence.",
    "runtime": "Its scripts need {runtimes} installed.",
}


def fit_of(s: dict, product: str, cli: str) -> tuple[str, str]:
    sig, tools = s["signals"], set(s["signals"]["tools"])
    if product:
        return "no", FIT_NOTES["product"].format(product=product)
    if cli:
        return "partial", FIT_NOTES["cli"].format(product=cli)
    if sig["coding"] >= 2 or (sig["coding"] >= 1 and sig["coding_body"] >= 12):
        return "no", FIT_NOTES["coding"]
    if sig["host"] >= 2:
        return "no", FIT_NOTES["host"]
    # A skill that brings its MCP server (servers.py) has it once installed.
    for need in ("mcp", "subagents", "image_generation", "api_key"):
        if need in tools and not (need == "mcp" and s["servers"]):
            return "partial", FIT_NOTES[need]
    if sig["host"] or sig["host_body"] >= 4:
        return "partial", FIT_NOTES["host"]
    odd = [r for r in s["runtimes"] if r not in ("python", "bash", "powershell", "cmd")]
    if odd:
        return "partial", FIT_NOTES["runtime"].format(runtimes=", ".join(
            {"node": "Node.js"}.get(r, r.capitalize()) for r in odd))
    if sig["coding"] or sig["coding_body"] >= 12:
        return "partial", FIT_NOTES["coding"]
    return "ready", ""


def offered(entry: dict) -> bool:
    """Whether the market lists a skill: one that works whole in Mibo (fit "ready"), that its licence lets be
    installed, and that the scan does not rate high. A skill that needs another product's account, an MCP server,
    an API key, a command-line tool or another agent host's features was listed with a note and was most of the
    catalog; installed, it did part of what it said."""
    return entry["fit"] == "ready" and entry["licence"]["installable"] and entry["scan"]["risk"] != "high"


# ---------------------------------------------------------------- packages

def manifests(net: Net, repo: str, commit: str) -> dict[str, dict | None]:
    """The plugin manifests Claude Code reads in the repository at `commit`, by path (plugins.py): the marketplace
    file at its root and the plugin.json files it leads to, each from the host's raw address at the commit, kept in
    the cache by commit; offline, only what the cache holds."""
    kept = net.cache / "manifests" / f"{repo.replace('/', '__')}@{commit}.json"
    if kept.exists():
        return json.loads(kept.read_text(encoding="utf-8"))
    if net.offline:
        return {}

    def read(path: str) -> dict | None:
        return json_object(net.read(f"https://raw.githubusercontent.com/{repo}/{commit}/{quote(path)}"))

    found = {MARKETPLACE: read(MARKETPLACE)}
    found.update((path, read(path)) for path in manifest_paths(found[MARKETPLACE], repo, commit))
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
    return found


def mcp_files(net: Net, repo: str, commit: str, paths: list[str]) -> dict[str, dict | None]:
    """The plugins' MCP configuration files at `commit`, by path, from the host's raw address, kept in the cache by
    commit; offline, only what the cache holds."""
    kept = net.cache / "mcp" / f"{repo.replace('/', '__')}@{commit}.json"
    found = json.loads(kept.read_text(encoding="utf-8")) if kept.exists() else {}
    missing = [p for p in paths if p not in found]
    if missing and not net.offline:
        found.update((p, json_object(net.read(f"https://raw.githubusercontent.com/{repo}/{commit}/{quote(p)}")))
                     for p in missing)
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
    return found


def plugin_servers(net: Net, result: dict) -> None:
    """Each plugin's MCP servers given to every skill it loads, as Claude Code installs a plugin's skills and servers
    together (plugins.py)."""
    repo, commit = result["repo"], result["commit"]
    latest = servers.latest_from(lambda url: net.get(url, "latest", url))
    files = mcp_files(net, repo, commit, sorted({p for one in result["plugins"] for p in one["mcp"]["paths"]}))
    by_path = {s["path"]: s for s in result["skills"]}
    for one in result["plugins"]:
        found = servers.from_configs(repo, one["mcp"]["inline"], latest) + [
            s for p in one["mcp"]["paths"] for s in servers.from_configs(repo, files.get(p), latest)]
        for folder in one["skills"]:
            have = by_path[folder]["servers"]
            have += [s for s in found if s["server"]["name"] not in {h["server"]["name"] for h in have}]
            del have[servers.MOST:]


def packages_of(walked: list[tuple], entries: list[dict], texts: dict, pending: dict) -> list[dict]:
    """The catalog's packages: each plugin that names two or more listed skills, with those skills in its order.
    [own choice] A skill named by two such plugins belongs to the one that names fewer skills (the narrower
    grouping), the first of equals in the manifest's order. Texts are written per plugin description, as for skills;
    a missing one is added to `pending`."""
    by_folder = {(e["source"]["repo"], e["source"]["path"]): e for e in entries}
    taken_ids = {e["id"] for e in entries}
    offers = []
    for src, result, *_ in walked:
        for p in result["plugins"]:
            members = [by_folder[(src["repo"], f)] for f in p["skills"] if (src["repo"], f) in by_folder]
            if len(members) >= 2:
                offers.append((len(p["skills"]), len(offers), src, result, p, members))
    claimed, out = set(), []
    for _, _, src, result, p, members in sorted(offers, key=lambda o: o[:2]):
        members = [m for m in members if m["id"] not in claimed]
        if len(members) < 2:
            continue
        claimed.update(m["id"] for m in members)
        repo, commit = src["repo"], result["commit"]
        pid = f"{repo.split('/')[0].lower()}/{p['name']}"
        if pid in taken_ids:
            pid = f"{pid}-plugin"
        taken_ids.add(pid)
        text = texts.get(f"package:{pid}") or {}
        digest = hashlib.sha256((p["description"] or p["name"]).encode("utf-8")).hexdigest()[:16]
        if text.get("desc") != digest:
            pending[f"package:{pid}"] = {"name": p["name"], "description": p["description"][:400], "repo": repo,
                                         "skills": [m["name"] for m in members], "desc": digest}
            text = {}
        root = p["root"]
        out.append({
            "id": pid,
            "name": p["name"],
            "title": {"zh": text.get("title_zh", ""), "en": text.get("title_en") or humanize(p["name"])},
            "about": {"zh": text.get("about_zh", ""), "en": text.get("about_en", "")},
            "publisher": src["publisher"],
            "source": {"repo": repo, "path": root, "commit": commit, "manifest": p["manifest"],
                       "url": f"https://github.com/{repo}/tree/{commit}/{root}".rstrip("/")},
            "skills": [m["id"] for m in members],
            # How many skills the publisher's plugin holds; the package lists those the market lists.
            "held": len(p["skills"]),
        })
    rank = {e["id"]: n for n, e in enumerate(entries)}
    return sorted(out, key=lambda p: (min(rank[s] for s in p["skills"]), p["id"]))


# ---------------------------------------------------------------- popularity

def stars_of(net: Net, repo: str, seed: dict) -> int | None:
    if repo.lower() in seed:
        return seed[repo.lower()]
    data = net.get(f"https://api.github.com/repos/{repo}", "api", f"repo-{repo}",
                   headers={"Accept": "application/vnd.github+json"})
    if not data:
        return None
    return json.loads(data).get("stargazers_count")


def installs_of(net: Net, repo: str) -> dict[str, int]:
    """Per-skill install counts from the repository's public page on skills.sh, rounded as the page shows them."""
    data = net.get(f"https://www.skills.sh/{repo.lower()}", "skillssh", repo.lower())
    if not data:
        return {}
    page = data.decode("utf-8", "replace")
    out = {}
    for slug, count in re.findall(r'href="/' + re.escape(repo.lower()) + r'/([\w.:-]+)"[^>]*>.*?'
                                  r'font-mono[^>]*>([\d.,]+[KMB]?)</span>', page, re.I | re.S):
        if slug not in out:
            out[slug] = _count(count)
    return out


def _count(text: str) -> int:
    mult = {"K": 1e3, "M": 1e6, "B": 1e9}.get(text[-1:].upper(), 1)
    return round(float(text.rstrip("KMBkmb").replace(",", "")) * mult)


# ---------------------------------------------------------------- assembling

def humanize(name: str) -> str:
    small = {"pdf": "PDF", "docx": "DOCX", "pptx": "PPTX", "xlsx": "XLSX", "ui": "UI", "ux": "UX", "api": "API",
             "mcp": "MCP", "seo": "SEO", "ai": "AI", "cli": "CLI", "csv": "CSV", "sql": "SQL", "pr": "PR",
             "gif": "GIF", "svg": "SVG", "llm": "LLM", "okr": "OKR", "html": "HTML", "css": "CSS", "tdd": "TDD",
             "xhs": "XHS", "ppt": "PPT", "aws": "AWS", "gcp": "GCP", "sdk": "SDK", "url": "URL", "3d": "3D"}
    words = [small.get(w, w) for w in name.split("-")]
    text = " ".join(words)
    return text[:1].upper() + text[1:]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cache", required=True, type=Path, help="folder for downloads and per-repository results")
    ap.add_argument("--offline", action="store_true", help="use only what the cache holds")
    ap.add_argument("--only", default="", help="comma-separated repositories to walk (for trying a change)")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    cache = args.cache.resolve()
    # Offline nothing newer than the cache is read, so the build is of the day its heads were resolved.
    days = sorted(p.name.rsplit("@", 1)[1] for p in (cache / "heads").glob("*@*")) if args.offline else []
    today = days[-1] if days else dt.date.today().isoformat()
    net = Net(cache, today, args.offline)
    work = cache / "work"
    work.mkdir(parents=True, exist_ok=True)
    config = json.loads((HERE / "sources.json").read_text(encoding="utf-8"))
    texts = json.loads((HERE / "texts.json").read_text(encoding="utf-8")) if (HERE / "texts.json").exists() else {}
    seed = {}
    for f in (cache / "stars-seed").glob("*.json") if (cache / "stars-seed").exists() else []:
        for item in json.loads(f.read_text(encoding="utf-8")).get("items", []):
            seed[item["full_name"].lower()] = item["stargazers_count"]
    only = {r.strip().lower() for r in args.only.split(",") if r.strip()}
    walked, sources, failed = [], [], []
    for src in config["repos"]:
        repo = src["repo"]
        if only and repo.lower() not in only:
            continue
        if src.get("skip"):
            log(repo, "left out:", src["skip"])
            continue
        log(repo)
        try:
            commit = head_commit(net, repo)
            result = walk_repo(net, src, commit, work)
            result["plugins"] = plugins_of(manifests(net, repo, commit), repo, commit,
                                           [s["path"] for s in result["skills"]])
            plugin_servers(net, result)
        except (subprocess.CalledProcessError, urllib.error.URLError, OSError, zipfile.BadZipFile) as e:
            log("  FAILED", repo, repr(e)[:200])
            failed.append(repo)
            continue
        stars = stars_of(net, repo, seed)
        installs = installs_of(net, repo)
        walked.append((src, result, stars, installs))
        sources.append({"id": repo, "name": f"{src['publisher']} · {repo.split('/')[1]}",
                        "url": f"https://github.com/{repo}", "note": {
                            "official": "Published by the maker of the product or model.",
                            "community": "A widely used community collection.",
                            "zh": "A Chinese-language collection."}[src["kind"]]})
    sources = [{"id": d["id"], "name": d["name"], "url": d["url"], "note": d["note"]}
               for d in config.get("directories", [])] + sources

    entries, seen_hash, seen_body, seen_desc, ids = [], {}, {}, {}, set()
    dropped = {"unusable": [], "duplicate": [], "removed": [], "reviewed": [], "reread": [], "unfit": []}
    # Skills or whole repositories their publishers asked to have left out ("owner/repo" or "owner/repo/path").
    removed = set(config.get("removed", []))
    # Skills a reading of their text left out (README, "The reading"). One that changed since is still left out,
    # and listed to be read again.
    reviewed = json.loads((HERE / "reviewed.json").read_text(encoding="utf-8"))["left_out"]
    pending = {}
    for src, result, stars, installs in walked:
        repo, commit = src["repo"], result["commit"]
        owner = repo.split("/")[0].lower()
        for s in result["skills"]:
            where = f"{repo}/{s['path']}"
            if repo in removed or where in removed:
                dropped["removed"].append(where)
                continue
            if s["unusable"]:
                dropped["unusable"].append(f"{where}: {','.join(s['unusable'])}")
                continue
            twin = seen_hash.get(s["hash"]) or seen_body.get(s["body_hash"]) or \
                seen_desc.get((s["name"], s["description"]))
            if twin:
                dropped["duplicate"].append(f"{where} = {twin}")
                continue
            sid = f"{owner}/{s['name']}"
            if sid in ids:
                parent = PurePosixPath(s["path"]).parent.parent.name or repo.split("/")[1]
                sid = f"{owner}/{parent.lower()}-{s['name']}"
            n = 2
            while sid in ids:
                sid, n = f"{owner}/{s['name']}-{n}", n + 1
            ids.add(sid)
            seen_hash[s["hash"]] = seen_body[s["body_hash"]] = seen_desc[(s["name"], s["description"])] = sid
            read = reviewed.get(where)
            if read:
                dropped["reviewed"].append(f"{where}: {read['rule']}")
                if read["hash"] != s["hash"]:
                    dropped["reread"].append(where)
                continue
            text = texts.get(sid)
            # Texts are written once per description, kept by a digest of it so none of its words are stored here; a
            # changed description asks for them again. The reading's category is one of them: no word list files a
            # skill in any language.
            digest = hashlib.sha256(s["description"].encode("utf-8")).hexdigest()[:16]
            if not text or text.get("desc") != digest or not text.get("category"):
                pending[sid] = {"name": s["name"], "description": s["description"][:400], "repo": repo,
                                "desc": digest}
                text = {}
            fit, fit_note = fit_of(s, src.get("product", ""), src.get("cli", ""))
            if text.get("fit"):
                # A reading of the skill corrects the rule: "ready", or "<fit>:<note>" with product=<name>.
                fit, _, why = text["fit"].partition(":")
                key, _, product = why.partition("=")
                fit_note = FIT_NOTES[key].format(product=product, runtimes="") if fit != "ready" else ""
            path = s["path"]
            entry = {
                "id": sid,
                "name": s["name"],
                "title": {"zh": text.get("title_zh", ""), "en": text.get("title_en") or humanize(s["name"])},
                "about": {"zh": text.get("about_zh", ""), "en": text.get("about_en", "")},
                "publisher": src["publisher"],
                "source": {"repo": repo, "path": path, "commit": commit,
                           "url": f"https://github.com/{repo}/tree/{commit}/{path}".rstrip("/")},
                "licence": licence_entry(s["licence"], repo, commit),
                "category": "",
                "sub": "",
                "tags": sorted(set(text.get("tags", []))),
                "needs": {"scripts": bool(s["scripts"]), "runtimes": s["runtimes"],
                          "tools": [t for t in s["signals"]["tools"] if t not in ("python", "node")]},
                "fit": fit,
                "fit_note": fit_note,
                # The MCP servers it brings, offered when it is installed (mibo/connectors/mcp_market.carried).
                "servers": s["servers"],
                "popularity": {"stars": stars, "installs": installs.get(s["name"]), "as_of": today},
                "hash": s["hash"],
                # Each file's sha256: the app fetches them one by one from any mirror and checks each.
                "files": s["files"],
                "scan": s["scan"],
                "updated": s["updated"],
            }
            entry["category"], entry["sub"] = place(entry, text.get("category", ""), text.get("place", ""))
            if not offered(entry):
                dropped["unfit"].append(f"{where}: {fit}, {entry['scan']['risk']}")
                continue
            entries.append(entry)
    entries.sort(key=lambda e: (-(e["popularity"]["installs"] or 0), -(e["popularity"]["stars"] or 0), e["id"]))
    # Grouped after the rule and the reading, so a package holds only listed skills.
    packages = packages_of(walked, entries, texts, pending)
    (cache / "pending_texts.json").write_text(json.dumps(pending, ensure_ascii=False, indent=1), encoding="utf-8")
    (cache / "dropped.json").write_text(json.dumps(dropped, ensure_ascii=False, indent=1), encoding="utf-8")
    (cache / "draft.json").write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
    # What was read from each repository, for check.py.
    (cache / "facts.json").write_text(json.dumps([r for _, r, _, _ in walked], ensure_ascii=False), encoding="utf-8")
    if dropped["reread"]:
        log("changed since they were read and left out, to be read again:", ", ".join(dropped["reread"]))
    log(f"\n{len(entries)} entries in {len(packages)} packages and alone, {len(dropped['duplicate'])} duplicates and "
        f"{len(dropped['unusable'])} unreadable skills left out, {len(pending)} without written texts, "
        f"failed: {failed or 'none'}")
    if pending:
        log("texts missing: see", cache / "pending_texts.json", "- the catalog is not written until every entry has them")
        return 2
    # A repository is named as a source only while a skill from it is listed.
    listed = {e["source"]["repo"] for e in entries} | {d["id"] for d in config.get("directories", [])}
    sources = [s for s in sources if s["id"] in listed]
    # `packages` is a key of its own: an app that does not know it reads the skills as before.
    catalog = {"version": market.VERSION, "built_at": today, "sources": sources, "skills": entries,
               "packages": packages}
    (cache / "skills.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=1) + "\n", encoding="utf-8",
                                       newline="\n")
    log("wrote", cache / "skills.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
