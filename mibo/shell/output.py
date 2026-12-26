"""What both runners of a command (run.py on Windows, posixrun.py on macOS and Linux) keep of it: its output to a bound,
the lines the page follows as they come, key files' names hidden in them, and how long it may run."""
from __future__ import annotations

import collections
import re
import threading

from mibo.shell.grants import SECRET_NAMES, SECRET_STARTS, SECRET_SUFFIXES

# Seconds a command may run, unless the tool asks for less.
TIME_LIMIT_S = 60
# Characters of output kept: the head and the tail of what is longer, cut between lines; of error text.
OUTPUT_HEAD = 9000
OUTPUT_TAIL = 3000
ERRORS_KEPT = 2500
# Characters kept of one line.
LINE_KEPT = 4000
# A path or a file name whose last part is a key file's, as grants.Places.blocked tells one. In a command's output it
# becomes HIDDEN, so no route names a file list_files hides. A name that is also a plain word (credentials, cookies,
# login data) counts only as a path's last part, or alone at the end of a listing's row, so prose keeps it.
_PART = r"[^\s\\/\"'<>|*?]"
_END = r"(?=$|[\s\"'<>|,;:)\]])"
_WORDS = "(?:" + "|".join(re.escape(n) for n in SECRET_NAMES if not re.search(r"[._]", n)) + ")"
_KEY = (rf"(?:{'|'.join(re.escape(n) for n in SECRET_NAMES if re.search(r'[._]', n))}"
        rf"|(?:{'|'.join(map(re.escape, SECRET_STARTS))}){_PART}*|{_PART}*(?:{'|'.join(map(re.escape, SECRET_SUFFIXES))}))")
SECRET_PATH = re.compile(rf"(?<![^\s\"'(\[<>|=,;])(?:{_PART}*[\\/])*{_KEY}{_END}|(?:{_PART}*[\\/])+{_WORDS}{_END}"
                         rf"|(?:^|(?<=\d))(?P<lead>[ \t]*){_WORDS}[ \t]*$", re.IGNORECASE | re.MULTILINE)
HIDDEN = "[hidden: key file]"
# What every such name holds: text with none is passed over, since SECRET_PATH takes a fifth of a second on a long line.
_PARTS = tuple(dict.fromkeys((*SECRET_NAMES, *SECRET_STARTS, *SECRET_SUFFIXES)))
# The letters that are i, s and k to re.IGNORECASE and not to str.lower().
_LIKE_ASCII = "\u0130\u0131\u017f\u212a"
# What stands for the middle of a line too long to keep (posixrun.py).
CUT = " [... the middle of this line left out ...] "


def hide_secret_names(text: str) -> str:
    """`text` with every key file's name or path as HIDDEN."""
    low = text.lower()
    if not any(part in low for part in _PARTS) and not any(letter in text for letter in _LIKE_ASCII):
        return text
    return SECRET_PATH.sub(lambda m: (m.group("lead") or "") + HIDDEN, text)


class Kept:
    """Output kept to a bound as it comes: the first lines, a rolling tail, and a count of the lines between."""

    def __init__(self):
        self.head: list[str] = []
        self.tail: collections.deque = collections.deque()
        self.head_chars = self.tail_chars = self.dropped = 0
        self.last = ""

    def add(self, line: str) -> None:
        line = line[:LINE_KEPT]
        if line.strip():
            self.last = line.strip()
        if self.head_chars + len(line) < OUTPUT_HEAD and not self.tail:
            self.head.append(line)
            self.head_chars += len(line) + 1
            return
        self.tail.append(line)
        self.tail_chars += len(line) + 1
        while self.tail_chars > OUTPUT_TAIL and len(self.tail) > 1:
            self.tail_chars -= len(self.tail.popleft()) + 1
            self.dropped += 1

    def text(self) -> str:
        cut = [f"[... {self.dropped} lines left out ...]"] if self.dropped else []
        return "\n".join(self.head + cut + list(self.tail)).strip("\n")


# The lines of a running command the page can still ask for (the code view's live output), and of each line the
# characters [own choice].
LIVE_LINES = 400
LIVE_CHARS = 1000


class Live:
    """A running command's output for the page, as it comes: the last LIVE_LINES lines, each numbered from 1 by its
    place in all the command printed, read from another thread while the command writes."""

    def __init__(self):
        self.lines: collections.deque = collections.deque(maxlen=LIVE_LINES)
        self.count = 0
        self.lock = threading.Lock()

    def add(self, line: str) -> None:
        with self.lock:
            self.lines.append(line[:LIVE_CHARS])
            self.count += 1

    def since(self, after: int) -> tuple[int, list[str]]:
        """(the number of the last line printed, the kept lines numbered above `after`)."""
        with self.lock:
            fresh = min(max(self.count - after, 0), len(self.lines))
            return self.count, list(self.lines)[len(self.lines) - fresh:]


def clipped(plain: str) -> str:
    return plain if len(plain) <= ERRORS_KEPT else plain[:ERRORS_KEPT] + f"\n[... {len(plain) - ERRORS_KEPT} characters left out ...]"
