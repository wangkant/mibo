"""Where the pane's WebView lies in the app window (browser.Pane): over the space the app page keeps under the
pane's bar, cut away under whatever of the app page lies over it, over the whole window for a video in full screen.
While the pane is in front the window is as wide as a site and the chat beside it want, where the screen allows
(`_room`); the size the person gave the window while a site was in front is kept."""
from __future__ import annotations

import ctypes
import math

# [own choice] The share of its screen's width the window grows to by itself when a page comes to the front (the
# desktop stays in sight at its sides, as beside a browser window that is not maximized), and the shape (width over
# height) it then takes: a window widened for a page is made taller with it.
ROOM_SHARE = 0.9
ROOM_SHAPE = 1.6


def roomed(form: tuple[int, int], wide: int, least: int, area: tuple[int, int],
           kept: tuple[int, int] | None) -> tuple[int, int]:
    """The size, in form px, a window of size `form` takes on work area `area`: `kept` (no narrower than `least`),
    else `wide` up to ROOM_SHARE of the screen or `least`; never smaller than it is nor grown past the screen."""
    width = max(kept[0], least) if kept else min(wide, max(round(area[0] * ROOM_SHARE), least))
    width = max(form[0], min(width, area[0]))
    high = kept[1] if kept else round(width / ROOM_SHAPE) if width > form[0] else form[1]
    return width, max(form[1], min(high, area[1]))


class PlacedPane:
    """The part of browser.Pane that places its WebView and sizes the window for it; `place` and `room` come from
    any thread, the rest runs on the form's."""

    def place(self, box: list, scale: float, cuts: list) -> None:
        self.ui(lambda: self._place(box, scale, cuts))

    def room(self, wide: float, least: float, scale: float) -> None:
        self.ui(lambda: self._room(wide, least, scale))

    def rescale(self, factor: float) -> None:
        """On the form's thread: the window came onto a monitor of another scale (`factor` times the
        last). The page's CSS px stay as they were, so it may not say where the pane is again."""
        if self._box is not None:
            self._place(self._css, self._scale * factor, self._cuts)

    def _place(self, box: list, scale: float, cuts: list) -> None:
        """The page's pane moved or changed size, or part of the app page came over it (`cuts`: [x, y, wide,
        high, radius] in CSS px, from its corner): the WebView follows, made the first time."""
        from System.Drawing import Rectangle  # noqa: PLC0415 platform
        if self._tab is None:
            return
        # The app page fills the form; its CSS px times its device pixel ratio make form px.
        origin = self.form.browser.webview.Location
        x, y, wide, high = (round(v * scale) for v in box)
        self._box = Rectangle(origin.X + x, origin.Y + y, max(wide, 1), max(high, 1))
        if cuts != self._cuts:
            self._cuts_before = [*self._cuts_before[-3:], (ctypes.windll.kernel32.GetTickCount(), self._cuts)]
        self._css, self._scale, self._cuts = box, scale, cuts
        if self._view is None:
            # An empty tab (Ctrl+T, the private button) waits for an address.
            if not self._tab.pending:
                return
            self._make(self._tab)
        elif not self._full:
            self._view.Bounds = self._box
        self._cut()
        self._zoom()

    def _cut(self) -> None:
        """Under the chat laid over the page, or the bar's suggestions, the WebView is cut away, not made smaller:
        the site keeps its width and its layout, and the app page shows where it is cut. Whole again in full
        screen and with nothing over it."""
        from System.Drawing import Rectangle, Region  # noqa: PLC0415 platform
        from System.Drawing.Drawing2D import GraphicsPath  # noqa: PLC0415 platform
        if self._cuts and not self._full:
            region = Region(Rectangle(0, 0, self._box.Width, self._box.Height))
            for cut in self._cuts:
                x, y, wide, high, radius = (round(v * self._scale) for v in cut)
                if radius <= 0:
                    region.Exclude(Rectangle(x, y, wide, high))
                    continue
                path, across = GraphicsPath(), min(2 * radius, wide, high)
                for at_x, at_y, start in ((x, y, 180), (x + wide - across, y, 270),
                                          (x + wide - across, y + high - across, 0), (x, y + high - across, 90)):
                    path.AddArc(Rectangle(at_x, at_y, across, across), start, 90)
                path.CloseFigure()
                region.Exclude(path)
            self._view.Region = region
        else:
            self._view.Region = None

    def _room(self, wide: float, least: float, scale: float) -> None:
        """The pane came to the front and its page asks for a window `wide` of its CSS px wide, and no narrower
        than `least` where the screen holds that (`roomed`); with 0 the pane left the front. The window grows once
        and never gets smaller; the size the person gave it while a site was in front (KEPT) is used instead of the
        page's. When the pane leaves the front the window takes back the size it had for the chat. Not while
        maximized or in full screen."""
        from System.Drawing import Point, Rectangle, Size  # noqa: PLC0415 platform
        from System.Windows.Forms import FormWindowState, Screen  # noqa: PLC0415 platform
        form, unit = self.form, self.form._scale
        if form.WindowState != FormWindowState.Normal or self._full:
            return
        if not wide:
            grown, self._roomed = self._roomed, None
            if grown is not None:
                left, top, was_wide, was_high = grown["before"]
                # Where it stood, unless the person moved it since.
                at = Point(left, top) if form.Location.Equals(grown["at"]) else form.Location
                form.Bounds = Rectangle(at, Size(round(was_wide * unit), round(was_high * unit)))
            return
        if self._roomed is not None:
            return
        area = Screen.FromControl(form).WorkingArea
        # The page counts its own CSS px inside the window; the frame around them is the form's.
        frame = form.Width - form.ClientSize.Width
        kept = self._kept["size"]
        size = Size(*roomed((form.Width, form.Height), math.ceil(frame + wide * scale), math.ceil(frame + least * scale),
                            (area.Width, area.Height), (round(kept[0] * unit), round(kept[1] * unit)) if kept else None))
        # It grows to the right and down; a window that stood on its screen is moved back only as far as keeps it there.
        left = min(form.Left, max(area.Left, area.Right - size.Width)) if form.Right <= area.Right else form.Left
        top = min(form.Top, max(area.Top, area.Bottom - size.Height)) if form.Bottom <= area.Bottom else form.Top
        self._roomed = {"before": (form.Left, form.Top, form.Width / unit, form.Height / unit), "at": Point(left, top),
                        "size": [round(size.Width / unit), round(size.Height / unit)]}
        form.Bounds = Rectangle(Point(left, top), size)

    def _resize_end(self, sender, args) -> None:
        """The person let go of the window's edge with a site in front: that size is the one sites get from now on."""
        from System.Windows.Forms import FormWindowState  # noqa: PLC0415 platform
        form, roomed = self.form, self._roomed
        if roomed is None or form.WindowState != FormWindowState.Normal:
            return
        size = [round(form.Width / form._scale), round(form.Height / form._scale)]
        if max(abs(size[0] - roomed["size"][0]), abs(size[1] - roomed["size"][1])) > 2:
            roomed["size"] = self._kept["size"] = size
            self._keep()

    def _full_screen(self, sender, args) -> None:
        """A video's full screen is the whole monitor's: the window covers it (`full`, then `cover`)."""
        self.full(sender, bool(sender.ContainsFullScreenElement))

    def shows(self, core) -> bool:
        return self._core is not None and core is not None and self._core.Equals(core)

    def cover(self, mine: bool | None) -> None:
        """The window went full screen: for the pane's own video (True) its WebView covers the whole
        window; for the page's player (False) it steps out of the way. None: back where the page keeps it."""
        if self._view is None:
            return
        self._full = mine is True
        if mine:
            self._view.Bounds = self.form.ClientRectangle
            self._view.BringToFront()
        else:
            self._view.Visible = mine is None and not self._quieted and not self._hidden
            if self._box is not None:
                self._view.Bounds = self._box
        self._cut()
        # A video full screen is at 1; back in the pane, its own zoom again.
        self._zoom()
