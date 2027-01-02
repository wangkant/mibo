"""A page in the person's own browser as system/access.py reads one, made of plain elements, with the hands of
desk/pagehands.py on it: no window, no browser. What a press would do is kept in `did`."""
from __future__ import annotations

import copy
from collections.abc import Callable
from types import SimpleNamespace

from mibo.safety.review import Verdict
from mibo.system import access

BUTTON, FIELD, AREA, BOX = "button", "textbox", "textbox", "checkbox"


class Element(access.Node):
    """One element, with the properties a test names; `kids` stand in it in order, one under another on the screen."""

    def __init__(self, role: str, name: str = "", *kids: Element, value: str = "", secret: bool = False, off: bool = False,
                 enabled: bool = True, rect: tuple | None = None, **said):
        self.role, self.name, self.kids, self.value, self.secret, self.off, self.enabled = role, name, list(kids), value, secret, off, enabled
        self.focused, self.cls, self.parent, self.rect = False, "", None, rect
        self.real = self
        # The page put another in its place: what is left answers with no size.
        self.drawn_anew = False
        self.said = {getattr(access, key.upper()): held for key, held in said.items()}
        for kid in kids:
            kid.parent = self

    def read(self, prop: int):
        return self.value if prop in (access.OLD_VALUE, access.VALUE) else self.name if prop == access.NAME else self.said.get(prop)

    def key(self) -> str:
        return str(id(self.real))

    def taken(self, parent: Element | None) -> Element:
        """The element as it stands now, which a later change of it leaves alone."""
        now = copy.copy(self.real)
        if self.real.drawn_anew:
            now.rect = (0, 0, 0, 0)
        now.parent, now.kids = parent, []
        now.kids = [kid.taken(now) for kid in self.real.kids]
        return now


def form(*kids: Element) -> Element:
    return Element("group", "", *kids, aria_role="form")


class Hands:
    """`page`: the hands on a page at `url` of `kids`. `verdict` answers the review, `yes` the question, `judge` the page judge
    (web/pagejudge.py ASKS), whose questions are kept in `judged`."""

    def __init__(self, monkeypatch, tmp_path, url: str, *kids: Element, said: str = "do it", verdict: Verdict | None = None, yes: bool | None = True,
                 drawn: Callable[[str], object] | None = None, mode: str = "auto", dialogs: tuple = (), judge: str = "readable"):
        from mibo.desk import page, pagehands
        from mibo.see.drawn import SAME, Drawn
        from mibo.system import win32
        from mibo.web import gate
        self.did: list[tuple] = []
        self.reviews: list[dict] = []
        self.cards: list[dict] = []
        self.judged: list[tuple[dict, dict]] = []
        # What the pill says of the steps, in their order.
        self.told: list[str] = []
        self.doc = Element("document", "Their page", *kids, value=url, rect=(0, 80, 1000, 4000), aria_role="document")
        for n, node in enumerate(self.doc.under()):
            node.rect = node.rect or (20, 100 + 30 * n, 24 if node.role in ("checkbox", "radio") else 200, 24)
        for node in (kid for dialog in dialogs for kid in (dialog, *dialog.under())):
            node.rect = (300, 300, 200, 40)
        self.shell = page.Shell(doc=self.doc, dialogs=list(dialogs))
        monkeypatch.setattr(page, "shell", lambda hwnd: self.shell)
        monkeypatch.setattr(access, "again", lambda node, scope=0: node.taken(node.parent))
        monkeypatch.setattr(access, "now", lambda node, prop: node.real.read(prop))
        monkeypatch.setattr(access, "lines", lambda node: [])
        monkeypatch.setattr(pagehands, "MOVES_S", 0.3)
        # A page of elements stands still at once: the waits for one that does not are tested on their own.
        monkeypatch.setattr(page, "QUIET_S", page.STILL_S)
        monkeypatch.setattr(page, "BOXES_S", 0.0)
        monkeypatch.setattr(pagehands, "PROOF_S", 0.2)
        for name, stands in (("alive", True), ("dpi_aware", None), ("pid_of", 1), ("title_of", "Their page"), ("class_of", "Chrome_WidgetWin_1"),
                             ("minimized", False), ("covered_whole", False), ("foreground", 7), ("scale_of", 1.0)):
            monkeypatch.setattr(win32, name, lambda *args, stands=stands: stands)
        view = page.PageView(7)
        monkeypatch.setattr(view, "_nameless", lambda: None)
        self.verdict, self.yes = verdict or Verdict("go", "asked for", "review", complete=True), yes
        self.page = pagehands.PageHands(view, SimpleNamespace(
            held=lambda: "", mode=lambda: mode, review=self._review, ask=self._ask, said=lambda: said, acted=lambda: None,
            saw=lambda card, files=(): self.did.append(("saw", card["kind"])), read_drawn=lambda image: "", busy=lambda: None, doing=self.told.append,
            resumed=lambda: False, rested=lambda hwnd: False, cue=lambda x, y: None, goes_on=lambda: False, elsewhere=lambda: 0.0,
            shown=lambda hwnd, tab: False, judge=lambda seen, hints: self.judged.append((seen, hints)) or judge), gate.Allowed(tmp_path))
        acts = self.page.acts
        monkeypatch.setattr(acts, "shown", lambda node: node)
        monkeypatch.setattr(acts, "covered", lambda node: "")
        monkeypatch.setattr(acts, "drawn", lambda node, role, *looks: drawn(node.name) if drawn else Drawn(SAME, node.name))
        monkeypatch.setattr(acts, "cut", lambda node: None)
        # The window's picture, the same before an act and after it unless a test draws on it.
        from PIL import Image
        self.picture = Image.new("RGB", (1000, 4100), "white")
        monkeypatch.setattr(acts, "pictured", lambda: (self.picture.copy(), (0, 0)))
        monkeypatch.setattr(acts, "shows", lambda line, found, box: True)
        monkeypatch.setattr(acts, "says", lambda line, box: True)
        monkeypatch.setattr(acts, "offered", lambda ident: [])
        monkeypatch.setattr(acts, "press", self._press)
        monkeypatch.setattr(acts, "quietly", lambda act, watch=0: self.did.append(("press", "a dialog")))
        monkeypatch.setattr(acts, "key", lambda keys, node: self.did.append(("key", keys)))
        monkeypatch.setattr(acts, "give", lambda node, path: self.did.append(("give", path)))
        monkeypatch.setattr(acts, "write", self._write)
        self.look = self.page.look({"most": 6000})

    def _press(self, node: Element, role: str) -> None:
        """A press; a link to another address takes the page there, as the browser does."""
        from mibo.web import gate
        self.did.append(("press", node.name))
        if node.role == "link" and gate.web(node.value) and node.value.partition("#")[0] != self.doc.value.partition("#")[0]:
            self.doc.value = node.value

    def _write(self, ident: int, node: Element, text: str, add: bool, leave: bool = False) -> str:
        self.did.append(("write", node.name, text))
        node.real.value = text
        self.page.view.nodes[ident] = node.taken(node.parent)
        return text

    def _review(self, action: dict) -> Verdict:
        self.reviews.append(action)
        return self.verdict

    def _ask(self, card: dict, verdict) -> dict | None:
        self.cards.append(card)
        return None if self.yes is None else {"yes": self.yes}

    def ref(self, name: str) -> int:
        return next(i for i, node in self.page.view.nodes.items() if node.name == name)

    def step(self, do: str, name: str = "", **more) -> dict:
        return self.page.steps([{"do": do, "what": "a step", **({"ref": self.ref(name)} if name else {}), **more}])

    @property
    def pressed(self) -> list[str]:
        return [one[1] for one in self.did if one[0] in ("press", "key", "give")]
