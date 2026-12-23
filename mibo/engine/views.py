"""The person's output filter, kept fresh from its file on disk."""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

logger = logging.getLogger("agent")


def _file_stamp(path: Path) -> tuple:
    """Identity, nanosecond mtime and size of a file; zeros when it is absent. An unreadable file raises."""
    try:
        st = path.stat()
    except FileNotFoundError:
        return (0, 0, 0, 0)
    return (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size)


class OutputFilter:
    """The person's own rules applied to every reply, read again whenever their file changes; a broken edit keeps
    the last good rules, a missing file has none."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._rules: list = []
        self._stamp: tuple = ()

    def apply(self, reply: str) -> str:
        """The reply with each rule's matches replaced by its `replacement`. The app ships no rules."""
        self._reload_if_stale()
        for f in self._rules:
            reply = f["regex"].sub(f["replacement"], reply)
        return reply

    def idle(self) -> bool:
        """Whether there are no rules, so a reply still being written reads as it will once it is whole."""
        self._reload_if_stale()
        return not self._rules

    def _reload_if_stale(self) -> None:
        try:
            stamp = _file_stamp(self.path)
        except OSError as exc:
            logger.warning("[Agent] output_filter stat failed: %s", exc)
            return
        if stamp == (0, 0, 0, 0):
            self._rules, self._stamp = [], stamp
            return
        if stamp == self._stamp:
            return
        try:
            rules = parse_filters(json.loads(self.path.read_text(encoding="utf-8-sig")))
            self._rules, self._stamp = rules, stamp
            logger.info("[Agent] output_filter loaded %d rules", len(rules))
        except Exception as e:
            logger.warning("[Agent] output_filter.json load failed: %s", e)


def parse_filters(data) -> list:
    """The output filter rules the agent applies: a pattern and what replaces
    its matches (nothing, unless the rule says). A rule whose pattern does
    not compile is left out. A file of the wrong shape raises."""
    raw = data.get("filters", []) if isinstance(data, dict) else data
    compiled = []
    for f in raw:
        pat = f.get("pattern")
        if not pat:
            continue
        try:
            compiled.append({
                "name": f.get("name", "?"),
                "regex": re.compile(pat, re.IGNORECASE | re.DOTALL),
                "replacement": f.get("replacement", ""),
            })
        except re.error as e:
            logger.warning("[Agent] output_filter '%s' regex compile failed: %s",
                           f.get("name"), e)
    return compiled
