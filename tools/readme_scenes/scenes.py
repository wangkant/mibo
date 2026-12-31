"""The scenes tools/readme_pictures.py takes: it starts pytest on this file; not run directly.

README_PICTURES (JSON): "out", the folder the pictures go to, and "cases", a list of [picture, language]."""
from __future__ import annotations

import io
import json
import math
import os
import tempfile
from datetime import datetime
from pathlib import Path
from string import Template
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from harness.clock import Clock
from harness.model import call, say, text
from harness.page import OWN_WINDOW, Browser, Page, _executable, measured
from harness.wait import until
from openpyxl import Workbook
from PIL import Image, ImageDraw

from mibo import updates
from mibo.cues import board, paint, place
from mibo.engine import search
from mibo.safety import review
from mibo.shell import grants
from mibo.window import pill

HERE = Path(__file__).parent
ASKED = json.loads(os.environ["README_PICTURES"])
OUT = Path(ASKED["out"])
NAMED = "my-model"
# CSS px. The window with a file beside the chat, the same reply for a phone, and what is drawn for half the 850 px GitHub
# shows a picture at: a chat and a browser, so that their text stays readable.
HERO, PHONE, HALF, SCREEN = (1120, 700), (430, 640), (540, 1100), (540, 396)
HALF_HIGH = 632
# Where the page begins in SCREEN, below the tabs and the address (screen.html).
PAGE_TOP = 72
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
                "[Town Record](https://town.example/library)",
        "pages": {"https://daily.example/night-trains": ("Daily Harbor", "Night trains return to the coast line"),
                  "https://town.example/library": ("Town Record", "City library to open on Sundays")},
    },
    "zh": {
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
                "2. **市图书馆周日开放。** 自一月起实行。[城市纪事](https://town.example/library)",
        "pages": {"https://daily.example/night-trains": ("海港日报", "沿海夜班列车恢复运行"),
                  "https://town.example/library": ("城市纪事", "市图书馆周日起开放")},
    },
}
# What the deck of the first picture says (deck.py).
DECKS = {
    "en": {
        "ask": "Make a presentation from the fourth-quarter sales in Documents",
        "table": "Q4 sales.xlsx", "file": "Sales review.pptx", "east": "", "names": ("Online", "Stores"),
        "rows": (("October", 412, 298), ("November", 536, 305), ("December", 648, 371)), "month": "Month",
        "title": "Fourth-quarter sales review", "when": "October to December 2026",
        "result": "Sales reached $2.57 million, led by online orders",
        "figures": (("$2.57M", "total sales"), ("62%", "came from online orders"), ("+57%", "online, October to December")),
        "online": "Online  $1.60M", "stores": "Stores  $0.97M",
        "trend": "Online sales grew every month ($1,000)", "steps": "Suggestions for the first quarter",
        "plan": (("truck", "January", "Extend delivery to weekends"), ("clock", "February", "Review store opening hours"),
                 ("warehouse", "March", "Open the second warehouse")),
        "done": "The presentation is ready. Its four slides show the quarter's results, the trend by month and suggestions for "
                "the first quarter. The figures come from “Q4 sales.xlsx”.",
    },
    "zh": {
        "ask": "根据文档中的第四季度销售数据，制作一份演示文稿",
        "table": "第四季度销售.xlsx", "file": "销售回顾.pptx", "east": "Microsoft YaHei", "names": ("线上", "门店"),
        "rows": (("10 月", 412, 298), ("11 月", 536, 305), ("12 月", 648, 371)), "month": "月份",
        "title": "第四季度销售回顾", "when": "2026 年 10 月至 12 月",
        "result": "销售额达 257 万元，线上订单占六成",
        "figures": (("257 万", "季度销售额（元）"), ("62%", "来自线上订单"), ("+57%", "线上增长，10 月至 12 月")),
        "online": "线上  160 万元", "stores": "门店  97 万元",
        "trend": "线上销售逐月增长（千元）", "steps": "第一季度建议",
        "plan": (("truck", "1 月", "配送服务延长至周末"), ("clock", "2 月", "调整门店营业时间"),
                 ("warehouse", "3 月", "启用第二仓库")),
        "done": "演示文稿已完成，共 4 页：季度业绩、月度趋势和第一季度建议。数据来自“第四季度销售.xlsx”。",
    },
}
# The site of the two pictures of the screen (screen.html): a form Mibo fills in, and a page it shows a place on.
SITES = {
    "en": {
        "site": "Riverside Library", "menu": "My account",
        "form": "Reserve a meeting room", "send": "Reserve",
        "fields": (("Date", "Thursday, December 17"), ("Time", "3:00 PM – 5:00 PM"), ("Name", "Lin Chen"), ("People", "6")),
        "doing": "Filling in the form",
        "loans": "My loans", "rows": (("Baking Bread at Home", "Due December 18"), ("A Short History of Maps", "Due December 18"),
                                      ("Atlas of the Night Sky", "Due December 21")),
        "renew": "Renew all", "say": "Renews all three at once",
    },
    "zh": {
        "site": "河畔图书馆", "menu": "我的账户",
        "form": "预约会议室", "send": "预约",
        "fields": (("日期", "12 月 17 日，周四"), ("时间", "15:00 – 17:00"), ("姓名", "陈琳"), ("人数", "6")),
        "doing": "填写预约表",
        "loans": "我的借阅", "rows": (("家庭烘焙入门", "12 月 18 日到期"), ("地图简史", "12 月 18 日到期"), ("星空图册", "12 月 21 日到期")),
        "renew": "全部续借", "say": "三本一次续借",
    },
}
# The chat from its beginning, and no ring round what was pressed.
CALM = """() => {
  document.activeElement.blur();
  for (const node of document.querySelectorAll("#chat-view *")) node.scrollTop = 0;
}"""
# Which of the three folders each file goes to.
INTO = (0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2)


@pytest.fixture(scope="module")
def chromium():
    started = Browser()
    # As on a screen at SCALE: the frame a deck is drawn in is a process of its own, which a page's own factor does not reach.
    started._browser.close()
    started._browser = started._playwright.chromium.launch(executable_path=_executable(started._playwright), headless=True,
                                                           args=[f"--force-device-scale-factor={SCALE}"])
    yield started
    started.close()


@pytest.fixture
def scene(app, model, monkeypatch, tmp_path, chromium):
    made = Scene(app, model, monkeypatch, tmp_path, chromium)
    yield made
    made.close()
    assert made.failed == [], "the app failed at these, so a picture may lack what they give"


class Scene:
    def __init__(self, app, model, monkeypatch, tmp, chromium) -> None:
        self.app, self.model, self.monkeypatch, self.tmp, self.chromium = app, model, monkeypatch, tmp, chromium
        self.contexts: list = []
        self.failed: list[str] = []
        # The app as its own window has it: the page draws that window's bar, and the pill has a key (window/pill.py).
        app.app.state.window = SimpleNamespace(
            frame_key="stand-in", compact_key="small", pill_key="pill", is_own_page=lambda key: key == "stand-in", pet=False,
            can_hide=True, frameless=True, maximized=False, front=True, figure=lambda: "mibo", take_goto=lambda: "",
            frame_seen=lambda: None, notify=lambda *told: None, pet_look=lambda: None)
        self.clock = Clock(monkeypatch, AFTERNOON.timestamp())
        # Auto-review counts only the person's recent messages, so it reads the same clock.
        monkeypatch.setattr(review, "time", updates.time)

    def open(self, lang: str, size: tuple[int, int], before: str = "", at: datetime = AFTERNOON) -> Page:
        self.app.post("/api/look/toured")
        self.app.post("/api/look/lang", {"lang": lang})
        measured(self.app)
        context = self.context(size)
        # The scripted model under a name a person could have given theirs.
        context.route("**/api/modelbar", lambda route: route.fulfill(
            json={**route.fetch().json(), "model": NAMED, "short": NAMED}))
        page = Page(context, self.app, False, before)
        page.page.on("response", lambda answer: self.failed.append(answer.url) if answer.status >= 500 else None)
        self.now(page, at)
        page.goto()
        page.page.locator(".chat-input:visible").wait_for()
        return page

    def context(self, size: tuple[int, int]):
        context = self.chromium._browser.new_context(
            viewport={"width": size[0], "height": size[1]}, device_scale_factor=SCALE, color_scheme="light",
            reduced_motion="reduce", service_workers="block")
        self.contexts.append(context)
        return context

    def close(self) -> None:
        """Its pages gone before what answers them is: a page left open goes on asking, and fails the next picture."""
        while self.contexts:
            context = self.contexts.pop()
            context.unroute_all(behavior="ignoreErrors")
            context.close()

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
    framed(Image.open(io.BytesIO(picture)).convert("RGB").crop(tuple(round(edge * SCALE) for edge in box)), name)


def framed(image: Image.Image, name: str) -> None:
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
    {"hero": hero, "works": works, "shows": shows, "files": files, "schedule": schedule}[name](scene, lang, SAID[lang])


def theirs(scene: Scene) -> Path:
    """The person's own folders under their own names, which the steps say; Documents of them."""
    names = [scene.tmp / name.title() for name in grants.DIRS]
    scene.monkeypatch.setenv(grants.DIRS_ENV, os.pathsep.join(map(str, names)))
    (scene.tmp / "Documents").mkdir()
    return scene.tmp / "Documents"


def hero(scene: Scene, lang: str, _said: dict) -> None:
    """A presentation made from a workbook, its slides beside the chat; then the reply alone, for a phone."""
    said, documents = DECKS[lang], theirs(scene)
    book = Workbook()
    for row in ((said["month"], *said["names"]), *said["rows"]):
        book.active.append(row)
    book.save(documents / said["table"])
    code = f"SAID = {said!r}\n{(HERE / 'deck.py').read_text(encoding='utf-8')}"
    scene.model.script(call("read_file", path=said["table"], folder=str(documents)), call("run_python", file="deck.py", code=code),
                       call("present_files", paths=[said["file"]]), say(said["done"]))
    page = scene.open(lang, HERO, OWN_WINDOW)
    p = page.page
    page.type(said["ask"])
    card = p.locator(".made-card")
    card.first.wait_for()
    replied(page)
    card.first.click()
    p.locator(".reply-panel").wait_for()
    p.wait_for_timeout(1500)
    page.settle()
    p.evaluate(CALM)
    keep(still(page), f"hero-{lang}.webp", (0, 0, *HERO))
    p.keyboard.press("Escape")
    p.set_viewport_size({"width": PHONE[0], "height": PHONE[1]})
    p.wait_for_timeout(600)
    p.evaluate(CALM)
    keep(still(page), f"hero-{lang}-phone.webp", (0, 0, *PHONE))


def browser(scene: Scene, lang: str, title: str, main: str) -> tuple[Image.Image, dict]:
    """A sample page in a plain browser, and the boxes of what in it has an id."""
    said = SITES[lang]
    page = scene.context(SCREEN).new_page()
    page.set_content(Template((HERE / "screen.html").read_text(encoding="utf-8")).substitute(
        tab=f"{title} - {said['site']}", address="library.example", site=said["site"], menu=said["menu"], main=f"<h1>{title}</h1>{main}"))
    boxes = page.evaluate("""() => Object.fromEntries([...document.querySelectorAll("[id]")].map((node) => {
      const { x, y, width, height } = node.getBoundingClientRect();
      return [node.id, [x, y, width, height]];
    }))""")
    return Image.open(io.BytesIO(page.screenshot())).convert("RGB"), boxes


def with_pill(scene: Scene, lang: str, image: Image.Image, **state) -> None:
    """The app's pill put on the picture where it stands on a screen: in the middle, below the browser's own bar."""
    scene.app.post("/api/look/lang", {"lang": lang})
    measured(scene.app)
    page = Page(scene.context(pill.SIZE), scene.app, True, "sessionStorage.setItem('mibo-press', 'pill');")
    page.goto("/pill")
    page.page.locator("#mark svg").wait_for()
    page.page.evaluate("(now) => paPill.at(now)", {
        "halted": "", "rests": False, "busy": False, "reply": [0, ""], "chat": "main", "mark": True, "low": False, "came": 1,
        "lang": lang, "n": 1, **state})
    page.page.wait_for_timeout(600)
    drawn = Image.open(io.BytesIO(page.page.screenshot(omit_background=True, animations="disabled"))).convert("RGBA")
    at = ((SCREEN[0] - pill.SIZE[0]) // 2 * SCALE, (PAGE_TOP + pill.GAP - pill.TOP) * SCALE)
    drawn = drawn.crop((0, 0, drawn.width, min(drawn.height, image.height - at[1])))
    image.paste(drawn, at, drawn)


def put(image: Image.Image, drawn: paint.Bitmap, x: float, y: float) -> None:
    layer = drawn.image()
    drawn.close()
    image.paste(layer, (round(x), round(y)), layer)


def pointer(image: Image.Image, x: float, y: float) -> None:
    arrow = paint.Bitmap(paint.LEANING_BOX * SCALE, paint.LEANING_BOX * SCALE)
    paint.leaning(arrow, SCALE, 0)
    put(image, arrow, (x - paint.LEANING_TIP) * SCALE, (y - paint.LEANING_TIP) * SCALE)


def works(scene: Scene, lang: str, _said: dict) -> None:
    """Mibo fills in a form in the person's browser: its pointer on the page, the pill with the step and Stop."""
    said = SITES[lang]
    fields = "".join(f"<label>{name}<span id='field{n}'>{value}</span></label>" for n, (name, value) in enumerate(said["fields"]))
    image, boxes = browser(scene, lang, said["form"], f"<div class='fields'>{fields}</div><span class='button'>{said['send']}</span>")
    with_pill(scene, lang, image, on="work", doing=said["doing"])
    x, y, wide, high = boxes[f"field{len(said['fields']) - 1}"]
    pointer(image, x + wide / 2, y + high / 2)
    framed(image, f"works-{lang}.webp")


def shows(scene: Scene, lang: str, _said: dict) -> None:
    """Mibo shows a place: the pen's circle, its note and its pointer, as cues/ draws them over a window."""
    said = SITES[lang]
    rows = "".join(f"<div class='row'><span id='row{n}'>{name}</span><i>{due}</i></div>" for n, (name, due) in enumerate(said["rows"]))
    image, boxes = browser(scene, lang, said["loans"], f"{rows}<span class='button' id='renew'>{said['renew']}</span>")
    with_pill(scene, lang, image, on="show", drawing=False, doing=said["say"])
    box, others = boxes.pop("renew"), list(boxes.values())
    size = paint.measured(said["say"], SCALE)
    ring = place.strokes("circle", box, others, 1, "button")
    spot = place.spot(box, size, others, (0, PAGE_TOP, SCREEN[0], SCREEN[1] - PAGE_TOP), ink=ring)
    mark = board.Board(still=True).draw(ring, board.Tie(), 0, start=(270, 90), rest=spot.rest)
    ink = paint.Ink(mark.strokes, mark.color, SCALE)
    ink.paint([(0, len(one.points)) for one in ink.strokes])
    put(image, ink.bitmap, ink.left * SCALE, ink.top * SCALE)
    note = paint.Bitmap(*(math.ceil((side + 2 * paint.ROOM) * SCALE) for side in size))
    paint.note(note, said["say"], SCALE, *size, 1, 0, 0)
    put(image, note, (spot.words[0] - paint.ROOM) * SCALE, spot.words[1] * SCALE - note.high // 2)
    pointer(image, *spot.rest)
    framed(image, f"shows-{lang}.webp")


def files(scene: Scene, lang: str, said: dict) -> None:
    theirs(scene)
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
    page.page.locator(".task-note").wait_for()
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
