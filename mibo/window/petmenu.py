"""The pet's right-click menu and the notification area's on Windows, drawn in the app's own neutral look."""
from __future__ import annotations

import ctypes
import functools
import io
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from mibo.window import petshot

if TYPE_CHECKING:
    from mibo.window.app import AppWindow

# The menu's colours in a light and a dark system theme (back, ink, hover, line, tick): --pa-surface, --pa-ink, --pa-hover
# and --pa-line as they lie on it, and --pa-accent of tokens.css; and how round its hover is (px).
MENU_COLORS = {"light": ("#ffffff", "#1d1d1f", "#f5f5f5", "#ebebeb", "#1f6fd1"),
               "dark": ("#2a2a2d", "#ececef", "#363639", "#3d3d40", "#6aa8f5")}
MENU_ROUND = 6
# A character's round face in the menu, and where the tick of the chosen one and the submenu's chevron begin, from the
# row's right edge (px).
FACE, TICK = 24, 26
_menu_class = None


def _round_corners(hwnd: int) -> None:
    """Windows 11's round corners and its own thin edge for a menu; nothing on Windows 10."""
    dwmapi = ctypes.WinDLL("dwmapi")
    # DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND.
    dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 33, ctypes.byref(ctypes.c_int(2)), 4)


@functools.lru_cache(maxsize=32)
def round_face(picture: Path, changed: float, size: int) -> bytes:
    """The square at the top left of `picture`, where a character's first head is, in a circle of `size` px: a PNG.
    `changed` is the file's own time, so that a picture written anew is read anew."""
    from PIL import Image, ImageDraw  # noqa: PLC0415 heavy

    with Image.open(picture) as whole:
        side = min(whole.size)
        face = whole.convert("RGBA").crop((0, 0, side, side)).resize((size, size), Image.Resampling.LANCZOS)
    # Drawn larger and scaled down, for a smooth edge.
    circle = Image.new("L", (size * 4, size * 4))
    ImageDraw.Draw(circle).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    out = Image.new("RGBA", (size, size))
    out.paste(face, mask=circle.resize((size, size), Image.Resampling.LANCZOS))
    kept = io.BytesIO()
    out.save(kept, "PNG")
    return kept.getvalue()


def _face_of(picture: Path | None, name: str, look):
    """A character's face as a .NET picture; one without a picture shows its initial, as the start screen does."""
    from System.Drawing import (  # noqa: PLC0415 platform
        Bitmap,
        Font,
        Graphics,
        GraphicsUnit,
        RectangleF,
        SolidBrush,
        StringAlignment,
        StringFormat,
        SystemFonts,
    )
    from System.Drawing.Drawing2D import SmoothingMode  # noqa: PLC0415 platform
    from System.IO import MemoryStream  # noqa: PLC0415 platform

    size = round(FACE * look.scale)
    if picture is not None:
        return Bitmap(MemoryStream(round_face(picture, picture.stat().st_mtime, size)))
    face = Bitmap(size, size)
    pen, middle = Graphics.FromImage(face), StringFormat()
    middle.Alignment = middle.LineAlignment = StringAlignment.Center
    pen.SmoothingMode = SmoothingMode.AntiAlias
    pen.FillEllipse(SolidBrush(look.rule), 0, 0, size - 1, size - 1)
    pen.DrawString(name[:1], Font(SystemFonts.MenuFont.FontFamily, size * 0.5, GraphicsUnit.Pixel), SolidBrush(look.ink),
                   RectangleF(0, 0, size, size), middle)
    pen.Dispose()
    return face


def _look_class():
    """The renderer's .NET class: pythonnet makes one of it, once per process."""
    global _menu_class
    if _menu_class is not None:
        return _menu_class
    import clr  # noqa: PLC0415 platform
    from System.Drawing import Pen, Rectangle, SolidBrush  # noqa: PLC0415 platform
    from System.Drawing.Drawing2D import GraphicsPath, SmoothingMode  # noqa: PLC0415 platform
    from System.Windows.Forms import (  # noqa: PLC0415 platform
        TextFormatFlags,
        TextRenderer,
        ToolStripArrowRenderEventArgs,
        ToolStripItemImageRenderEventArgs,
        ToolStripItemRenderEventArgs,
        ToolStripItemTextRenderEventArgs,
        ToolStripProfessionalRenderer,
        ToolStripRenderEventArgs,
        ToolStripSeparatorRenderEventArgs,
    )

    def end(item) -> int:
        """Where a row ends to the eye, in its own px: as far from the menu's right edge as it begins from the left."""
        return min(item.Width, item.Owner.Width - 2 * item.Bounds.Left)

    # pythonnet overrides a protected method only when told its .NET signature.
    def override(kind):
        return clr.clrmethod(None, [kind])

    class MenuLook(ToolStripProfessionalRenderer):
        __namespace__ = "Mibo.Pet"

        def __init__(self):
            pass

        @override(ToolStripRenderEventArgs)
        def OnRenderToolStripBackground(self, e):
            e.Graphics.Clear(self.back)

        @override(ToolStripRenderEventArgs)
        def OnRenderToolStripBorder(self, e):
            # Windows 11 draws its own edge round the rounded window.
            if not self.rounded:
                pen = Pen(self.rule)
                e.Graphics.DrawRectangle(pen, 0, 0, e.ToolStrip.Width - 1, e.ToolStrip.Height - 1)
                pen.Dispose()

        @override(ToolStripRenderEventArgs)
        def OnRenderImageMargin(self, e):
            pass

        @override(ToolStripItemRenderEventArgs)
        def OnRenderMenuItemBackground(self, e):
            if not (e.Item.Selected and e.Item.Enabled):
                return
            inset = round(2 * self.scale)
            box = Rectangle(inset, 0, end(e.Item) - 2 * inset, e.Item.Height)
            path, d = GraphicsPath(), round(MENU_ROUND * 2 * self.scale)
            path.AddArc(box.X, box.Y, d, d, 180, 90)
            path.AddArc(box.Right - d, box.Y, d, d, 270, 90)
            path.AddArc(box.Right - d, box.Bottom - d, d, d, 0, 90)
            path.AddArc(box.X, box.Bottom - d, d, d, 90, 90)
            path.CloseFigure()
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias
            brush = SolidBrush(self.hover)
            e.Graphics.FillPath(brush, path)
            brush.Dispose()
            path.Dispose()

        @override(ToolStripSeparatorRenderEventArgs)
        def OnRenderSeparator(self, e):
            pen = Pen(self.rule)
            middle, side = e.Item.Height // 2, round(10 * self.scale)
            e.Graphics.DrawLine(pen, side, middle, e.Item.Width - side, middle)
            pen.Dispose()

        @override(ToolStripArrowRenderEventArgs)
        def OnRenderArrow(self, e):
            # A small chevron for the submenu, in the text's colour.
            k = self.scale
            box, pen = e.ArrowRectangle, Pen(self.ink, 1.6 * k)
            x, y = end(e.Item) - TICK * k + 14 * k, box.Y + box.Height / 2
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias
            e.Graphics.DrawLine(pen, float(x), y - 3 * k, x + 3 * k, float(y))
            e.Graphics.DrawLine(pen, x + 3 * k, float(y), float(x), y + 3 * k)
            pen.Dispose()

        @override(ToolStripItemTextRenderEventArgs)
        def OnRenderItemText(self, e):
            # In the middle of the row's height, as its face is; the stock one starts at the padding.
            box = Rectangle(e.TextRectangle.X, 0, e.TextRectangle.Width, e.Item.Height)
            TextRenderer.DrawText(e.Graphics, e.Text, e.TextFont, box, self.ink,
                                  e.TextFormat | TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine)

        @override(ToolStripItemImageRenderEventArgs)
        def OnRenderItemImage(self, e):
            # The face alone: the stock one draws a box of the system's blue behind that of a ticked row.
            e.Graphics.DrawImage(e.Image, e.ImageRectangle)

        @override(ToolStripItemImageRenderEventArgs)
        def OnRenderItemCheck(self, e):
            # At the right of the row, whose left has the face.
            k = self.scale
            pen = Pen(self.tick, 1.6 * k)
            x, y = end(e.Item) - TICK * k + 12 * k, e.Item.Height / 2
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias
            e.Graphics.DrawLine(pen, x - 4 * k, float(y), x - k, y + 3 * k)
            e.Graphics.DrawLine(pen, x - k, y + 3 * k, x + 5 * k, y - 3 * k)
            pen.Dispose()

    _menu_class = MenuLook
    return _menu_class


def _look(scale: float):
    """A renderer that draws the menu flat, with a rounded hover, thin rules between groups, and the
    system's light or dark theme; `scale` device px per px, the monitor's where the menu shows."""
    from System.Drawing import ColorTranslator  # noqa: PLC0415 platform

    from mibo.system import win32  # noqa: PLC0415 platform

    look = _look_class()()
    look.back, look.ink, look.hover, look.rule, look.tick = (
        ColorTranslator.FromHtml(value) for value in MENU_COLORS["dark" if win32.dark_apps() else "light"])
    # Windows 11 (build 22000 on) rounds the menu itself (_round_corners).
    look.rounded = sys.getwindowsversion().build >= 22000
    look.scale = scale
    return look


def _px(scale: float, *sizes: float):
    from System.Windows.Forms import Padding  # noqa: PLC0415 platform
    return Padding(*(round(size * scale) for size in sizes))


def _item(look, label: str, handler=None, tag: str = "", over: float = 6):
    """A row of a menu drawn by `look`."""
    from System.Windows.Forms import ToolStripMenuItem  # noqa: PLC0415 platform
    entry = ToolStripMenuItem(label)
    # Rows 32 px high at 100 %, 36 with a face.
    entry.ForeColor, entry.Padding = look.ink, _px(look.scale, 4, over, 4, over)
    if handler is not None:
        entry.Click += handler
    entry.Tag = tag
    return entry


def _strip(look, groups):
    """The menu of `groups` of rows, a thin rule between two."""
    from System.Drawing import Font, Size, SystemFonts  # noqa: PLC0415 platform
    from System.Windows.Forms import ContextMenuStrip, Padding, ToolStripSeparator  # noqa: PLC0415 platform

    scale, menu = look.scale, ContextMenuStrip()
    menu.Renderer, menu.ShowImageMargin = look, False
    # WinForms on the .NET Framework sizes a font by the main monitor's scale, wherever the menu shows.
    menu.Font = Font(SystemFonts.MenuFont.FontFamily, 9 * scale * 96 / ctypes.windll.user32.GetDpiForSystem())
    menu.Padding, menu.MinimumSize = _px(scale, 3, 4, 3, 4), Size(round(148 * scale), 0)
    for i, group in enumerate(groups):
        if i:
            menu.Items.Add(ToolStripSeparator())
        for entry in group:
            menu.Items.Add(entry)
    # WinForms makes the rows as wide as the longest one, the menu's own least width or not: a short menu's are widened.
    rows = [entry for group in groups for entry in group]
    short = max(0, round(142 * scale) - max(entry.GetPreferredSize(Size.Empty).Width for entry in rows))
    for entry in rows:
        pad = entry.Padding
        entry.Padding = Padding(pad.Left, pad.Top, pad.Right + short, pad.Bottom)
    _round_corners(menu.Handle.ToInt64())
    return menu


def tray(owner: AppWindow, scale: float):
    """The notification area's menu, on the window's thread, for a monitor of `scale`: the app, its settings, the pet shown
    or hidden, quitting."""
    words, look = owner.words(), _look(scale)
    item = functools.partial(_item, look)
    groups = [(item(words["open"], owner._open_click), item(words["settings"], owner._settings_click))]
    if owner.pet:
        # Turned off, or out of sight while something fills the screen.
        away = owner._pet_off or owner._hushed
        groups.append((item(words["pet"], owner._pet_click) if away else item(words["hide"], owner._tuck_click),))
    return _strip(look, (*groups, (item(words["quit"], owner._quit_click),)))


def _menu(owner: AppWindow, snoozed: bool):
    """The pet's menu, on its thread, in groups: the app and its settings; a find now, or none for an hour; the
    characters by their faces; hiding the pet; quitting."""
    from System.Windows.Forms import ToolStripItemImageScaling  # noqa: PLC0415 platform

    words, look = owner.words(), _look(owner._pet.native._scale)
    item, px = functools.partial(_item, look), functools.partial(_px, look.scale)
    people = item(words["characters"])
    people.DropDown.Renderer, people.DropDown.Padding = look, px(3, 4, 3, 4)
    current = owner.figure()
    for key, label, picture in owner.figures():
        entry = item(label, owner._figure_click, key, 4)
        entry.Image, entry.ImageScaling = _face_of(picture, label, look), getattr(ToolStripItemImageScaling, "None")
        entry.Checked = key == current
        people.DropDownItems.Add(entry)
    menu = _strip(look, (
        (item(words["open"], owner._open_click), item(words["settings"], owner._settings_click)),
        (item(words["bring"], owner._bring_click),
         item(words["unsnooze"], owner._snooze_click, "off") if snoozed
         else item(words["snooze"], owner._snooze_click, "on")),
        # Mibo alone is no choice.
        (*([people] if people.DropDownItems.Count > 1 else []), item(petshot.label(), owner._share_click), item(words["hide"], owner._tuck_click)),
        (item(words["quit"], owner._quit_click),),
    ))
    _round_corners(people.DropDown.Handle.ToInt64())
    return menu


def show(owner: AppWindow) -> None:
    """The pet's menu at the cursor."""
    snoozed = bool(owner._pet.evaluate_js("petSnoozed()"))

    def make() -> None:
        from System.Windows.Forms import Cursor  # noqa: PLC0415 platform

        # Made anew each time: the tick moves with the character chosen, the label with the snooze.
        if owner._pet_strip is not None:
            owner._pet_strip.Dispose()
        owner._pet_strip = _menu(owner, snoozed)
        # A menu with no foreground window behind it stays open when clicked away from.
        ctypes.windll.user32.SetForegroundWindow(owner._pet.native.Handle.ToInt64())
        owner._pet_strip.Show(Cursor.Position)

    owner._on_pet(make)
