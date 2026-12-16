"""How the reply model uses each tool, per day and model: calls, errors, arguments refused, repeats, seconds and
result size. Kept on this computer beside the model use tally and never sent anywhere; names and counts only,
never what a call was given or returned.

    python -m mibo.toolcounts [runtime folder] [days]
"""
from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

from mibo.model.usage import KEEP_DAYS, day_of, load
from mibo.store.storage import atomic_write_text

FILE = "tool_counts.json"
FIELDS = ("calls", "errors", "invalid", "unknown", "repeated", "seconds", "chars")
_lock = threading.Lock()


def count(rows: dict, name: str, *, error: bool, invalid: bool, unknown: bool, repeated: bool, seconds: float,
          chars: int) -> None:
    """One call into a turn's {tool: row}."""
    row = rows.setdefault(name, dict.fromkeys(FIELDS, 0))
    for field, add in (("calls", 1), ("errors", error), ("invalid", invalid), ("unknown", unknown),
                       ("repeated", repeated), ("seconds", seconds), ("chars", chars)):
        row[field] += add


def add(runtime: Path, model: str, rows: dict, now: float) -> None:
    """A turn's rows added to the day's under `model`; the oldest days past KEEP_DAYS dropped."""
    if not rows:
        return
    path = Path(runtime) / FILE
    with _lock:
        days = load(path)
        day = days.setdefault(day_of(now), {}).setdefault(model or "?", {})
        for name, row in rows.items():
            kept = day.setdefault(name, {})
            for field in FIELDS:
                kept[field] = round(kept.get(field, 0) + row[field], 3)
        days = {d: days[d] for d in sorted(days)[-KEEP_DAYS:]}
        # Rebuildable tallies: no fsync.
        atomic_write_text(path, json.dumps({"days": days}, ensure_ascii=False), fsync=False)


def table(days: dict, last: int = KEEP_DAYS) -> str:
    """The last `last` days added up per model and tool, most called first."""
    totals: dict = {}
    for day in sorted(days)[-last:]:
        for model, tools in days[day].items():
            for name, row in tools.items():
                into = totals.setdefault((model, name), dict.fromkeys(FIELDS, 0))
                for field in FIELDS:
                    into[field] += row.get(field, 0)
    lines = [f"{'model':<28} {'tool':<24} {'calls':>6} {'errors':>6} {'invalid':>7} {'unknown':>7} "
             f"{'repeat':>6} {'avg s':>6} {'avg chars':>9}"]
    for (model, name), row in sorted(totals.items(), key=lambda kv: (kv[0][0], -kv[1]["calls"])):
        n = row["calls"] or 1
        lines.append(f"{model[:28]:<28} {name[:24]:<24} {row['calls']:>6} {row['errors']:>6} {row['invalid']:>7} "
                     f"{row['unknown']:>7} {row['repeated']:>6} {row['seconds'] / n:>6.1f} {row['chars'] / n:>9.0f}")
    return "\n".join(lines)


if __name__ == "__main__":
    from mibo.store.paths import runtime_dir
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else runtime_dir()
    print(table(load(folder / FILE), int(sys.argv[2]) if len(sys.argv) > 2 else KEEP_DAYS))
