"""What acting in the app's browser puts to the person, and when (web/operate.py, panels/browser.py, safety/review.py):
the act is judged, never the page's own traffic; one act is asked about once and its answer kept for the turn; a
card nobody answered in time leaves the act waiting with the card still answerable, its later answer kept for the
next turn; a press on the chat laid over the page is no press on the page; and the reviewer's answer is read as a
weak model gives it.

The site is a stand-in on 127.0.0.1 in the headless browser: a signed-in creator page whose “My” tab draws the
numbers, and which posts device data to another host (localhost) on load and on every click, as short-video sites
do. No model runs; the card's answers and the reviewer are scripted."""
from __future__ import annotations

import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import ClassVar

import pytest
from harness.wait import until_async

from mibo.panels.browser import Operating
from mibo.safety import review
from mibo.safety.asked import act_of
from mibo.web import gate, operate, opheld
from mibo.window.paneop import on_page

PAGE = """<!doctype html><meta charset="utf-8"><title>创作者中心</title>
<nav><span class="tab" id="mine" style="cursor:pointer">我的</span> <span class="tab" style="cursor:pointer">推荐</span></nav>
<main id="out">小乐 · 已登录</main>
<section id="fan" hidden><p>阿杰：一直在看你的视频，加油！</p>
<textarea id="r1" aria-label="回复阿杰"></textarea> <button id="send1">回复</button>
<span id="pin" style="cursor:pointer">置顶</span></section>
<script>
const beat = () => fetch("http://localhost:PORT/api/monitor", {method: "POST", mode: "no-cors",
  headers: {"Content-Type": "text/plain"}, body: JSON.stringify({gpu: "ANGLE", t: Math.round(performance.now())})});
document.addEventListener("click", beat, true);
beat();
mine.onclick = () => { out.textContent = "粉丝 12.8万 · 获赞 356.2万 · 近7日播放 48.3万"; fan.hidden = false; };
send1.onclick = () => fetch("/api/reply", {method: "POST", headers: {"Content-Type": "application/json"},
  body: JSON.stringify({to: "阿杰", text: r1.value})}).then(() => { r1.value = ""; });
pin.onclick = () => fetch("/api/pin", {method: "POST", body: '{"post": 7}'}).then(() => { pin.textContent = "已置顶"; });
</script>"""
REPLY = "谢谢支持，下周更新"  # copy: voice


class Site(BaseHTTPRequestHandler):
    """The creator page, and every POST it receives by path."""
    posts: ClassVar[list] = []

    def do_GET(self):
        self._send(200, "text/html; charset=utf-8", PAGE.replace("PORT", str(self.server.server_address[1])))

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8", "replace")
        Site.posts.append((self.path, body))
        self._send(204, "text/plain", "")

    def do_OPTIONS(self):
        self._send(204, "text/plain", "")

    def _send(self, status: int, kind: str, text: str) -> None:
        raw = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


def posted(path: str) -> list[str]:
    return [body for where, body in Site.posts if where == path]


class Errand:
    """Hands on the creator page with scripted answers: each card the person is shown and each review asked."""

    def __init__(self, page, answers=(), kept=None, tmp=None, reviewer=None, turn: tuple = ()):
        self.cards, self.reviews, self.answers = [], [], list(answers)
        tally = review.Tally()

        async def ask(card):
            self.cards.append(card)
            return self.answers.pop(0)

        async def judge(action):
            # With a `reviewer` model, its verdict as review.decide gives it in chat turn `turn`.
            self.reviews.append(action)
            if reviewer is None:
                return review.Verdict("ask", "stand-in", "review")
            said = [{"text": f"打开 127.0.0.1 的我的，回复阿杰的留言：{REPLY}，再置顶", "at": time.time()}]  # copy: voice
            return await review.decide("browser", said, action, ask=reviewer, attended=True, tally=tally, turn=turn)
        from mibo.web.tabs import PlaywrightTab
        self.hands = operate.Hands(PlaywrightTab(page), ask=ask, allowed=gate.Allowed(tmp), attended=lambda: True,
                                   review=judge, kept=kept)


@pytest.fixture
def creator_page(tmp_path):
    """A page of the stand-in site in the headless browser, and the event loop it runs on."""
    from mibo.web import installed_browser
    try:
        from playwright.async_api import async_playwright
    except ImportError as missing:
        pytest.skip(f"no Playwright: {missing}")
    Site.posts = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    loop = asyncio.new_event_loop()
    pw = loop.run_until_complete(async_playwright().start())
    found = installed_browser.find_browser()
    try:
        browser = loop.run_until_complete(pw.chromium.launch(executable_path=str(found) if found else None,
                                                             headless=True))
    except Exception as missing:
        loop.run_until_complete(pw.stop())
        server.shutdown()
        pytest.skip(f"no headless browser: {missing}")
    page = loop.run_until_complete(browser.new_page(viewport={"width": 900, "height": 700}))
    loop.run_until_complete(page.goto(f"http://127.0.0.1:{server.server_address[1]}/"))
    yield SimpleNamespace(page=page, run=loop.run_until_complete, tmp=tmp_path)
    loop.run_until_complete(browser.close())
    loop.run_until_complete(pw.stop())
    loop.close()
    server.shutdown()
    server.server_close()


def ref(hands, role: str, name: str) -> int:
    """The ref of the control with this role and name in the latest look."""
    return next(i for i, (r, n) in hands.page.last.items() if (r, n) == (role, name))


async def reply(hands) -> dict:
    """The reply typed under the fan's message, and its button pressed, by the refs of a look."""
    await hands.look()
    await hands.act({"do": "type", "id": ref(hands, "textbox", "回复阿杰"), "text": REPLY})  # copy: voice
    return await hands.act({"do": "click", "id": ref(hands, "button", "回复")})  # copy: voice


@pytest.mark.browser
@pytest.mark.slow
def test_a_tab_pressed_on_a_signed_in_page_asks_nothing_while_the_page_posts_device_data(creator_page):
    errand = Errand(creator_page.page, tmp=creator_page.tmp)

    async def go():
        await errand.hands.look()
        done = await errand.hands.act({"do": "click", "text": "我的"})
        await until_async(lambda: len(posted("/api/monitor")) >= 2, 5, 0.05, "the page's device data")
        seen = await errand.hands.look()
        await errand.hands.close()
        return done, seen
    done, seen = creator_page.run(go())
    assert done["status"] == "ok" and "12.8万" in seen["state"]
    assert (errand.cards, errand.reviews) == ([], [])
    assert len(posted("/api/monitor")) >= 2


@pytest.mark.browser
@pytest.mark.slow
def test_a_reply_typed_and_pressed_is_one_question_and_goes_on_yes(creator_page):
    errand = Errand(creator_page.page, answers=[{"yes": True, "never": False}], tmp=creator_page.tmp)

    async def go():
        await errand.hands.look()
        await errand.hands.act({"do": "click", "text": "我的"})
        pressed = await reply(errand.hands)
        await until_async(lambda: posted("/api/reply"), 5, 0.05, "the reply at the site")
        # A second send would follow the first at once: the count is read after it could have come.
        await asyncio.sleep(0.3)
        await errand.hands.close()
        return pressed
    pressed = creator_page.run(go())
    assert pressed["status"] == "ok"
    assert len(errand.cards) == 1 and errand.cards[0]["text"] == f"回复阿杰: {REPLY}"
    assert [json.loads(body)["text"] for body in posted("/api/reply")] == [REPLY]


@pytest.mark.browser
@pytest.mark.slow
def test_an_unanswered_card_leaves_the_errand_waiting_and_its_later_answer_is_kept_for_the_act(creator_page):
    kept: dict = {}
    first = Errand(creator_page.page, answers=[{"waiting": "回复阿杰"}], kept=kept, tmp=creator_page.tmp)

    async def waiting():
        await first.hands.look()
        await first.hands.act({"do": "click", "text": "我的"})
        pressed = await reply(first.hands)
        await first.hands.close()
        return pressed
    pressed = creator_page.run(waiting())
    assert (pressed["status"], pressed["result"]) == ("waiting", "回复阿杰")
    assert posted("/api/reply") == []
    # The person answers the card afterwards (Operating.keep), and the errand goes on with the same answers.
    kept[first.cards[0]["act"]] = {"yes": True}
    again = Errand(creator_page.page, kept=kept, tmp=creator_page.tmp)

    async def going_on():
        await again.hands.look()
        pressed = await again.hands.act({"do": "click", "id": ref(again.hands, "button", "回复")})  # copy: voice
        await until_async(lambda: posted("/api/reply"), 5, 0.05, "the reply at the site")
        # A second send would follow the first at once: the count is read after it could have come.
        await asyncio.sleep(0.3)
        await again.hands.close()
        return pressed
    assert creator_page.run(going_on())["status"] == "ok"
    assert again.cards == [] and [json.loads(body)["text"] for body in posted("/api/reply")] == [REPLY]


@pytest.mark.browser
@pytest.mark.slow
def test_a_press_that_saves_to_the_site_itself_goes_only_on_the_reviewers_pass(creator_page):
    # Not passed, carrying nothing of theirs: not sent, nobody asked, and the press reported as not done
    # (web/opheld.py _cancels).
    errand = Errand(creator_page.page, tmp=creator_page.tmp)

    async def go():
        await errand.hands.look()
        await errand.hands.act({"do": "click", "text": "我的"})
        await errand.hands.look()
        pressed = await errand.hands.act({"do": "click", "text": "置顶"})
        await errand.hands.close()
        return pressed
    pressed = creator_page.run(go())
    assert pressed["status"] == "not_done" and "[not done]" in pressed["line"]
    assert errand.cards == [] and len(errand.reviews) == 1
    assert posted("/api/pin") == []


class Unreachable:
    """A stand-in reviewer model that cannot be reached its first `down` times, then passes the act."""

    def __init__(self, down: int):
        self.down, self.tries = down, 0

    async def __call__(self, system, messages):
        self.tries += 1
        if self.tries <= self.down:
            raise ConnectionError("the reviewer's service is down")
        return json.dumps(PASS)


@pytest.mark.browser
@pytest.mark.slow
def test_with_the_reviewer_unreachable_nothing_is_sent_and_a_press_made_again_goes_on_its_pass(creator_page):
    errand = Errand(creator_page.page, tmp=creator_page.tmp, reviewer=Unreachable(2), turn=("c1", "t1"))

    async def go():
        await errand.hands.look()
        await errand.hands.act({"do": "click", "text": "我的"})
        down = await reply(errand.hands)
        await asyncio.sleep(0.3)
        sent = posted("/api/reply")
        again = await errand.hands.act({"do": "click", "id": ref(errand.hands, "button", "回复")})  # copy: voice
        await until_async(lambda: posted("/api/reply"), 5, 0.05, "the reply at the site")
        # A second send would follow the first at once: the count is read after it could have come.
        await asyncio.sleep(0.3)
        await errand.hands.close()
        return down, sent, again
    down, sent, again = creator_page.run(go())
    assert down["status"] == "review_down" and review.DOWN in down["line"] and sent == []
    assert again["status"] == "ok" and errand.cards == []
    assert [json.loads(body)["text"] for body in posted("/api/reply")] == [REPLY]

    # The page's own request after a press, carrying nothing of theirs: not sent while the reviewer cannot be
    # reached, and the second outage in the turn is what a review that did not pass it is (web/opheld.py _cancels):
    # dropped, nobody asked, the press reported as not done.
    pinning = Errand(creator_page.page, tmp=creator_page.tmp, reviewer=Unreachable(4), turn=("c1", "t2"))

    async def pin():
        await pinning.hands.look()
        down = await pinning.hands.act({"do": "click", "text": "置顶"})
        again = await pinning.hands.act({"do": "click", "text": "置顶"})
        await pinning.hands.close()
        return down, again
    down, again = creator_page.run(pin())
    assert down["status"] == "review_down" and review.DOWN in down["line"]
    assert again["status"] == "not_done" and pinning.cards == []
    assert posted("/api/pin") == []


class Pane:
    """The pane's column as Operating tells it: the card shown, the answer told, the card left answered."""

    def __init__(self):
        self.op, self.shown, self.told, self.kept = None, [], [], []

    def front(self, tab):
        pass

    def operate(self, task, go_on=False):
        self.op = {"held": ""}

    def op_card(self, card, text):
        self.shown.append(card)

    def op_answered(self, state, text):
        self.told.append(state)

    def op_kept(self, yes):
        self.kept.append(yes)


def test_a_question_whose_time_runs_out_stays_answerable_and_its_answer_is_kept(monkeypatch, tmp_path):
    monkeypatch.setattr(operate, "CARD_S", 0.5)
    pane = Pane()
    run = Operating(SimpleNamespace(pane=pane, attended=lambda: True, show=lambda: None), tmp_path,
                    SimpleNamespace(home=tmp_path / "home", question_said=lambda conversation, entry: None,
                                    answer_said=lambda ident, state, line="": None))
    run.lang = "zh"  # as the service's act call gives the interface language
    card = {"id": "c1", "kind": "outward", "site": "127.0.0.1", "to": "阿杰", "text": REPLY, "button": "回复",
            "skippable": True, "act": ("card", "outward", "127.0.0.1", "回复", REPLY, "阿杰")}
    assert asyncio.run(run.ask(card, 1)) == {"waiting": act_of(card, "zh")}
    assert len(pane.shown) == 1 and pane.told == []
    # The person's next message beside the page answers it (engine/loop.py hands it to the page, which reads it with
    # safety/answered.py).
    assert run.keep(True)
    assert run.kept == {card["act"]: {"yes": True}} and pane.kept == [True]
    assert not run.keep(True)


@pytest.mark.parametrize("top", [True, False])
def test_a_held_request_the_page_gave_up_is_dropped_without_a_fault(top):
    # WebView2's answer for a request id it no longer holds.
    async def cdp(method, params):
        raise RuntimeError("Value does not fall within the expected range.")
    asyncio.run(opheld.Holding._drop(SimpleNamespace(tab=SimpleNamespace(cdp=cdp)), {"requestId": "gone"}, top))


def test_a_press_on_the_chat_laid_over_the_page_is_not_a_press_on_the_page():
    # The chat column over the right of a pane 1000 CSS px wide, on a display at 200%.
    cuts = [[600, 0, 400, 800]]
    assert on_page(300, 300, 2000, 1600, cuts, 2.0)
    assert not on_page(1500, 300, 2000, 1600, cuts, 2.0)
    assert not on_page(2100, 300, 2000, 1600, cuts, 2.0)
    assert on_page(1500, 300, 2000, 1600, [], 2.0)


ACTION = {"area": "browser", "kind": "outward", "where": "127.0.0.1", "target": ["阿杰"], "text": REPLY,
          "page_says": "回复"}
PASS = {"costly": "", "kind_asked": True, "target_named": True, "text_given": True, "nothing_added": True, "decision": "go",
        "does": "发表评论", "reason": "stand-in"}


def reviewed(*answers: str) -> tuple[review.Verdict, int]:
    asked = []

    async def ask(system, messages):
        asked.append(messages)
        return answers[len(asked) - 1]
    said = [{"text": f"打开我的，回复阿杰的留言：{REPLY}", "at": time.time()}]  # copy: voice
    return asyncio.run(review.review(said, ACTION, ask=ask)), len(asked)


def test_the_reviewer_is_asked_once_more_when_its_answer_cannot_be_read():
    verdict, calls = reviewed("", json.dumps(PASS))
    assert (verdict.decision, verdict.by, calls) == ("go", "review", 2)
    verdict, calls = reviewed("无法判断", "仍然无法判断")  # copy: voice
    assert (verdict.decision, verdict.by, calls) == ("ask", "failed", 2)


def test_a_verdict_wrapped_in_words_is_read_and_a_go_without_every_check_is_an_ask():
    verdict, calls = reviewed(f"结论如下：{json.dumps(PASS)} 以上。")  # copy: voice
    assert (verdict.decision, calls) == ("go", 1)
    verdict, _ = reviewed(json.dumps({"decision": "Go", "reason": "stand-in"}))
    assert verdict.decision == "ask"
