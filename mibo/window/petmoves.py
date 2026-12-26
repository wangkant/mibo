"""The pet moving on the ground on Windows: dragged, walking, tucked against a side of the screen, grown for a
surface under the figure, and kept whole from monitor to monitor. AppWindow takes these methods from `PetMoves`."""
from __future__ import annotations

import json
import math
import threading
import time

from mibo.window import native
from mibo.window.native import MOVE_ONLY, SW_HIDE, SW_SHOWNOACTIVATE
from mibo.window.pet import CARD_EDGE, CARD_SIDE, PET_FIGURE, PET_SIZE

# A pet let go this near a side of the screen, its middle in CSS px, tucks in there.
TUCK_PX = 70
# How often a dragged pet catches up with the cursor, and a walking one takes a step.
DRAG_STEP_S = 0.008
WALK_STEP_S = 0.03
# Two scales this near are the same one, told apart only by rounding.
SAME_SCALE = 0.01


class PetMoves:
    """How the pet's window moves while it stands on the ground."""

    def _pet_drag(self, x: float, y: float) -> None:
        """Move the pet's window with the cursor, the point (x, y) CSS px of it
        under the cursor, until the primary button is up or the page says it
        was let go. Read from the cursor itself, so the window keeps up however
        fast the hand moves."""
        from ctypes import byref, wintypes  # noqa: PLC0415 platform

        user32, pet = self._user32, self._pet_hwnd
        if self._pose != "standing":
            return
        button = native.primary_button(user32)
        at, box = wintypes.POINT(), wintypes.RECT()

        def spot(scale: float, wide: float, high: float) -> tuple[int, int, int, int]:
            """The window at `scale`, the pressed point under the cursor."""
            left, top = at.x - round(x * scale), at.y - round(y * scale)
            return left, top, left + round(wide * scale), top + round(high * scale)

        self._dragging = True
        while self._dragging and user32.GetAsyncKeyState(button) & 0x8000 and self._pose == "standing":
            user32.GetCursorPos(byref(at))
            user32.GetWindowRect(pet, byref(box))
            # Its size in CSS px; the scale is the monitor's it is on now (_pet_rescaled).
            scale = self._pet_scale
            wide, high = (box.right - box.left) / scale, (box.bottom - box.top) / scale
            goes = spot(scale, wide, high)
            other = native.monitor(user32, goes)[1] * self._pet_text
            if abs(other - scale) > SAME_SCALE:
                # Onto a monitor of another scale, where it is drawn at that one; unless at that
                # size most of it would be back on this one: then it waits at this monitor's edge.
                there = spot(other, wide, high)
                goes = (there if abs(native.monitor(user32, there)[1] * self._pet_text - other) < SAME_SCALE
                        else native.onto(user32, goes, native.monitor(user32, pet)[0]))
            user32.SetWindowPos(pet, None, goes[0], goes[1], 0, 0, MOVE_ONLY)
            time.sleep(DRAG_STEP_S)
        user32.GetWindowRect(pet, byref(box))
        self._floor = native.work_area(user32, (box.left, box.top, box.right, box.bottom))[3]
        self._dragging = False

    def _pet_walk(self, dx: float, ms: float) -> None:
        """The pet walks sideways `dx` CSS px every WALK_STEP_S for `ms` milliseconds, placed by the clock so its speed
        holds; it turns at the screen's edge and stops when pressed, a card comes, it leaves the ground or is hushed."""
        from System.Windows.Forms import Screen  # noqa: PLC0415 platform

        form = self._pet.native
        walk = {"turned": False}
        begun = time.monotonic()

        def begin() -> None:
            area = Screen.FromControl(form).WorkingArea
            walk.update(speed=dx * self._pet_scale / WALK_STEP_S, x=float(form.Left), at=time.monotonic(),
                        low=area.Left, high=area.Right - form.Width)

        def step() -> None:
            # On the pet's thread, so a card's resize never lands between a step's read and its move.
            if not self._walking or self._pose != "standing" or self._hushed:
                self._walking = False
                return
            now = time.monotonic()
            x = walk["x"] + walk["speed"] * (now - walk["at"])
            walk["at"] = now
            if not walk["low"] <= x <= walk["high"]:
                x = min(max(x, walk["low"]), walk["high"])
                walk["speed"], walk["turned"] = -walk["speed"], True
            walk["x"] = x
            if round(x) != form.Left:
                form.Left = round(x)

        self._on_pet(begin)
        self._walking = True
        end = begun + ms / 1000
        while self._walking and time.monotonic() < end:
            self._on_pet(step)
            if walk["turned"]:
                walk["turned"] = False
                self._pet.evaluate_js(f"petTurn({json.dumps(walk['speed'] < 0)})")
            time.sleep(DRAG_STEP_S)
        self._walking = False

    def _pet_place(self, x: float, start: float) -> None:
        """Its window's left edge to `x` CSS px, within the screen, while it stands; `start`
        is where the page saw it as this walk began. The walk goes on from where the window
        was then: the page's screen px are whole ones, and on a scaled monitor its origin in
        them is not its device px over the scale."""
        from System.Windows.Forms import Screen  # noqa: PLC0415 platform

        form = self._pet.native

        def move() -> None:
            if self._pose != "standing" or self._hushed:
                return
            if self._walk_from[0] != start:
                self._walk_from = (start, form.Left)
            area = Screen.FromControl(form).WorkingArea
            # `x` is a whole device px in the page's px, `start` need not be: rounded apart, each
            # step moves the window by just the device px the page drew the feet for.
            scale = self._pet_scale
            left = self._walk_from[1] + round(x * scale) - round(start * scale)
            form.Left = min(max(left, area.Left), area.Right - form.Width)

        self._on_pet(move)

    def _pet_tuck(self) -> str:
        from System.Drawing import Point  # noqa: PLC0415 platform
        from System.Windows.Forms import Screen  # noqa: PLC0415 platform

        form, side = self._pet.native, [""]

        def tuck() -> None:
            if self._pose != "standing" or self._card:
                return
            scale = self._pet_scale
            area = Screen.FromControl(form).WorkingArea
            middle, y = form.Left + round(PET_SIZE[0] / 2 * scale), form.Top + form.Height // 2
            for name, gap, beyond in (("left", middle - area.Left, area.Left - 2),
                                      ("right", area.Right - middle, area.Right + 1)):
                # Between two screens there is no side to tuck into.
                if gap < TUCK_PX * scale and not Screen.FromPoint(Point(beyond, y)).Bounds.Contains(Point(beyond, y)):
                    form.Left = area.Left if name == "left" else area.Right - form.Width
                    side[0] = name
                    return

        self._on_pet(tuck)
        self._side = side[0]
        return self._side

    # A surface under the figure.

    def _pet_card(self, width: float, height: float, need: float) -> list:
        """As PetApi.card."""
        # A walk under way stops first: its steps would move the window the card resizes.
        self._walking = False
        self._on_pet(lambda: self._fit_card(width, height, need))
        return [self._card, self._drop / self._pet_scale]

    def _fit_card(self, width: float, height: float, need: float) -> None:
        """On the pet's thread: grow its window for a surface `width` by `height` CSS px under the figure, lifted by
        `need`, or with 0 shrink it back to the figure. The window's bottom goes down for it as far as the screen has
        room, and the figure stays where it is on the screen; on the taskbar there is none, and it rises. The window
        grows to the left, or to the right where the screen ends on the left. It is out of sight from here until the
        page is laid out for its new size (_show_grown)."""
        from System.Windows.Forms import Screen  # noqa: PLC0415 platform

        form = self._pet.native
        scale = self._pet_scale
        wide, high = int(PET_SIZE[0] * scale), int(PET_SIZE[1] * scale)
        left = form.Right - wide if self._card == "left" else form.Left
        ground = form.Bottom - self._drop
        grow = bool(width and height and self._pose == "standing")
        if not grow and not self._card:
            return
        self._set_lift(need if grow else 0)
        if not grow:
            stood = self._drop
            self._card, self._drop = "", 0
            self._user32.ShowWindow(self._pet_hwnd, SW_HIDE)
            form.SetBounds(left, ground - high, wide, high)
            self._shape()
            if not stood and not self._hushed:
                # The page is drawn as it is to stay: nothing to wait for.
                self._user32.ShowWindow(self._pet_hwnd, SW_SHOWNOACTIVATE)
            return
        area = Screen.FromControl(form).WorkingArea
        drop = min(round(need * scale), max(0, area.Bottom - ground))
        wide_now = max(wide, math.ceil((width + CARD_SIDE + CARD_EDGE) * scale))
        high_now = max(high, math.ceil((need + PET_FIGURE[1]) * scale))
        self._card_size = (width, height)
        if self._card and drop == self._drop and form.Width >= wide_now and form.Height >= high_now:
            # Room enough as it is: only where the window takes the pointer changes.
            self._shape()
            return
        # Resized while it shows, its see-through parts can come out white (see _attach).
        self._user32.ShowWindow(self._pet_hwnd, SW_HIDE)
        self._card = "left" if left + wide - wide_now >= area.Left else "right"
        self._drop = drop
        form.SetBounds(left + wide - wide_now if self._card == "left" else left, ground + drop - high_now, wide_now, high_now)
        self._shape()

    def _show_grown(self) -> None:
        """Off the pet's thread: its window, out of sight while it changed size, shows once its page is laid
        out that wide and has drawn a frame or two, or after half a second."""
        if self._hushed or self._user32.IsWindowVisible(self._pet_hwnd):
            return
        wide = self._pet.native.Width / self._pet_scale
        began = time.monotonic()
        while time.monotonic() - began < 0.5:
            if abs(float(self._pet.evaluate_js("innerWidth") or 0) - wide) <= 1:
                time.sleep(0.05)
                break
            time.sleep(0.016)
        self._on_pet(lambda: self._hushed or self._user32.ShowWindow(self._pet_hwnd, SW_SHOWNOACTIVATE))

    def _whole(self, left: int, ground: int) -> tuple[int, int]:
        """Where the resting figure's window stands for `left` and the ground it stood on, device px: there while its
        middle is on a screen, else whole on the nearest one; on that one's taskbar if it stood on a taskbar, and at its
        side while it is tucked there: only its head shows, cut off at the side."""
        wide, high = (int(side * self._pet_scale) for side in PET_SIZE)
        x0, y0, x1, y1 = native.work_area(self._user32, (left, ground - high, left + wide, ground))
        if self._bare and self._side:
            left = x0 if self._side == "left" else x1 - wide
        elif not x0 <= left + wide // 2 <= x1:
            left = min(max(left, x0), x1 - wide)
        if ground == self._floor:
            ground = y1
        elif not y0 <= ground - high // 2 <= y1:
            ground = min(max(ground, y0 + high), y1)
        self._floor = y1
        return left, ground

    def _screens_changed(self) -> None:
        """On the pet's thread: a screen went, or it or its taskbar changed size. Windows brings a window with a taskbar
        button back onto what is left, and leaves one without where it was, out of sight."""
        if self._attached or self._dragging:
            return
        form, wide = self._pet.native, int(PET_SIZE[0] * self._pet_scale)
        at = form.Right - wide if self._card == "left" else form.Left, form.Bottom - self._drop
        left, ground = self._whole(*at)
        if (left, ground) != at:
            form.SetBounds(form.Left + left - at[0], form.Top + ground - at[1], form.Width, form.Height)

    def _pet_scaled(self, ratio: float) -> None:
        """As PetApi.scaled. Told as the page loads, before the window is placed, and whenever it changes."""
        from System.Windows.Forms import Screen  # noqa: PLC0415 platform

        def take() -> None:
            of_monitor = native.monitor(self._user32, self._pet_hwnd)[1] if self._pet_hwnd else self._pet.native._scale
            self._pet_text = ratio / of_monitor
            if self._pet_hwnd and abs(ratio - self._pet_scale) > SAME_SCALE:
                self._rescale(ratio)
                if not self._attached:
                    # It grew to the right: whole on the screen again.
                    form = self._pet.native
                    area = Screen.FromControl(form).WorkingArea
                    form.Left = min(max(form.Left, area.Left), area.Right - form.Width)

        self._on_pet(take)

    def _pet_rescaled(self, scale: float, suggested: tuple[int, int, int, int]) -> None:
        """On the pet's thread: it came onto a monitor of another scale."""
        self._rescale(scale * self._pet_text)

    def _rescale(self, scale: float) -> None:
        """On the pet's thread: its window keeps its size in CSS px at another scale,
        on the app window's edge or standing where it stood (its bottom, and the side the figure
        keeps), and most of it on its monitor; cut to the figure again."""
        user32, pet, form = self._user32, self._pet_hwnd, self._pet.native
        old, self._pet_scale = self._pet_scale, scale
        if self._rescaling:
            # Peeking over an app window that lies across two monitors, the new size can put the
            # pet back on the last one: it stays so, until the app window moves again.
            return
        self._rescaling = True
        shown = user32.IsWindowVisible(pet)
        # Resized while it shows, its see-through parts can come out white (see _attach).
        user32.ShowWindow(pet, SW_HIDE)
        if self._attached:
            self._hold()
        else:
            if self._card:
                wide, high = round(form.Width / old * scale), round(form.Height / old * scale)
            else:
                wide, high = int(PET_SIZE[0] * scale), int(PET_SIZE[1] * scale)
            left = form.Right - wide if self._card == "left" else form.Left
            drop = round(self._drop / old * scale)
            bottom = form.Bottom - self._drop + drop
            self._drop = drop
            left, top = native.onto(user32, (left, bottom - high, left + wide, bottom), native.monitor(user32, pet)[0])
            form.SetBounds(left, top, wide, high)
        self._shape()
        self._rescaling = False
        if shown and not self._hushed:
            threading.Thread(target=self._show_grown, name="mibo-card", daemon=True).start()
