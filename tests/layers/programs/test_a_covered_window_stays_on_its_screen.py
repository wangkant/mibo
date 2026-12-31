"""A browser window others cover is shown by two pixels at an edge of its own monitor while it is read
(win32.at_the_edge, page.Sight): never on another monitor, where Windows would rescale it and the person would see it
over their work, nor beside no monitor at all, where nothing draws it. On one monitor it lands where the edge of the
whole desktop put it before."""
from __future__ import annotations

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("the window is moved on Windows only", allow_module_level=True)

from mibo.system import win32

# GetWindowRect has an invisible border round what DWM draws (7 px on Windows 10 and 11).
BORDER = 7


def rects(left: int, top: int, right: int, bottom: int):
    """(GetWindowRect, the frame drawn) of a window whose drawn frame is these."""
    return (left - BORDER, top, right + BORDER, bottom + BORDER), (left, top, right, bottom)


def desktop_edge(window, shown, desktop_right: int) -> tuple[int, int]:
    """Where the right edge of the whole desktop put a window (SM_XVIRTUALSCREEN + SM_CXVIRTUALSCREEN)."""
    return desktop_right - 2 - (shown[0] - window[0]), window[1]


def landing(frame, screen, screens) -> tuple[int, int, int, int]:
    """The frame drawn where edge_spot puts the window."""
    window, shown = rects(*frame)
    x, y = win32.edge_spot(window, shown, screen, screens)
    left, top = shown[0] + x - window[0], shown[1] + y - window[1]
    return left, top, left + shown[2] - shown[0], top + shown[3] - shown[1]


def on(frame, m) -> int:
    """How many pixels of `frame` a monitor draws."""
    return max(0, min(frame[2], m[2]) - max(frame[0], m[0])) * max(0, min(frame[3], m[3]) - max(frame[1], m[1]))


def shown_by_a_sliver_alone(frame, screens) -> bool:
    """Two columns of it are on a monitor, and no more of it is on any."""
    return 0 < sum(on(frame, m) for m in screens) <= 2 * (frame[3] - frame[1])


@pytest.mark.parametrize("frame", [(100, 50, 900, 650), (0, 0, 1920, 1040), (1500, 900, 2400, 1300)],
                         ids=["a window", "maximised", "running off the bottom right"])
def test_on_one_monitor_it_goes_where_the_edge_of_the_desktop_put_it(frame):
    window, shown = rects(*frame)
    screen = (0, 0, 1920, 1080)
    assert win32.edge_spot(window, shown, screen, [screen]) == desktop_edge(window, shown, screen[2])


def test_with_a_monitor_to_the_right_it_goes_to_the_left_edge_of_its_own_and_never_over_the_other():
    # (2026-12-28: put at its own monitor's right edge, all of it but two columns lay over the monitor beside it.)
    laptop, outside = (0, 0, 1920, 1080), (1920, -200, 4480, 1240)
    frame = (200, 100, 1000, 700)
    there = landing(frame, laptop, [laptop, outside])
    assert there[2] == laptop[0] + 2 and there[1] == frame[1]
    assert on(there, outside) == 0 and shown_by_a_sliver_alone(there, [laptop, outside])
    # One on the monitor to the right keeps its rows and goes to that one's right edge, beside no monitor.
    frame = (2500, 1100, 3300, 1230)
    there = landing(frame, outside, [laptop, outside])
    assert there[0] == outside[2] - 2 and there[1] == frame[1] and on(there, laptop) == 0


def test_with_a_monitor_to_the_right_beside_other_rows_it_stays_at_its_own_right_edge():
    # The edge of the whole desktop lies beside no monitor at these rows: nothing would draw the sliver there.
    laptop, low = (0, 0, 1920, 1080), (1920, 1080, 3840, 2160)
    there = landing((200, 100, 1000, 700), laptop, [laptop, low])
    assert there[0] == laptop[2] - 2 and on(there, low) == 0 and shown_by_a_sliver_alone(there, [laptop, low])


def test_between_two_monitors_it_goes_to_the_right_edge_of_the_desktop():
    left, middle, right = (-1920, 0, 0, 1080), (0, 0, 2560, 1440), (2560, 0, 4480, 1080)
    there = landing((300, 200, 1100, 800), middle, [left, middle, right])
    assert there[0] == right[2] - 2 and shown_by_a_sliver_alone(there, [left, middle, right])


@pytest.mark.parametrize("screens", [
    [(0, 0, 1920, 1080)], [(0, 0, 1920, 1080), (1920, 0, 3840, 1080)], [(-2560, -360, 0, 1080), (0, 0, 1920, 1080)],
    [(0, 0, 1920, 1080), (1920, -200, 4480, 1240), (4480, 0, 5560, 1920)], [(0, 0, 1920, 1080), (0, 1080, 1920, 2160)]],
    ids=["one", "side by side", "a bigger one to the left", "three in a row", "one over the other"])
@pytest.mark.parametrize("frame", [(100, 50, 900, 650), (0, 0, 1920, 1040)], ids=["a window", "maximised"])
def test_wherever_the_monitors_stand_only_a_sliver_of_it_is_drawn(screens, frame):
    for screen in screens:
        moved = (frame[0] + screen[0], frame[1] + screen[1], frame[2] + screen[0], frame[3] + screen[1])
        there = landing(moved, screen, screens)
        assert shown_by_a_sliver_alone(there, screens), (screen, there)


@pytest.mark.parametrize("frame", [(100, 1500, 900, 1900), (100, -900, 900, -300)], ids=["below", "above"])
def test_one_off_every_row_of_its_monitor_is_brought_onto_it(frame):
    screen = (0, 0, 1920, 1080)
    window, shown = rects(*frame)
    _x, y = win32.edge_spot(window, shown, screen, [screen])
    top = shown[1] + y - window[1]
    bottom = top + shown[3] - shown[1]
    assert bottom >= screen[1] + 2 and top <= screen[3] - 2, (top, bottom)
