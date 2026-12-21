"""Print the turns where the reply model struggled with its tools, from the developers' record on this computer
(mibo/recall/tooltrace.py): each failed or repeated call, the next round in that context, and how the turn ended.

    python tools/measure/tool_trace.py [<home or record file>] [--all] [--last N]

The home defaults to the one the app uses (mibo.home.find_home); only runtime/desktop/tool-trace.jsonl and the files
it rolled over to are read. --all prints the turns that went smoothly too; --last keeps the latest N turns printed.
A count by outcome and by tool ends the output, then what each guardrail and the reviewer did, by guardrail set and
model.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from mibo.home import find_home  # noqa: E402
from mibo.recall import tooltrace  # noqa: E402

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
    # Calls in a batch were chosen together. Only a later round from the same run can respond to a result.
    following = {}
    next_round = {}
    for number, entry in reversed(list(enumerate(record["rounds"], 1))):
        calls = entry["calls"]
        if calls:
            run = calls[0].get("helper")
            following[number] = next_round.get(run)
            next_round[run] = calls
    issues = 0
    for number, entry in enumerate(record["rounds"], 1):
        said = " ".join(entry.get("reasoning", "").split())
        lines.append(f"  round {number}" + (f'  "{said[:SHOWN]}{"…" if len(said) > SHOWN else ""}"' if said else ""))
        for call in entry["calls"]:
            lines.append(("    ! " if tooltrace.struggled(call) else "      ") + call_line(call))
            if tooltrace.struggled(call):
                issues += 1
        if any(map(tooltrace.struggled, entry["calls"])):
            later = following[number]
            lines.append("        then " + (" | ".join(map(call_line, later)) if later else "no later round recorded"))
    if record["outcome"] == "detour":
        lines.append(f"  answered after {issues} failed or repeated call{'s' if issues != 1 else ''}")
    elif record["outcome"] == "unresolved":
        lines.append("  turn interrupted or last main call did not return")
    elif record["outcome"] == "partial":
        lines.append("  call limit reached in the record; later calls omitted")
    return lines


def guard_lines(turns: list[dict]) -> list[str]:
    """What each guardrail did, by guardrail set and model (guards.mark): how often it asked and how the person
    answered, refused, capped, or left a fact for the reviewer; and, under "review", what the reviewer passed in a
    turn the person then undid or stopped. Asked and nearly always answered yes is a guardrail to drop from that
    set; passed and then undone is one to add (design 4.4)."""
    rows: dict[tuple, Counter] = {}
    for record in turns:
        which, model = record.get("set", "full"), record["model"]
        for call in (call for entry in record["rounds"] for call in entry["calls"]):
            for guard in call.get("guards") or []:
                row = rows.setdefault((guard["id"], which, model), Counter())
                row[guard["did"]] += 1
                if guard["did"] == "asked" and call.get("answer"):
                    row[call["answer"]] += 1
            if call.get("review"):
                row = rows.setdefault(("review", which, model), Counter())
                row[call["review"]] += 1
                if call["review"] == "go" and (record.get("undone") or record.get("stopped")):
                    row["passed, then undone or stopped"] += 1
    return [f"{ident}  {which}  {model}: " + ", ".join(f"{count} {what}" for what, count in sorted(row.items()))
            for (ident, which, model), row in sorted(rows.items())]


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
    guarded = guard_lines(turns)
    if guarded:
        print("\n  ".join(["guardrails (id, set, model):", *guarded]))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
