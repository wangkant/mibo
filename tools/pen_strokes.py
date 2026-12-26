"""Make mibo/data/strokes/hanzi.txt, the middles of the strokes of the common Chinese characters, out of Make Me a Hanzi's
graphics.txt (https://github.com/skishore/makemeahanzi, commit bddc96d41bef78427ed0e034e9f7e31d71fd1b92):

    python tools/pen_strokes.py graphics.txt

The characters are the first levels of GB 2312 (simplified) and of Big5 (traditional). Each stroke keeps the few points
that give its form, on a grid of 64."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mibo.cues.letters import FILE, SIGNS  # noqa: E402

# The source's box: 1024 wide and high, the upper edge at 900, y upwards.
SIDE, TOP = 1024, 900
# A point nearer than this to the line between its neighbours says nothing of the form; a turn sharper than this is a corner.
NEAR, CORNER = 17, math.radians(58)
HEAD = """# The middles of the strokes of {count} Chinese characters, a line each: the character, then its strokes in their order, each a row
# of points, two signs a point (across and down, on a grid of 64); a point given twice is a corner.
# Derived from graphics.txt of Make Me a Hanzi (https://github.com/skishore/makemeahanzi), itself derived from the fonts
# "AR PL KaitiM GB" and "AR PL KaitiM Big5", Copyright (C) 1999 Arphic Technology Co., Ltd.
# Changed for Mibo on 2026-12-24 by tools/pen_strokes.py: only the strokes' middles kept, of the common characters, with fewer points.
# Under the Arphic Public License: ARPHICPL.TXT beside this file. No warranty.
"""


def common() -> set[str]:
    simplified = {bytes((a, b)) for a in range(0xB0, 0xD8) for b in range(0xA1, 0xFF)}
    traditional = {bytes((a, b)) for a in range(0xA4, 0xC7) for b in (*range(0x40, 0x7F), *range(0xA1, 0xFF))}
    return {raw.decode(code, "ignore") for code, signs in (("gb2312", simplified), ("big5", traditional)) for raw in signs} - {""}


def fewer(points: list) -> list:
    """Douglas and Peucker's: the points without which the line would lie more than NEAR off."""
    (ax, ay), (bx, by) = points[0], points[-1]
    long = math.hypot(bx - ax, by - ay) or 1
    off = [abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / long for x, y in points[1:-1]]
    if not off or max(off) <= NEAR:
        return [points[0], points[-1]]
    at = off.index(max(off)) + 1
    return fewer(points[:at + 1])[:-1] + fewer(points[at:])


def packed(points: list) -> str:
    kept = fewer(points)
    grid = [(min(63, max(0, round(x / SIDE * 63))), min(63, max(0, round((TOP - y) / SIDE * 63)))) for x, y in kept]
    out = [grid[0]]
    for a, b, c in zip(grid, grid[1:], grid[2:]):
        turn = abs(math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0]))
        out += [b, b] if min(turn, math.tau - turn) > CORNER else [b]
    return "".join(SIGNS[x] + SIGNS[y] for x, y in [*out, grid[-1]])


def main() -> None:
    wanted, rows = common(), []
    for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["character"] in wanted:
            rows.append(f"{row['character']} {' '.join(map(packed, row['medians']))}\n")
    FILE.parent.mkdir(exist_ok=True)
    FILE.write_text(HEAD.format(count=len(rows)) + "".join(sorted(rows)), encoding="utf-8", newline="\n")
    print(len(rows), "of", len(wanted), "characters,", FILE.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
