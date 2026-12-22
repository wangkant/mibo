"""The scenes tools/readme_pictures.py takes: it starts pytest on this file; not run directly.

README_PICTURES (JSON): "out", the folder the pictures go to, and "cases", a list of [picture, language]."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import queue
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from harness.clock import Clock
from harness.model import call, held, say, text
from harness.page import Browser, Page, measured
from harness.pane import Pane
from harness.wait import until
from PIL import Image, ImageDraw

from mibo import updates
from mibo.engine import search
from mibo.safety import review
from mibo.shell import grants
from mibo.web import installed_browser
from mibo.web.pageops import Page as Looked
from mibo.web.tabs import PaneTab
from mibo.window.paneop import OperatedPane

ASKED = json.loads(os.environ["README_PICTURES"])
OUT = Path(ASKED["out"])
SHOP = Path(__file__).with_name("shop.html")
ADDRESS = "https://shop.example"
FRAME = "readme-window"
NAMED = "my-model"
# CSS px. The hero's window is as narrow as it can be with the chat beside the page, so its text stays readable at the
# 850 px GitHub shows a picture at; the other two are drawn for half that width.
HERO, HALF = (1080, 796), (540, 1100)
HALF_HIGH = 780
SCALE = 2
QUALITY = 88
# Each picture lies on a pale ground with its corners round: on a white page nothing else would show where it ends.
GROUND, MARGIN, RADIUS = "#e4ebf5", 20, 14
WAIT_S = 30
# Every picture's day, on this computer's clock, so that a second run gives the same pictures: a Tuesday afternoon and
# evening, and the next morning at 8.
AFTERNOON, EVENING, MORNING = (datetime(2026, 12, 15, 15, 20), datetime(2026, 12, 15, 21, 4),
                               datetime(2026, 12, 16, 8, 0))

SAID = {
    "en": {
        "order": "Order the cheapest 27-inch 4K monitor with USB-C on shop.example",
        "narrow": "Show only monitors with USB-C", "buy": "Open the order for the Heron 27 at $279.00",
        "pay": "Pay for the order", "does": "Order the Heron 27 monitor", "reason": "a payment",
        "sort": "Sort my Downloads folder by type",
        "sorted": "Your Downloads folder is sorted: 5 documents, 4 pictures and 2 recordings, each in a folder "
                  "for its kind.",
        "folders": ("Documents", "Pictures", "Music"),
        "files": ("Lease agreement.pdf", "Invoice November.pdf", "Travel plan.docx", "Budget 2026.xlsx",
                  "Reading list.txt", "Harbor at dusk.jpg", "Floor plan.png", "Garden.jpg", "Family dinner.jpg", "Interview.mp3", "Lecture 3.m4a"),
        "daily": "Every morning at 8, summarize the latest news for me",
        "title": "News summary", "request": "Summarize the latest news, with links to the sources", "when": "every morning at 8",
        "made": "Done. The first summary comes tomorrow at 8:00.",
        "query": "latest news",
        "news": "Good morning. Two main stories today:\n\n"
                "1. **Night trains return to the coast line.** Service resumes on Friday, after a year of track work. "
                "[Daily Harbor](https://daily.example/night-trains)\n"
                "2. **The city library opens on Sundays.** The new hours begin in January. "
                "[Town Record](https://record.example/library)",
        "pages": {"https://daily.example/night-trains": ("Daily Harbor", "Night trains return to the coast line"),
                  "https://record.example/library": ("Town Record", "City library to open on Sundays")},
    },
    "zh": {
        "order": "在 shop.example 订购最便宜的 27 英寸 4K 显示器，要带 USB-C 接口",
        "narrow": "只显示带 USB-C 接口的显示器", "buy": "打开苍鹭 27 的订单，¥1,899.00",
        "pay": "为订单付款", "does": "订购苍鹭 27 显示器", "reason": "付款",
        "sort": "把下载文件夹按类型整理好",
        "sorted": "下载文件夹已整理好：5 份文档、4 张图片和 2 段录音，已分别移入对应类型的文件夹。",
        "folders": ("文档", "图片", "音频"),
        "files": ("租房合同.pdf", "11 月发票.pdf", "旅行计划.docx", "2026 年预算.xlsx", "书单.txt", "黄昏的港口.jpg",
                  "户型图.png", "花园.jpg", "家庭聚餐.jpg", "访谈录音.mp3", "第三讲.m4a"),
        "daily": "每天早上 8 点为我汇总最新要闻",
        "title": "要闻汇总", "request": "汇总最新要闻，并附上来源链接", "when": "每天早上 8 点",
        "made": "已设置好，首次汇总将于明天 8:00 发送。",
        "query": "最新要闻",
        "news": "早上好，今天有两条主要新闻：\n\n"
                "1. **沿海夜班列车恢复运行。** 线路施工历时一年，周五起恢复。[海港日报](https://daily.example/night-trains)\n"
                "2. **市图书馆周日开放。** 自一月起实行。[城市纪事](https://record.example/library)",
        "pages": {"https://daily.example/night-trains": ("海港日报", "沿海夜班列车恢复运行"),
                  "https://record.example/library": ("城市纪事", "市图书馆周日起开放")},
    },
}
# Which of the three folders each file goes to.
INTO = (0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2)


class ShownPane(Pane):
    """The tests' pane, telling the app's page of a run as the window's own pane does (paneop.OperatedPane)."""
    operate, op_step, op_said, op_result = (OperatedPane.operate, OperatedPane.op_step, OperatedPane.op_said,
                                            OperatedPane.op_result)
    op_card, op_answered, op_end, _tell_op = (OperatedPane.op_card, OperatedPane.op_answered, OperatedPane.op_end,
                                              OperatedPane._tell_op)
    _op_last = _reading = None

    def __init__(self, browser=None) -> None:
        super().__init__(browser)
        self.told: queue.Queue = queue.Queue()

    def tell(self, state: dict) -> None:
        self.told.put(json.loads(json.dumps(state)))

    def ui(self, do) -> None:
        """What the window's own thread does (its watch on the person's input) has no part here."""

    _watch_input = _unwatch_input = _hush = _uncue = None

    def shop(self, lang: str) -> None:
        """The shop answered inside the pane's browser, its pages drawn at the pictures' scale."""
        async def make() -> None:
            self.context = await self._browser.new_context(device_scale_factor=SCALE, color_scheme="light")
            await self.context.route(f"{ADDRESS}/**", lambda route: route.fulfill(
                body=SHOP.read_text(encoding="utf-8").replace("{lang}", lang), content_type="text/html; charset=utf-8"))
        self._call(make)

    def sized(self, wide: float, high: float) -> None:
        self._call(lambda: self._tab(0)["page"].set_viewport_size({"width": round(wide), "height": round(high)}))

    def picture(self) -> bytes:
        return self._call(lambda: self._tab(0)["page"].screenshot())

    def refs(self) -> dict:
        """Each named control of the page in front, by its name."""
        page, found = Looked(PaneTab(self, self.front_of)), {}
        # On a thread of its own: this one runs the page's own loop.
        reader = threading.Thread(target=lambda: asyncio.run(page.state(6000)))
        reader.start()
        reader.join()
        for ident, (_, name) in page.last.items():
            found.setdefault(name, ident)
        return found


@pytest.fixture(scope="module")
def chromium():
    started = Browser()
    yield started
    started.close()


@pytest.fixture
def scene(app, model, monkeypatch, tmp_path, chromium):
    made = Scene(app, model, monkeypatch, tmp_path, chromium)
    yield made
    assert made.failed == [], "the app failed at these, so a picture may lack what they give"
    for context in made.contexts:
        context.close()


class Scene:
    def __init__(self, app, model, monkeypatch, tmp, chromium) -> None:
        self.app, self.model, self.monkeypatch, self.tmp, self.chromium = app, model, monkeypatch, tmp, chromium
        self.contexts: list = []
        self.failed: list[str] = []
        self.clock = Clock(monkeypatch, AFTERNOON.timestamp())
        # Auto-review counts only the person's recent messages, so it reads the same clock.
        monkeypatch.setattr(review, "time", updates.time)

    def open(self, lang: str, size: tuple[int, int], before: str = "", at: datetime = AFTERNOON) -> Page:
        self.app.post("/api/look/toured")
        self.app.post("/api/look/lang", {"lang": lang})
        measured(self.app)
        context = self.chromium._browser.new_context(
            viewport={"width": size[0], "height": size[1]}, device_scale_factor=SCALE, color_scheme="light",
            reduced_motion="reduce", service_workers="block")
        self.contexts.append(context)
        # The scripted model under a name a person could have given theirs.
        context.route("**/api/modelbar", lambda route: route.fulfill(
            json={**route.fetch().json(), "model": NAMED, "short": NAMED}))
        page = Page(context, self.app, False, before)
        page.page.on("response", lambda answer: self.failed.append(answer.url) if answer.status >= 500 else None)
        self.now(page, at)
        page.goto()
        page.page.locator(".chat-input:visible").wait_for()
        return page

    def now(self, page: Page, at: datetime) -> None:
        self.clock.now = at.timestamp()
        page.page.clock.set_fixed_time(at)


def chat_of(page: Page, high: float = 0) -> tuple:
    """The chat's column as `keep` cuts it, or its first `high` px."""
    box = page.page.locator("#chat-view").bounding_box()
    return box["x"], box["y"], box["x"] + box["width"], box["y"] + (high or box["height"])


def still(page: Page) -> bytes:
    """The page as it stands; a picture anyone can see shows no folder of the computer it was taken on."""
    assert tempfile.gettempdir() not in page.page.inner_text("body").replace("\\\\", "\\")
    page.page.mouse.move(-1, -1)
    page.page.evaluate("document.fonts.ready")
    return page.page.screenshot(caret="hide", animations="disabled")


def keep(picture: bytes, name: str, box: tuple) -> None:
    """The part of the picture in `box` (CSS px: left, top, right, bottom) on its ground, as WebP."""
    image = Image.open(io.BytesIO(picture)).convert("RGB").crop(tuple(round(edge * SCALE) for edge in box))
    ground = Image.new("RGB", tuple(side + 2 * MARGIN * SCALE for side in image.size), GROUND)
    # The corners drawn four times as large and scaled down, so their edge is smooth.
    mask = Image.new("L", tuple(side * 4 for side in image.size))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), RADIUS * SCALE * 4, fill=255)
    ground.paste(image, (MARGIN * SCALE,) * 2, mask.resize(image.size, Image.Resampling.LANCZOS))
    OUT.mkdir(parents=True, exist_ok=True)
    ground.save(OUT / name, "WEBP", quality=QUALITY, method=6)


def replied(page: Page) -> None:
    page.page.locator(".chat-send:visible:not(.stopping)").wait_for()
    page.settle()


@pytest.mark.parametrize(("name", "lang"), ASKED["cases"])
def test_picture(name, lang, scene):
    {"hero": hero, "files": files, "schedule": schedule}[name](scene, lang, SAID[lang])


def hero(scene: Scene, lang: str, said: dict) -> None:
    pane = ShownPane.start(installed_browser.find_browser())
    try:
        pane.shop(lang)
        pane.open_tab(f"{ADDRESS}/monitors")
        _hero(scene, lang, said, pane)
    finally:
        pane.stop()


def _hero(scene: Scene, lang: str, said: dict, pane: ShownPane) -> None:
    app, model = scene.app, scene.model
    app.app.state.window = SimpleNamespace(pane=pane, show=lambda: None, attended=lambda: True, frame_key=FRAME,
                                           is_own_page=lambda key: key == FRAME, pet_look=lambda: None,
                                           # As on Windows, where the page draws the window's own three buttons.
                                           frameless=True, maximized=False, figure=lambda: "mibo",
                                           take_goto=lambda: "", frame_seen=lambda: None,
                                           browse_place=lambda *place: True, browse_room=lambda *room: True,
                                           browse_do=lambda *press: True)
    page = scene.open(lang, HERO, before=f"sessionStorage.setItem('mibo-frame', {FRAME!r});")
    p = page.page

    def told(**state) -> None:
        tab = pane.tabs()[0]
        p.evaluate("(s) => paBrowse(s)", {"url": tab["url"], "title": tab["title"], "back": tab["url"] != opened,
                                          "forward": False, "loading": False, "private": False, **state})

    def until_there(there, what: str) -> None:
        """The pane's word passed on to the page while something is waited for."""
        end = time.monotonic() + WAIT_S
        while not there():
            assert time.monotonic() < end, f"{what} did not come"
            while not pane.told.empty():
                p.evaluate("(s) => paBrowse(s)", pane.told.get())
            p.wait_for_timeout(100)

    p.locator("#side-toggle").click()
    opened = pane.tabs()[0]["url"]
    told(open=True)
    p.locator("section.browse").wait_for(state="visible")
    # The sidebar folds in a movement; the page has its place once that has ended.
    p.evaluate("Promise.allSettled(document.getAnimations().map((motion) => motion.finished))")
    p.wait_for_timeout(300)
    area = p.locator(".browse-area").bounding_box()
    pane.sized(area["width"], area["height"])
    listed = pane.refs()
    buy = next(ident for name, ident in listed.items() if name.endswith((" Heron 27", " 苍鹭 27")))
    usb = next(ident for name, ident in listed.items() if "USB-C" in name)
    ordered, pay = threading.Event(), {"do": "click", "ref": 0, "what": said["pay"]}
    model.script(call("look"),
                 call("act", steps=[{"do": "click", "ref": usb, "what": said["narrow"]},
                                    {"do": "click", "ref": buy, "what": said["buy"]}]),
                 held(ordered, call("act", steps=[pay])))
    model.script(*[text(json.dumps({"asks": "readable", "say": ""}))] * 8, purpose="judge")
    model.script(text(json.dumps({
        "does": said["does"], "costly": "order", "kind_asked": True, "target_named": True, "text_given": True,
        "nothing_added": True, "decision": "ask", "reason": said["reason"]})), purpose="reviewer")
    page.type(said["order"])
    until_there(lambda: model.left() == 0, "the order page")
    pay["ref"] = next(ident for name, ident in pane.refs().items() if "279" in name or "1,899" in name)
    ordered.set()
    card = p.locator(".chat-messages .ask-card .pa-btn-primary")
    until_there(lambda: card.count() and app.get("/api/browser/confirm").json().get("card"), "the approval")
    told()
    p.wait_for_timeout(300)
    # The composer has the focus while the question waits; the picture leaves its ring out.
    p.evaluate("document.activeElement.blur()")
    until_there(lambda: pane.told.empty(), "the run's last word")
    shop = base64.b64encode(pane.picture()).decode()
    p.evaluate("""async (data) => {
      const view = Object.assign(new Image(), { src: `data:image/png;base64,${data}` });
      await view.decode();
      view.style.cssText = "display: block; width: 100%; height: 100%";
      document.querySelector(".browse-area").replaceChildren(view);
    }""", shop)
    taken = still(page)
    keep(taken, f"hero-{lang}.webp", (0, 0, *HERO))
    keep(taken, f"hero-{lang}-phone.webp", chat_of(page))
    model.scripts["judge"].clear()
    model.script(say("OK."))
    p.locator(".chat-messages .ask-card .pa-btn-secondary").click()
    until_there(lambda: model.left() == 0, "the reply")


def files(scene: Scene, lang: str, said: dict) -> None:
    # The person's own folders under their own names, which the steps say.
    scene.monkeypatch.setenv(grants.DIRS_ENV, os.pathsep.join(str(scene.tmp / name.title()) for name in grants.DIRS))
    downloads = scene.tmp / "Downloads"
    downloads.mkdir()
    for n, name in enumerate(said["files"]):
        (downloads / name).write_bytes(bytes(1000 + n))
    moves = [{"from": name, "to": f"{said['folders'][into]}/{name}"}
             for name, into in zip(said["files"], INTO, strict=True)]
    scene.model.script(call("list_files", path=str(downloads)),
                       call("move_files", folder=str(downloads), moves=moves), say(said["sorted"]))
    page = scene.open(lang, HALF)
    page.type(said["sort"])
    changes = page.page.locator(".act-chg-head")
    changes.wait_for()
    replied(page)
    changes.click()
    page.page.locator(".act-chg-foot button").scroll_into_view_if_needed()
    keep(still(page), f"files-{lang}.webp", chat_of(page, HALF_HIGH))


def schedule(scene: Scene, lang: str, said: dict) -> None:
    async def rows(web, query, *rest, **more) -> list[dict]:
        return [{"title": title, "url": url, "snippet": site} for url, (site, title) in said["pages"].items()]

    def page_of(route) -> None:
        """What the app would read of a page of the search (panels/links.py)."""
        url = parse_qs(urlsplit(route.request.url).query)["url"][0]
        site, title = said["pages"][url]
        route.fulfill(json={"url": url, "site": site, "host": urlsplit(url).hostname, "title": title, "description": "",
                            "embed": "", "length": None, "kind": "page", "ok": True, "given": True, "picture": "",
                            "icon": ""})
    scene.monkeypatch.setattr(search.WebSearch, "_search_rows", rows)
    scene.model.script(call("schedule_create", title=said["title"], kind="task", request=said["request"],
                            when=said["when"], rule={"repeat": "daily", "time": "08:00"}), say(said["made"]))
    page = scene.open(lang, HALF, at=EVENING)
    page.page.route("**/api/link/preview*", page_of)
    page.type(said["daily"])
    page.page.locator(".task-note-text").wait_for()
    replied(page)
    scene.now(page, MORNING)
    # The next day's first turn has the memory go over the day before: nothing in it to keep.
    scene.model.script(text(json.dumps({"facts": [], "plans": [], "summary": "", "topics": [], "health": []})),
                       purpose="fold")
    scene.model.script(call("web_search", query=said["query"]), say(said["news"]))
    (task,) = scene.app.get("/api/schedule").json()["tasks"]
    scene.app.post("/api/schedule", {"action": "run", "id": task["id"]})
    until(lambda: scene.model.left() == 0 and scene.app.get("/api/schedule").json()["tasks"][0]["runs"], WAIT_S, 0.1,
          "the first run")
    page.reload()
    page.page.locator(".task-mark").wait_for()
    page.settle()
    keep(still(page), f"schedule-{lang}.webp", chat_of(page, HALF_HIGH))
