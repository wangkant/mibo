"""Characters as the strokes a hand writes them in, for the pen's own labels of a few characters: digits and Latin letters
drawn here, Chinese characters by the middles of their strokes from data/strokes (Make Me a Hanzi, under the Arphic Public
License: see the notice there)."""
from __future__ import annotations

import functools
import itertools
from pathlib import Path

from mibo.cues import pen

# At most this many characters are written; anything longer is read better in a note.
MOST = 4
# How tall a character is written, px at 100 %, and what of it a Latin letter and the gap after one take.
TALL, LATIN, GAP = 30.0, 0.78, 0.13
FILE = Path(__file__).resolve().parents[1] / "data" / "strokes" / "hanzi.txt"
# The grid the file's points are on, one printable sign a coordinate.
SIGNS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"

_LETTERS = """
0 34,4 12,20 4,52 14,86 34,97 54,82 60,50 52,18 34,4 24,8
1 14,26 36,4 / 35,50 34,98
2 8,27 20,8 42,5 54,24 40,54 7,95 / 30,91 62,93
3 10,14 32,3 50,18 41,40 22,46 / 48,52 56,74 38,95 6,88
4 40,3 22,38 4,66 / 30,64 66,63 | 48,36 46,70 44,100
5 17,8 12,44 / 34,37 55,54 50,82 28,97 5,88 | 16,8 56,5
6 48,5 24,28 8,60 14,88 34,97 54,84 52,62 34,54 12,68
7 5,8 34,7 60,5 / 42,42 26,98
8 50,18 32,4 14,16 20,38 42,52 55,74 38,96 14,90 10,68 30,48 48,32 50,16
9 54,24 36,5 12,16 10,40 28,54 50,40 55,22 / 54,56 44,98
A 30,3 16,50 2,98 | 30,3 48,50 64,98 | 12,66 54,62
B 10,5 10,98 | 10,7 40,6 50,24 36,44 12,47 / 44,50 58,72 42,94 8,97
C 60,20 40,4 16,20 5,54 20,90 42,97 62,84
D 10,5 10,97 | 8,7 40,12 62,42 52,80 6,97
E 10,5 9,97 / 52,95 | 10,7 52,5 | 10,50 44,48
F 10,5 9,98 | 10,7 52,5 | 10,50 44,48
G 60,20 40,4 16,20 5,54 20,90 44,96 60,80 62,56 / 40,57
H 8,5 8,98 | 58,4 57,98 | 8,52 57,49
I 10,5 10,97
J 42,5 42,70 30,95 6,86
K 10,5 10,98 | 54,5 30,34 12,54 / 34,74 58,98
L 10,5 9,96 / 50,94
M 6,98 12,6 / 38,72 / 64,5 / 70,98
N 8,98 10,6 / 54,94 / 56,4
O 38,4 14,18 4,52 16,86 38,97 60,82 68,50 58,17 38,4 28,7
P 10,5 10,98 | 9,7 42,7 54,28 38,50 10,54
Q 38,4 14,18 4,52 16,86 38,97 60,82 68,50 58,17 38,4 28,7 | 42,72 70,102
R 10,5 10,98 | 9,7 42,7 54,28 38,50 12,53 / 34,74 56,98
S 54,16 34,4 12,16 16,38 40,54 54,76 36,96 6,86
T 4,7 60,5 | 32,6 31,98
U 7,5 7,62 20,93 42,93 56,62 57,4
V 3,5 30,97 / 58,4
W 3,5 20,96 / 40,30 / 58,96 / 78,4
X 5,5 56,98 | 55,4 4,97
Y 4,5 30,50 | 56,4 30,50 20,98
Z 6,7 54,5 / 5,96 / 58,94
a 42,50 20,42 6,66 14,94 34,90 44,60 43,46 / 44,84 54,97
b 8,2 8,95 | 9,62 28,44 46,60 42,88 22,98 8,88
c 42,52 26,42 7,62 12,90 30,97 44,88
d 42,54 22,43 6,66 14,94 34,90 44,66 | 46,2 45,97
e 9,70 42,66 36,46 20,43 6,66 14,92 32,97 46,86
f 40,10 26,3 17,20 16,98 | 3,46 36,44
g 42,50 20,42 6,64 14,90 34,86 44,60 43,46 / 44,108 30,128 6,120
h 8,2 8,98 | 9,66 28,44 42,58 43,98
i 8,44 8,97 | 7,18 9,24
j 20,44 20,108 2,126 | 19,18 21,24
k 8,2 8,98 | 40,44 10,70 / 42,98
l 8,2 8,82 20,97
m 7,45 7,98 | 8,64 24,44 34,58 34,98 | 35,64 52,44 62,58 63,98
n 8,45 8,98 | 9,66 28,44 42,58 43,98
o 26,43 8,56 8,84 25,97 44,84 44,56 26,43 18,46
p 8,45 8,130 | 9,62 28,44 46,60 42,88 22,98 9,88
q 42,54 22,43 6,66 14,94 34,90 44,66 | 45,45 44,130
r 8,45 8,98 | 9,68 20,48 36,46
s 38,50 20,43 10,56 26,70 38,84 22,97 5,90
t 18,16 17,80 28,97 40,90 | 3,45 36,43
u 7,45 8,82 22,97 38,84 42,46 / 43,84 52,97
v 4,45 22,96 / 42,44
w 4,45 17,96 / 30,56 / 43,96 / 58,44
x 6,45 42,97 | 41,44 4,97
y 5,45 24,92 | 44,44 24,92 6,128
z 6,47 40,45 / 5,95 / 42,94
"""


def _read(text: str) -> list[list[pen.Point | None]]:
    """Strokes parted by |, points in hundredths, / after a corner."""
    return [[None if part == "/" else tuple(int(n) / 100 for n in part.split(",")) for part in one.split()] for one in text.split("|")]


_OWN = {row[0]: _read(row[2:]) for row in _LETTERS.strip().splitlines()}


@functools.cache
def _hanzi() -> str:
    return FILE.read_text(encoding="utf-8")


@functools.lru_cache(maxsize=64)
def glyph(sign: str) -> list[list[pen.Point | None]] | None:
    """The strokes of a character in a box of 1, None for one the pen cannot write."""
    if sign in _OWN:
        return _OWN[sign]
    start = _hanzi().find(f"\n{sign} ") if "\u4e00" <= sign <= "\u9fff" else -1
    if start < 0:
        return None
    row = _hanzi()[start + 3:_hanzi().index("\n", start + 1)]
    return [_points(one) for one in row.split()]


def _points(one: str) -> list[pen.Point | None]:
    points = [(SIGNS.index(a) / 63, SIGNS.index(b) / 63) for a, b in zip(one[::2], one[1::2])]
    return [points[0], *(None if b == a else b for a, b in itertools.pairwise(points))]


def writes(text: str) -> bool:
    """Whether the pen writes this label by hand."""
    return 0 < len(text) <= MOST and all(glyph(sign) for sign in text)


def _wide(sign: str) -> float:
    """What a character takes of the line; a Chinese one has its own room round it."""
    return max(p[0] for one in _OWN[sign] for p in one if p) * LATIN + GAP if sign in _OWN else 1.0


def width(text: str, tall: float = TALL) -> float:
    return tall * sum(map(_wide, text))


def write(text: str, x: float, y: float, tall: float = TALL, seed: int = 1) -> list[pen.Stroke]:
    """The label with its upper left at (x, y), every character on one line."""
    out = []
    for n, sign in enumerate(text):
        size = tall * (LATIN if sign in _OWN else 1)
        out += pen.written(glyph(sign), x, y + (tall - size) * 0.7, size, seed + n)
        x += tall * _wide(sign)
    return out
