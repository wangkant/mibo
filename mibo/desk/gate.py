"""The fixed line, in another program, between what the character may do by
itself and what goes to the reviewer or the person, drawn by a control's
structure and the key pressed, never by what anything is called.

Free is only what structure shows changes nothing outside the window: a look,
a scroll, moving the focus, opening a right-click menu or a submenu, unfolding
or folding a control that runs no command (no Invoke pattern), selecting an
item of a list, a tree or a row of tabs that runs no command and is no combo
box's, an item of a file view, opening a folder there, typing into a field of
the task's own window that holds no secret or clicking in one, a key that
moves about or edits, and the Cancel of a dialog the program opened, known by
its control id, when the task typed nothing there. A radio button, a combo
box's option, an item that also runs a command and a split menu item's command
apply something, so the reviewer reads them, as it reads typing into a dialog
or another window, whose field may apply as it is typed or left. No name frees
a press, as in Claude Cowork "an automated check also reviews Claude's actions
before they run".

Code names an act only where structure or a key says what it is: in the
shell's file views a file pressed or entered opens in its program ("open"),
Delete moves the selection to the Recycle Bin ("recycle"), Shift+Delete
deletes it for good ("delete"), a paste, an undo or a new name changes files
("file"); Ctrl+S writes the file and Ctrl+P prints; Ctrl+Enter sends; a button
in a window where the task typed into a field, and Enter in a one-line field,
submit what was typed ("submit"). Every other press is "press".

No list of words reads what a control does, in any display language, as a
page's press is read since its vocabularies went (web/gate.py). What a press
really does and what it costs the person is the reviewer's reading, in
automatic review, of its name, its window's title and, for a dialog, the
dialog's words (safety/review.py `does`, `costly`; Claude Code's auto mode leaves
the same to its classifier): a press it reads as paying, deleting for good or
throwing away unsaved work, changing an account or a setting, granting access
or binding the person becomes that cost's card (`read_onto`), asked every
time, with no always-allow and reached by no earlier yes (cardwait.reaches),
and one it gave no full reading of is asked on its own. With no reviewer (the
person's Ask every time for the program) every such press is asked of the
person. A press nothing here reads is judged as an outward act
(`reviewed_as`), so it is held like one once the turn read material and the
person's words do not name the window (crossing.held).
"""
from __future__ import annotations

import os
import re

from mibo.safety.cardwait import UNREAD, reviewed_risk
from mibo.web.opoutside import costly_read

KINDS = ("send", "delete", "recycle", "file", "open", "order", "account", "grant", "bind", "setting", "print",
         "submit", "press")
# A Win32 dialog's Cancel by its control id (winuser.h: IDCANCEL 2, a value MessageBox returns:
# learn.microsoft.com/windows/win32/api/winuser/nf-winuser-messagebox), which UI Automation gives as the
# AutomationId of a dialog's control in every display language.
CANCEL_IDS = frozenset({"2"})
# The shell's views of files and folders (File Explorer and the common file dialog).
SHELL_CLASSES = {"UIItem", "UIItemsView", "UIProperty", "SysTreeView32", "DirectUIHWND", "ShellTabWindowClass"}
# The key of a cost-only reading (`cost_action`); review.messages shows the reviewer named fields alone, never it.
COST_ONLY = "cost_only"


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
        if k == "enter":
            return "open", "Enter opens the selected item"
    if k in ("delete", "shift+delete") and not editing:
        return "delete", f"{keys} deletes {name or 'the selected item'!r}"
    if k in ("enter", "space"):
        if role in ("button", "menuitem", "link", "checkbox", "radio", "listitem", "treeitem", "tab"):
            return press(focused, main)
        if role == "document" or (role == "textbox" and focused.hwnd and _multiline(focused.hwnd)):
            return "", "a new line in a document"
        if role == "textbox" and k == "enter":
            return "submit", f"Enter in {name or 'a field'!r} submits or sends what it holds"
    if not main and not editing and (k == "enter" or re.fullmatch(r"(?:alt\+)?[a-z0-9]", k)):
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
    """File Explorer's address bar runs what is typed into it: only an existing folder may go there."""
    return os.path.isdir(os.path.expandvars(text.strip().strip('"')))


def reviewed_as(kind: str) -> str:
    """The kind an act goes to the reviewer as. A press nothing here reads may send something out of the window:
    it is judged as an outward act, and so held as one once the turn read material and the person's words do not
    name the window (crossing.held)."""
    return "outward" if kind == "press" else kind


def cost_unread(verdict) -> bool:
    """Code's floor asked about the act before the reviewer was reached (the turn read material and the window is
    not named, a link the person did not give): nobody has read what it costs yet. The gate then asks the reviewer
    for that reading alone, as a plain press with no text (`cost_action`), for the card: without it a payment
    would be asked as an ordinary step, which an earlier yes of the turn reaches."""
    return verdict is not None and verdict.by == "code" and verdict.decision == "ask" and verdict.key != "cap"


def cost_action(action: dict) -> dict:
    """`action` as the reviewer is shown it for its cost alone: a press, which code's floor on an outward act and
    on outgoing text does not stop. COST_ONLY marks it for a tally of its own (desk/panel.Desk.review): nothing is
    passed by it, so it spends none of the day's passes and counts in no row of refusals."""
    return {**action, "kind": "press", "text": "", COST_ONLY: True}


def risk_read(kind: str, read) -> str:
    """The risk a press is asked as by the reviewer's reading of it (cardwait.reviewed_risk): the cost it read, on
    its own when it gave no full reading or code's floor stopped that reading too, else as its kind."""
    return UNREAD if cost_unread(read) else reviewed_risk(kind, read)


def read_onto(card: dict, verdict) -> str:
    """The reviewer's reading of an act put onto its card as a page's card takes it (web/opoutside.costly_read):
    what the act does; a cost it read makes the card that cost's, asked every time and reached by no earlier yes
    (cardwait.reaches); a reviewer that gave no full reading, or was not reached for one, leaves the card unread.
    `verdict` is None when nobody reviewed it. The card's kind then."""
    if verdict is not None:
        costly_read(card, {"does": verdict.does, "costly": verdict.costly,
                           "unread": verdict.unread or cost_unread(verdict)})
    return card["kind"]


def _dialog_button(node, ids: frozenset) -> bool:
    """A button of a Win32 dialog (window class #32770) whose control id is one of `ids`: a control with a window
    of its own, as an element drawn inside one (a page the dialog shows) takes any id its author gives it."""
    return node.role == "button" and bool(node.hwnd) and node.auto in ids and _common_dialog(node.top)


def _common_dialog(hwnd: int) -> bool:
    from mibo.system import win32
    return win32.class_of(hwnd) == "#32770"


def _multiline(hwnd: int) -> bool:
    from mibo.system import win32
    return win32.multiline(hwnd)
