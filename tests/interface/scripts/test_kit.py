"""paKit (kit.js), member by member, against literal expectations: the elements and icons it draws, where it places
a menu and how the keys walk it, the day's line in two locales, what it sends and makes of each answer, what a
message can carry and how a picture is shrunk to go, and that nothing is read before it is asked. The kit is loaded
on a bare page of the app's origin beside the catalog, with nothing else drawing on it."""
from __future__ import annotations

from pathlib import Path

import pytest

import mibo

pytestmark = pytest.mark.browser

KIT = Path(mibo.__file__).parent / "static" / "welcome" / "kit.js"
PROBE = ("<!doctype html><meta charset=utf-8><body><script src=/assets/i18n.js></script>"
         "<script src=/locale.js></script><script src=/assets/kit.js></script>")
MEMBERS = {"I", "el", "button", "svg", "strokes", "iconButton", "outRow", "goes", "anchor", "mark", "instructionsOf", "badge", "renaming", "placeAbove", "placeBelow", "scrolls",
           "rove", "radios", "chooseOpen", "menuRow", "menuButton", "debounce", "motion", "toBox", "fill", "hostOf", "dayLabel", "token", "frame", "pressHeaders", "composing",
           "api", "file", "files", "playerFrame", "orPlain", "fault"}
SVG_NS = "http://www.w3.org/2000/svg"
HTML_NS = "http://www.w3.org/1999/xhtml"
# Every icon the pages draw from the shared table, by name.
ICONS = {
    "up": '<path d="M12 19V5M5 12l7-7 7 7"/>',
    "stop": '<rect x="5" y="5" width="14" height="14" rx="2.5"/>',
    "mic": '<path d="M12 19v3"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><rect x="9" y="2" width="6" height="13" rx="3"/>',
    "reply": '<path d="M9 17l-5-5 5-5"/><path d="M20 18v-2a4 4 0 0 0-4-4H4"/>',
    "heart": '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7z"/>',
    "open": '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
    "more": '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
    "tv": '<rect x="2" y="7" width="20" height="15" rx="2"/><path d="m17 2-5 5-5-5"/>',
    "video": '<rect x="2" y="4" width="20" height="16" rx="4"/><path d="m10 9 5 3-5 3z"/>',
    "file": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M16 13H8M16 17H8M10 9H8"/>',
    "branch": '<path d="M6 3v12"/><circle cx="18" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M18 9a9 9 0 0 1-9 9"/>',
    "post": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "globe": '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/>',
    "shrink": '<path d="m14 10 7-7"/><path d="M20 10h-6V4"/><path d="m3 21 7-7"/><path d="M4 14h6v6"/>',
    "edit": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h4"/><path d="M14 3v5h5"/>'
            '<path d="M19.3 12.7 14 18l-.6 2.6 2.6-.6 5.3-5.3a1.4 1.4 0 0 0-2-2z"/>',
    "tune": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    "bang": '<path d="M12 5v8.5M12 18.5v.01"/>',
    "x": '<path d="M18 6 6 18M6 6l12 12"/>',
    "skip": '<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6M9 9l6 6"/>',
    "less": '<circle cx="12" cy="12" r="10"/><path d="M8 12h8"/>',
    "raise": '<circle cx="12" cy="12" r="10"/><path d="M8 12h8M12 8v8"/>',
    "seen": '<path d="M20 6 9 17l-5-5"/>',
    "alert": '<circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/>',
    "talk": '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22z"/>',
    "folder": '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5M12 15V3"/>',
    "undo": '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
    "save": '<path d="M15.2 3a2 2 0 0 1 1.4.6l3.8 3.8a2 2 0 0 1 .6 1.4V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M17 21v-7H7v7M7 3v4a1 1 0 0 0 1 1h7"/>',
    "copy": '<rect x="8" y="8" width="14" height="14" rx="2"/><path d="M4 16a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2"/>',
    "alarm": '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2 2M5 3 2 6M22 6l-3-3M6.38 18.7 4 21M17.64 18.67 20 21"/>',
    "calendar": '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
    "help": '<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
    "ghost": '<path d="M9 10h.01M15 10h.01M12 2a8 8 0 0 0-8 8v12l3-3 2.5 2.5L12 19l2.5 2.5L17 19l3 3V10a8 8 0 0 0-8-8z"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "add": '<path d="M12 6v12M6 12h12" />',
    "desk": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M3 9h18M6.5 6.5h.01M9.5 6.5h.01"/>',
    "chevron": '<path d="m9 6 6 6-6 6"/>',
    "square": '<rect x="6.5" y="6.5" width="11" height="11" rx="1.5" />',
    "minimize": '<rect x="3" y="4" width="18" height="16" rx="2.5" /><path d="M14.5 4v16M7 9.5l2.5 2.5L7 14.5" />',
    "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.34-4.34"/>',
    "external": '<path d="M14 4h6v6" /><path d="M10 14 20 4" /><path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4" />',
    "private": '<path d="M3 3l18 18" /><path d="M10.6 5.1A9.8 9.8 0 0 1 12 5c5 0 8.5 4.5 9.5 7a13 13 0 0 1-2.6 3.8M6.6 6.6C4.4 8 3 10.2 2.5 12c1 2.5 4.5 7 9.5 7 1.9 0 3.6-.6 5-1.5" /><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2" />',
    "cross": '<path d="M7 7l10 10M17 7 7 17" />',
    "ask": '<circle cx="12" cy="12" r="8.5" /><path d="M12 7.5v5.5M12 16.2v.3" />',
    "down": '<path d="m6 9 6 6 6-6"/>',
    "right": '<path d="m9 18 6-6-6-6"/>',
    "left": '<path d="m15 18-6-6 6-6"/>',
    "newTalk": '<path d="M12 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.4 2.6a2.1 2.1 0 0 1 3 3L12.4 14.6a2 2 0 0 1-.9.5l-2.9.8a.5.5 0 0 1-.6-.6l.8-2.9a2 2 0 0 1 .5-.9z"/>',
    "pencil": '<path d="M21.17 6.81a1 1 0 0 0-3.98-3.98L3.84 16.17a2 2 0 0 0-.5.83l-1.32 4.35a.5.5 0 0 0 .62.62l4.35-1.32a2 2 0 0 0 .83-.5z"/>',
}
TEXT_KINDS = ["txt", "text", "md", "markdown", "rst", "csv", "tsv", "json", "jsonl", "yaml", "yml", "toml", "ini", "cfg", "conf", "log", "xml", "html", "htm", "css", "scss", "js", "mjs", "cjs", "ts", "tsx", "jsx", "vue", "py", "ipynb", "java", "kt", "kts", "scala", "go", "rs", "c", "h", "cc", "cpp", "hpp", "cs", "m", "mm", "swift", "rb", "php", "pl", "lua", "r", "sql", "sh", "bash", "zsh", "ps1", "bat", "cmd", "tex", "bib", "srt", "vtt", "diff", "patch"]


def kit_page(app, browser, lang: str = "en"):
    page = browser.open(app, "/kit-probe", lang=lang, settle=False)
    page.context.route(f"{app.url}/kit-probe", lambda route: route.fulfill(body=PROBE, content_type="text/html"))
    page.page.goto(f"{app.url}/kit-probe")
    page.page.wait_for_function("() => window.paKit && window.paI18n && window.paI18n.locale")
    return page


def test_the_kit_holds_its_members_and_every_shared_icon(app, browser):
    page = kit_page(app, browser)
    assert set(page.page.evaluate("() => Object.keys(window.paKit)")) == MEMBERS
    assert page.page.evaluate("() => window.paKit.I") == ICONS
    assert page.errors == []


def test_a_row_holds_a_tile_a_name_a_line_and_what_it_ends_in(app, browser):
    page = kit_page(app, browser)
    drawn = page.page.evaluate("""() => {
      const { el, outRow, goes } = paKit;
      const mark = Object.assign(el("span", "mine"), { textContent: "S" });
      const text = (row) => [row.className, ...[...row.children].map((n) => [n.getAttribute("class"), n.textContent])];
      return [text(outRow(el("div", "made"), { tile: mark, name: "<b>Tides</b>", about: "Low at six" }, goes())),
              text(outRow(el("button"), { tile: paKit.I.file, name: "a.txt" })),
              outRow(el("div"), { tile: "", name: "x", about: el("em", "", "said") }).querySelector(".out-about > em").textContent];
    }""")
    # Words are text; a tile of one's own keeps its class.
    assert drawn[0] == ["made out-row", ["out-tile mine", "S"], ["out-words", "<b>Tides</b>Low at six"], ["i out-go", ""]]
    assert drawn[1] == ["out-row", ["out-tile", ""], ["out-words", "a.txt"]] and drawn[2] == "said"
    assert page.errors == []


# The text goes in only when it is truthy: 0 and false write nothing, "0" does.
@pytest.mark.parametrize(("cls", "text", "html"), [
    (None, None, "<div></div>"), ("", "", "<div></div>"), ("c", "", '<div class="c"></div>'),
    ("c", 0, '<div class="c"></div>'), ("c", False, '<div class="c"></div>'), ("", "x", "<div>x</div>"),
    ("a b", "x", '<div class="a b">x</div>'), ("c", "0", '<div class="c">0</div>'), (None, 5, "<div>5</div>"),
])
def test_el_writes_the_class_and_a_truthy_text(app, browser, cls, text, html):
    page = kit_page(app, browser)
    made = page.page.evaluate("([cls, text]) => paKit.el('div', cls ?? undefined, text ?? undefined).outerHTML",
                              [cls, text])
    assert made == html


def test_a_button_and_an_icon_button_are_drawn_named_and_pressed(app, browser):
    page = kit_page(app, browser)
    drawn = page.page.evaluate("""() => {
      const pressed = [];
      const plain = paKit.button("b", "Label", (event) => pressed.push(["plain", event.type]));
      const bare = paKit.button("", 0, () => pressed.push(["bare"]));
      const icon = paKit.iconButton("ib", paKit.I.x, "Close", (event) => pressed.push(["icon", event.type]));
      document.body.append(plain, bare, icon);
      for (const node of [plain, bare, icon]) node.click();
      return { plain: plain.outerHTML, bare: bare.outerHTML, icon: icon.outerHTML, pressed,
        spaces: [icon, ...icon.querySelectorAll("*")].map((node) => node.namespaceURI) };
    }""")
    assert drawn["plain"] == '<button class="b" type="button">Label</button>'
    assert drawn["bare"] == '<button type="button"></button>'
    assert drawn["icon"] == ('<button class="ib" type="button" aria-label="Close" title="Close"><svg viewBox="0 0 24 24" '
                             'aria-hidden="true" class="i"><path d="M18 6 6 18M6 6l12 12"></path></svg></button>')
    assert drawn["pressed"] == [["plain", "click"], ["bare"], ["icon", "click"]]
    assert drawn["spaces"] == [HTML_NS, SVG_NS, SVG_NS]


def test_svg_and_strokes_draw_in_the_svg_namespace(app, browser):
    page = kit_page(app, browser)
    drawn = page.page.evaluate("""() => {
      const seen = (node) => [node.outerHTML, [node, ...node.querySelectorAll("*")].map((n) => n.namespaceURI)];
      return {
        plain: seen(paKit.svg(paKit.I.up)), big: seen(paKit.svg(paKit.I.up, "big")), none: seen(paKit.svg(paKit.I.up, "")),
        nul: seen(paKit.svg(paKit.I.up, null)), one: seen(paKit.strokes(["M1 1h2"], "c")), two: seen(paKit.strokes(["M1 1h2", "M3 3v4"], "c")),
        string: seen(paKit.strokes("M1 1h2", "c")), empty: seen(paKit.strokes([], "e")),
      };
    }""")
    up = '<path d="M12 19V5M5 12l7-7 7 7"></path>'
    assert drawn["plain"] == [f'<svg viewBox="0 0 24 24" aria-hidden="true" class="i">{up}</svg>', [SVG_NS, SVG_NS]]
    assert drawn["big"] == [f'<svg viewBox="0 0 24 24" aria-hidden="true" class="big">{up}</svg>', [SVG_NS, SVG_NS]]
    # An empty or null class leaves the svg without a class attribute.
    assert drawn["none"] == [f'<svg viewBox="0 0 24 24" aria-hidden="true">{up}</svg>', [SVG_NS, SVG_NS]]
    assert drawn["nul"] == drawn["none"]
    assert drawn["one"] == ['<svg viewBox="0 0 24 24" aria-hidden="true" class="c"><path d="M1 1h2"></path></svg>',
                            [SVG_NS, SVG_NS]]
    assert drawn["two"] == ['<svg viewBox="0 0 24 24" aria-hidden="true" class="c"><path d="M1 1h2"></path>'
                            '<path d="M3 3v4"></path></svg>', [SVG_NS, SVG_NS, SVG_NS]]
    assert drawn["string"] == drawn["one"]
    assert drawn["empty"] == ['<svg viewBox="0 0 24 24" aria-hidden="true" class="e"></svg>', [SVG_NS]]


def test_strokes_without_a_class_write_no_class_attribute(app, browser):
    page = kit_page(app, browser)
    drawn = page.page.evaluate("() => [undefined, '', null].map((cls) => paKit.strokes(['M1 1'], cls).outerHTML)")
    assert drawn == ['<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M1 1"></path></svg>'] * 3


def test_a_link_opens_apart_and_tells_the_page_nothing(app, browser):
    page = kit_page(app, browser)
    made = page.page.evaluate("""() => [paKit.anchor("https://x.test/a?b=1").outerHTML,
      paKit.anchor("https://x.test", "lnk").outerHTML, paKit.anchor("/local", "").outerHTML]""")
    assert made == ['<a href="https://x.test/a?b=1" target="_blank" rel="noopener noreferrer"></a>',
                    '<a class="lnk" href="https://x.test" target="_blank" rel="noopener noreferrer"></a>',
                    '<a href="/local" target="_blank" rel="noopener noreferrer"></a>']


def test_fill_and_host_of(app, browser):
    page = kit_page(app, browser)
    filled = page.page.evaluate("""() => [paKit.fill("{a} {b} {a}", { a: 1 }), paKit.fill("{n}", { n: 0 }),
      paKit.fill("{n}", { n: null }), paKit.fill("{a-b} {} {_x}", { _x: "y" }), paKit.fill("{a}", { a: "$&$1" }),
      paKit.fill("no keys", {})]""")
    assert filled == ["1  1", "0", "", "{a-b} {} y", "$&$1", "no keys"]
    # Chinese sets a Latin word apart with a space, and no Han character from the next.
    named = page.page.evaluate("""() => ["OpenRouter", "智谱 GLM", "通义千问", "谱"].map((name) =>
      paKit.fill("前往 {name} 获取 API 密钥", { name }))""")
    assert named == ["前往 OpenRouter 获取 API 密钥", "前往智谱 GLM 获取 API 密钥", "前往通义千问获取 API 密钥", "前往谱获取 API 密钥"]
    assert page.page.evaluate("""() => paKit.fill("Use {name} here", { name: "智谱" })""") == "Use 智谱 here"
    hosts = page.page.evaluate("""(urls) => urls.map(paKit.hostOf)""", [
        "https://www.example.com/x", "example.com", "bad url", "http://WWW.Example.COM:8080/", "https://www2.x.com",
        "https://sub.www.x.com", "file:///C:/x", "mailto:a@b.c", "https://www.bücher.de", "", "https://127.0.0.1:3/x"])
    assert hosts == ["example.com", "", "", "example.com", "www2.x.com", "sub.www.x.com", "", "", "xn--bcher-kva.de", "",
                     "127.0.0.1"]


# Today, then the day shown: [y, month from 0, d, h(, min)], read on the page's own clock.
DAYS = [
    ([2026, 11, 19, 12], [2026, 11, 19, 0, 0], "Today · Sat, Dec 19", "今天 · 12月19日周六"),
    ([2026, 11, 19, 12], [2026, 11, 19, 23, 59], "Today · Sat, Dec 19", "今天 · 12月19日周六"),
    ([2026, 11, 19, 12], [2026, 11, 18, 23, 59], "Yesterday · Fri, Dec 18", "昨天 · 12月18日周五"),
    ([2026, 11, 19, 12], [2026, 11, 18, 0, 0], "Yesterday · Fri, Dec 18", "昨天 · 12月18日周五"),
    ([2026, 11, 19, 12], [2026, 11, 17, 23, 59], "Thu, Dec 17", "12月17日周四"),
    ([2026, 11, 19, 12], [2026, 11, 20, 9, 0], "Sun, Dec 20", "12月20日周日"),
    ([2026, 11, 19, 0], [2026, 0, 1, 0, 0], "Thu, Jan 1", "1月1日周四"),
    ([2027, 0, 1, 0], [2026, 11, 31, 22, 0], "Yesterday · Thu, Dec 31, 2026", "昨天 · 2026年12月31日周四"),
    ([2027, 0, 1, 0], [2026, 11, 30, 22, 0], "Wed, Dec 30, 2026", "2026年12月30日周三"),
    ([2027, 0, 1, 0], [2027, 0, 1, 0, 0], "Today · Fri, Jan 1", "今天 · 1月1日周五"),
    ([2026, 2, 5, 9], [2026, 1, 3, 9, 0], "Tue, Feb 3", "2月3日周二"),
    ([2026, 2, 5, 9], [2025, 2, 5, 9, 0], "Wed, Mar 5, 2025", "2025年3月5日周三"),
]
DAY_LABELS = """([cases, w]) => {
  const Real = Date;
  return cases.map(([today, then]) => {
    const now = new Real(...today).getTime();
    window.Date = class extends Real {
      constructor(...args) { args.length ? super(...args) : super(now); }
      static now() { return now; }
    };
    try {
      return paKit.dayLabel(new Real(...then).getTime(), w);
    } finally {
      window.Date = Real;
    }
  });
}"""


@pytest.mark.parametrize(("lang", "words", "column"), [
    ("en", {"today": "Today", "yesterday": "Yesterday"}, 2), ("zh", {"today": "今天", "yesterday": "昨天"}, 3)])
def test_a_day_is_today_yesterday_or_its_date_with_the_year_when_not_this_one(app, browser, lang, words, column):
    page = kit_page(app, browser, lang)
    got = page.page.evaluate(DAY_LABELS, [[[today, then] for today, then, *_ in DAYS], words])
    assert got == [row[column] for row in DAYS]


# A chat 800 by 600 at (0, 100); the composer's wrap 300 by 100 inside it, its top at 500 (or fixed at `top` with no
# chat round it, the page's body 820 high); the "+" 40 by 30 at the wrap's top + 20; a menu `tall` high.
PLACE_ABOVE = """(geos) => geos.map(({ chat = true, left = 50, top = 300, tall }) => {
  document.body.style.margin = "0";
  document.body.style.height = "820px";
  const box = (parent, css) => {
    const node = document.createElement("div");
    Object.assign(node.style, { position: "absolute", ...css });
    parent.append(node);
    return node;
  };
  const host = chat ? box(document.body, { position: "fixed", top: "100px", left: "0px", width: "800px", height: "600px" })
    : document.body;
  if (chat) host.className = "chat";
  const wrap = box(host, chat ? { left: `${left}px`, top: "400px", width: "300px", height: "100px" }
    : { position: "fixed", left: `${left}px`, top: `${top}px`, width: "300px", height: "100px" });
  const button = box(wrap, { left: "0px", top: "20px", width: "40px", height: "30px" });
  const menu = box(wrap, { left: "0px", bottom: "0px", width: "200px", overflow: "auto" });
  box(menu, { position: "static", height: `${tall}px` });
  Object.assign(menu.style, { maxHeight: "1px", bottom: "2px", left: "3px" });
  paKit.placeAbove(menu, button, wrap);
  const placed = { maxHeight: menu.style.maxHeight, bottom: menu.style.bottom, left: menu.style.left };
  (chat ? host : wrap).remove();
  return placed;
})"""


def test_a_menu_opens_upward_until_the_room_above_runs_out(app, browser):
    page = kit_page(app, browser)
    geos = [{"tall": 400}, {"tall": 401}, {"tall": 1000}, {"tall": 401, "left": 1150}, {"tall": 300, "chat": False},
            {"tall": 301, "chat": False}]
    clear = {"maxHeight": "", "bottom": "", "left": ""}
    assert page.page.evaluate(PLACE_ABOVE, geos) == [
        clear,
        {"maxHeight": "576px", "bottom": "87px", "left": "48px"},
        {"maxHeight": "576px", "bottom": "-88px", "left": "48px"},
        # Past the chat's right end: whole inside it.
        {"maxHeight": "576px", "bottom": "87px", "left": "-558px"},
        clear,
        {"maxHeight": "796px", "bottom": "87px", "left": "48px"},
    ]


# A button 40 by 30 whose top is `top` and right edge `right`, in a window 820 high; the menu 200 by 150.
PLACE_BELOW = """(geos) => geos.map(({ top, right }) => {
  const box = (css) => {
    const node = document.createElement("div");
    Object.assign(node.style, { position: "fixed", ...css });
    document.body.append(node);
    return node;
  };
  const from = box({ top: `${top}px`, left: `${right - 40}px`, width: "40px", height: "30px" });
  const menu = box({ width: "200px", height: "150px", left: "1px", top: "1px" });
  paKit.placeBelow(menu, from);
  const placed = { left: menu.style.left, top: menu.style.top };
  from.remove();
  menu.remove();
  return placed;
})"""


def test_a_menu_opens_under_its_button_unless_the_window_ends_too_soon(app, browser):
    page = kit_page(app, browser)
    geos = [{"top": 100, "right": 500}, {"top": 700, "right": 500}, {"top": 100, "right": 1190},
            {"top": 100, "right": 100}, {"top": 628, "right": 500}, {"top": 627, "right": 500},
            {"top": 100, "right": 208}, {"top": 100, "right": 209}]
    assert page.page.evaluate(PLACE_BELOW, geos) == [
        {"left": "300px", "top": "134px"}, {"left": "300px", "top": "546px"}, {"left": "990px", "top": "134px"},
        {"left": "8px", "top": "134px"}, {"left": "300px", "top": "474px"}, {"left": "300px", "top": "661px"},
        {"left": "8px", "top": "134px"}, {"left": "9px", "top": "134px"},
    ]


# Four items in a box; `hide` are hidden after rove is set, and items() leaves the hidden out.
ROVE = """async ({ keys, start, hide }) => {
  const host = document.createElement("div");
  host.tabIndex = -1;
  const items = [0, 1, 2, 3].map((i) => {
    const node = document.createElement("button");
    node.textContent = String(i);
    host.append(node);
    return node;
  });
  document.body.append(host);
  paKit.rove(host, () => items.filter((item) => !item.hidden));
  for (const i of hide) items[i].hidden = true;
  (start === -1 ? host : items[start]).focus();
  const seen = [];
  for (const key of keys) {
    const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
    document.activeElement.dispatchEvent(event);
    seen.push([key, document.activeElement === host ? "box" : document.activeElement.textContent, event.defaultPrevented]);
  }
  host.remove();
  return seen;
}"""


@pytest.mark.parametrize(("keys", "start", "hide", "seen"), [
    (["ArrowDown"] * 4, 0, [], [["ArrowDown", "1", True], ["ArrowDown", "2", True], ["ArrowDown", "3", True],
                                ["ArrowDown", "0", True]]),
    (["ArrowUp"], 0, [], [["ArrowUp", "3", True]]),
    (["ArrowDown"], 0, [1], [["ArrowDown", "2", True]]),
    (["ArrowUp"], 2, [1], [["ArrowUp", "0", True]]),
    # Home and End go to its ends, past what is hidden, and from the box itself too.
    (["End", "Home"], 1, [3], [["End", "2", True], ["Home", "0", True]]),
    (["End"], -1, [], [["End", "3", True]]),
    # The walk alone: no Escape or Tab, and nothing else is stopped.
    (["Escape", "Tab", "a"], 1, [], [["Escape", "1", False], ["Tab", "1", False], ["a", "1", False]]),
    # From the box itself (no item focused) down takes the first and up the one before the last.
    (["ArrowDown"], -1, [], [["ArrowDown", "0", True]]),
    (["ArrowUp"], -1, [], [["ArrowUp", "2", True]]),
])
def test_the_keys_walk_a_menu_and_wrap_at_its_ends(app, browser, keys, start, hide, seen):
    page = kit_page(app, browser)
    assert page.page.evaluate(ROVE, {"keys": keys, "start": start, "hide": hide}) == seen


def test_the_arrow_keys_choose_in_a_group_of_radio_buttons_and_wrap_at_its_ends(app, browser):
    page = kit_page(app, browser)
    assert page.page.evaluate("""(keys) => {
      const host = document.createElement("div");
      const all = [0, 1, 2].map((i) => Object.assign(document.createElement("button"), { textContent: String(i) }));
      host.append(...all);
      document.body.append(host);
      const chosen = [];
      paKit.radios(host, () => all, (one) => (chosen.push(one.textContent), one.focus()));
      all[0].focus();
      for (const key of keys)
        document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
      host.remove();
      return chosen;
    }""", ["ArrowRight", "ArrowDown", "ArrowDown", "ArrowLeft", "ArrowUp", "Home", "Enter"]) == ["1", "2", "0", "2", "1"]


def test_debounce_runs_once_after_a_burst_with_its_last_arguments(app, browser):
    page = kit_page(app, browser)
    # Stopped before the burst: an installed clock otherwise moves on with real time, and a busy machine would
    # cross the 250 ms between the steps.
    page.page.clock.install(time=0)
    page.page.clock.pause_at(60_000)
    page.page.evaluate("""() => {
      window.__calls = [];
      window.__debounced = paKit.debounce((...args) => __calls.push(args), 250);
      __debounced("a");
      __debounced("b", 2);
      __debounced("c", 3);
    }""")
    page.page.clock.run_for(249)
    assert page.page.evaluate("() => __calls") == []
    page.page.clock.run_for(1)
    assert page.page.evaluate("() => __calls") == [["c", 3]]
    page.page.evaluate("() => { __debounced('d'); }")
    page.page.clock.run_for(200)
    page.page.evaluate("() => { __debounced('e'); }")
    page.page.clock.run_for(249)
    assert page.page.evaluate("() => __calls") == [["c", 3]]
    page.page.clock.run_for(1)
    assert page.page.evaluate("() => __calls") == [["c", 3], ["e"]]


def test_motion_follows_reduced_motion(app, browser):
    page = kit_page(app, browser)
    page.page.emulate_media(reduced_motion="no-preference")
    smooth = page.page.evaluate("() => paKit.motion()")
    page.page.emulate_media(reduced_motion="reduce")
    assert [smooth, page.page.evaluate("() => paKit.motion()")] == ["smooth", "auto"]


# The kit's own source run with its names for the document, the page's address and storage shadowed by traps that
# record every property read.
TRAPPED = """<!doctype html><meta charset=utf-8><body><script>
window.__touched = [];
const trap = (name, real) => new Proxy(real, {
  get(target, prop) {
    __touched.push(`${name}.${String(prop)}`);
    const value = Reflect.get(target, prop);
    return typeof value === "function" ? value.bind(target) : value;
  },
});
const shadow = { document: trap("document", document), location: trap("location", location),
  sessionStorage: trap("sessionStorage", sessionStorage), localStorage: trap("localStorage", localStorage) };
const win = new Proxy(window, {
  get(target, prop) {
    if (prop in shadow) return __touched.push(`window.${String(prop)}`), shadow[prop];
    return Reflect.get(target, prop);
  },
  set: (target, prop, value) => Reflect.set(target, prop, value),
});
(function (window, self, globalThis, top, parent, frames, document, location, sessionStorage, localStorage) {
%s
})(win, win, win, win, win, win, shadow.document, shadow.location, shadow.sessionStorage, shadow.localStorage);
window.__atLoad = __touched.slice();
</script>"""


def test_the_kit_reads_no_document_storage_or_address_until_asked(app, browser):
    page = kit_page(app, browser)
    page.context.route(f"{app.url}/kit-trapped", lambda route: route.fulfill(
        body=TRAPPED % KIT.read_text(encoding="utf-8"), content_type="text/html"))
    page.page.goto(f"{app.url}/kit-trapped")
    page.page.wait_for_function("() => window.__atLoad && window.paKit")
    assert page.page.evaluate("() => __atLoad") == []
    page.page.evaluate("() => { sessionStorage.setItem('mibo-setup-token', 'tk'); sessionStorage.setItem('mibo-frame', 'fr'); }")
    asked = page.page.evaluate("() => [paKit.token(), paKit.frame(), __touched.slice()]")
    assert asked == ["tk", "fr", ["sessionStorage.getItem", "sessionStorage.getItem"]]
    assert page.errors == []


def test_token_frame_and_the_press_headers_come_from_session_storage_alone(app, browser):
    page = kit_page(app, browser)
    got = page.page.evaluate("""() => {
      const seen = [[null, null], ["tk", null], ["tk", "fr"], ["tk", null, "pr"], ["tk", "fr", "pr"]].map(([token, frame, press]) => {
        sessionStorage.clear();
        if (token) sessionStorage.setItem("mibo-setup-token", token);
        if (frame) sessionStorage.setItem("mibo-frame", frame);
        if (press) sessionStorage.setItem("mibo-press", press);
        return [paKit.token(), paKit.frame(), Object.entries(paKit.pressHeaders())];
      });
      sessionStorage.clear();
      localStorage.setItem("mibo-setup-token", "lt");
      localStorage.setItem("mibo-frame", "lf");
      seen.push([paKit.token(), paKit.frame(), Object.entries(paKit.pressHeaders())]);
      localStorage.clear();
      return seen;
    }""")
    def headers(token, frame):
        return [["Content-Type", "application/json"], ["X-Mibo-Setup-Token", token], ["X-Mibo-Window", frame]]

    # The small chat's key is carried by its presses and is no window's: such a page draws no bar and no browser.
    assert got == [["", "", headers("", "")], ["tk", "", headers("tk", "")], ["tk", "fr", headers("tk", "fr")],
                   ["tk", "", headers("tk", "pr")], ["tk", "fr", headers("tk", "fr")], ["", "", headers("", "")]]


def test_a_key_an_input_method_took_is_told_from_one_of_the_persons(app, browser):
    page = kit_page(app, browser)
    # WebKit's Enter that ends a composition comes after compositionend: isComposing false, keyCode 229.
    assert page.page.evaluate("""() => [{ isComposing: true, keyCode: 229 }, { isComposing: true, keyCode: 13 },
      { isComposing: false, keyCode: 229 }, { isComposing: false, keyCode: 13 }]
      .map((how) => paKit.composing(new KeyboardEvent("keydown", { key: "Enter", ...how })))""") == [True, True, True, False]


# What api and file hand fetch, and what they make of its answer, with fetch answering `answer`.
ASKED = """async ({ token, frame, answer, call }) => {
  sessionStorage.clear();
  sessionStorage.setItem("mibo-setup-token", token);
  if (frame) sessionStorage.setItem("mibo-frame", frame);
  const real = window.fetch;
  const asked = [];
  const signal = new AbortController().signal;
  window.fetch = async (url, init) => {
    asked.push({ url, init: Object.keys(init), method: init.method ?? null, headers: Object.entries(init.headers),
      body: init.body instanceof Blob ? ["blob", init.body.type, [...new Uint8Array(await init.body.arrayBuffer())]]
        : init.body ?? null,
      credentials: init.credentials ?? null, keepalive: init.keepalive ?? null, signal: init.signal === signal });
    return new Response(answer.body, { status: answer.status, headers: { "Content-Type": "application/json" } });
  };
  const calls = {
    get: () => paKit.api("chat"),
    post: () => paKit.api("chat", { x: 1 }),
    null: () => paKit.api("chat", null),
    own: () => paKit.api("window", { y: 2 }, { own: true, keepalive: true, signal }),
    blob: () => paKit.api("pictures", new Blob([new Uint8Array([1, 2, 200])], { type: "image/png" })),
    text: () => paKit.file("/api/files/x", "text"),
    bytes: async () => [...new Uint8Array(await paKit.file("/api/m.vrm", "arrayBuffer"))],
    blobFile: async () => (await paKit.file("/api/p.png", "blob")).size,
  };
  let result;
  try {
    result = ["value", await calls[call]()];
  } catch (error) {
    result = ["threw", error.message];
  } finally {
    window.fetch = real;
  }
  return [result, asked];
}"""
JSON_HEADERS = [["Content-Type", "application/json"], ["X-Mibo-Setup-Token", "tk"]]
INIT = ["keepalive", "signal", "method", "headers", "body", "credentials"]


def _asked(url, method, headers, body, keepalive=False, signal=False):
    return {"url": url, "init": INIT, "method": method, "headers": headers, "body": body, "credentials": "same-origin",
            "keepalive": keepalive, "signal": signal}


def test_api_sends_the_token_the_method_the_body_and_the_window_key_only_when_own(app, browser):
    page = kit_page(app, browser)
    ok = {"status": 200, "body": '{"a":1}'}

    def ask(call, frame="fr"):
        return page.page.evaluate(ASKED, {"token": "tk", "frame": frame, "answer": ok, "call": call})

    assert ask("get") == [["value", {"a": 1}], [_asked("/api/chat", "GET", JSON_HEADERS, None)]]
    assert ask("post") == [["value", {"a": 1}], [_asked("/api/chat", "POST", JSON_HEADERS, '{"x":1}')]]
    assert ask("null") == [["value", {"a": 1}], [_asked("/api/chat", "POST", JSON_HEADERS, "null")]]
    # Only a press the window's own page may make carries the window's key, and only when there is one.
    assert ask("own") == [["value", {"a": 1}], [_asked("/api/window", "POST", [*JSON_HEADERS, ["X-Mibo-Window", "fr"]],
                                                       '{"y":2}', keepalive=True, signal=True)]]
    assert ask("own", frame=None) == [["value", {"a": 1}], [_asked("/api/window", "POST", JSON_HEADERS, '{"y":2}',
                                                                   keepalive=True, signal=True)]]
    assert ask("blob") == [["value", {"a": 1}], [_asked(
        "/api/pictures", "POST", [["Content-Type", "application/octet-stream"], ["X-Mibo-Setup-Token", "tk"]],
        ["blob", "image/png", [1, 2, 200]])]]


@pytest.mark.parametrize(("status", "body", "result"), [
    (200, '{"a":1}', ["value", {"a": 1}]), (200, "not json", ["value", {}]), (200, '{"error":"e"}', ["threw", "e"]),
    (200, '{"detail":"d"}', ["value", {"detail": "d"}]),
    (400, '{"detail":"d"}', ["threw", "d"]), (500, '{"error":"e","detail":"d"}', ["threw", "e"]),
    (500, "not json", ["threw", "generic"]), (404, "{}", ["threw", "generic"]),
])
def test_api_answers_with_the_json_or_throws_its_error(app, browser, status, body, result):
    page = kit_page(app, browser)
    for call in ("get", "post", "blob"):
        got, _ = page.page.evaluate(ASKED, {"token": "tk", "frame": "fr", "answer": {"status": status, "body": body},
                                           "call": call})
        assert got == result, call


def test_a_press_reaches_the_app_with_its_headers(app, browser):
    page = kit_page(app, browser)
    seen = []

    def echo(route) -> None:
        request = route.request
        seen.append([request.method, request.headers.get("content-type"), request.headers.get("x-mibo-setup-token"),
                     request.headers.get("x-mibo-window"), request.post_data])
        route.fulfill(json={"ok": True})

    page.page.route("**/api/kit-echo", echo)
    got = page.page.evaluate("""async () => {
      sessionStorage.setItem("mibo-setup-token", "tk");
      sessionStorage.setItem("mibo-frame", "fr");
      return [await paKit.api("kit-echo", { a: 1 }, { own: true }), await paKit.api("kit-echo")];
    }""")
    assert got == [{"ok": True}, {"ok": True}]
    assert seen == [["POST", "application/json", "tk", "fr", '{"a":1}'], ["GET", "application/json", "tk", None, None]]


def test_file_asks_with_the_token_alone_and_reads_as_asked(app, browser):
    page = kit_page(app, browser)

    def file_asked(url):
        return {"url": url, "init": ["headers", "credentials"], "method": None, "headers": [["X-Mibo-Setup-Token", "tk"]],
                "body": None, "credentials": "same-origin", "keepalive": None, "signal": False}

    for status, results in ((200, (["value", "hello"], ["value", [104, 101, 108, 108, 111]], ["value", 5])),
                            (404, (["threw", "file_gone"],) * 3)):
        for call, url, result in zip(("text", "bytes", "blobFile"), ("/api/files/x", "/api/m.vrm", "/api/p.png"),
                                     results):
            got = page.page.evaluate(ASKED, {"token": "tk", "frame": "fr", "answer": {"status": status, "body": "hello"},
                                             "call": call})
            assert got == [result, [file_asked(url)]], (status, call)


def test_what_a_message_can_carry(app, browser):
    page = kit_page(app, browser)
    got = page.page.evaluate("""async () => {
      const { LIMITS, PICTURES, TEXT_KINDS, extOf, base64Of } = paKit.files;
      const names = ["a.TXT", "noext", ".bashrc", "a.tar.gz", "trailing.", "dir.v2/file", "", "Ü.Md", "a..b"];
      const bytes = [[], [0, 127, 128, 255, 200], [104, 105], [255, 254, 253, 252]];
      return { LIMITS, PICTURES: [...PICTURES], TEXT_KINDS: [...TEXT_KINDS], ext: names.map(extOf),
        base64: await Promise.all(bytes.map((b) => base64Of(new Blob([new Uint8Array(b)])))) };
    }""")
    assert got["LIMITS"] == {"text": 8000, "most": 4, "picked": 20 * 1024 * 1024, "picture": 1000000, "side": 1600,
                             "file": 512 * 1024, "document": 20 * 1024 * 1024, "frames": 20, "frameSide": 768}
    assert got["PICTURES"] == ["image/png", "image/jpeg", "image/webp", "image/gif"]
    assert got["TEXT_KINDS"] == TEXT_KINDS
    assert got["ext"] == ["txt", "", "bashrc", "gz", "", "v2/file", "", "md", "b"]
    assert got["base64"] == ["", "AH+A/8g=", "aGk=", "//79/A=="]


# A picture of w by h (flat, or noise past the byte limit) as sendable gives it back.
SENDABLE = """async (sizes) => {
  const verdicts = [];
  for (const [w, h, noise] of sizes) {
    const canvas = Object.assign(document.createElement("canvas"), { width: w, height: h });
    const draw = canvas.getContext("2d");
    if (noise) {
      const image = draw.createImageData(w, h);
      for (let at = 0; at < image.data.length; at += 65536) crypto.getRandomValues(image.data.subarray(at, at + 65536));
      draw.putImageData(image, 0, 0);
    } else {
      draw.fillStyle = "#3a7";
      draw.fillRect(0, 0, w, h);
    }
    const file = new File([await new Promise((done) => canvas.toBlob(done, "image/png"))], "p.png", { type: "image/png" });
    const out = await paKit.files.sendable(file);
    const bitmap = await createImageBitmap(out);
    verdicts.push({ big: file.size > paKit.files.LIMITS.picture, same: out === file, type: out.type,
      w: bitmap.width, h: bitmap.height, within: out.size <= 1000000 });
    bitmap.close();
  }
  return verdicts;
}"""


def test_a_picture_goes_as_picked_when_small_enough_else_smaller_as_webp(app, browser):
    page = kit_page(app, browser)
    got = page.page.evaluate(SENDABLE, [[10, 10, False], [1600, 20, False], [1601, 20, False], [2000, 100, False],
                                        [20, 3200, False], [600, 600, True]])
    flat = {"big": False, "within": True}
    assert got[:5] == [
        {**flat, "same": True, "type": "image/png", "w": 10, "h": 10},
        {**flat, "same": True, "type": "image/png", "w": 1600, "h": 20},
        {**flat, "same": False, "type": "image/webp", "w": 1600, "h": 20},
        {**flat, "same": False, "type": "image/webp", "w": 1600, "h": 80},
        {**flat, "same": False, "type": "image/webp", "w": 10, "h": 1600},
    ]
    noisy = got[5]
    assert noisy["big"] and not noisy["same"] and noisy["type"] == "image/webp" and noisy["within"]
    assert noisy["w"] == noisy["h"] <= 600


# A flat w by h PNG through sendable with each WebP pass answered at the next of `sizes` bytes (a real encoder's sizes
# differ from one build to the next), every canvas drawn and every bitmap closed counted.
SHRINK = """async ({ w, h, sizes }) => {
  const realBitmap = window.createImageBitmap;
  const realToBlob = HTMLCanvasElement.prototype.toBlob;
  const passes = [];
  let closed = 0;
  window.createImageBitmap = async (source) => {
    const bitmap = await realBitmap(source);
    const close = bitmap.close.bind(bitmap);
    bitmap.close = () => { closed += 1; close(); };
    return bitmap;
  };
  HTMLCanvasElement.prototype.toBlob = function (done, type, quality) {
    passes.push([this.width, this.height, type, quality]);
    done(new Blob([new Uint8Array(sizes[passes.length - 1])], { type }));
  };
  try {
    const canvas = Object.assign(document.createElement("canvas"), { width: w, height: h });
    canvas.getContext("2d").fillRect(0, 0, w, h);
    const png = await new Promise((done) => realToBlob.call(canvas, done, "image/png"));
    const file = new File([png], "p.png", { type: "image/png" });
    const out = await paKit.files.sendable(file);
    return { same: out === file, size: out.size, passes, closed };
  } finally {
    window.createImageBitmap = realBitmap;
    HTMLCanvasElement.prototype.toBlob = realToBlob;
  }
}"""


@pytest.mark.parametrize(("w", "h", "sizes", "shrunk"), [
    (10, 10, [], {"same": True, "passes": []}),
    (1601, 20, [5], {"same": False, "size": 5, "passes": [[1600, 20]]}),
    # Over the byte limit twice: each pass draws the picture three quarters as wide and high as the one before.
    (2000, 999, [1000001, 1000001, 1000000], {"same": False, "size": 1000000,
                                              "passes": [[1600, 799], [1200, 599], [900, 450]]}),
])
def test_a_picture_shrinks_by_quarters_until_within_the_limit_and_its_bitmap_is_closed(app, browser, w, h, sizes,
                                                                                       shrunk):
    page = kit_page(app, browser)
    got = page.page.evaluate(SHRINK, {"w": w, "h": h, "sizes": sizes})
    assert got["closed"] == 1
    assert got["same"] is shrunk["same"]
    assert got["passes"] == [[*size, "image/webp", 0.85] for size in shrunk["passes"]]
    if not shrunk["same"]:
        assert got["size"] == shrunk["size"]
