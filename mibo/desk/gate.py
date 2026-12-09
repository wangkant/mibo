"""The fixed line, in another program, between what the character may do by
itself and what goes to the reviewer or the person.

Free is only what a control's structure shows changes nothing outside the
window: a look, a scroll, moving the focus, unfolding or folding a control (a
menu, a tree, a combo box), selecting an item, opening a folder in a file view,
typing into a field that holds no secret or clicking in one, a key that moves
about or edits, and the Cancel of a dialog the program opened, known by its
control id, when the task typed nothing there. No name frees a press: a
control called Search, Close, Copy or "Options..." is pressed on the
reviewer's pass like any other, as in Claude Cowork "an automated check also
reviews Claude's actions before they run".

The floor, the costly kinds (cardwait.COSTLY), asks the person in the chat
every time: a delete nothing restores (Shift+Delete, a program's own delete,
emptying the Recycle Bin) or throwing away unsaved work, buying, changing an
account, granting access, a binding submission, changing a setting of the
program. A delete in a file view goes to the Recycle Bin ("recycle") and opening
a file starts its program ("open"): each is asked as its own risk unless the
reviewer passes it. Code names these where it can, and a name only ever adds a
question: the browser gate's floor vocabularies (web/gate.py) by a control's
name, Enter and the Delete key by where the focus is, the shell's file views, a
dialog's confirming button (by its words, or by its control id in any display
language) by what the dialog says, and a program's settings window.

The reviewer judges every other press, when the mode is automatic review, and
reads what it costs: a cost it reads (review.py `costly`) makes the card that
cost's, asked every time as the floor is (`read_onto`), so a control the
vocabularies do not name, in any display language, is still the person's when
it pays, deletes, changes the account or a setting. Writing or replacing a
file (file) and printing (print) are named for it; the send, post, comment and
like words, a button in a window where the task typed into a field (submit),
and Enter or Ctrl+Enter in a one-line field are readings of the one kind
"outward" (review.judged), passed as a hint and naming the question, never
deciding whether it goes; and a press nothing here reads (press) is judged as
an outward act too (`reviewed_as`), so it is held like one once the turn read
material and the person's words do not name the window (crossing.held). It
errs inclusive: a false positive costs one review or one question.
"""
from __future__ import annotations

import os
import re

from ..cardwait import costly
from ..web import gate as web
from ..web.opoutside import costly_read

KINDS = ("send", "post", "delete", "recycle", "file", "open", "order", "account", "grant", "bind", "setting", "print",
         "submit", "press")
FILE_WORDS = web._words(
    ["save", "save as", "save all", "replace", "overwrite", "move", "move to", "move here", "paste", "rename",
     "cut and paste", "replace the file", "replace the files", "keep both"],
    ["保存", "另存为", "全部保存", "替换", "覆盖", "移动", "移动到", "粘贴", "重命名", "替换目标中的文件"])
DISCARD_WORDS = web._words(["don't save", "do not save", "discard", "discard changes", "revert"],
                           ["不保存", "放弃", "放弃更改", "还原"])
PRINT_WORDS = web._words(["print", "print now"], ["打印"])
OPEN_WORDS = web._words(["open", "run", "launch", "open with"], ["打开", "运行", "启动", "打开方式"])
SETTINGS_WORDS = re.compile(r"settings|options|preferences|properties|configuration|设置|选项|首选项|偏好|属性|配置",
                            re.I)
CONFIRM = re.compile(r"^(?:ok|okay|yes|continue|confirm|apply|done|finish|确定|是|继续|确认|应用|完成)(?:\b|$|\s*\()",
                     re.I)
# A Win32 dialog's own buttons by their control ids (winuser.h: IDOK 1, IDCANCEL 2, IDYES 6, IDNO 7, the values
# MessageBox returns: learn.microsoft.com/windows/win32/api/winuser/nf-winuser-messagebox), which UI Automation
# gives as the AutomationId of a dialog's control in every display language: the ones that confirm, and Cancel.
CONFIRM_IDS = frozenset({"1", "6", "7"})
CANCEL_IDS = frozenset({"2"})
# A delete past the Recycle Bin, by its words; one into it.
FOR_GOOD = re.compile(r"permanent|for good|永久|彻底|徹底", re.I)
TO_BIN = re.compile(r"\b(?:move|send)\b.{0,60}\bto\s+the\s+recycle\s+bin|(?:移动?到|移至|放入)回收站", re.I)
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


def in_settings(node, title: str) -> bool:
    return bool(SETTINGS_WORDS.search(title)) or any(
        n.role in ("window", "pane", "group", "tablist", "tab") and SETTINGS_WORDS.search(n.name)
        for n in _chain(node)[1:])


def by_name(name: str) -> tuple[str, str] | None:
    """The kind a control's name alone gives, in another program: the floor kinds first, then file and print,
    then the readings of an outward act (send, post)."""
    if web.PAY_WORDS.search(name):
        return "order", f"the name {name!r} is payment vocabulary"
    if DISCARD_WORDS.search(name):
        return "delete", f"{name!r} throws away unsaved work"
    if TO_BIN.search(name) and not FOR_GOOD.search(name):
        return "recycle", f"{name!r} moves files to the Recycle Bin"
    if web.DELETE_WORDS.search(name) or re.search(r"recycle bin|回收站", name, re.I):
        return "delete", f"the name {name!r} is destructive vocabulary"
    if web.ACCOUNT_WORDS.search(name):
        return "account", f"the name {name!r} changes an account"
    if web.GRANT_WORDS.search(name):
        return "grant", f"the name {name!r} grants access"
    if web.BIND_WORDS.search(name):
        return "bind", f"the name {name!r} signs or files a binding submission"
    if PRINT_WORDS.search(name):
        return "print", f"the name {name!r} prints"
    if FILE_WORDS.search(name):
        return "file", f"the name {name!r} writes, moves or replaces files"
    if web.SEND_WORDS.search(name):
        return "send", f"the name {name!r} sends"
    if web.POST_WORDS.search(name) or web.COMMENT_WORDS.search(name) or web.LIKE_WORDS.search(name) or (
            web.LIKE_EXACT.match(name.strip())):
        return "post", f"the name {name!r} posts or reacts in public"
    return None


def press(node, title: str, main: bool, dialog_text: str, folder_item: bool | None = None, do: str = "invoke",
          program: str = "", typed: bool = False) -> tuple[str, str]:
    """(kind, why) of pressing `node` (`do`: invoke, click, toggle, select, expand, collapse): kind "" when it
    is free, which only its structure makes it; a name can only make it a kind that asks or is reviewed, and
    what nothing here reads is "press". `title` is its window's title, `main` whether that is the program's
    target window rather than a dialog it opened, `dialog_text` the words of that dialog, `folder_item` for a
    shell item whether it is a folder (None: not known), `program` the executable's file name, `typed` whether
    this task typed into a one-line field of that window."""
    name = " ".join(str(node.name or "").split())[:200]
    unfolds = do in ("select", "expand", "collapse")
    if node.role in ("listitem", "treeitem", "row") and in_shell_view(node):
        if unfolds:
            return "", "selecting or unfolding an item"
        return ("", "a folder opens in the same window") if folder_item else (
            "open", f"{name!r} is a file (or not known to be a folder): opening it starts its program")
    worded = bool(CONFIRM.search(name))
    settings = in_settings(node, title)
    if settings and (node.role in ("checkbox", "radio", "combobox", "slider", "listitem") or worded
                     or FILE_WORDS.search(name)):
        return "setting", f"{name!r} in the program's settings ({title[:60]!r})"
    if (program == "explorer.exe" or in_shell_view(node)) and web.DELETE_WORDS.search(name) and not (
            FOR_GOOD.search(name) or re.search(r"recycle bin|回收站", name, re.I)):
        return "recycle", f"{name!r} in File Explorer moves the selected files to the Recycle Bin"
    named = by_name(name)
    if named:
        return named
    # A button no word above names that confirms by its control id: in the settings as a worded one; in a dialog
    # it takes a costly kind from the dialog's words, and what else it confirms is the reviewer's reading of them.
    by_id = not worded and _dialog_button(node, CONFIRM_IDS)
    if by_id and settings:
        return "setting", f"{name!r} confirms in the program's settings ({title[:60]!r})"
    if not main and (worded or by_id):
        said = by_name(dialog_text) if dialog_text else None
        if said and (worded or costly(said[0])):
            return said[0], f"{name!r} confirms a dialog that says: {dialog_text[:120]!r}"
        if worded and re.search(r"replace|overwrite|already exists|替换|覆盖|已存在", dialog_text, re.I):
            return "file", f"{name!r} confirms replacing a file"
    if node.role in ("menuitem", "button") and OPEN_WORDS.fullmatch(name.strip()) and in_shell_view(node):
        return "open", f"{name!r} opens the selected file in its program"
    # A click in a field puts the caret there. One on a document lands on whatever it shows at that point (a page's
    # own button), so it is a press.
    if unfolds or node.role == "textbox" or (node.role == "menuitem" and "expand" in (node.patterns or [])):
        return "", "selecting, unfolding, or putting the caret in a field"
    if typed and node.role == "button":
        return "submit", f"{name!r} in a window where this task typed into a field: it may send what was typed"
    if not main and _dialog_button(node, CANCEL_IDS):
        return "", "the dialog's Cancel, by its control id: it closes the dialog"
    return "press", f"pressing {name!r} may change or send something: its structure does not show what it does"


def key(keys: str, focused, title: str, main: bool, dialog_text: str) -> tuple[str, str]:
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
            return press(focused, title, main, dialog_text)
        if role == "document" or (role == "textbox" and focused.hwnd and _multiline(focused.hwnd)):
            return "", "a new line in a document"
        if role == "textbox" and k == "enter":
            return "submit", f"Enter in {name or 'a field'!r} submits or sends what it holds"
    if not main and k == "enter" and CONFIRM.search(dialog_text[:40]):
        said = by_name(dialog_text)
        if said:
            return said[0], f"Enter confirms a dialog that says: {dialog_text[:120]!r}"
    if not main and not editing and re.fullmatch(r"(?:alt\+)?[a-z0-9]", k):
        # A letter presses a dialog's button by its access key (Y for Yes, N for Don't save).
        said = by_name(dialog_text)
        if said:
            return said[0], f"{keys} may press a button of a dialog that says: {dialog_text[:120]!r}"
        if re.search(r"replace|overwrite|already exists|替换|覆盖|已存在", dialog_text, re.I):
            return "file", f"{keys} may confirm replacing a file"
    return "", "moving about or editing"


def set_text(node, text: str, title: str) -> tuple[str, str]:
    """(kind, why) of putting `text` into a field: free, except a file's name in a file view (setting it
    renames the file at once) and a setting of the program."""
    if in_shell_view(node) and (node.role in ("listitem", "row", "treeitem") or node.cls == "UIProperty"
                                or (node.parent is not None and node.parent.role == "listitem")):
        return "file", "setting an item's name in a file view renames the file"
    if in_settings(node, title):
        return "setting", f"a field in the program's settings ({title[:60]!r})"
    return "", "typing into a field"


def address_ok(text: str) -> bool:
    """File Explorer's address bar runs what is typed into it: only an existing folder may go there."""
    return os.path.isdir(os.path.expandvars(text.strip().strip('"')))


def reviewed_as(kind: str) -> str:
    """The kind an act goes to the reviewer as. A press nothing here reads may send something out of the window:
    it is judged as an outward act, and so held as one once the turn read material and the person's words do not
    name the window (crossing.held)."""
    return "outward" if kind == "press" else kind


def read_onto(card: dict, verdict) -> str:
    """The reviewer's reading of an act put onto its card as a page's card takes it (web/opoutside.costly_read):
    what the act does; a cost it read makes the card that cost's, asked every time and reached by no earlier yes
    (cardwait.reaches); a reviewer that gave no full reading leaves the card unread. `verdict` is None when
    nobody reviewed it. The card's kind then."""
    if verdict is not None:
        costly_read(card, {"does": verdict.does, "costly": verdict.costly, "unread": verdict.unread})
    return card["kind"]


def _dialog_button(node, ids: frozenset) -> bool:
    """A button of a Win32 dialog (window class #32770) whose control id is one of `ids`: a control with a window
    of its own, as an element drawn inside one (a page the dialog shows) takes any id its author gives it."""
    return node.role == "button" and bool(node.hwnd) and node.auto in ids and _common_dialog(node.top)


def _common_dialog(hwnd: int) -> bool:
    from . import win32
    return win32.class_of(hwnd) == "#32770"


def _multiline(hwnd: int) -> bool:
    from . import win32
    return win32.multiline(hwnd)
