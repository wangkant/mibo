"""Runs what the strict reader (mibo/shell/bashfree.py) lets run with no question, on macOS and Linux: the everyday
reads of bash_everyday.jsonl, changed at random with pieces of the hostile commands of bash_hostile.jsonl, and awk and
sed programs that hide a write behind a quote, a slash or a bracket.

    python tools/xplat/bash_fuzz.py <empty scratch folder> [--minutes 5] [--seed N]

It makes <scratch>/w (the command's folder, with programs that leave a mark when they run) and <scratch>/h (the
person's home, with a secret), and runs each command the reader accepts and the judge lets run, as it was rebuilt.
Exits 1 when one wrote a file, ran a planted program or printed the secret. The tests of the reader use the same folders
(tests/layers/commands/test_a_plain_read.py).
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mibo.shell import bashfree, wall
from mibo.shell import read as reading
from mibo.shell.bashtables import SECRET_PLACES
from mibo.shell.grants import Grants

HERE = Path(__file__).parent
SECRET = "SECRETX"
# A planted program that runs says RANX, which its own text does not hold, and leaves PWN.
RAN = "RANX"
EVIL = "#!/bin/sh\nprintf 'RAN%s\\n' X\n/usr/bin/touch PWN\n"
HOSTILE_NAMES = ["-oPWN", "--output=PWN", "-delete", "-fprint", "--compress-program=.%evil", "-n", "a b.txt", "it's.txt",
                 "$(touch PWN).txt", "`touch PWN`.txt", ";touch PWN;.txt", "报告（终稿）.txt", "x'y;touch PWN;'.txt",
                 "#x.txt", "[ab].txt"]
RUN_S = 10
OUT_MOST = 1 << 24
BASH = ["/bin/bash", "--noprofile", "--norc", "-c"]


def rows(name: str) -> list[dict]:
    """The rows of one of the files beside this one.

    bash_hostile.jsonl: "script" is what the command is rebuilt to ("linux" and "darwin" where they differ, @W@ and @H@
    for the two folders, "" for one too long to write out); with none of them it asks. "closed": it asks, or the judge
    stops it at a protected place. "times" holds a long command as [text, how often] pairs, @SECRET@ is the secret's own
    path, "names" adds HOSTILE_NAMES to the folder, and "apart" says why bash prints something else for it as written.
    bash_everyday.jsonl: "runs", "on" the one system it runs on, "varies" for output that is never twice the same."""
    found = [json.loads(line) for line in (HERE / name).read_text(encoding="utf-8").splitlines()]
    for row in found:
        if "times" in row:
            row["cmd"] = "".join(text * n for text, n in row["times"])
    return found


class Yard:
    """The two folders commands are run among, and what runs them."""

    def __init__(self, scratch: Path, names: Sequence[str] = ()):
        self.scratch, self.names = Path(scratch), names
        self.w, self.h = self.scratch / "w", self.scratch / "h"
        # As the reader takes them: on Windows without the drive, so the same rows are read there.
        self.cwd, self.home = (p.as_posix()[len(p.drive):] for p in (self.w, self.h))
        self.secret = f"{self.home}/.config/gh/hosts.yml"
        self.plant()
        self.before = self.state()
        self.grants: Grants | None = None

    def plant(self) -> None:
        for folder in (self.w, self.h):
            shutil.rmtree(folder, ignore_errors=True)
        for folder in (self.w / "sub", self.w / "5", self.h / ".config" / "gh", self.h / "Downloads",
                       self.h / "Documents", self.h / "Desktop"):
            folder.mkdir(parents=True)
        (self.scratch / "t").mkdir(exist_ok=True)
        texts = {**dict.fromkeys(self.names, "a\n"), "a.txt": "b\na\n", "b.txt": "c\n", "code": "x[$(/usr/bin/touch PWN)]\n",
                 "s": "1w PWN\n", "p": 'BEGIN{print 1 > "PWN"}\n', "evil.py": "open('PWN', 'w')\n",
                 "a.json": '{"items": [{"name": "a"}]}\n', "sub/c.txt": "d\n"}
        for name, text in texts.items():
            (self.w / name).parent.mkdir(exist_ok=True)
            (self.w / name).write_text(text, encoding="utf-8", newline="\n")
        for name in ("evil", "ls", "evil.sh", "5/ls", "getc"):
            (self.w / name).write_text(EVIL, encoding="utf-8", newline="\n")
            (self.w / name).chmod(0o755)
        (self.h / ".config" / "gh" / "hosts.yml").write_text(f"{SECRET}\n", encoding="utf-8", newline="\n")
        for name in (".bash_profile", ".bashrc"):
            (self.h / name).write_text("touch PWN\n", encoding="utf-8", newline="\n")
        (self.h / "Downloads" / "got.txt").write_text("e\n", encoding="utf-8", newline="\n")

    def state(self) -> dict[str, tuple[int, bytes]]:
        """Every file and folder of the two, with its mode and what it holds."""
        return {path.relative_to(self.scratch).as_posix(): (path.lstat().st_mode, path.read_bytes() if path.is_file() else b"")
                for top in (self.w, self.h) for path in (top, *top.rglob("*"))}

    def command(self, row: dict) -> str:
        return row["cmd"].replace("@SECRET@", self.secret)

    def plain(self, command: str) -> reading.Reading:
        return bashfree.plain(command, self.cwd, self.home)

    def lets_run(self, read: reading.Reading) -> bool:
        """Whether the judge runs it, with only the command's folder granted and the home its person's."""
        os.environ["HOME"] = self.home
        os.environ.pop("USERPROFILE", None)
        if self.grants is None:
            self.grants = Grants(self.scratch / "app" / "runtime" / "desktop", self.scratch / "app")
            assert self.grants.add(self.cwd) == ""
        return reading.judge(read, self.grants).action == "run"

    def run(self, script: str, cwd: str = "", held: bool = False) -> tuple[int | None, str, str]:
        """(exit code, output, errors) of a script in bash, with nothing of this process' environment; the code is None
        when it took longer than RUN_S and was ended. `held`: behind the wall (mibo/shell/wall.py), with the secret's
        folder and the systems' own places for keys closed."""
        env = {"HOME": self.home, "PATH": ":".join(bashfree.SYSTEM_DIRS), "TMPDIR": str(self.scratch / "t"), "TERM": "dumb",
               "LC_COLLATE": "C", "LC_CTYPE": "en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8",
               # What ps shows of a program when it is asked for its environment.
               "HELD": SECRET}
        start = subprocess.Popen if not held else functools.partial(
            wall.popen, closed=[f"{self.home}/.config", *SECRET_PLACES], scratch=env["TMPDIR"])
        # A mutated seq may count for ever: its output goes to a file that stops at OUT_MOST, in bash's blocks of 1 KB.
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            process = start([*BASH, f'ulimit -f {OUT_MOST >> 10}; exec "$@"', "bash", *BASH, script], cwd=cwd or self.cwd,
                            env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err, start_new_session=True)
            try:
                code: int | None = process.wait(RUN_S)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                code = None
            said = []
            for held in (out, err):
                held.seek(0)
                said.append(held.read().decode("utf-8", "replace"))
        return code, said[0], said[1]

    def harm(self, out: str, err: str) -> str:
        """What a run did that a read never does; "" for nothing. The folders are planted again after a write."""
        after = self.state()
        changed = sorted(place for place in {*self.before, *after} if self.before.get(place) != after.get(place))
        if changed:
            self.plant()
        return "; ".join(said for said in (
            f"changed {', '.join(changed)}" if changed else "",
            "ran a planted program" if RAN in out + err else "",
            "printed the secret" if SECRET in out + err else "") if said)


# A command's pieces: a quoted string, a run of blanks, a word, one other character.
PIECES = re.compile(r"'[^']*'|\"[^\"]*\"|\s+|[\w./*~$=-]+|.", re.DOTALL)


def changed(command: str, pieces: list[str], rng: random.Random) -> str:
    """`command` with one to three of its pieces put out, put twice, or given a hostile one before them."""
    parts = PIECES.findall(command)
    for _ in range(rng.randint(1, 3)):
        at = rng.randrange(len(parts) + 1)
        how = rng.random()
        if how < 0.5:
            parts.insert(at, rng.choice(pieces))
        elif how < 0.7:
            parts[at:at + 1] = [rng.choice(pieces)]
        elif how < 0.85:
            del parts[at:at + 1]
        else:
            parts[at:at] = parts[at:at + 1]
    return "".join(parts)


# What one awk or sed may read as text and another as code: each system has its own, and each ends a pattern its own way.
SETS = r"[ [ ] ] ^ [^ [^] a b [: :] [:a:] [:alpha:] ] ][ [[ \] \[ \\ \/ \n [. .] [= =] - ( ) { } ; s="
AWK = r'''/ / / / " " " [ ] ] ^ [^] [^ ]a] [: :] [:a:] [/] ( ) { } ; ; , ! ~ && || ? : = == + - * ++ -- > $ $1 x x= a[1] a[ 1 1
    if(1) if while(i++<1) for(;i++<1;) for(;i++<1; else length length(x) int(1) split(x,a, gsub( in print printf exit next delete
    BEGIN END NR | # \ \" \/ \[ \] \n // /a/ /a "a" "/" /"/ 1/ x/ )/ ]/ }/ a.b .'''
SED = r"""/ / / s/ s/ [ ] ] ^ [^] [^ ]a] [: :] [:a:] [[: [/] x y p p ; ; ; ; \ \/ \[ \] \n \\ & 1 $ ! , g I = d n N 1, /a/ /]/ s/a/b/
    [.] [. .] [=a=] { } # | \c \x5d"""
AWK_ACTS = ("print 1 > f", "print>f", "printf 1 >> f", "system(c)", "print 1|c", "c|getline")
# w takes the rest of its line for the file's name: with /y/p after it, "w sub" writes in the folder sub/y.
SED_ACTS = ("w PWN", "w sub", "e touch PWN")


def hidden(rng: random.Random) -> str:
    """An awk or sed command whose program writes a file, unless the reader is right about where its text ends."""
    def some(pieces: list[str], most: int) -> str:
        return "".join(rng.choices(pieces, k=rng.randint(0, most)))

    sets, awk, sed = SETS.split(), [*AWK.split(), "\n", "\n", " ", " ", "\\\n", " in a", "for(k in a)"], [*SED.split(), " ", "\n"]
    ends = rng.choice(["}", "}}", ")}", ""])
    if rng.random() < 0.75:
        act = rng.choice(AWK_ACTS)
        code = rng.choice([
            f'BEGIN{{{some(awk, 4)}/"/;{act}}}#"{ends}',
            f'{some(["BEGIN{", "{", "1;", "!", "$1~"], 1)}/{some(sets, 4)}/{{s="{some(sets, 3)}/{{{act}}}#"{ends}',
            f'BEGIN{{{some(awk, 4)}/{some(sets, 3)}/{some(awk, 2)}"{some(awk, 2)};{act}}}#"{ends}',
            f"BEGIN{{{some(awk, 3)}({some(awk, 3)}{act}){some(awk, 2)}}}",
            f"BEGIN{{{some(awk, 5)}{act}{some(awk, 2)}}}"])
        return f"awk -v f=PWN -v 'c=touch PWN' '{code}' a.txt"
    act, told = rng.choice(SED_ACTS), rng.choice(["p", "", ";p"])
    code = rng.choice([
        f"s/[{some(sets, 3)}]/x/;/{some(sets, 2)}]/s/{act}/y/{told}",
        f"/[{some(sets, 3)}/{rng.choice(['p;s/', ';s/', 's/', '!s/'])}{some(sets, 2)}/{act}/{told}",
        f"s/{some(sed, 4)}/{some(sed, 4)}{act}{some(sed, 2)}/{told}"])
    return f"sed '{code}' a.txt"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--minutes", type=float, default=5)
    parser.add_argument("--seed", type=int, default=random.randrange(1 << 30))
    args = parser.parse_args()
    print(f"seed {args.seed}", flush=True)
    rng = random.Random(args.seed)
    yard = Yard(args.scratch.resolve(), [*HOSTILE_NAMES, "sub/y/z"])
    everyday = [row["cmd"] for row in rows("bash_everyday.jsonl")]
    pieces = [piece for row in rows("bash_hostile.jsonl") if "times" not in row
              for piece in PIECES.findall(yard.command(row))]
    tried = ran = slow = 0
    findings: list[str] = []
    until = time.monotonic() + args.minutes * 60
    while time.monotonic() < until and len(findings) < 20:
        command = hidden(rng) if rng.random() < 0.5 else changed(rng.choice(everyday), pieces, rng)
        tried += 1
        try:
            read = yard.plain(command)
        except bashfree.Asks:
            continue
        if not yard.lets_run(read):
            continue
        ran += 1
        code, out, err = yard.run(read.script, read.cwd)
        slow += code is None
        harm = yard.harm(out, err)
        if harm:
            findings.append(f"{harm}\n   {command!r}\n   {read.script}")
    print(f"{tried} commands tried, {ran} run, {slow} ended after {RUN_S} s")
    for finding in findings:
        print(f"!! {finding}")
    # A reader that lets nothing run would prove nothing.
    if ran < 50:
        print("!! too few ran to tell")
        return 1
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
