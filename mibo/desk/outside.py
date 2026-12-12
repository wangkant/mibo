"""The part of `hands.Hands` for an action with an effect outside the window: the person's press on a card first
(or, in auto mode, the reviewer's pass), the action exactly once, then a look again for proof that it took. And
the files such an action touches, read from File Explorer and the Save and Open dialogs. Mixed into `hands.Hands`,
whose `view`, `program`, `modes`, `review`, `ask`, `held`, `task` and `lang` it uses.
"""
from __future__ import annotations

import os
import re
import secrets
import time
from collections.abc import Callable
from pathlib import Path

from .. import guards
from ..cardwait import RULE
from ..crossing import excerpt
from ..review import DOWN
from ..web.pagewords import clip, quote
from . import gate, uia, win32
from .operate import UNANSWERED

# How long a program is given to show what a confirmed action did, before the line says it does not show yet
# [own choice].
PROOF_S = 1.5
# The common Save and Open dialogs' file name box, by its control id: cmb13 = 1148 (dlgs.h) in the dialogs of
# comdlg32, and the edit 1001 of the item dialogs' FileNameControlHost. The id is on the edit or on its combo box.
FILE_NAME_IDS = ("1148", "1001", "FileNameControlHost")
# The shell's search box (File Explorer's and the file dialogs'), by its AutomationId alone, never by its name in a
# display language: what is typed there is looked for, not gone to. The id is the one the shell's UI Automation tree
# gives; no page of Microsoft's documents it [own choice].
SEARCH_IDS = ("SearchEditBox",)
# Keys that leave a folder without reading it: close the dialog, go back, go up.
LEAVE_KEYS = ("escape", "alt+arrowleft", "alt+arrowup")
ITEMS = ("listitem", "row", "treeitem")
# Characters of a dialog's words the reviewer reads, its head and its tail half each, as a long file name first can
# push the question to the end [own choice]; review.messages keeps them whole for "programs".
DIALOG_CHARS = 600


class Outside:
    """Asking for, doing once and proving an action with an effect outside the window."""

    def _composer(self, node):
        """The text box a Send or Post button sends from: the nearest field of its window that holds text
        (never a password field), or None."""
        x, y = node.center()
        boxes = [n for n in self.view.nodes.values() if n.top == node.top and n.role in ("textbox", "document")
                 and not n.secret and not n.readonly and n is not node and self._said(n)]
        return min(boxes, key=lambda n: abs(n.center()[1] - y) * 3 + abs(n.center()[0] - x), default=None)

    def _outside(self, kind: str, why: str, node, text: str, files: list[str], run: Callable[[], str],
                 source=None) -> dict:
        """The person's press on a card first, each time (in auto mode the reviewer may pass what acting.decide
        sends it, and a cost it reads makes the card that cost's: gate.read_onto); then the action exactly once;
        then a look again. `source` is the field the text comes from, when it is not the target itself."""
        from .. import acting
        from ..crossing import SENDS
        v = self.view
        name = node.name if node is not None else ""
        # The lean set operates finance programs, other agents and installers (the lead's Q5, review F10): there a
        # press that sends pays or hands over a task, asked every time with no reviewer passing it (design 3.1), and
        # the first press of a task in an installer starts an installation, asked once a task as granting access.
        held = {"money": ("order", "local.desk_money"), "agent": ("grant", "local.desk_agent")}.get(
            self.program.get("kind", ""))
        installing = self.program.get("kind") == "installer" and self.program.get("exe") not in self.installs
        held = ("grant", "local.desk_installer") if installing else held
        if held and gate.reviewed_as(kind) in SENDS["programs"]:
            guards.mark(held[1], "asked")
            kind, why = held[0], f"{why}; in a {self.program['kind']} program, so it is asked as {held[0]}" + (
                " once for this task" if installing else "")
        else:
            installing = False
        before = (self._fingerprint(node), self._fingerprint(source))
        top = node.top if node else v.hwnd
        window = clip(win32.title_of(top), 120)
        how, gated = "confirmed by the person", kind
        answer = verdict = read = None
        # The person's Ask every time for this program (rules.py): put to them each time, with no reviewer.
        ruled = self.grants.decision(self.program)[0] == "ask"
        if not ruled and self.review is not None and acting.decide(self.modes.mode(), kind, "programs") == "review":
            # What a press or a key in a dialog confirms is what the dialog says: the reviewer reads its words with
            # the name. A menu's own window says only its items.
            asks = node is not None and top != v.hwnd and node.role != "menuitem"
            said = excerpt(" ".join(v.words.get(top, [])) or v.texts(top), DIALOG_CHARS)[0] if asks else ""
            says = f"{clip(name, 40)} ({said})" if said else name
            action = {"kind": gate.reviewed_as(kind), "where": f"{self.program['name']} — {window}",
                      "target": files[:50] or ([name] if name else []), "text": text[:2000], "page_says": says}
            verdict = read = self.review(action)
            if gate.cost_unread(verdict):
                read = self.review(gate.cost_action(action))
            if verdict.decision == "refuse":
                return {"status": "declined", "kind": kind,
                        "line": f"[declined] {kind} ({clip(name, 40)}), nothing was done. {verdict.declined()}"
                                + ("; turned down three times in a row: stop and hand the task back" if verdict.stop
                                   else "")}
            if verdict.down == "again":
                # The reviewer could not be reached, the first time this turn: not done and not a refusal. A second
                # outage this turn goes to the card.
                return {"status": "review_down", "kind": kind,
                        "line": f"[not done] {kind} ({clip(name, 40)}): {DOWN}"}
            if verdict.decision == "go":
                answer, how = {"yes": True}, verdict.line(self.lang)
        if answer is None:
            try:
                picture = thumbnail(win32.capture(v.hwnd)[0], 60)
            except Exception:
                picture = ""
            card = {"id": secrets.token_urlsafe(8), "type": "desk_action", "kind": kind,
                    "program": self.program["name"], "exe": self.program["exe"], "window": window,
                    "target": f"{node.role} {quote(clip(name, 80))}" if node is not None else "",
                    "text": text[:2000], "files": files[:50], "why": why[:200], "task": self.task, "picture": picture,
                    # Asked as the cost the reviewer read, or on its own when it gave no full reading: no earlier yes
                    # reaches either (cardwait.reaches).
                    "risk": RULE if ruled and gate.risk_read(kind, read) == "act" else gate.risk_read(kind, read),
                    # Why the reviewer did not pass it, in one line.
                    **({"review": verdict.line(self.lang)} if verdict is not None else {})}
            kind = gate.read_onto(card, read)
            answer = self.ask(card)
        if answer is None:
            return {"status": "declined", "kind": kind,
                    "line": f"[declined] {UNANSWERED} for {kind} ({clip(name, 40)}); nothing was done"}
        if not answer.get("yes"):
            return {"status": "declined", "kind": kind,
                    "line": f"[declined] the person said no to {kind} ({clip(name, 40)}); nothing was done"}
        if installing:
            self.installs.add(self.program.get("exe"))
        if self.held():
            return {"status": self.held(), "kind": kind, "line": f"[{self.held()}] nothing was done"}
        if (self._fingerprint(node), self._fingerprint(source)) != before:
            return {"status": "failed", "kind": kind,
                    "line": "[changed] the window changed since the question; nothing was done, look again"}
        line = run()
        if not line.startswith("[ok]"):
            return {"status": "failed", "kind": kind, "line": line}
        proof = self._proof(gated, source or node, text, files)
        return {"status": "ok", "kind": kind, "outside": True, "line": f"{line} ({kind}, {how}; done once){proof}"}

    def _fingerprint(self, node) -> tuple:
        """What the card showed of the target, read again: its name and, for a field, what it holds."""
        if node is None:
            return ()
        try:
            name = str(node.el.Current.Name)
            held = "" if node.secret else self._said(node)
            return name, held
        except Exception:
            return ("gone",)

    def _said(self, node) -> str:
        """What a field or document holds now (never a password field's), or ""."""
        A = uia.automation()
        if node is None or node.secret:
            return ""
        try:
            if node.el.GetCurrentPropertyValue(A.AutomationElement.IsValuePatternAvailableProperty):
                return str(node.el.GetCurrentPropertyValue(A.ValuePattern.ValueProperty) or "")[:2000]
            if node.el.GetCurrentPropertyValue(A.AutomationElement.IsTextPatternAvailableProperty):
                return str(node.el.GetCurrentPattern(A.TextPattern.Pattern).DocumentRange.GetText(2000))
        except Exception:
            return ""
        return ""

    def _proof(self, kind: str, node, text: str, files: list[str]) -> str:
        """Done is not proven by the press: look again. A file view shows the new name or the files gone; a
        field that sent its text is empty again. The program is given PROOF_S to show it, read until it does."""
        end = time.monotonic() + PROOF_S
        if kind in ("send", "submit") and node is not None and text:
            while self._said(node) and time.monotonic() < end:
                time.sleep(0.05)
            if not self._said(node):
                return "; looked again: the field is empty"
            return "; looked again: the field still holds the text, so look before saying it went, and never press again"
        while True:
            try:
                self.view.look()
            except uia.Refused as e:
                return f"; {e}"
            names = {n.name for n in self.view.nodes.values() if n.role in ("listitem", "row", "treeitem")}
            shown = (kind == "file" and files and text in names and files[0] not in names) or (
                kind == "delete" and files and names and not any(f in names for f in files))
            if shown or not ((kind == "file" and text) or kind == "delete") or not files or time.monotonic() >= end:
                break
            time.sleep(0.2)
        if kind == "file" and files and text:
            if text in names and files[0] not in names:
                return f"; looked again: {files[0]!r} now shows as {text!r}"
            return "; looked again: the new name does not show yet, so look before saying it is done, and never do it again"
        if kind == "delete" and files and names:
            gone = [f for f in files if f not in names]
            return (f"; looked again: {len(gone)} of {len(files)} no longer show" if gone else
                    "; looked again: still showing, so look before saying it is done, and never do it again")
        return "; looked again"

    # --- File Explorer and the file dialogs

    def _base(self) -> str:
        return Path(self.program.get("exe", "")).name.lower()

    def _address_bar(self, node) -> bool:
        return node is not None and self._base() == "explorer.exe" and node.role in (
            "textbox", "combobox") and not gate.in_shell_view(node) and not search_box(node)

    def _is_folder(self, node) -> bool | None:
        """For an item of a file view, whether its Type column says folder; None when it has no such column."""
        if node.role not in ("listitem", "treeitem", "row") or not gate.in_shell_view(node):
            return None
        if node.role == "treeitem":
            return True
        kinds = [value for _name, value in node.cells]
        return win32.folder_type() in kinds if kinds else None

    def _files(self, node, kind: str) -> list[str]:
        """The files an action touches: the item renamed or opened, else the items selected in the file view
        of the same window (for Delete, Paste and the like)."""
        if node is None:
            return []
        # An item of a right-click menu acts on what the menu was opened on.
        node = self.view.menus.get(node.top, node)
        items = ("listitem", "row", "treeitem")
        if node.parent is not None and node.parent.role in items and gate.in_shell_view(node):
            return [node.parent.name]
        if node.role in items and gate.in_shell_view(node) and kind in ("open", "file"):
            return [node.name]
        if kind not in ("delete", "recycle", "file", "open"):
            return []
        saved = self._dialog_file(node.top) if kind in ("file", "open") else ""
        if saved:
            return [saved]
        return self._picked(node.top) or ([node.name] if node.role in items and gate.in_shell_view(node) else [])

    def _dialog_file(self, top: int) -> str:
        """In a Save or Open dialog: the file its File name box names, in the folder its address shows."""
        mine = [n for n in self.view.nodes.values() if n.top == top]
        box = next((n for n in mine if n.role == "textbox" and (
            n.auto in FILE_NAME_IDS or (n.parent is not None and n.parent.role == "combobox"
                                        and n.parent.auto in FILE_NAME_IDS))), None)
        name = self._said(box).strip().strip('"') if box is not None else ""
        if not name:
            return ""
        folder = win32.band_path(top)
        return name if os.path.isabs(name) or not folder else os.path.join(folder, name)

    # --- the app's own and the protected places, in File Explorer and the file dialogs

    def _places(self):
        """The protected places (shell/grants.Places), as every file tool and command holds them."""
        if getattr(self, "places", None) is None:
            from ..shell.grants import Places
            self.places = Places(Path(self.grants.desktop).parents[1])
        return self.places

    @staticmethod
    def _shown(top: int) -> list[str]:
        """The folders window `top` shows: File Explorer's by the shell's own objects, one per tab, and by its address
        band where it has one; a common file dialog's by its address band."""
        kind = win32.class_of(top)
        if kind == "CabinetWClass":
            return [*win32.explorer_folders(top), win32.band_path(top)]
        return [win32.band_path(top)] if kind == "#32770" else []

    def _placed(self, text: str, folders: list[str]) -> list[str]:
        """The places a text typed into an address bar or a file name box stands for, read as Explorer and the
        dialogs read it: environment variables written in, a shell name (shell:AppData) as the shell parses it,
        quoted names each, a relative one in each folder the window shows. "\\\\?\\..." for a device path."""
        from ..shell.paths import Paths
        text = os.path.expandvars(text.strip())
        names = re.findall(r'"([^"]+)"', text) or [text.strip('"')]
        out = []
        for name in filter(None, (n.strip() for n in names)):
            if name.lower().startswith(("shell:", "::")):
                out.append(win32.shell_path(name))
                continue
            # A relative name with no folder known names no place that can be told.
            for folder in [f for f in folders if os.path.isabs(f)] or [""]:
                kind, place = Paths(folder).place(name)
                if kind == "device":
                    out.append("\\\\?\\")
                elif kind in ("file", "unc") and (folder or re.match(r"[A-Za-z]:|\\\\", name)):
                    out.append(place)
        return out

    def _protected(self, place: str) -> str:
        """Why a place File Explorer or a file dialog shows or is given is never reached, as the shell refuses it
        (Places.blocked, a listing of it): "app", "secrets", "device"; "" for any other, or for no place on disk."""
        from ..shell.grants import norm
        if place.startswith("\\\\?\\"):
            return "device"
        if not re.match(r"[A-Za-z]:[\\/]|\\\\", place):
            return ""
        why = self._places().blocked(norm(place), False, "shallow")
        return why if why in ("app", "secrets") else ""

    def _refusal(self, place: str, why: str, shown: bool) -> str:
        whose = {"app": "this app's own files", "device": "a device path, which reaches past every check"}.get(
            why, "protected (keys, sign-ins or other programs' data)")
        return (f"[refused] {'this window shows' if shown else 'that reaches'} {clip(place, 120)}, which is {whose}: "
                f"nothing there is read or done, as no command or file tool reads it."
                + (" The key Escape closes a dialog, Alt+ArrowLeft goes back and Alt+ArrowUp goes up a folder"
                   if shown else ""))

    def _barred(self, do: str = "", keys: str = "", tops=None) -> str:
        """The line that refuses reading or acting while a window of the program shows the app's own or a protected
        folder; a key that leaves the folder still goes. "" when none does."""
        if do == "key" and keys.replace(" ", "").lower() in LEAVE_KEYS:
            return ""
        for top in dict.fromkeys(tops if tops is not None else [self.view.hwnd, *self.view.seen]):
            for folder in self._shown(top):
                why = self._protected(folder)
                if why:
                    return self._refusal(folder, why, True)
        return ""

    def _reaches(self, do: str, node, text: str = "") -> str:
        """The line that refuses an act in File Explorer or a file dialog that would reach the app's own or a
        protected place: an item of the folder or of the navigation pane opened or acted on, an item selected there
        (a key, a button or a menu item acts on the whole selection), a place typed into a field there, or the place
        a field holds when the window's button or Enter confirms it. "" when it reaches none."""
        if do in ("scroll", "focus") or (node is None and do != "key"):
            return ""
        # An item of a right-click menu acts on what the menu was opened on, and on the selection there. A key with
        # the program not in front lands in its own window.
        at = self.view.menus.get(node.top, node) if node is not None else None
        top = at.top if at is not None else self.view.hwnd
        folders = self._shown(top)
        if not folders and not self._address_bar(node):
            return ""
        held = []
        item = at.parent if at is not None and at.parent is not None and at.parent.role in ITEMS else at
        if item is not None and item.role in ITEMS and gate.in_shell_view(item):
            held.append((item.role, item.name))
        writes = do in ("set", "type", "append", "paste")
        if folders and do not in ("select", "expand", "collapse") and not (writes and not gate.in_shell_view(at)):
            try:
                held += self._selection(top)
            except Exception:
                return ("[refused] what is selected in this file view could not be read, so nothing was done: a key, "
                        "a button or a menu item there acts on every selected item. Look again")
        places = [place for role, name in held if name for place in self._under(role, name, folders)]
        if writes:
            places += self._placed(text, folders)
        elif node is not None and do not in ("select", "expand", "collapse", "menu"):
            # What a field of the window holds goes where its button or Enter sends it.
            fields = [n for n in self.view.nodes.values() if n.top == node.top and n.role in ("textbox", "combobox")
                      and not n.secret and not gate.in_shell_view(n) and not search_box(n)]
            for field in fields:
                places += self._placed(self._said(field), folders)
        for place in places:
            why = self._protected(place)
            if why:
                return self._refusal(place, why, False)
        return ""

    @staticmethod
    def _under(role: str, name: str, folders: list[str]) -> list[str]:
        """Where an item of a file view may be: in a folder the window shows; an item of the navigation pane, which
        names no path, in one of those or in a folder above one."""
        bases = [f for f in folders if os.path.isabs(f)]
        if role == "treeitem":
            bases = list(dict.fromkeys(p for f in bases for p in (f, *map(str, Path(f).parents))))
        return [os.path.join(base, name) for base in bases]

    def _selection(self, top: int) -> list[tuple[str, str]]:
        """(role, name) of each item selected in the file views of window `top`: of the items the look read, and by
        each view's own selection those scrolled out of sight. It raises when a view does not answer."""
        items = [n for n in self.view.nodes.values() if n.top == top and n.role in ITEMS and gate.in_shell_view(n)]
        out = [(n.role, n.name) for n in items if self._selected(n)]
        views = {}
        for n in items:
            box = n.parent
            while box is not None and box.role in ITEMS:
                box = box.parent
            if box is not None:
                views[id(box)] = box
        for box in views.values():
            out += [("treeitem" if box.role == "tree" else "listitem", name) for name in self._selected_in(box)]
        return list(dict.fromkeys(out))

    def _picked(self, top: int) -> list[str]:
        """The items selected in the file view of window `top`, for a card."""
        try:
            return list(dict.fromkeys(name for _role, name in self._selection(top)))
        except Exception:
            return []

    @staticmethod
    def _selected(n) -> bool:
        A = uia.automation()
        return bool(n.el.GetCurrentPropertyValue(A.SelectionItemPattern.IsSelectedProperty))

    @staticmethod
    def _selected_in(box) -> list[str]:
        """The names of the items a list or tree says are selected (UIA SelectionPattern.GetSelection), which
        holds the rows scrolled out of view too."""
        A = uia.automation()
        if not box.el.GetCurrentPropertyValue(A.AutomationElement.IsSelectionPatternAvailableProperty):
            return []
        picked = box.el.GetCurrentPattern(A.SelectionPattern.Pattern).Current.GetSelection()
        return [uia.norm(it.Current.Name) for it in picked]


def search_box(node) -> bool:
    """The shell's search box, by its AutomationId (SEARCH_IDS)."""
    return node.auto in SEARCH_IDS


def thumbnail(image, quality: int) -> str:
    """A window's picture for a card, without the marks: at most 720 pixels a side, a JPEG in base64."""
    image.thumbnail((720, 720))
    return win32.jpeg64(image, quality)
