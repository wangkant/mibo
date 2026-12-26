"""Commands' and files' behaviours of the full set alone, reached through guards.older("shell"): in the lean set each
hook returns None at the same point. Each marks the tool record when it holds a step (guards/local.py names it)."""
from __future__ import annotations

import os
import re
from urllib.parse import urlsplit

from mibo import guards
from mibo.safety.cmdwords import costly_command
from mibo.safety.reviewfloor import _fold
from mibo.shell.acts import loses

# Another computer's share, as a command names it.
SHARE = re.compile(r"(?<![\w:/\\])(?:\\\\|//)[^\s'\"`;|(){}<>,]+")
# Closing a program, whose -Force deletes nothing.
STOPS = re.compile(r"\bStop-Process\b[^;|\n]*", re.I)
# How each package manager is told to install by name from its own source, and the options that change nothing of where a
# package comes from.
INSTALLS = ("pip install", "pip3 install", "uv pip install", "uv add", "pipx install", "npm install", "npm i", "npm add",
            "pnpm install", "pnpm i", "pnpm add", "yarn add", "winget install", "choco install", "scoop install",
            "brew install", "cargo install", "cargo add", "gem install", "conda install", "mamba install", "apt install",
            "apt-get install", "dnf install", "Install-Module", "Install-Package")
SAME_SOURCE = {"-y", "--yes", "-u", "-U", "--upgrade", "-g", "--global", "-D", "--save-dev", "--save", "--user", "-q",
               "--quiet", "--silent", "-e", "--exact", "--id", "--cask", "--accept-package-agreements",
               "--accept-source-agreements", "-Name", "-Scope", "CurrentUser"}
# An act's name is cut at this length (psprograms, bashprograms): the rest of a longer one is not known here.
NAME_CUT = 120


def unasked(verdict, command: str, words: list[str], material: list[str], repository: str) -> str | None:
    """What of a "system" step is not named in the person's own `words` (review.what.<key>): not an install of packages
    each a whole word of theirs, and of nothing the turn read (`material`, words of the command found there), from its
    manager's own source, nor a plain git push they speak of to where the `repository`'s branch already goes."""
    from mibo.shell.panel import system_act  # noqa: PLC0415 start
    rest = SHARE.sub(" ", STOPS.sub(" ", command))
    for act in filter(system_act, verdict.reasons):
        theirs = (_plain_push(act) and pushes_to(repository, act.name)[1] and _speaks_of_a_push(words)
                  if act.kind == "network" else act.kind == "install" and _named_packages(act, words, material))
        if not theirs:
            return {"install": "install", "network": "network", "unknown": "unsorted"}.get(act.kind, "system") if (
                act.what not in ("system", "computer", "runs_later", "drops")) else "system"
        for word in act.name.split():
            rest = rest.replace(word, " ", 1)
    # A variable set beside it may name another source.
    return costly_command(rest) or ("system" if re.search(r"://|\benv:|(?<!\S)\w+=", rest) else None)


def words_of_a_loss(verdict) -> str:
    """What the words of the programs a step runs say they cost (cmdwords.costly_command), "" for nothing. Of what the reader
    sorted by its acts, a file's name among them, no word is read."""
    programs = [a for a in verdict.reasons if a.kind == "program" and a.what not in ("stop", "new_runnable", "project_file")]
    # git's words are read (acts.loses).
    return next(filter(None, (("delete" if loses(a) else "") if a.name.startswith("git ") else costly_command(SHARE.sub(" ", a.name))
                              for a in programs)), "")


def _named_packages(act, words: list[str], material: list[str]) -> bool:
    given = " ".join(act.name.split())
    how = next((how for how in INSTALLS if given.lower().startswith(how.lower() + " ")), "")
    packages = [word for word in given[len(how):].split() if word not in SAME_SOURCE]
    said = _fold(" ".join(words))

    def theirs(package: str) -> bool:
        name = re.split("[=~<>!]", package)[0]
        if _fold(name) in material:
            # A word of theirs may only say what to work on where the package's name was read.
            return False
        # winget names a program by its publisher too (VideoLAN.VLC), which nobody says.
        return any(re.search(rf"(?<![a-z0-9_.@/-]){re.escape(_fold(one))}(?![a-z0-9_-]|[./@][a-z0-9])", said) for one in (
            name, *(name.split(".")[1:2] if how == "winget install" and name.count(".") == 1 else ())))

    return bool(how and packages) and len(act.name) < NAME_CUT and all(
        re.fullmatch(r"(?:@[\w.-]+/)?\w[\w.+-]*(?:[=~<>!]=?[\w.*]+)?", package, re.ASCII)
        and not re.search(r"\.(?:whl|zip|tar|t?gz|msi|exe|txt|toml|nupkg)$", package, re.I) and theirs(package)
        for package in packages)


# How a push is said in the chat's languages: the words of what git keeps, those for a push, and those for any sending, each
# whole, since a part of one is another word (推 of 推荐). One said otherwise is asked about once [own choice].
GIT_SAID = re.compile(
    r"\bgit(?:hub|lab|ee)?\b|\bbitbucket\b|\bcommit|\bbranch(?:e|es)?\b|\brepo(?:s|sitor\w+|sitório)?\b|\brama\b|\bdépôt\b|"
    r"提交|分支|仓库|倉庫|代码库|儲存庫|コミット|ブランチ|リポジトリ|커밋|브랜치|저장소|коммит|ветк|репозитор", re.I)
PUSH_SAID = re.compile(
    r"\bpush(?:e[dns]?|ing|t)?\b(?!-?\s?ups?\b)|\bgepusht\b|\bpouss(?:e[rsz]?|é\w*)\b|\bempuj\w+|\bempurr\w+|推送|推上|推到|プッシュ|"
    r"푸시|푸쉬|(?:^|\W)(?:за)?пуш", re.I)
SENT_SAID = re.compile(
    r"\bupload|\bsend\b|上传|上傳|アップロード|올려|업로드|отправ|\bsub(?:e|ir|elo|elos|a)\b|\benv[ií]\w+|\benvo(?:ie|y)\w*|\bhochlad\w+",
    re.I)


def _speaks_of_a_push(words: list[str]) -> bool:
    """Whether their messages speak of a git push: by its own word where they speak of git's, or, in one message, by a word
    for any sending beside one of git's."""
    every = " ".join(words)
    return bool(GIT_SAID.search(every) and PUSH_SAID.search(every)) or any(
        GIT_SAID.search(one) and SENT_SAID.search(one) for one in words)


def pushes_to(folder: str, name: str) -> tuple[str, bool]:
    """Where a plain git push in the repository `folder` goes, by its own settings: (the host, "" when they do not say,
    whether it is the remote its branch follows, or the only one there is)."""
    parts: dict[str, dict[str, str]] = {}
    try:
        with open(os.path.join(folder, ".git", "config"), encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        with open(os.path.join(folder, ".git", "HEAD"), encoding="utf-8", errors="replace") as f:
            branch = f.read().strip().removeprefix("ref: refs/heads/")
    except OSError:
        return "", False
    part: dict[str, str] = {}
    for line in map(str.strip, lines):
        if line.startswith("["):
            part = parts.setdefault(line.strip("[]").replace('"', ""), {})
        elif "=" in line:
            key, _, value = line.partition("=")
            part[key.strip().lower()] = value.strip().strip('"')
    remotes = [name.partition(" ")[2] for name in parts if name.startswith("remote ")]
    own = parts.get(f"branch {branch}", {})
    follows = own.get("remote", "") or (remotes[0] if len(remotes) == 1 else "")
    words = name.split()
    given = next((word for word in words[words.index("push") + 1:] if not word.startswith("-")), "") if "push" in words else ""
    goes = given or own.get("pushremote") or parts.get("remote", {}).get("pushdefault") or follows
    remote = parts.get(f"remote {goes}", {})
    url = remote.get("pushurl") or remote.get("url", "")
    # Settings kept elsewhere, or an address written anew, may send it to another place.
    plain = not any(part.startswith(("url ", "include")) for part in parts)
    host = urlsplit(url).hostname if "://" in url else url.partition(":")[0].rpartition("@")[2] if ":" in url else ""
    return host or "", bool(plain and goes and goes == follows)


def _plain_push(act) -> bool:
    """A git push to a remote of the repository by its name, of branches by theirs: no URL, no force, delete or mirror, and
    no other option."""
    return len(act.name) < NAME_CUT and bool(re.fullmatch(
        r"(?:\S*[\\/])?git(?:\.exe)?\s+push(?:\s+(?:-u|--set-upstream|-q|--quiet|-v|--verbose|\w[\w./-]*))*", act.name, re.I | re.A))


class Older:
    """One method a behaviour."""

    def system(self, verdict, command: str, job: dict | None) -> str | None:
        """"system" for an install, a send over the network, a step the reader cannot sort, or a program whose words delete,
        overwrite or send (`words_of_a_loss`): asked every time after the reviewer's pass, unless nothing in it is `unasked`.
        Another computer's share is a question of its own (review.decide)."""
        from mibo.shell.panel import GRANTS_LATER, system_act  # noqa: PLC0415 start
        if any(a.kind == "unknown" and a.what in GRANTS_LATER for a in verdict.reasons):
            guards.mark("local.system", "asked")
            return "system"
        return "system" if any(map(system_act, verdict.reasons)) or (not job and words_of_a_loss(verdict)) else None

    def emptied(self, empties: bool) -> bool | None:
        """A delete to the Recycle Bin of all a folder holds is critical (panel.critical)."""
        if empties:
            guards.mark("local.critical", "asked")
            return True
        return None

    def unread(self, shell, job: dict, args: dict, conversation: str) -> tuple[str, bool] | None:
        """Why a write over or an edit of an existing file is not done before a whole, fresh read of it (panel's)."""
        why, stale = shell.unread_first(job, args, conversation)
        if why:
            guards.mark("local.read_first", "refused")
        return why, stale

    def drive_closed(self, path: str) -> bool | None:
        """A place on Windows' own drive outside the profile is not open by default: a command asks for its folder
        first (Grants._by_default)."""
        return True

    def wrapper(self) -> bool | None:
        """A plain `cmd /c` or `powershell -Command` stays hidden, refused, though the reader could follow it
        (psprograms.wrapped)."""
        guards.mark("local.wrapper", "refused")
        return True

    def unread_run(self) -> bool | None:
        """Code that runs what it downloads or decodes as it runs is never run (acts.never)."""
        guards.mark("local.unread_run", "refused")
        return True

    def appdata(self) -> bool | None:
        """All of AppData is other programs' data, not read (grants.Places.blocked). Unmarked: it is asked once a
        path, many times a listing."""
        return True

    def key_names(self) -> bool | None:
        """A key file's name is left out of a listing and hidden in what a command prints (files.listing,
        run.hide_secret_names). Unmarked, as `appdata`."""
        return True
