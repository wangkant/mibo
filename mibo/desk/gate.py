"""The fixed line, in another program, between what the character may do by
itself and what goes to the reviewer or the person, drawn by a control's
structure and the key pressed, never by what anything is called.

Free is only what changes nothing outside the window; the rest is named by structure or key, else "press"."""
from __future__ import annotations

import os
import re

from mibo.see.cost import read_onto as read_onto  # re-export: floors
from mibo.see.cost import reviewed_as as reviewed_as  # re-export: floors
from mibo.shell.paths import names_share

KINDS = ("send", "delete", "recycle", "file", "open", "order", "account", "grant", "bind", "setting", "print",
         "submit", "press")
# A Win32 dialog's Cancel by its control id (winuser.h: IDCANCEL 2, a value MessageBox returns:
# learn.microsoft.com/windows/win32/api/winuser/nf-winuser-messagebox), which UI Automation gives as the
# AutomationId of a dialog's control in every display language.
CANCEL_IDS = frozenset({"2"})
# The shell's views of files and folders (File Explorer and the common file dialog).
SHELL_CLASSES = {"UIItem", "UIItemsView", "UIProperty", "SysTreeView32", "DirectUIHWND", "ShellTabWindowClass"}


def _chain(node) -> list:
    out = []
    while node is not None:
        out.append(node)
        node = node.parent
    return out


def in_shell_view(node) -> bool:
    return any(n.cls in SHELL_CLASSES for n in _chain(node))


def _in_combo(node) -> bool:
    return any(n.role == "combobox" for n in _chain(node))


def press(node, main: bool, folder_item: bool | None = None, do: str = "invoke", typed: bool = False,
          option: bool = False) -> tuple[str, str]:
    """(kind, why) of pressing `node` (`do`: invoke, click, toggle, select, expand, collapse, menu): kind "" when
    it is free, which only its structure makes it; its name is never read. `main` is whether its window is the
    program's target window rather than a dialog it opened, `folder_item` for a shell item whether it is a folder
    (None: not known), `typed` whether this task typed into a one-line field of that window, `option` whether a
    select names an option of a list or a combo box."""
    name = " ".join(str(node.name or "").split())[:200]
    patterns = node.patterns or []
    if node.role in ("listitem", "treeitem", "row") and in_shell_view(node):
        if do in ("select", "expand", "collapse", "menu"):
            return "", "selecting or unfolding an item"
        return ("", "a folder opens in the same window") if folder_item else (
            "open", f"{name!r} is a file (or not known to be a folder): opening it starts its program")
    if do == "menu":
        return "", "a right-click menu only shows its commands, each judged as it is pressed"
    # UI Automation's ExpandCollapse only shows or hides children; Invoke runs the control's command, and a split
    # control has both (learn.microsoft.com/windows/win32/winauto/uiauto-implementingexpandcollapse).
    if do in ("expand", "collapse"):
        if "invoke" not in patterns:
            return "", "unfolding or folding a control that runs no command"
    elif do == "select":
        # Selecting a radio button or a combo box's option applies a choice; a list's, a tree's or a tab row's own
        # item that runs no command only shows it (SelectionItem: .../uiauto-implementingselectionitem).
        if (node.role in ("listitem", "treeitem", "tab") and "invoke" not in patterns and not option
                and not _in_combo(node)):
            return "", "selecting an item of a list, a tree or a row of tabs"
    # A click in a field puts the caret there; a submenu that runs no command only opens. One on a document lands on
    # whatever it shows at that point (a page's own button), so it is a press.
    elif node.role == "textbox" or (node.role == "menuitem" and "expand" in patterns and "invoke" not in patterns):
        return "", "putting the caret in a field, or opening a submenu"
    if typed and node.role == "button":
        return "submit", f"{name!r} in a window where this task typed into a field: it may send what was typed"
    if not main and _dialog_button(node, CANCEL_IDS):
        return "", "the dialog's Cancel, by its control id: it closes the dialog"
    return "press", f"pressing {name!r} may change or send something: its structure does not show what it does"


# Keys that open the selected item of a file view: Enter, and Enter with Ctrl or Shift, which File Explorer also takes
# as opening it (the runners started a selected program so, run 53097832770).
SHELL_OPENS = frozenset({"enter", "ctrl+enter", "shift+enter", "ctrl+shift+enter"})
# Keys that only move about: in a money or agent program every other key may act at once (hands.Hands._key).
NAVIGATION = frozenset({"arrowup", "arrowdown", "arrowleft", "arrowright", "tab", "shift+tab", "pageup", "pagedown",
                        "home", "end", "escape"})


def field_of(node) -> tuple:
    """A field as a task's typing remembers it: its window, its own window handle, its role and its name."""
    return node.top, node.hwnd, node.role, node.name


def key(keys: str, focused, title: str, main: bool) -> tuple[str, str]:
    """(kind, why) of one keystroke, by the key and where the focus is."""
    k = keys.replace(" ", "").lower()
    role = focused.role if focused is not None else ""
    name = " ".join(str(getattr(focused, "name", "") or "").split())[:120]
    editing = role in ("textbox", "document")
    if focused is not None and in_shell_view(focused) and role != "textbox" and k in SHELL_OPENS:
        return "open", f"{keys} opens the selected item"
    if k in ("ctrl+enter", "alt+s", "ctrl+shift+enter"):
        return "send", f"{keys} sends in most programs"
    if k == "ctrl+s":
        return "file", f"{keys} saves, overwriting the file ({title[:60]!r})"
    if k == "ctrl+p":
        return "print", f"{keys} prints"
    if focused is not None and in_shell_view(focused):
        if k == "shift+delete":
            return "delete", f"{keys} deletes the selected files for good, past the Recycle Bin"
        if k in ("delete", "ctrl+d"):
            return "recycle", f"{keys} moves the selected files to the Recycle Bin"
        if k in ("ctrl+v", "ctrl+shift+v", "ctrl+z", "ctrl+y"):
            return "file", f"{keys} in a file view pastes, moves back or redoes files"
        if k == "enter" and role == "textbox":
            return "file", "Enter renames the file"
    if k in ("delete", "shift+delete") and not editing:
        return "delete", f"{keys} deletes {name or 'the selected item'!r}"
    if k in ("enter", "space"):
        if role in ("button", "menuitem", "link", "checkbox", "radio", "listitem", "treeitem", "tab"):
            return press(focused, main)
        if role == "document" or (role == "textbox" and focused.hwnd and _multiline(focused.hwnd)):
            return "", "a new line in a document"
        if role == "textbox" and k == "enter":
            return "submit", f"Enter in {name or 'a field'!r} submits or sends what it holds"
    if not main and not editing and (k == "enter" or re.fullmatch(r"(?:alt\+)?(?:.|numpad\d)", k)):
        # In a dialog Enter presses its default button, and a letter one by its access key (DM_GETDEFID and
        # mnemonics: learn.microsoft.com/windows/win32/dlgbox/dlgbox-programming-considerations): which one, and
        # what it confirms, is not read here.
        return "press", f"{keys} may press a button of the dialog"
    return "", "moving about or editing"


def set_text(node, main: bool = True) -> tuple[str, str]:
    """(kind, why) of putting text into a field: a file's name in a file view renames the file at once; a field of a
    dialog or another window than the task's own is read by the reviewer [own choice], since what it holds may apply
    as it is typed or left. Typing into a field of the task's own window stays free: what applies it there is a
    press or a key, which is judged."""
    if in_shell_view(node) and (node.role in ("listitem", "row", "treeitem") or node.cls == "UIProperty"
                                or (node.parent is not None and node.parent.role == "listitem")):
        return "file", "setting an item's name in a file view renames the file"
    if not main:
        return "press", "typing into a field of a dialog or another window: it may apply as it is typed or left"
    return "", "typing into a field"


def address_ok(text: str) -> bool:
    """File Explorer's address bar runs what is typed into it: only an existing folder of this computer may go there,
    as a share is reached the moment it is looked at (the open tool asks first)."""
    return not names_share(text) and os.path.isdir(os.path.expandvars(text.strip().strip('"')))


def _dialog_button(node, ids: frozenset) -> bool:
    """A button of a Win32 dialog (window class #32770) whose control id is one of `ids`: a control with a window
    of its own, as an element drawn inside one (a page the dialog shows) takes any id its author gives it."""
    return node.role == "button" and bool(node.hwnd) and node.auto in ids and _common_dialog(node.top)


def _common_dialog(hwnd: int) -> bool:
    from mibo.system import win32  # noqa: PLC0415 platform
    return win32.class_of(hwnd) == "#32770"


def _multiline(hwnd: int) -> bool:
    from mibo.system import win32  # noqa: PLC0415 platform
    return win32.multiline(hwnd)
