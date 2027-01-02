"""Two parts `hands.Hands` holds as fields. `Outward`: an action with an effect outside the window, the person's press on
a card first (or, in auto mode, the reviewer's pass), the action exactly once, then a look again for proof that it
took. `Folders`: File Explorer and the Save and Open dialogs, the files an action there touches, and the app's own and
the protected places nothing there reads or reaches.
"""
from __future__ import annotations

import glob
import json
import os
import re
import secrets
import time
from collections.abc import Callable
from pathlib import Path

from mibo import guards
from mibo.desk import gate
from mibo.desk import grants as g
from mibo.desk.gate import FILE_NAME_IDS
from mibo.desk.operate import UNANSWERED
from mibo.safety import acting
from mibo.safety.cardwait import RULE, UNREAD, reviewed_risk
from mibo.safety.crossing import SENDS, downloaded, excerpt, titled
from mibo.safety.opcarry import WHERE_TO, each, listed, names_in
from mibo.safety.review import DOWN
from mibo.see import cost
from mibo.shell.grants import SECRET_DIRS, Places, holds, key_name, norm, parts_of
from mibo.shell.paths import Paths, names_share
from mibo.system import uia, win32
from mibo.text import i18n
from mibo.text.pagewords import clip, quote

# How long a program is given to show what a confirmed action did, before the line says it does not show yet
# [own choice].
PROOF_S = 1.5
# Windows asking whether to run a file (grants.prompt_up): the task ends there and the answer is the person's.
PROMPT = ("Windows is asking whether to run {what} (SmartScreen or the shell's security warning): that decision is the "
          "person's, and neither a card nor the reviewer ever presses it for them. Tell them it waits for their answer in "
          "the Windows prompt")
# How long Windows is given, after a confirmed open of a file from the web, to ask the person whether to run it
# (SmartScreen looks the file up online first) [own choice].
PROMPT_S = 5.0
# What an item of File Explorer's Send to menu does, by its entry's extension (data/shell_menus.json).
SEND_TO = json.loads((Path(__file__).resolve().parents[1] / "data" / "shell_menus.json").read_text(encoding="utf-8"))["sendto"]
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
# Characters of another field of the window a question shows, and how many files shown there the reviewer is told
# [own choice, both].
FIELD_CHARS, FILES_TOLD = 80, 20
# What a file attached to a message is shown as: a name that ends as documents, pictures, films and archives do.
ATTACHED = re.compile(r"[^\\/]\.(?:docx?|xlsx?|pptx?|pdf|od[tsp]|rtf|csv|txt|zip|7z|rar|jpe?g|png|gif|heic|webp|mp[34]|mov|wav|m4a|eml|"
                      r"msg|ics)(?!\w)", re.I)
# Characters of a field or document as Hands reads it (hands.Hands._said): one this long may be cut [own choice].
SAID_MAX = 100_000
# How far past the sides of a message box the name over its chat may stand, in pixels: the buttons beside the box [own choice].
BESIDE_BOX = 120


def prompt_result(what: str = "a program") -> dict:
    """The result that hands a task to the person while Windows asks them whether to run something."""
    return {"status": "handover", "line": "[handover] " + PROMPT.format(what=what),
            "why": {code: i18n.t("desk.securityPrompt", code) for code in i18n.CODES}}


def raw_values(text: str, typed: list[str]) -> dict:
    """{"values": the raw words an act may send}: `text`, and what the fields this task typed into hold (`typed`); {}
    where none are known, one could not be read ("") or one may be cut."""
    values = list(dict.fromkeys([*([text] if text else []), *typed]))
    return {"values": values} if values and all(0 < len(value) < SAID_MAX for value in values) else {}


def chat_over(view, box, program: str):
    """The text that stands highest over a message box, as a messenger names the open chat there, for a window whose title says
    nothing but its program's name; or None."""
    left, top, wide, _high = box.rect
    over = [n for n in view.placed.get(box.top, ()) if left - BESIDE_BOX <= n.center()[0] <= left + wide + BESIDE_BOX
            and n.rect[1] + n.rect[3] <= top and re.search(r"\w", n.name) and n.name.casefold() != program.casefold()]
    return min(over, key=lambda n: (n.rect[1], n.rect[0]), default=None)


class Outward:
    """Asking for, doing once and proving an action with an effect outside the window. `installs` are the installers
    this task's person let it operate."""

    def __init__(self, *, grants, modes, review: Callable[[dict], object] | None, ask: Callable[[dict], dict | None],
                 held: Callable[[], str], lang: str, said: Callable[[object], str], went: Callable[[], None] = lambda: None,
                 came: Callable[[object, object, list[str]], list[str]] = lambda view, node, files: []):
        self.grants = grants
        self.modes = modes
        # Auto mode's reviewer on one action (review.decide's Verdict), for what acting.decide sends it.
        self.review = review
        self.ask = ask
        self.held = held
        self.lang = lang
        self.said = said
        # Told once the act was done.
        self.went = went
        # Of the files an open starts, those from the web, by their paths (Folders.came).
        self.came = came
        self.installs: set[str] = set()

    def confirm(self, view, program: dict, task: str, kind: str, why: str, node, text: str, files: list[str],
                run: Callable[[], str], source=None, typed: list[str] = (), check: Callable[[], str] | None = None) -> dict:
        """The person's press on a card first, each time (in auto mode the reviewer may pass what acting.decide
        sends it, and a cost it reads makes the card that cost's: see/cost.read_onto); then the action exactly once;
        then a look again, or `check`, which reads what it did on disk. `source` is the field the text comes from, when
        it is not the target itself; `typed` what the fields of the window this task typed into hold now."""
        v = view
        name = node.name if node is not None else ""
        # What came from the web is started as Start starts it (desk/panel.py `_launch`): never in the full set; in the
        # lean set asked on its own, with no reviewer and no earlier yes covering it.
        came = self.came(v, node, files) if kind == "open" else []
        if came and guards.older("shell").unread_run():
            return {"status": "refused", "kind": kind,
                    "line": f"[refused] {clip(came[0], 120)} came from the web, and what came from the web is never "
                            f"started for them; they open it themselves"}
        if came:
            guards.mark("local.unread_run", "asked")
            why, files = f"{why}; it came from the web, which nobody read", came
        # The lean set operates finance programs, other agents and installers (the lead's Q5, review F10): there a
        # press that sends pays or hands over a task, asked every time with no reviewer passing it (design 3.1), and
        # the first press of a task in an installer starts an installation, asked once a task as granting access.
        held = {"money": ("order", "local.desk_money"), "agent": ("grant", "local.desk_agent")}.get(
            program.get("kind", ""))
        installing = program.get("kind") == "installer" and program.get("exe") not in self.installs
        held = ("grant", "local.desk_installer") if installing else held
        if held and cost.reviewed_as(kind) in SENDS["programs"]:
            guards.mark(held[1], "asked")
            kind, why = held[0], f"{why}; in a {program['kind']} program, so it is asked as {held[0]}" + (
                " once for this task" if installing else "")
        else:
            installing = False
        top = node.top if node else v.hwnd
        title = win32.title_of(top)
        window = clip(title, 120)
        # What a send takes along besides its text: what this task typed into the window, and each filled field there,
        # whoever filled it in (a recipient's name in To or Cc); the files the window shows may be attached.
        sends = cost.reviewed_as(kind) in SENDS["programs"]
        mine = [n for n in v.nodes.values() if sends and n.top == top]
        beside = [n for n in mine if n.role in ("textbox", "combobox", "document") and not n.secret and not n.readonly
                  and n is not source]
        holding = [self.said(n) for n in beside]
        filled = [(n, clip(n.name, 40), held) for n, held in zip(beside, holding) if held.strip() and held not in (text, *typed)]
        # Those of one line stand in the question, where the task has words of its own to send.
        one_line = [(name, held) for n, name, held in filled if n.role != "document"]
        lines = one_line if text or typed else []
        others = [(name, held) for name, held in lines if WHERE_TO.search(held)]
        rest = [(name, clip(held, FIELD_CHARS)) for name, held in lines if (name, held) not in others]
        sent, asked = ("\n".join(dict.fromkeys(filter(None, [
            *(f"{name}: {held}" if name else held for name, held in fields), text, *typed]))) for fields in (others, others + rest))
        told, left = listed([(name, held) for _, name, held in filled])
        attached = list(dict.fromkeys(clip(n.name, FIELD_CHARS) for n in mine if ATTACHED.search(n.name) and not gate.in_shell_view(n)))
        # Whom a message goes to: the chat or the document the title names, else the one named over the message box.
        named, box = titled(program["name"], title)[-1:], source or node
        chat = chat_over(v, box, program["name"]) if sends and not named and text and box is not None else None
        named = named or ([clip(chat.name, FIELD_CHARS)] if chat else [])
        before = (self._fingerprint(node), self._fingerprint(source), self._name_of(chat), _steady(title))
        how, gated = "confirmed by the person", kind
        answer = verdict = None
        # The person's Ask every time for this program (safety/rules.py): put to them each time, with no reviewer.
        ruled = self.grants.decision(program)[0] == "ask"
        if not came and not ruled and self.review is not None and acting.decide(self.modes.mode(), kind, "programs") == "review":
            # What a press or a key in a dialog confirms is what the dialog says: the reviewer reads its words with
            # the name. A menu's own window says only its items.
            asks = node is not None and top != v.hwnd and node.role != "menuitem"
            said = excerpt(" ".join(v.words.get(top, [])) or v.texts(top), DIALOG_CHARS)[0] if asks else ""
            says = f"{clip(name, 40)} ({said})" if said else name
            judged = cost.reviewed_as(kind)
            # Whom or what an act that sends is for: the chat or the document the title or the window names, not the button.
            whom = (" — ".join(titled(program["name"], window)) or " ".join(named)) if judged in SENDS["programs"] else ""
            told_chat = judged in SENDS["programs"] and bool(text)
            labels = {self.said(n): clip(n.name, 40) for n in v.nodes.values() if n.top == top and n.role in (
                "textbox", "combobox")} if typed else {}
            action = {"kind": judged, "where": f"{program['name']} — {window}", "control": clip(name, 40),
                      "sends": [*([("", text)] if text else []), *one_line, *(
                          (labels.get(held) or "typed", held) for held in typed if held not in ("", text))],
                      **({"chat": named[0]} if chat else {}),
                      "target": files[:50] or [t for t in (whom or name,) if t], "page_says": says,
                      "text": sent,
                      # Other fields may be no part of what goes, so what they hold is not said to be their words either.
                      **({"other_fields": [*told, *([left] if left else [])], "page_adds": True} if told else {}),
                      **({"shown_beside": attached[:FILES_TOLD]} if attached else {}),
                      **({"partial": True} if any(len(one) >= SAID_MAX for one in (text, *typed)) else {}),
                      # Whom the window names, and what its To or Cc may hold.
                      **({"whom": [*named, *each(held for n, _, held in filled if n.role != "document"),
                                   *names_in(held for n, _, held in filled if n.role == "document")]} if told_chat else {}),
                      # No yes to a message whose chat nobody could read covers another, nor does a run they watched.
                      **({"facts": [guards.FACTS["no_chat"]], "tied": [secrets.token_hex(4)]} if told_chat and not named else {}),
                      **({"beyond": True} if (text or typed) and not named else {}),
                      **raw_values(text, [*typed, *(held for _, held in others)])}
            verdict = self.review(action)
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
                    "program": program["name"], "exe": program["exe"], "window": window,
                    "target": f"{node.role} {quote(clip(name, 80))}" if node is not None else "",
                    "text": "\n".join(filter(None, [*([clip(chat.name, FIELD_CHARS)] if chat else []), asked])), "files": files[:50],
                    "why": why[:200], "task": task, "picture": picture,
                    # Asked as the cost the reviewer read, or on its own when it gave no full reading: no earlier yes
                    # reaches either (cardwait.reaches).
                    "risk": UNREAD if came else RULE if ruled and reviewed_risk(kind, verdict) == "act" else reviewed_risk(
                        kind, verdict),
                    **({"review": i18n.t("ask.fromWeb", self.lang)} if came else {}),
                    # Why the reviewer did not pass it, in one line, and the reading itself for how far a yes reaches.
                    **({"review": verdict.line(self.lang), "verdict": verdict} if verdict is not None else {})}
            kind = cost.read_onto(card, verdict)
            answer = self.ask(card)
        if answer is None:
            return {"status": "declined", "kind": kind,
                    "line": f"[declined] {UNANSWERED} for {kind} ({clip(name, 40)}); nothing was done"}
        if not answer.get("yes"):
            return {"status": "declined", "kind": kind,
                    "line": f"[declined] the person said no to {kind} ({clip(name, 40)}); nothing was done"}
        if installing:
            self.installs.add(program.get("exe"))
        if self.held():
            return {"status": self.held(), "kind": kind, "line": f"[{self.held()}] nothing was done"}
        if (self._fingerprint(node), self._fingerprint(source), self._name_of(chat), _steady(win32.title_of(top))) != before or (
                (text or typed) and [self.said(n) for n in beside] != holding):
            return {"status": "failed", "kind": kind,
                    "line": "[changed] the window changed since the question; nothing was done, look again"}
        before = set(win32.top_windows()) if came else None
        line = run()
        if not line.startswith("[ok]"):
            return {"status": "failed", "kind": kind, "line": line}
        self.went()
        if came:
            # Windows may ask the person whether to run it: that answer is theirs (`prompt_result`).
            end = time.monotonic() + PROMPT_S
            while not self.held() and not g.prompt_up(before, frozenset(v.pids)) and time.monotonic() < end:
                time.sleep(0.2)
            if g.prompt_up(before, frozenset(v.pids)):
                asked = prompt_result(quote(clip(Path(came[0]).name, 80)))
                return {**asked, "kind": kind, "outside": True, "line": f"{line} ({kind}, {how}; done once); {asked['line']}"}
        proof = check() if check is not None else self._proof(view, gated, source or node, text, files)
        return {"status": "ok", "kind": kind, "outside": True, "line": f"{line} ({kind}, {how}; done once){proof}"}

    def _fingerprint(self, node) -> tuple:
        """What the card showed of the target, read again: its name and, for a field, what it holds."""
        if node is None:
            return ()
        try:
            name = str(node.el.Current.Name)
            held = "" if node.secret else self.said(node)
            return name, held
        except Exception:
            return ("gone",)

    @staticmethod
    def _name_of(node) -> str:
        """What a text of the window says now; "" for none, or one that is gone."""
        try:
            return "" if node is None else str(node.el.Current.Name)
        except Exception:
            return ""

    def _proof(self, view, kind: str, node, text: str, files: list[str]) -> str:
        """Done is not proven by the press: look again. A file view shows the new name or the files gone; a
        field that sent its text is empty again. The program is given PROOF_S to show it, read until it does."""
        end = time.monotonic() + PROOF_S
        if kind in ("delete", "recycle") and files and all(os.path.isabs(f) for f in files):
            return on_disk(lambda: [f for f in files if not os.path.lexists(f)], len(files), "no longer show")
        if kind in ("send", "submit") and node is not None and text:
            while self.said(node) and time.monotonic() < end:
                time.sleep(0.05)
            if not self.said(node):
                return "; looked again: the field is empty"
            return "; looked again: the field still holds the text, so look before saying it went, and never press again"
        while True:
            try:
                view.look()
            except uia.Refused as e:
                return f"; {e}"
            names = {n.name for n in view.nodes.values() if n.role in ("listitem", "row", "treeitem")}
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


class Folders:
    """File Explorer and the file dialogs: the files an action there touches, and the app's own and the protected
    places (shell/grants.Places, as every file tool and command holds them) a window there shows or is given.
    `said`, `selected` and `selected_in` read a field, an item and a view's selection."""

    def __init__(self, desktop: Path, *, said: Callable[[object], str], selected: Callable[[object], bool],
                 selected_in: Callable[[object], list[str]]):
        self.desktop = desktop
        self.said = said
        self.selected = selected
        self.selected_in = selected_in
        self.places = None

    def files(self, view, node, kind: str) -> list[str]:
        """The files an action touches, each by its path where a folder the window shows holds it: the item renamed or
        opened, else the items selected in the file view of the same window (for Delete, Paste and the like)."""
        if node is None:
            return []
        # An item of a right-click menu acts on what the menu was opened on.
        node = view.menus.get(node.top, node)
        if node.parent is not None and node.parent.role in ITEMS and gate.in_shell_view(node):
            return self.placed(node.top, node.parent)
        if node.role in ITEMS and gate.in_shell_view(node) and kind in ("open", "file"):
            return self.placed(node.top, node)
        if kind not in ("delete", "recycle", "file", "open"):
            return []
        saved = self.dialog_file(view, node.top) if kind in ("file", "open") else ""
        if saved:
            return [saved]
        return self.picked(view, node.top) or (
            self.placed(node.top, node) if node.role in ITEMS and gate.in_shell_view(node) else [])

    def placed(self, top: int, item) -> list[str]:
        """The file on disk an item of window `top`'s file view is (`paths`), or the folder: where its name may stand for several, as
        report.txt and report.log both show as "report" while extensions are hidden, the one the view has selected when
        the item is; its name where no folder the window shows holds it."""
        found = self.paths(top, [item.name]) or [
            p for folder in filter(os.path.isabs, self._shown(top)) for p in [os.path.join(folder, item.name)]
            if item.name and os.path.isdir(p)]
        if len(found) > 1 and self._chosen(item):
            chosen = {os.path.normcase(p) for p in win32.explorer_selected(top)}
            found = [p for p in found if os.path.normcase(p) in chosen] or found
        return list(dict.fromkeys(found)) or [item.name]

    def _chosen(self, item) -> bool:
        try:
            return self.selected(item)
        except Exception:
            return False

    def menu_kind(self, name: str) -> str:
        """What an item of a file's right-click menu named `name` does where the shell's own lists say: "file" for an
        entry of Send to that writes a file (SEND_TO, by the entry in the SendTo folder whose display name it shows) and
        for an item of New, which makes one (win32.new_types, by its type's name), "send" for one that sends it; ""
        for any other, which may open or run the file."""
        want = " ".join(name.split()).casefold()
        folder = win32.shell_path("shell:sendto")
        for entry in os.scandir(folder) if folder and os.path.isdir(folder) else ():
            kind = SEND_TO.get(os.path.splitext(entry.name)[1].lower(), "")
            if kind and " ".join(win32.display_name(entry.path).split()).casefold() == want:
                return kind
        return "file" if any(" ".join(win32.type_name(ext).split()).casefold() == want for ext in win32.new_types()) else ""

    def in_dialog(self, view, top: int) -> bool:
        """Whether window `top` is a common Save or Open dialog: one with a file name box."""
        return any(n.top == top and gate.file_dialog_box(n, gate.FILE_NAME_BOXES) for n in view.nodes.values())

    def came(self, view, node, files: list[str]) -> list[str]:
        """Of the files an open in a file view starts (`files`, and what its view has selected), those that came from the
        web (crossing.downloaded), by their paths; [] for an open elsewhere."""
        top = view.menus.get(node.top, node).top if node is not None else view.hwnd
        return [path for path in self.paths(top, [*files, *self.picked(view, top)]) if downloaded(path)]

    def paths(self, top: int, names: list[str]) -> list[str]:
        """The files on disk that items of window `top`'s file view name, in each folder it shows (the shell's own
        objects, win32.explorer_folders): the item's name itself, and each file whose name without its last extension
        it is, as Explorer hides known extensions by default (so "a.txt" stands for a.txt.exe too). A path the shell gave
        (win32.explorer_selected) stands for itself, also in a view of no folder on disk, as Home or search results."""
        out = [name for name in names if os.path.isabs(name) and os.path.isfile(name)]
        for folder in filter(os.path.isabs, self._shown(top)):
            for name in filter(None, names):
                whole = os.path.join(folder, name)
                out += [whole] if os.path.isfile(whole) else []
                out += [p for p in glob.glob(os.path.join(glob.escape(folder), glob.escape(name) + ".*"))
                        if os.path.splitext(os.path.basename(p))[0] == name and os.path.isfile(p)]
        return list(dict.fromkeys(out))

    def dialog_file(self, view, top: int) -> str:
        """In a Save or Open dialog: the file its File name box names, in the folder its address shows."""
        mine = [n for n in view.nodes.values() if n.top == top]
        box = next((n for n in mine if n.role == "textbox" and (
            n.auto in FILE_NAME_IDS or (n.parent is not None and n.parent.role == "combobox"
                                        and n.parent.auto in FILE_NAME_IDS))), None)
        name = self.said(box).strip().strip('"') if box is not None else ""
        if not name:
            return ""
        folder = win32.band_path(top)
        return name if os.path.isabs(name) or not folder else os.path.join(folder, name)

    def picked(self, view, top: int) -> list[str]:
        """The items selected in the file view of window `top`, for a card: by their paths as the shell gives them, else
        each by the one file its name stands for, or its name."""
        chosen = win32.explorer_selected(top) if win32.class_of(top) == "CabinetWClass" else []
        if chosen:
            return chosen
        try:
            names = list(dict.fromkeys(name for _role, name in self._selection(view, top)))
        except Exception:
            return []
        return [found[0] if len(found) == 1 else name for name in names for found in [self.paths(top, [name])]]

    def barred(self, view, do: str = "", keys: str = "", tops=None) -> str:
        """The line that refuses reading or acting while a window of the program shows the app's own or a protected
        folder; a key that leaves the folder still goes. "" when none does."""
        if do == "key" and keys.replace(" ", "").lower() in LEAVE_KEYS:
            return ""
        for top in dict.fromkeys(tops if tops is not None else [view.hwnd, *view.seen]):
            for folder in self._shown(top):
                why = self._protected(folder)
                if why:
                    return self._refusal(folder, why, True)
        return ""

    def reaches(self, view, exe: str, do: str, node, text: str = "") -> str:
        """The line that refuses an act in File Explorer or a file dialog that would reach the app's own or a
        protected place: an item of the folder or of the navigation pane opened or acted on, an item selected there
        (a key, a button or a menu item acts on the whole selection), a place typed into a field there, or the place
        a field holds when the window's button or Enter confirms it. "" when it reaches none."""
        if do in ("scroll", "focus") or (node is None and do != "key"):
            return ""
        # An item of a right-click menu acts on what the menu was opened on, and on the selection there. A key with
        # the program not in front lands in its own window.
        at = view.menus.get(node.top, node) if node is not None else None
        top = at.top if at is not None else view.hwnd
        folders = self._shown(top)
        if not folders and not address_bar(node, exe):
            return ""
        held = []
        item = at.parent if at is not None and at.parent is not None and at.parent.role in ITEMS else at
        if item is not None and item.role in ITEMS and gate.in_shell_view(item):
            held.append((item.role, item.name))
        writes = do in ("set", "type", "append", "paste")
        if folders and do not in ("select", "expand", "collapse") and not (writes and not gate.in_shell_view(at)):
            try:
                held += self._selection(view, top)
            except Exception:
                return ("[refused] what is selected in this file view could not be read, so nothing was done: a key, "
                        "a button or a menu item there acts on every selected item. Look again")
        places = [place for role, name in held if name for place in self._under(role, name, folders)]
        if writes:
            places += self._placed(text, folders)
        elif node is not None and do not in ("select", "expand", "collapse", "menu"):
            # What a field of the window holds goes where its button or Enter sends it.
            fields = [n for n in view.nodes.values() if n.top == node.top and n.role in ("textbox", "combobox")
                      and not n.secret and not gate.in_shell_view(n) and not search_box(n)]
            for field in fields:
                places += self._placed(self.said(field), folders)
        for place in places:
            why = self._protected(place)
            if why:
                return self._refusal(place, why, False)
        return ""

    def _places(self):
        if self.places is None:
            self.places = Places(Path(self.desktop).parents[1])
        return self.places

    @staticmethod
    def _shown(top: int) -> list[str]:
        """The folders window `top` shows: File Explorer's by the shell's own objects, one per tab, and by its address
        band where it has one; a common file dialog's by its address band."""
        kind = win32.class_of(top)
        if kind == "CabinetWClass":
            return [*win32.explorer_folders(top), win32.band_path(top)]
        return [win32.band_path(top)] if kind == "#32770" else []

    @staticmethod
    def _placed(text: str, folders: list[str]) -> list[str]:
        """The places a text typed into an address bar or a file name box stands for, read as Explorer and the
        dialogs read it: environment variables written in, a shell name (shell:AppData) as the shell parses it,
        quoted names each, a relative one in each folder the window shows. "\\\\?\\..." for a device path."""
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
        if place.startswith("\\\\?\\"):
            return "device"
        if not re.match(r"[A-Za-z]:[\\/]|\\\\", place):
            return ""
        if names_share(place):
            # By its text alone: a share is reached the moment it is looked at, and nothing typed there is asked yet.
            parts = parts_of(place)
            return "secrets" if any(holds(parts, d) >= 0 for d in SECRET_DIRS) or key_name(parts[-1]) else ""
        why = self._places().blocked(norm(place), False, "shallow")
        return why if why in ("app", "secrets") else ""

    @staticmethod
    def _refusal(place: str, why: str, shown: bool) -> str:
        whose = {"app": "this app's own files", "device": "a device path, which reaches past every check"}.get(
            why, "protected (keys, sign-ins or other programs' data)")
        return (f"[refused] {'this window shows' if shown else 'that reaches'} {clip(place, 120)}, which is {whose}: "
                f"nothing there is read or done, as no command or file tool reads it."
                + (" The key Escape closes a dialog, Alt+ArrowLeft goes back and Alt+ArrowUp goes up a folder"
                   if shown else ""))

    @staticmethod
    def _under(role: str, name: str, folders: list[str]) -> list[str]:
        """Where an item of a file view may be: in a folder the window shows; an item of the navigation pane, which
        names no path, in one of those or in a folder above one."""
        bases = [f for f in folders if os.path.isabs(f)]
        if role == "treeitem":
            bases = list(dict.fromkeys(p for f in bases for p in (f, *map(str, Path(f).parents))))
        return [os.path.join(base, name) for base in bases]

    def _selection(self, view, top: int) -> list[tuple[str, str]]:
        """(role, name) of each item selected in the file views of window `top`: of the items the look read, and by
        each view's own selection those scrolled out of sight. It raises when a view does not answer."""
        items = [n for n in view.nodes.values() if n.top == top and n.role in ITEMS and gate.in_shell_view(n)]
        out = [(n.role, n.name) for n in items if self.selected(n)]
        views = {}
        for n in items:
            box = n.parent
            while box is not None and box.role in ITEMS:
                box = box.parent
            if box is not None:
                views[id(box)] = box
        for box in views.values():
            out += [("treeitem" if box.role == "tree" else "listitem", name) for name in self.selected_in(box)]
        return list(dict.fromkeys(out))


def on_disk(done: Callable[[], list[str]], wanted: int, said: str) -> str:
    """The line's proof from the disk: `done()` read until it gives all `wanted`, PROOF_S at most; "n of m <said>"."""
    end = time.monotonic() + PROOF_S
    while len(done()) < wanted and time.monotonic() < end:
        time.sleep(0.1)
    found = len(done())
    if found:
        return f"; looked on disk: {found} of {wanted} {said}" + (
            "" if found == wanted else ", so look before saying the rest is done, and never do it again")
    return "; looked on disk: none yet, so look before saying it is done, and never do it again"


def renamed(old: str, new: str) -> Callable[[], str]:
    """The proof of a rename from the disk: `new` there and `old` gone (or one name, with only its case changed)."""
    def check() -> str:
        end = time.monotonic() + PROOF_S
        while time.monotonic() < end and not _moved(old, new):
            time.sleep(0.1)
        if _moved(old, new):
            return f"; looked on disk: {quote(clip(old, 120))} now shows as {quote(clip(new, 120))}"
        there = [p for p in glob.glob(glob.escape(os.path.splitext(new)[0]) + "*") if os.path.dirname(p) == os.path.dirname(new)]
        return (f"; looked on disk: {quote(clip(new, 120))} is not there"
                + (f" ({', '.join(quote(os.path.basename(p)) for p in there[:3])} is)" if there else "")
                + ", so it is not renamed as asked: look before saying it is done, and never do it again")
    return check


def _moved(old: str, new: str) -> bool:
    if os.path.normcase(old) == os.path.normcase(new):
        return os.path.basename(new) in os.listdir(os.path.dirname(new) or ".")
    return os.path.lexists(new) and not os.path.lexists(old)


def _steady(title: str) -> str:
    """A window's title without what changes by itself: a count of what is new, a mark of what is not saved."""
    return re.sub(r"[(\[\uff08\u3010]\s*\d+\+?\s*[)\]\uff09\u3011]|^\W*\d+\W|[\W_]", "", title)


def composer(view, node, said: Callable[[object], str]):
    """The text box a Send or Post button sends from: the nearest field of its window that holds text
    (never a password field), or None."""
    x, y = node.center()
    boxes = [n for n in view.nodes.values() if n.top == node.top and n.role in ("textbox", "document")
             and not n.secret and not n.readonly and n is not node and said(n)]
    return min(boxes, key=lambda n: abs(n.center()[1] - y) * 3 + abs(n.center()[0] - x), default=None)


def address_bar(node, exe: str) -> bool:
    """File Explorer's address bar, which runs what is typed."""
    return node is not None and Path(exe).name.lower() == "explorer.exe" and node.role in (
        "textbox", "combobox") and not gate.in_shell_view(node) and not search_box(node)


def is_folder(node) -> bool | None:
    """For an item of a file view, whether its Type column says folder; None when it has no such column."""
    if node.role not in ("listitem", "treeitem", "row") or not gate.in_shell_view(node):
        return None
    if node.role == "treeitem":
        return True
    kinds = [value for _name, value in node.cells]
    return win32.folder_type() in kinds if kinds else None


def search_box(node) -> bool:
    """The shell's search box, by its AutomationId (SEARCH_IDS)."""
    return node.auto in SEARCH_IDS


def thumbnail(image, quality: int) -> str:
    """A window's picture for a card, without the marks: at most 720 pixels a side, a JPEG in base64."""
    image.thumbnail((720, 720))
    return win32.jpeg64(image, quality)
