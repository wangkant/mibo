"""Print the turns where the reply model struggled with its tools, from the developers' record on this computer
(mibo/tooltrace.py): each failed or repeated call, what the model tried next, and whether the turn got there.

    python tools/tool_trace.py [<home or record file>] [--all] [--last N]

The home defaults to the one the app uses (mibo.home.find_home); only runtime/desktop/tool-trace.jsonl and the files
it rolled over to are read. --all prints the turns that went smoothly too; --last keeps the latest N turns printed.
A count by outcome and by tool ends the output.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mibo import tooltrace  # noqa: E402
from mibo.home import find_home  # noqa: E402

SHOWN = 160


def records(where: Path) -> list[dict]:
    """The turns of a record file, or of a home's record, the oldest first."""
    files = [where] if where.is_file() else tooltrace.files(where / "runtime")
    return [record for file in files for record in tooltrace.read(file)]


def call_line(call: dict) -> str:
    parts = [call["tool"], call["state"] + (f" ({call['field']})" if call.get("field") else "")]
    if call.get("attempt", 1) > 1:
        parts.append(f"attempt {call['attempt']}")
    if "ms" in call:
        parts.append(f"{call['ms']} ms")
    if call.get("helper"):
        parts.append(f"by helper {call['helper']}")
    return "  ".join(parts)


def turn_lines(record: dict) -> list[str]:
    """One turn: its rounds, each failed or repeated call marked with what came next, and how it ended."""
    lines = [f"{record['at']}  chat {record['chat']}  turn {record['turn']}  {record['model']}  {record['outcome']}"]
    flat = [call for entry in record["rounds"] for call in entry["calls"]]
    at = 0
    for number, entry in enumerate(record["rounds"], 1):
        said = " ".join(entry.get("reasoning", "").split())
        lines.append(f"  round {number}" + (f'  "{said[:SHOWN]}{"…" if len(said) > SHOWN else ""}"' if said else ""))
        for call in entry["calls"]:
            at += 1
            lines.append(("    ! " if tooltrace.struggled(call) else "      ") + call_line(call))
            if tooltrace.struggled(call):
                lines.append("        then " + (call_line(flat[at]) if at < len(flat) else "no further call"))
    issues = sum(map(tooltrace.struggled, flat))
    if record["outcome"] == "detour":
        lines.append(f"  got there after {issues} failed or repeated call{'s' if issues != 1 else ''}")
    elif record["outcome"] == "unresolved":
        lines.append("  did not get there")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The turns where the reply model struggled with its tools.")
    parser.add_argument("where", nargs="?", type=Path, help="a Mibo home or a record file")
    parser.add_argument("--all", action="store_true", help="print every turn, not only those that struggled")
    parser.add_argument("--last", type=int, default=0, help="print only the latest N turns")
    args = parser.parse_args(argv)
    turns = records(args.where or find_home())
    shown = [r for r in turns if args.all or r["outcome"] != "finished"]
    for record in shown[-args.last:] if args.last else shown:
        print("\n".join(turn_lines(record)) + "\n")
    outcomes = Counter(r["outcome"] for r in turns)
    print(f"{len(turns)} turns: " + ", ".join(f"{outcomes[o]} {o}" for o in tooltrace.OUTCOMES))
    tools = Counter(call["tool"] for r in turns for entry in r["rounds"] for call in entry["calls"]
                    if tooltrace.struggled(call))
    if tools:
        print("failed or repeated: " + ", ".join(f"{tool} {n}" for tool, n in tools.most_common()))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
