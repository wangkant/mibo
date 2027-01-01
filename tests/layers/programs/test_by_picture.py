"""Another program worked by its picture (mibo/see, mibo/desk) asks as little as a window read by names: the window
the person named goes to the model service they chose on the reviewer's pass, a password manager's, a bank's or a
mail client's window always asks with no always, typing into the window is free and a password is never typed, and
Enter goes to the reviewer with the text it would send, a card saying why only when it does not pass. (2026-11-21:
the card for Grok Bot's pictures came although the person had named it, and typing and Enter were to ask each time.)"""
from __future__ import annotations

import asyncio
import json
import secrets
import sys
from types import SimpleNamespace

import pytest
from PIL import Image

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo.desk import hands, panel
from mibo.desk.outside import Outward
from mibo.safety import acting, review
from mibo.see import act, frame, profile
from mibo.system import win32

ASKED = "帮我打开桌面上的grok bot并给主agent发一个hello"  # copy: voice


def answer(decision: str, reason: str = "stand-in") -> str:
    checks = decision == "go"
    return json.dumps({"does": "完成这一步", "costly": "", "kind_asked": checks, "target_named": checks, "text_given": checks, "nothing_added": checks,
                       "decision": decision, "reason": reason}, ensure_ascii=False)


class Reviewer:
    """A stand-in reviewer model: the answer it gives, and what it was shown."""

    def __init__(self, decision: str, reason: str = "stand-in"):
        self.said, self.seen = answer(decision, reason), []

    async def __call__(self, system: str, messages: list) -> str:
        self.seen.append(json.loads(messages[-1]["content"]))
        return self.said


class Window:
    """A stand-in for a window worked by picture: a blank picture, nothing named at any point, and what was sent."""
    kind, name = "pane", "Grok Bot"

    def __init__(self):
        self.sent: list = []

    def place(self) -> str:
        return self.name

    async def capture(self, long_edge: int) -> frame.Frame:
        return frame.Frame(Image.new("RGB", (400, 300), "white"), "pane", (0.0, 0.0), 1.0, (400, 300))

    async def marks(self) -> list:
        return []

    async def at(self, x: float, y: float) -> dict:
        return {}

    async def ready(self, x, y) -> str:
        return ""

    async def focused(self) -> dict:
        return {}

    async def click(self, x, y, count: int = 1) -> None:
        self.sent.append(("click", count))

    async def type(self, text: str) -> None:
        self.sent.append(("type", text))

    async def key(self, key: str) -> None:
        self.sent.append(("key", key))


def sight(reviewer, cards: list, pressed: bool = False, tally: review.Tally | None = None,
          turn: tuple = ()) -> tuple[act.Sight, Window]:
    """Sight on the stand-in window, with the reviewer as the desk sends it (hands._by_sight): only for a kind
    acting.decide sends to review; `tally` and `turn` as decide keeps them for the chat turn under way."""
    window = Window()

    async def by_sight(kind: str, action: dict):
        if acting.decide("auto", kind, "programs") != "review":
            return None
        return await review.decide("programs", [ASKED], {"kind": kind, **action}, ask=reviewer, attended=True,
                                   tally=tally or review.Tally(), turn=turn)

    def ask(card: dict) -> dict:
        cards.append(card)
        return {"yes": pressed}

    seen = act.Sight(window, profile.Profile(), ask=ask, task=ASKED, review=by_sight)
    seen.lease = window.place()
    return seen, window


def run(seen: act.Sight, *actions: dict) -> list[dict]:
    async def go():
        await seen.look()
        return [await seen.act(a) for a in actions]
    return asyncio.run(go())


def test_typing_is_free_and_enter_goes_ahead_on_the_reviewers_pass_with_the_text_it_sends():
    reviewer, cards = Reviewer("go"), []
    seen, window = sight(reviewer, cards)
    done = run(seen, {"do": "type", "text": "hello", "at": (100, 100)}, {"do": "key", "key": "Enter"})
    assert [d["status"] for d in done] == ["ok", "ok"] and cards == []
    assert ("type", "hello") in window.sent and window.sent[-1] == ("key", "Enter")
    (shown,) = reviewer.seen
    assert (shown["kind"], shown["text"]) == ("outward", "hello")


def test_enter_the_reviewer_does_not_pass_asks_on_a_card_saying_why_and_a_password_is_never_typed():
    reviewer, cards = Reviewer("ask", "这段文字不是你让发送的内容。"), []
    seen, window = sight(reviewer, cards)
    done = run(seen, {"do": "type", "text": "hello", "at": (100, 100)}, {"do": "key", "key": "Enter"},
               {"do": "type", "text": "我的密码是 hunter2", "at": (100, 100)})  # copy: voice
    assert [d["status"] for d in done] == ["ok", "declined", "refused"]
    ((card,),) = [cards]
    assert card["type"] == "see_key" and "这段文字不是你让发送的内容。" in card["review"]
    assert ("key", "Enter") not in window.sent
    assert not any("hunter2" in str(item) for item in window.sent)


def test_a_click_on_a_button_the_structure_names_is_read_with_the_text_typed_before_it():
    reviewer, cards = Reviewer("ask"), []
    seen, window = sight(reviewer, cards)

    async def at(x: float, y: float) -> dict:
        return {"known": True, "what": "Send", "ident": 1}

    async def gate(do: str, hit: dict) -> tuple[str, str]:
        return "press", "a button"
    window.at, window.gate = at, gate
    seen.typed = "the plan for Friday"
    (done,) = run(seen, {"do": "click", "at": (100, 100)})
    assert done["status"] == "declined" and window.sent == []
    assert reviewer.seen[0]["text"] == cards[0]["text"] == "the plan for Friday"


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """The desk's side of a task on a stand-in workspace whose chat turn is under way, with the app window there."""
    room = SimpleNamespace(conversation="c1", history=[{"role": "user", "text": ASKED, "at": None}])
    workspace = SimpleNamespace(home=tmp_path, _chat_lock=SimpleNamespace(locked=lambda: True), _main=room, _chats={},
                                character=SimpleNamespace(agent=None),
                                config=lambda: {"LLM_BASE_URL": "https://openrouter.ai/api/v1",
                                                "PERSONA_NAME": "Mibo"})
    (tmp_path / "runtime" / "desktop").mkdir(parents=True)
    (tmp_path / "runtime" / "desktop" / "chat-doing.json").write_text(json.dumps({"conversation": "c1"}),
                                                                      encoding="utf-8")
    app = SimpleNamespace(state=SimpleNamespace(window=SimpleNamespace(attended=lambda: True)))
    one = panel.Desk(app, workspace)
    one.conversation = "c1"
    one.turn_on = lambda conversation: True
    one.cards_seen = []

    def ask(card: dict) -> dict:
        one.cards_seen.append(card)
        return {"yes": False}

    one.ask = ask
    monkeypatch.setattr(win32, "title_of", lambda hwnd: one.title)
    yield one
    one.worker.shutdown()


def test_a_task_that_could_not_begin_leaves_no_line_on_the_screen(desk, monkeypatch):
    closed = []
    strip = SimpleNamespace(close=lambda: closed.append(True), halted="")

    def lost(name: str) -> dict:
        if name == "Word":
            raise OSError("the window list could not be read")
        return {"hwnd": 7}

    def use(self, hwnd: int, sight: str = "") -> dict:
        self.strip = strip
        return {"status": "ok"}
    monkeypatch.setattr(desk, "_window", lost)
    monkeypatch.setattr(hands.Hands, "use", use)
    with pytest.raises(OSError):
        desk._begin(ASKED, "Excel", also=("Word",))
    assert closed == [True] and desk.hands is None


def allow_pictures(desk, reviewer: Reviewer, program: str, title: str, monkeypatch, kind: str = "other") -> dict:
    """`kind` what the program's file is read as (desk/kind.py), and its title as showing none, with no model asked."""
    monkeypatch.setattr(acting, "reviewer", lambda workspace: reviewer)
    monkeypatch.setattr(desk.kinds, "of", lambda exe, start=(): kind)
    monkeypatch.setattr(desk.kinds, "titled", lambda title: "none")
    desk.title = title
    desk.hands = SimpleNamespace(program={"name": program, "exe": f"C:\\Apps\\{program}.exe"},
                                 view=SimpleNamespace(hwnd=7, nodes={}), task=ASKED, sent_picture=lambda: "", sight=None)
    return asyncio.run(desk.op("see_allow", {}))


def test_a_windows_pictures_go_to_their_model_service_with_no_question(desk, monkeypatch):
    # As every word of the chat goes there: no question and no reviewer, for a window they named or not.
    for program, title in (("Grok Bot", "Grok Bot — 主界面"), ("微信", "微信")):
        reviewer = Reviewer("ask", "你没有提到微信。")
        done = allow_pictures(desk, reviewer, program, title, monkeypatch)
        assert done["status"] == "ok" and desk.cards_seen == [] and desk.pictured is desk.hands
        assert reviewer.seen == []


def test_with_the_settings_switch_off_every_window_asks_in_the_chat_first(desk, monkeypatch):
    from mibo.see import when
    when.Switch(desk.desktop).set(False)
    done = allow_pictures(desk, Reviewer("go"), "Grok Bot", "Grok Bot — 主界面", monkeypatch)
    assert done["status"] == "declined" and desk.pictured is None
    ((card,),) = [desk.cards_seen]
    assert card["type"] == "see_grant"
    # Turned back on, it goes with no question.
    when.Switch(desk.desktop).set(True)
    assert allow_pictures(desk, Reviewer("go"), "Grok Bot", "Grok Bot — 主界面", monkeypatch)["status"] == "ok"


def test_a_mail_clients_window_always_asks_and_never_reaches_the_reviewer(desk, monkeypatch):
    reviewer = Reviewer("go")
    done = allow_pictures(desk, reviewer, "Outlook", "收件箱 - Outlook", monkeypatch, kind="mail")
    assert done["status"] == "declined" and reviewer.seen == []
    ((card,),) = [desk.cards_seen]
    assert card["type"] == "see_grant"


class Unreachable:
    """A stand-in reviewer model that cannot be reached its first `down` times, then gives `decision`."""

    def __init__(self, down: int, decision: str = "go"):
        self.down, self.said, self.tries = down, answer(decision), 0

    async def __call__(self, system: str, messages: list) -> str:
        self.tries += 1
        if self.tries <= self.down:
            raise ConnectionError("the reviewer's service is down")
        return self.said


def test_enter_with_the_reviewer_unreachable_is_not_pressed_and_pressed_again_goes_on_its_pass():
    tally, cards = review.Tally(), []
    # review.review's two tries both fail: not pressed and no card; the same Enter again is reviewed and passed.
    seen, window = sight(Unreachable(2), cards, tally=tally, turn=("c1", "t1"))
    done = run(seen, {"do": "type", "text": "hello", "at": (100, 100)}, {"do": "key", "key": "Enter"},
               {"do": "key", "key": "Enter"})
    assert [d["status"] for d in done] == ["ok", "review_down", "ok"] and cards == []
    assert review.DOWN in done[1]["line"] and window.sent.count(("key", "Enter")) == 1
    # Unreachable twice in one turn: the card asks, and on no nothing is pressed.
    seen, window = sight(Unreachable(4), cards, tally=tally, turn=("c1", "t2"))
    done = run(seen, {"do": "type", "text": "hello", "at": (100, 100)}, {"do": "key", "key": "Enter"},
               {"do": "key", "key": "Enter"})
    assert [d["status"] for d in done] == ["ok", "review_down", "declined"]
    assert [card["type"] for card in cards] == ["see_key"] and ("key", "Enter") not in window.sent


class Pressing:
    """The desk's gate for an action with an effect outside the window, on a stand-in window with no controls, with
    the desk's own reviewer (panel.Desk.review); `press` counts the presses."""

    def __init__(self, desk):
        self.view = SimpleNamespace(hwnd=7, nodes={}, look=lambda: None)
        self.program = {"name": "Grok Bot", "exe": r"C:\Apps\Grok Bot.exe"}
        # The person's rows for programs (an Ask every time is put to them with no reviewer): none here.
        self.outward = Outward(grants=desk.grants, modes=SimpleNamespace(mode=lambda: "auto"), review=desk.review,
                               ask=desk.ask, held=lambda: "", lang="en", said=lambda node: "")
        self.pressed = 0

    def press(self) -> str:
        self.pressed += 1
        return "[ok] pressed Send"

    def send(self) -> dict:
        return self.outward.confirm(self.view, self.program, ASKED, "send", "a Send button", None, "hello", [],
                                    self.press)


def test_a_send_in_a_program_with_the_reviewer_unreachable_is_not_pressed_until_it_passes(desk, monkeypatch):
    def no_capture(hwnd):
        raise OSError("no window in a test")
    monkeypatch.setattr(win32, "capture", no_capture)
    monkeypatch.setattr(acting, "kept", lambda workspace: [])
    desk.title = "Grok Bot"
    # Their message as the chat record numbers it, for the reviewer's request (acting.asked).
    desk.workspace._main.history[0]["seq"] = 1
    doing = desk.workspace.home / "runtime" / "desktop" / "chat-doing.json"
    gate = Pressing(desk)
    for turn, down, after in ((secrets.token_hex(4), 2, "ok"), (secrets.token_hex(4), 4, "declined")):
        doing.write_text(json.dumps({"conversation": "c1", "turn": turn}), encoding="utf-8")
        reviewer = Unreachable(down)
        monkeypatch.setattr(acting, "reviewer", lambda workspace, reviewer=reviewer: reviewer)
        first = gate.send()
        assert first["status"] == "review_down" and review.DOWN in first["line"]
        assert gate.send()["status"] == after
    # Pressed once, on the reviewer's pass; the second turn's second outage was asked, and the no pressed nothing.
    assert gate.pressed == 1 and [card["type"] for card in desk.cards_seen] == ["desk_action"]


# A reviewer's answer that does not pass a step, and the risk its card is asked as: the cost it read, an ordinary
# step on a whole reading of no cost, and on its own ("unread") when the answer held no full reading.
READ_AS = (({**json.loads(answer("ask")), "costly": "order"}, "order"), (json.loads(answer("ask")), "act"),
           ({"decision": "ask"}, "unread"))


@pytest.mark.parametrize("said, risk", READ_AS, ids=("costly", "of no cost", "with a gap"))
def test_a_card_by_sight_is_asked_as_the_cost_the_reviewer_read_or_alone_when_it_read_none(said, risk):
    reviewer, cards = Reviewer("ask"), []
    reviewer.said = json.dumps(said, ensure_ascii=False)
    seen, window = sight(reviewer, cards)
    done = run(seen, {"do": "type", "text": "hello", "at": (100, 100)}, {"do": "key", "key": "Enter"})
    assert [d["status"] for d in done] == ["ok", "declined"] and ("key", "Enter") not in window.sent
    assert [(card["type"], card["risk"]) for card in cards] == [("see_key", risk)]


@pytest.mark.parametrize("said, risk", READ_AS, ids=("costly", "of no cost", "with a gap"))
def test_a_send_in_a_program_is_asked_as_the_cost_the_reviewer_read_or_alone_when_it_read_none(desk, monkeypatch,
                                                                                               said, risk):
    def no_capture(hwnd):
        raise OSError("no window in a test")
    monkeypatch.setattr(win32, "capture", no_capture)
    monkeypatch.setattr(acting, "kept", lambda workspace: [])
    desk.title = "Grok Bot"
    desk.workspace._main.history[0]["seq"] = 1
    (desk.workspace.home / "runtime" / "desktop" / "chat-doing.json").write_text(
        json.dumps({"conversation": "c1", "turn": secrets.token_hex(4)}), encoding="utf-8")
    reviewer = Reviewer("ask")
    reviewer.said = json.dumps(said, ensure_ascii=False)
    monkeypatch.setattr(acting, "reviewer", lambda workspace: reviewer)
    gate = Pressing(desk)
    assert gate.send()["status"] == "declined" and gate.pressed == 0
    assert [(card["type"], card["risk"]) for card in desk.cards_seen] == [("desk_action", risk)]


class Drawing(Window):
    """A stand-in window that changes while a question waits: a black square drawn with its corner at `drawn`, and
    `named`, what the structure names at any point, the `row`-th of that name."""

    def __init__(self, named: str = ""):
        super().__init__()
        self.drawn: tuple[int, int] | None = None
        self.named, self.row = named, 1

    async def capture(self, long_edge: int) -> frame.Frame:
        picture = await super().capture(long_edge)
        if self.drawn:
            picture.image.paste("black", (*self.drawn, self.drawn[0] + 20, self.drawn[1] + 20))
        return picture

    async def at(self, x: float, y: float) -> dict:
        return {"known": bool(self.named), "role": "button", "name": self.named, "what": f"button {self.named}",
                "ident": [42, self.row]}

    async def gate(self, mode: str, hit: dict) -> tuple[str, str]:
        return "send", "a button that sends"


@pytest.mark.parametrize("named, meanwhile, status", [
    ("", {"drawn": (110, 90)}, "failed"),           # drawn where it points
    ("", {"drawn": (320, 240)}, "ok"),              # drawn far from it
    ("Send", {"named": "Delete all"}, "failed"),    # another button there
    ("Delete", {"row": 2}, "failed"),               # the same button of the next row
    ("Send", {"drawn": (110, 90)}, "ok"),           # the same button, its picture live
])
def test_a_press_by_picture_lands_only_on_what_its_question_showed(named, meanwhile, status):
    window = Drawing(named)

    async def ask(card: dict) -> dict:
        for what, value in meanwhile.items():
            setattr(window, what, value)
        return {"yes": True}

    async def doubted(kind: str, action: dict):
        return None

    seen = act.Sight(window, profile.Profile(), ask=ask, task=ASKED, review=doubted)
    (done,) = run(seen, {"do": "click", "at": (120, 100)})
    assert (done["status"], window.sent) == (status, [("click", 1)] if status == "ok" else [])
    assert ("[changed]" in done["line"] and "look again" in done["line"]) == (status == "failed")


def test_a_key_answered_after_the_window_moved_is_not_pressed(monkeypatch):
    window, moved = Drawing(), []
    monkeypatch.setattr(act.capture, "stale", lambda picture: "the window moved" if moved else "")

    async def ask(card: dict) -> dict:
        moved.append(card)
        return {"yes": True}

    async def doubted(kind: str, action: dict):
        return None

    seen = act.Sight(window, profile.Profile(), ask=ask, task=ASKED, review=doubted)
    (done,) = run(seen, {"do": "key", "key": "Enter"})
    assert (done["status"], window.sent, len(moved)) == ("failed", [], 1) and "[changed]" in done["line"]
