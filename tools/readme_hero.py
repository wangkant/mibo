"""Draw the README's top picture into docs/readme/mibo-en.svg and mibo-zh.svg.

    python tools/readme_hero.py [--only en,zh]

One animated SVG per language: Mibo orders a monitor in its built-in browser on an invented shop and stops to ask
before it pays. The app's own words come from mibo/locales, the figure from mibo/static/welcome/figures/mibo.svg;
the shop and its products are made up here. With reduced motion the picture is its last frame.
"""
from __future__ import annotations

import argparse
import itertools
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "readme"
FIGURE = ROOT / "mibo" / "static" / "welcome" / "figures" / "mibo.svg"

CW, CH = 1600, 1374
W, H, SC = 1000, 770, 1.46  # the app window in its own pixels, and its scale on the canvas
WX, WY = 70, 172
SB, PX0, PX1 = 52, 53, 611  # sidebar, browser panel
PGX, PGY, PW, PH = 55, 51, 554, 717
CX0, AV_X, TX, R = 612, 636, 676, 974  # chat column
CARD_X, CARD_W2, COMP_Y = 629, 354, 600
RUN_BOTTOM, ROW = COMP_Y - 10, 32.14
T = 20.0  # the loop, seconds
EPS = 0.004

INK, SEC, DIM, MID = "#1a1a1c", "#68686f", "#6f6f76", "#323236"
LINE, LINE2, CANVAS, SUNK = "#e8e8eb", "#dadade", "#fcfcfd", "#f6f6f7"
ACC, ACCT = "#3e6aa4", "#e6effd"
GREEN, GREEN_D = "#0f6b4f", "#0a4f3a"
SHOP_INK, SHOP_SEC, SHOP_LINE, SHOP_BG = "#17201c", "#5d6762", "#e3e7e5", "#f6f8f7"
POINTER = "#2f6fd8"

# The timeline.
FOCUS, TYPE0, TYPE1, ENTER = 0.95, 1.1, 2.45, 2.65
CLICK1, CLICK2, SCAN0, SCAN1 = 3.9, 5.7, 6.9, 8.3
ADD, GO, RING, ASK = 9.4, 10.6, 11.7, 12.0
NAV1, NAV2 = ENTER + 0.15, GO + 0.5  # the middle of each page change
STEP3, STEP4, STEP5, STEP6, STEP6B, STEP7 = ENTER, 3.05, 4.9, 6.5, 8.6, 9.9

# Segoe UI advances per 2048 em for U+0020..U+007E, by weight; CJK is one em.
ADV = {
    400: "561 582 803 1210 1104 1676 1639 471 618 618 854 1401 444 819 444 798 1104 1104 1104 1104 1104 1104 1104 1104 "
         "1104 1104 444 444 1401 1401 1401 918 1956 1321 1174 1268 1436 1036 1000 1405 1454 545 731 1188 964 1839 1532 "
         "1544 1147 1544 1225 1088 1073 1407 1272 1913 1208 1132 1168 618 776 618 1401 850 549 1042 1204 946 1206 1071 "
         "641 1206 1159 496 496 1018 496 1764 1159 1200 1204 1206 712 869 694 1159 981 1480 940 991 926 618 490 618 1401",
    600: "563 622 896 1211 1137 1721 1465 529 680 680 889 1422 494 823 494 847 1137 824 1137 1137 1180 1137 1143 1098 "
         "1137 1143 494 494 1422 1422 1422 909 1955 1375 1237 1272 1469 1060 1029 1428 1506 597 812 1251 1001 1893 1571 "
         "1548 1197 1548 1275 1115 1130 1440 1314 1978 1268 1182 1202 680 829 680 1422 850 591 1069 1234 963 1234 1088 "
         "706 1234 1192 535 535 1075 535 1814 1195 1223 1234 1234 758 883 740 1195 1039 1549 1026 1041 951 680 570 680 1422",
    700: "565 670 1010 1213 1178 1776 1740 600 756 756 932 1448 555 828 555 908 1178 1178 1178 1178 1178 1178 1178 1178 "
         "1178 1178 555 555 1448 1448 1448 897 1954 1440 1313 1278 1510 1090 1065 1456 1569 649 912 1329 1047 1960 1618 "
         "1553 1258 1553 1337 1148 1200 1481 1366 2058 1342 1243 1243 756 893 756 1448 850 643 1102 1270 983 1268 1108 "
         "785 1268 1233 582 582 1145 582 1876 1239 1252 1270 1268 815 901 797 1239 1110 1633 1131 1102 981 756 668 756 1448",
}
ADV = {w: [int(n) for n in s.split()] for w, s in ADV.items()}
MORE = {400: {"“": 772, "”": 772, "’": 469, "″": 772, "…": 1501, "–": 1024, "·": 444, "¥": 1104},
        600: {"“": 879, "”": 879, "’": 525, "″": 879, "…": 1666, "–": 1024, "·": 494, "¥": 1137},
        700: {"“": 1010, "”": 1010, "’": 594, "″": 1010, "…": 1868, "–": 1024, "·": 555, "¥": 1178}}


def tw(s: str, size: float, weight: int = 400) -> float:
    table = 400 if weight == 500 else weight
    total = 0
    for ch in s:
        code = ord(ch)
        if 32 <= code < 127:
            total += ADV[table][code - 32]
        elif code >= 0x2E80:
            total += 2048
        else:
            total += MORE[table][ch]
    return total * size / 2048 * (1.015 if weight == 500 else 1)


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;")


def text(x, y, s, size=13, weight=400, fill=INK, anchor="start"):
    w = tw(s, size, weight)
    x -= w if anchor == "end" else w / 2 if anchor == "middle" else 0
    wt = f' font-weight="{weight}"' if weight != 400 else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}"{wt} fill="{fill}" textLength="{w:.1f}">'
            f'{esc(s)}</text>')


def fit(s, size, maxw, weight=400):
    if tw(s, size, weight) <= maxw:
        return s
    while tw(s + "…", size, weight) > maxw:
        s = s[:-1].rstrip()
    return s + "…"


def wrap(s, size, maxw, weight=400):
    """Lines no wider than maxw: at spaces, or between characters where the text has none."""
    if any(ord(c) >= 0x2E80 for c in s):
        # An opening mark stays with what it opens, a closing one with what it closes.
        words, glue = re.findall(r"[“（]*(?:[!-~¥]+|.)[”），。、？：；]*", s), ""
    else:
        words, glue = s.split(" "), " "
    lines, cur = [], ""
    for word in words:
        trial = cur + (glue if cur else "") + word
        if cur and tw(trial, size, weight) > maxw:
            lines.append(cur.rstrip())
            cur = word.lstrip()
        else:
            cur = trial
    lines.append(cur)
    # As text-wrap: pretty does, the narrowest setting of as many lines, so the last is not a stub.
    if len(lines) > 1 and maxw > 120:
        tighter = wrap(s, size, maxw - 6, weight)
        if len(tighter) == len(lines):
            return tighter
    return lines


def icon(x, y, size, body, stroke=SEC, sw=1.8, fill="none"):
    return (f'<svg x="{x:.1f}" y="{y:.1f}" width="{size}" height="{size}" viewBox="0 0 24 24" overflow="visible" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round">'
            f'{body}</svg>')


def rect(x, y, w, h, rx=0, fill="none", stroke=None, sw=1, extra=""):
    s = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
    r = f' rx="{rx}"' if rx else ""
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}"{r} fill="{fill}"{s}{extra}/>'


# ---- animation: classes whose keyframes are written once -----------------------------------------------------------
class Motion:
    def __init__(self):
        self.css, self.seen = [], {}

    def _add(self, body, ease):
        key = (body, ease)
        if key not in self.seen:
            name = f"m{len(self.seen)}"
            self.seen[key] = name
            self.css.append(f"@keyframes {name} {{ {body} }}")
            self.css.append(f".{name} {{ animation: {name} {T:g}s {ease} infinite; }}")
        return self.seen[key]

    def _frames(self, pts, fmt, ease="linear"):
        assert all(a[0] <= b[0] for a, b in itertools.pairwise(pts)), pts
        out, last = [], None
        for t, v in pts:
            pct = f"{t / T * 100:.3f}".rstrip("0").rstrip(".")
            if pct != last:
                out.append(f"{pct}% {{ {fmt(v)} }}")
            last = pct
        return self._add(" ".join(out), ease)

    def vis(self, *spans, fi=0.0, fo=0.0):
        """Seen during each span (start, end[, fade in, fade out]), unseen otherwise."""
        pts = []
        for a, b, *fades in spans:
            i, o = fades or (fi, fo)
            pts += [(0, 1)] if a <= 0 else [(a, 0), (a + max(i, EPS), 1)]
            pts += [(T, 1)] if b >= T else [(b, 1), (b + max(o, EPS), 0)]
        pts = ([(0, 0)] if pts[0][0] > 0 else []) + pts + ([(T, 0)] if pts[-1][0] < T else [])
        return self._frames(pts, lambda v: f"opacity: {v};")

    def move(self, v0, *moves, ease="cubic-bezier(.45,0,.2,1)", unit="px"):
        """At v0; each (t0, t1, v) goes to v between t0 and t1; back at v0 when the loop ends."""
        pts, cur = [(0, v0)], v0
        for t0, t1, v in moves:
            pts += [(t0, cur), (max(t1, t0 + EPS), v)]
            cur = v
        pts += [(T - EPS, cur), (T, v0)]
        return self._frames(pts, lambda v: f"transform: translate({v[0]:.1f}{unit}, {v[1]:.1f}{unit});", ease)

    def raw(self, name, frames, rule):
        self.css.append(f"@keyframes {name} {{ {frames} }}")
        self.css.append(rule)


def g(markup, cls, on=True):
    return f'<g class="{cls}"{"" if on else " opacity=" + chr(34) + "0" + chr(34)}>{markup}</g>'


# ---- words -----------------------------------------------------------------------------------------------------------
SHOP = {
    "en": {
        "shop": "Example Shop", "search": "Search", "query": "27-inch 4K monitor", "cart": "Cart", "home": "Popular monitors",
        "home_n": "24 products", "cats": ["Monitors", "Laptops", "Keyboards", "Audio"],
        "results": "Results for “27-inch 4K monitor”", "count": "{n} results", "chips": ["Under $300", "USB-C", "IPS", "144 Hz"],
        "sort": ("Sort:", "Top rated"), "showing": "Showing 2 of 2 results", "add": "Add to cart", "added": "In cart",
        "toast": "Added to cart", "checkout": "Checkout",
        "perks": [("Free shipping", "On orders over $50"), ("30-day returns", "No questions asked"),
               ("2-year warranty", "On every monitor")],
        "crumbs": ["Cart", "Delivery", "Review and pay"], "review": "Review your order", "summary": "Order summary",
        "subtotal": "Subtotal", "shipping": "Shipping", "free": "Free", "total": "Total", "place": "Place order",
        "tax": "Prices include tax.", "meta": "USB-C 65 W, quantity 1",
        "deliver": ("Deliver to", "Home", "Standard delivery, 3 to 5 days"),
        "pay": ("Pay with", "Saved card", "The card this shop has on file"),
        "arrive": ("Estimated arrival", "Dec 14 to Dec 16"), "change": "Change",
        "foot": ["Help", "Returns", "Shipping", "Privacy"], "secure": "Secure checkout",
        "titles": ("Example Shop", "27-inch 4K monitor – Example Shop", "Checkout – Example Shop"),
        "request": ["Order a 27-inch 4K monitor with USB-C", "on shop.example, under $300."], "time": "10:42 AM",
        "amount": "$279.00", "model": "my-model",
        "products": {
            "A": ("27″ 4K IPS, 144 Hz", "$449", ["IPS", "144 Hz", "HDMI 2.1"]),
            "B": ("27″ 4K IPS monitor", "$279", ["IPS", "60 Hz", "USB-C 65 W"]),
            "C": ("27″ 4K VA monitor", "$239", ["VA", "60 Hz", "HDMI"]),
            "D": ("27″ 4K IPS, USB-C hub", "$299", ["IPS", "60 Hz", "USB-C 90 W"]),
            "E": ("27″ 4K IPS, slim", "$259", ["IPS", "60 Hz", "HDMI"]),
            "F": ("27″ 4K IPS, ergonomic", "$329", ["IPS", "75 Hz", "USB-C 65 W"])},
        "alt": "Mibo ordering a monitor in its built-in browser beside the chat, asking before it pays"},
    "zh": {
        "shop": "示例商城", "search": "搜索", "query": "27 英寸 4K 显示器", "cart": "购物车", "home": "热门显示器",
        "home_n": "共 24 件", "cats": ["显示器", "笔记本电脑", "键盘", "音频"],
        "results": "“27 英寸 4K 显示器”的搜索结果", "count": "共 {n} 件", "chips": ["2000 元以下", "USB-C", "IPS", "144Hz"],
        "sort": ("排序：", "评分最高"), "showing": "已显示全部 2 件商品", "add": "加入购物车", "added": "已加入",
        "toast": "已加入购物车", "checkout": "去结算",
        "perks": [("免运费", "订单满 300 元"), ("30 天退货", "无需说明理由"), ("两年质保", "适用于所有显示器")],
        "crumbs": ["购物车", "配送", "确认并付款"], "review": "确认订单", "summary": "订单摘要",
        "subtotal": "商品小计", "shipping": "运费", "free": "免运费", "total": "合计", "place": "提交订单",
        "tax": "价格已含税。", "meta": "USB-C 65W，数量 1",
        "deliver": ("配送至", "家", "标准配送，3 至 5 天送达"),
        "pay": ("支付方式", "已保存的银行卡", "本店已留存的银行卡"),
        "arrive": ("预计送达", "12 月 14 日至 16 日"), "change": "更改",
        "foot": ["帮助", "退货", "配送", "隐私"], "secure": "安全结算",
        "titles": ("示例商城", "27 英寸 4K 显示器 - 示例商城", "结算 - 示例商城"),
        "request": ["在 shop.example 上订购一台 27 英寸 4K、", "带 USB-C 的显示器，预算 2000 元以内。"], "time": "10:42",
        "amount": "¥1,899.00", "model": "my-model",
        "products": {
            "A": ("27 英寸 4K IPS 144Hz", "¥2,999", ["IPS", "144Hz", "HDMI 2.1"]),
            "B": ("27 英寸 4K IPS 显示器", "¥1,899", ["IPS", "60Hz", "USB-C 65W"]),
            "C": ("27 英寸 4K VA 显示器", "¥1,599", ["VA", "60Hz", "HDMI"]),
            "D": ("27 英寸 4K IPS 带扩展坞", "¥1,999", ["IPS", "60Hz", "USB-C 90W"]),
            "E": ("27 英寸 4K IPS 窄边框", "¥1,749", ["IPS", "60Hz", "HDMI"]),
            "F": ("27 英寸 4K IPS 升降款", "¥2,299", ["IPS", "75Hz", "USB-C 65W"])},
        "alt": "Mibo 在对话旁的内置浏览器中订购显示器，付款前先征求确认"},
}
LOOKS = {"A": ("art4", "#f4edff", "#e3d8fb", 4.7, "2,318"), "B": ("art2", "#eaf2ff", "#d6e4fb", 4.6, "1,204"),
             "C": ("art1", "#fff0e6", "#fbdcc9", 4.1, "687"), "D": ("art3", "#e8f6f0", "#cfeadf", 4.4, "856"),
             "E": ("art5", "#eef1f5", "#dde2ea", 4.0, "412"), "F": ("art6", "#fdeef2", "#f8d9e2", 4.5, "930")}
ELAPSED = [(0, 3), (STEP3, 9), (STEP4, 12), (STEP5, 17), (STEP6, 22), (STEP6B, 28), (STEP7, 33), (ASK + 0.2, 38)]


def app_words(lang):
    """The app's own sentences for this scene, from its locale file."""
    words = json.loads((ROOT / "mibo" / "locales" / f"{lang}.json").read_text(encoding="utf-8"))
    shop = SHOP[lang]

    def at(path, **fill):
        node = words
        for part in path.split("."):
            node = node[part]
        return node.format(**fill) if fill else node

    join = at("steplog.wordJoin")
    act = at("browser.acts.withAmount", act=at("browser.acts.order"), amount=shop["amount"])
    # The question as mibo/safety/asked.py words a costly page act.
    question = join.join([at("ask.costly.order"), at("ask.in", what=act, where="shop.example") + at("steplog.fullStop"),
                          at("ask.goOn")])

    def click(name):
        return at("lines.web.click", name=name)

    return {
        "working": at("activity.live.operate"), "elapsed": lambda s: at("activity.elapsed", t=at("activity.seconds", s=s)),
        "acting": at("browse.col.modes.acting"), "waiting": at("browse.col.modes.waiting"),
        "thinking": at("browse.col.thinking"), "stop": at("browse.col.stop"), "take": at("browse.col.take"),
        "auto": at("browse.modes.auto"), "chip": at("browse.chip.live", name="Mibo"),
        "placeholder": at("chat.placeholder", name="Mibo"), "question": question,
        "pay": at("ask.acts.orderAmount", amount=shop["amount"]), "decline": at("ask.decline"),
        "wait": at("browser.steps.wait", act=act),
        "steps": [at("lines.web.navigate", host="shop.example"),
               at("lines.web.type", text=shop["query"], name=shop["search"]), at("lines.web.press", key="Enter"),
               click(shop["chips"][0]), click(shop["chips"][1]), click(shop["add"]), click(shop["checkout"])]}


# ---- Mibo's figure -------------------------------------------------------------------------------------------------
def figure():
    """(the figure's markup, the same with its own ids for the small faces)."""
    svg = FIGURE.read_text(encoding="utf-8")
    svg = re.sub(r"<!--.*?-->", "", svg, flags=re.S)
    body = svg[svg.index(">") + 1:svg.rindex("</svg>")]
    while 'class="prop' in body:
        # What it holds or wears is hidden in the drawing: left out, each group to its own closing tag.
        start = body.index('<g class="prop')
        depth, at = 0, start
        for tag in re.finditer(r"<g\b|</g>", body[start:]):
            depth += 1 if tag.group() != "</g>" else -1
            if not depth:
                at = start + tag.end()
                break
        body = body[:start] + body[at:]
    body = re.sub(r">\s+<", "><", body).strip()
    return body, body.replace('id="mibo-', 'id="fc-').replace("url(#mibo-", "url(#fc-")


HANDS = ('<rect x="94" y="246" width="50" height="34" rx="17" fill="url(#mibo-arm)" stroke="#c8ccd2" stroke-width="2"/>'
         '<rect x="256" y="246" width="50" height="34" rx="17" fill="url(#mibo-arm)" stroke="#c8ccd2" stroke-width="2"/>'
         '<path d="M108 252v10M120 251v11M132 252v10M268 252v10M280 251v11M292 252v10" stroke="#c8ccd2" '
         'stroke-width="2.5" stroke-linecap="round"/>')
RW = 300
RH = RW * 475 / 400
RX, RY = 1120, WY - 262 * RW / 400
GEAR = ('<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38'
        'a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73'
        'l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25'
        'a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74'
        'l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4'
        'a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>')


def face(x, y, d, cid):
    k = d / 36
    return (f'<clipPath id="{cid}"><circle cx="{x + d / 2}" cy="{y + d / 2}" r="{d / 2}"/></clipPath>'
            f'<g clip-path="url(#{cid})"><use href="#face" x="{x + d / 2 - 29.03 * k:.2f}" y="{y - 9.98 * k:.2f}" '
            f'width="{58.06 * k:.2f}" height="{68.94 * k:.2f}"/></g>')


def mibo_css(m):
    def frames(pts, fmt):
        return " ".join(f"{t / T * 100:.2f}% {{ transform: {fmt(v)}; }}" for t, v in pts)

    # Its eyes follow the pointer and the work, then look out at the reader.
    look = [(0, (-4, 5)), (FOCUS, (-8, 2)), (ENTER, (-8, 2)), (CLICK1 - .1, (-10, 3)), (CLICK2 - .1, (-9, 3)),
            (SCAN0, (-10, 5)), (SCAN1, (-6, 5)), (ADD - .1, (-9, 6)), (GO - .1, (-6, 3)), (RING, (-6, 5)),
            (ASK + .8, (0, 7)), (13.6, (0, 7)), (14.4, (0, 0)), (T - .5, (0, 0)), (T, (-4, 5))]
    blinks = [1.7, 4.4, 8.9, 13.1, 14.6, 17.4]
    blink = [(0, 1)] + [p for b in blinks for p in ((b, 1), (b + .09, .08), (b + .2, 1))] + [(T, 1)]
    # It ducks as the loop turns over, so the restart reads as a fresh look.
    peek = [(0, 12), (.7, 0), (ASK + .3, 0), (ASK + .7, -4), (T - .5, -4), (T, 12)]
    sway = [(0, 0), (ENTER, 0), (ENTER + .2, -6), (ENTER + .45, 4), (ENTER + .7, 0), (ASK + .3, 0), (ASK + .5, -6),
            (ASK + .75, 4), (ASK + 1, 0), (T, 0)]
    m.raw("look", frames(look, lambda v: f"translate({v[0]}px, {v[1]}px)"),
          f".mibo .eyes {{ animation: look {T:g}s ease-in-out infinite; }}")
    m.raw("blink", frames(blink, lambda v: f"scaleY({v})"),
          f".mibo .e-open {{ transform-origin: 0 226px; animation: blink {T:g}s infinite; }}")
    m.raw("peek", frames(peek, lambda v: f"translateY({v}px)"),
          f".mibo .figure {{ animation: peek {T:g}s ease-in-out infinite; }}")
    m.raw("sway", frames(sway, lambda v: f"rotate({v}deg)"),
          f".mibo .antenna {{ transform-origin: 200px 124px; animation: sway {T:g}s ease-in-out infinite; }}")
    m.raw("glow", "0%, 100% { transform: scale(1); opacity: .9; } 50% { transform: scale(1.22); opacity: 1; }",
          ".mibo .tip { transform-origin: 200px 80px; animation: glow 2.5s ease-in-out infinite; }")


# ---- the invented shop ---------------------------------------------------------------------------------------------
ARTS = """
<linearGradient id="a1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4b2a86"/><stop offset=".55" stop-color="#d1507f"/><stop offset="1" stop-color="#ff9d6c"/></linearGradient>
<linearGradient id="a2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#071a33"/><stop offset="1" stop-color="#0c4a5a"/></linearGradient>
<linearGradient id="a3" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7db4f2"/><stop offset="1" stop-color="#e4f1ff"/></linearGradient>
<linearGradient id="a5" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#bff3e4"/><stop offset="1" stop-color="#35b7b0"/></linearGradient>
<linearGradient id="metal" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#b9bec6"/><stop offset=".5" stop-color="#eef0f3"/><stop offset="1" stop-color="#a9aeb7"/></linearGradient>
<linearGradient id="glare" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".28"/><stop offset=".45" stop-color="#fff" stop-opacity="0"/></linearGradient>
<radialGradient id="floor"><stop offset="0" stop-color="#101828" stop-opacity=".28"/><stop offset="1" stop-color="#101828" stop-opacity="0"/></radialGradient>
<symbol id="art1" viewBox="0 0 160 92" preserveAspectRatio="none">
  <rect width="160" height="92" fill="url(#a1)"/><circle cx="112" cy="46" r="17" fill="#ffe2a8"/>
  <path d="M0 62 C30 48 58 54 84 64 S136 76 160 58 V92 H0z" fill="#7a2a6b"/>
  <path d="M0 76 C34 62 70 70 100 78 S142 84 160 74 V92 H0z" fill="#3a1650"/>
</symbol>
<symbol id="art2" viewBox="0 0 160 92" preserveAspectRatio="none">
  <rect width="160" height="92" fill="url(#a2)"/>
  <path d="M-6 58 C24 18 54 70 84 34 S134 12 168 40" fill="none" stroke="#5ef2c0" stroke-width="13" stroke-opacity=".55" stroke-linecap="round"/>
  <path d="M-6 70 C28 36 60 80 92 50 S140 30 168 56" fill="none" stroke="#7aa8ff" stroke-width="9" stroke-opacity=".5" stroke-linecap="round"/>
  <path d="M0 80 L26 66 L44 76 L70 60 L98 78 L124 68 L160 82 V92 H0z" fill="#061826"/>
  <g fill="#fff" fill-opacity=".8"><circle cx="20" cy="14" r=".9"/><circle cx="64" cy="9" r=".7"/><circle cx="118" cy="16" r=".9"/><circle cx="142" cy="8" r=".7"/></g>
</symbol>
<symbol id="art3" viewBox="0 0 160 92" preserveAspectRatio="none">
  <rect width="160" height="92" fill="url(#a3)"/><circle cx="38" cy="26" r="9" fill="#fff" fill-opacity=".9"/>
  <path d="M0 70 L34 34 L56 56 L88 22 L128 62 L144 50 L160 64 V92 H0z" fill="#3f6fb5"/>
  <path d="M88 22 L100 34 L92 38 L86 32 L78 38 L76 35z" fill="#fff" fill-opacity=".9"/>
  <path d="M0 80 L30 60 L58 76 L92 54 L130 78 L160 70 V92 H0z" fill="#1d3f78"/>
</symbol>
<symbol id="art4" viewBox="0 0 160 92" preserveAspectRatio="none">
  <rect width="160" height="92" fill="#2a1848"/>
  <circle cx="58" cy="50" r="34" fill="#ff5d8f" fill-opacity=".85"/><circle cx="96" cy="40" r="30" fill="#ffb347" fill-opacity=".8"/>
  <circle cx="84" cy="66" r="24" fill="#7b5cff" fill-opacity=".8"/>
</symbol>
<symbol id="art5" viewBox="0 0 160 92" preserveAspectRatio="none">
  <rect width="160" height="92" fill="url(#a5)"/>
  <path d="M0 60 C40 40 70 76 110 54 S150 40 160 46 V92 H0z" fill="#0d7c86" fill-opacity=".8"/>
  <path d="M0 74 C36 60 80 86 118 70 S150 62 160 66 V92 H0z" fill="#07535f"/>
</symbol>
<symbol id="art6" viewBox="0 0 160 92" preserveAspectRatio="none">
  <rect width="160" height="92" fill="#171a22"/><rect width="34" height="92" fill="#1f232e"/>
  <g stroke-width="3" stroke-linecap="round"><path d="M44 16h38" stroke="#7aa8ff"/><path d="M50 27h56" stroke="#e7c06a"/>
  <path d="M50 38h30" stroke="#5ed6a4"/><path d="M56 49h62" stroke="#c9ced8"/><path d="M56 60h40" stroke="#f08aa6"/>
  <path d="M44 71h22" stroke="#7aa8ff"/><path d="M8 16h18M8 27h14M8 38h18M8 49h12" stroke="#3a4152"/></g>
</symbol>
"""
STAR = "M12 2.6l2.9 6 6.6.9-4.8 4.6 1.2 6.5L12 17.5 6.1 20.6l1.2-6.5L2.5 9.5l6.6-.9z"
BAG = "M7.5 9.5h13l-1.3 9.5H8.8z M10.5 9.5V8a3.5 3.5 0 0 1 7 0v1.5"
CHECK = '<path d="M5 12.5l4.5 4.5L19 7.5"/>'
PERK_ICONS = ['<path d="M3 7h11v9H3zM14 10h4l3 3v3h-7z"/><circle cx="7.5" cy="17.5" r="1.8"/><circle cx="17.5" cy="17.5" r="1.8"/>',
              '<path d="M4 12a8 8 0 1 0 2.4-5.7L4 8.6"/><path d="M4 4v4.6h4.6"/>',
              '<path d="M12 3l7 3v5.5c0 4.3-3 7.7-7 9.5-4-1.8-7-5.2-7-9.5V6z"/><path d="M9 12l2.2 2.2L15.2 10"/>']
CARD_W, CARD_H, IMG_H = 250, 372, 184
GRID_Y, CHIP_Y, CHIP_H = 160, 112, 32
SEARCH_X, SEARCH_W = 186, 232


def slot(i):
    return 20 + (i % 2) * (CARD_W + 14), GRID_Y + (i // 2) * (CARD_H + 15)


def monitor(cx, top, w, art):
    h = w * 0.58
    x = cx - w / 2
    return "".join([
        f'<ellipse cx="{cx}" cy="{top + h + 31:.1f}" rx="{w * .42:.1f}" ry="7" fill="url(#floor)"/>',
        f'<path d="M{cx - 9} {top + h - 2:.1f} h18 l3 27 h-24z" fill="url(#metal)"/>',
        rect(cx - w * .2, top + h + 24, w * .4, 5.5, 2.75, "url(#metal)"), rect(x, top, w, h, 5, "#14161b"),
        f'<use href="#{art}" x="{x + 2.5:.1f}" y="{top + 2.5:.1f}" width="{w - 5:.1f}" height="{h - 6.5:.1f}"/>',
        rect(x + 2.5, top + 2.5, w - 5, h - 6.5, 0, "url(#glare)")])


class Scene:
    def __init__(self, lang):
        self.lang, self.s, self.a, self.m = lang, SHOP[lang], app_words(lang), Motion()
        self.n = 0

    def nid(self, p="i"):
        self.n += 1
        return f"{p}{self.n}"

    # -- the shop's pages --
    def card_def(self, key):
        """One product card at the origin, to be placed with <use>."""
        name, price, tags = self.s["products"][key]
        art, t0, t1, rate, count = LOOKS[key]
        o = [f'<linearGradient id="t{key}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{t0}"/>'
             f'<stop offset="1" stop-color="{t1}"/></linearGradient>',
             f'<clipPath id="r{key}"><rect x="16" y="232" width="{70 * rate / 5:.1f}" height="16"/></clipPath>',
             f'<g id="c{key}">', rect(0, 2, CARD_W, CARD_H, 14, "#0f1f18", extra=' fill-opacity=".05"'),
             rect(0, 0, CARD_W, CARD_H, 14, "#ffffff", SHOP_LINE), rect(8, 8, CARD_W - 16, IMG_H, 9, f"url(#t{key})"),
             monitor(CARD_W / 2, 30, 176, art), text(16, 222, name, 15, 600, SHOP_INK)]
        stars = "".join(f'<path transform="translate({16 + k * 14} 233) scale(.56)" d="{STAR}"/>' for k in range(5))
        o.append(f'<g fill="#d9dde0">{stars}</g><g fill="#e59a2e" clip-path="url(#r{key})">{stars}</g>')
        o.append(text(92, 245, f"{rate}", 13, 600, SHOP_INK) + text(116, 245, f"({count})", 13, 400, SHOP_SEC))
        tx = 16
        for tag in tags:
            w = tw(tag, 12, 500) + 16
            hot = tag.startswith("USB-C")
            o.append(rect(tx, 260, w, 24, 12, "#e4f3ec" if hot else "#f1f3f2"))
            o.append(text(tx + 8, 276.5, tag, 12, 500, GREEN_D if hot else "#3d4642"))
            tx += w + 6
        o.append(text(16, 345, price, 24, 700, SHOP_INK))
        bw = self.add_w()
        o.append(rect(CARD_W - 16 - bw, 320, bw, 34, 17, GREEN))
        o.append(text(CARD_W - 16 - bw / 2, 341.5, self.s["add"], 13, 600, "#ffffff", "middle"))
        return "".join(o) + "</g>"

    def add_w(self):
        return max(tw(self.s["add"], 13, 600) + 34, 96)

    def use(self, key, i):
        x, y = slot(i)
        return f'<use href="#c{key}" x="{x}" y="{y}"/>'

    def chip_boxes(self):
        x, out = 20, []
        for c in self.s["chips"]:
            w = 12 + 14 + 7 + tw(c, 13, 500) + 14
            out.append((x, w))
            x += w + 8
        return out

    def chip(self, k, on):
        (x, w), c = self.chip_boxes()[k], self.s["chips"][k]
        mark = (f'<path d="M{x + 13:.1f} {CHIP_Y + 16.5} l3.6 3.6 l6.6 -7.4" fill="none" stroke="#fff" stroke-width="1.9" '
                f'stroke-linecap="round" stroke-linejoin="round"/>' if on else
                f'<circle cx="{x + 19:.1f}" cy="{CHIP_Y + 16}" r="5.5" fill="none" stroke="#aab3ae" stroke-width="1.4"/>')
        return (rect(x, CHIP_Y, w, CHIP_H, 16, GREEN if on else "#ffffff", None if on else "#d3d9d6") + mark
                + text(x + 33, CHIP_Y + 20.5, c, 13, 500, "#ffffff" if on else SHOP_INK))

    def perks_strip(self, y):
        o = [rect(0, y, PW, PH - y, 0, "#eef2f0"), rect(0, y, PW, 1, 0, SHOP_LINE)]
        for k, (a, b) in enumerate(self.s["perks"]):
            x = 20 + k * 178
            o += [icon(x, y + 24, 22, PERK_ICONS[k], GREEN, 1.7), text(x + 32, y + 34, a, 13, 600, SHOP_INK),
                  text(x + 32, y + 52, b, 12, 400, SHOP_SEC)]
        return "".join(o)

    def home(self):
        s = self.s
        o = [rect(0, 62, PW, PH - 62, 0, SHOP_BG), text(20, 96, s["home"], 18, 700, SHOP_INK),
             text(PW - 20, 96, s["home_n"], 13, 400, SHOP_SEC, "end")]
        x = 20
        for k, c in enumerate(s["cats"]):
            w = tw(c, 13, 600 if k == 0 else 400)
            o.append(text(x, CHIP_Y + 20.5, c, 13, 600 if k == 0 else 400, SHOP_INK if k == 0 else SHOP_SEC))
            if k == 0:
                o.append(rect(x, CHIP_Y + 29, w, 2, 1, GREEN))
            x += w + 26
        o.append(rect(20, CHIP_Y + 31, PW - 40, 1, 0, SHOP_LINE))
        return "".join(o + [self.use(key, i) for i, key in enumerate("ECAF")])

    def results(self):
        s, m = self.s, self.m
        o = [rect(0, 62, PW, PH - 62, 0, SHOP_BG), text(20, 96, s["results"], 18, 700, SHOP_INK)]
        for n, span in ((6, (0, CLICK1 + .1)), (4, (CLICK1 + .1, CLICK2 + .1)), (2, (CLICK2 + .1, T))):
            o.append(g(text(PW - 20, 96, s["count"].format(n=n), 13, 400, SHOP_SEC, "end"), m.vis(span)))
        for k, click in ((0, CLICK1), (1, CLICK2)):
            o.append(g(self.chip(k, False), m.vis((0, click + .05))) + g(self.chip(k, True), m.vis((click + .05, T))))
        o.append(self.chip(2, False) + self.chip(3, False))
        o.append(icon(PW - 34, CHIP_Y + 9, 14, '<path d="m6 9 6 6 6-6"/>', SHOP_SEC, 2))
        o.append(text(PW - 40, CHIP_Y + 20.5, s["sort"][1], 13, 600, SHOP_INK, "end"))
        o.append(text(PW - 40 - tw(s["sort"][1], 13, 600) - 5, CHIP_Y + 20.5, s["sort"][0], 13, 400, SHOP_SEC, "end"))
        # What the filters leave: cards drop out, then the rest close up.
        def delta(a, b):
            return slot(b)[0] - slot(a)[0], slot(b)[1] - slot(a)[1]
        gone1, gone2 = m.vis((0, CLICK1 + .1, 0, .25)), m.vis((0, CLICK2 + .1, 0, .25))
        aside, close = (CLICK1 + .35, CLICK1 + .75), (CLICK1 + .6, CLICK1 + 1.0)
        o.append(g(g(self.use("C", 4), m.move((0, 0), (*close, delta(4, 2)))), gone2))
        o.append(g(g(self.use("E", 5), m.move((0, 0), (*close, delta(5, 3)))), gone2))
        o.append(g(self.use("A", 0), gone1) + g(self.use("F", 2), gone1))
        o.append(g(self.use("D", 3), m.move((0, 0), (*close, delta(3, 1)))))
        o.append(g(self.use("B", 1), m.move((0, 0), (*aside, delta(1, 0)))))
        end = [text(PW / 2, GRID_Y + CARD_H + 49, s["showing"], 13, 400, SHOP_SEC, "middle"),
               self.perks_strip(GRID_Y + CARD_H + 81)]
        o.append(g("".join(end), m.vis((CLICK2 + .5, T, .3, 0))))
        o.append(self.scan())
        # The first card's button once it is in the cart.
        bw, (x, y) = self.add_w(), slot(0)
        bx = x + CARD_W - 16 - bw
        lw = tw(s["added"], 13, 600)
        added = (rect(bx, y + 320, bw, 34, 17, "#ffffff", GREEN, 1.5)
                 + icon(bx + (bw - lw - 20) / 2, y + 330, 14, CHECK, GREEN, 2.6)
                 + text(bx + (bw - lw - 20) / 2 + 20, y + 341.5, s["added"], 13, 600, GREEN_D))
        o.append(g(added, m.vis((ADD + .08, T))))
        o.append(g(g(self.toast(), m.move((0, -10), (ADD + .15, ADD + .45, (0, 0)))), m.vis((ADD + .15, T, .15, 0))))
        return "".join(o)

    def toast_box(self):
        bw = tw(self.s["checkout"], 13, 600) + 28
        w = 46 + max(tw(self.s["toast"], 13, 600), 76) + 12 + bw + 12
        return PW - 20 - w, 72, w, 60, bw

    def toast(self):
        s = self.s
        x, y, w, h, bw = self.toast_box()
        o = [rect(x, y + 6, w, h, 14, "#0f1f18", extra=' fill-opacity=".16" filter="url(#soft)"'),
             rect(x, y, w, h, 14, "#ffffff", SHOP_LINE), rect(x + 14, y + 19, 22, 22, 11, "#e4f3ec"),
             icon(x + 19, y + 24, 12, CHECK, GREEN, 2.8), text(x + 46, y + 26, s["toast"], 13, 600, SHOP_INK),
             text(x + 46, y + 44, fit(s["products"]["B"][0], 12, w - 46 - bw - 20), 12, 400, SHOP_SEC),
             rect(x + w - 12 - bw, y + 14, bw, 32, 16, GREEN),
             text(x + w - 12 - bw / 2, y + 34.5, s["checkout"], 13, 600, "#ffffff", "middle")]
        return "".join(o)

    def scan(self):
        """A band of light crosses the two cards left; what it reads is marked for a moment."""
        m = self.m
        (x0, y0), (x1, _) = slot(0), slot(1)
        cid = self.nid("c")
        o = [f'<clipPath id="{cid}"><rect x="{x0}" y="{y0}" width="{CARD_W}" height="{CARD_H}" rx="14"/>'
             f'<rect x="{x1}" y="{y0}" width="{CARD_W}" height="{CARD_H}" rx="14"/></clipPath>']
        band = rect(-130, y0, 130, CARD_H, 0, "url(#scan)")
        o.append(f'<g clip-path="url(#{cid})">'
                 + g(g(band, m.move((0, 0), (SCAN0, SCAN1, (PW + 130, 0)), ease="linear")), m.vis((SCAN0, SCAN1)))
                 + "</g>")
        dur = SCAN1 - SCAN0
        for key, x in (("B", x0), ("D", x1)):
            _, price, tags = self.s["products"][key]
            usb = sum(tw(t, 12, 500) + 22 for t in tags[:2])
            marks = [(x + 12, y0 + 229, 100 + tw(f"({LOOKS[key][4]})", 13) + 8, 22, 6),
                     (x + 14 + usb, y0 + 258, tw(tags[2], 12, 500) + 20, 28, 14),
                     (x + 10, y0 + 320, tw(price, 24, 700) + 12, 34, 8)]
            for mx, my, mw, mh, r in marks:
                at = SCAN0 + dur * (mx + mw / 2 + 60) / (PW + 130)
                o.append(g(rect(mx, my, mw, mh, r, "#4f8ef7", "#4f8ef7", 1.5, ' fill-opacity=".13" stroke-opacity=".75"'),
                           m.vis((at, SCAN1 + .25, .15, .35))))
        return "".join(o)

    def checkout(self):
        s = self.s
        o = [rect(0, 62, PW, PH - 62, 0, "#ffffff")]
        x = 20
        for k, c in enumerate(s["crumbs"]):
            last = k == len(s["crumbs"]) - 1
            o.append(text(x, 95, c, 13, 600 if last else 400, SHOP_INK if last else SHOP_SEC))
            x += tw(c, 13, 600 if last else 400) + 8
            if not last:
                o.append(icon(x, 85, 12, '<path d="m9 6 6 6-6 6"/>', "#9aa39e", 2))
                x += 20
        o.append(text(20, 137, s["review"], 25, 700, SHOP_INK))
        lw, rx, rw = 280, 318, 216
        o.append(rect(20, 158, lw, 170, 12, "url(#tB)") + monitor(20 + lw / 2, 178, 172, LOOKS["B"][0]))
        o.append(text(20, 357, s["products"]["B"][0], 15, 600, SHOP_INK))
        o.append(text(20 + lw, 357, s["amount"], 15, 600, SHOP_INK, "end"))
        o.append(text(20, 378, s["meta"], 13, 400, SHOP_SEC))
        y = 398
        for label, value, note in (s["deliver"], s["pay"]):
            o += [rect(20, y, lw, 1, 0, SHOP_LINE), text(20, y + 25, label, 12, 400, SHOP_SEC),
                  text(20, y + 47, value, 15, 600, SHOP_INK), text(20, y + 67, note, 13, 400, SHOP_SEC),
                  text(20 + lw, y + 47, s["change"], 13, 600, GREEN, "end")]
            y += 86
        o += [rect(20, y, lw, 1, 0, SHOP_LINE), text(20, y + 25, s["arrive"][0], 12, 400, SHOP_SEC),
              text(20, y + 47, s["arrive"][1], 15, 600, SHOP_INK)]
        # The summary, with the one control that pays.
        o.append(rect(rx, 158, rw, 236, 14, SHOP_BG))
        o.append(text(rx + 18, 191, s["summary"], 16, 700, SHOP_INK))
        for k, (a, b) in enumerate(((s["subtotal"], s["amount"]), (s["shipping"], s["free"]))):
            o.append(text(rx + 18, 222 + k * 26, a, 13, 400, SHOP_SEC))
            o.append(text(rx + rw - 18, 222 + k * 26, b, 13, 400, SHOP_INK, "end"))
        o.append(rect(rx + 18, 264, rw - 36, 1, 0, "#d9dfdc"))
        o.append(text(rx + 18, 298, s["total"], 15, 600, SHOP_INK))
        o.append(text(rx + rw - 18, 299, s["amount"], 21, 700, SHOP_INK, "end"))
        bx, by, bw, bh = rx + 18, 322, rw - 36, 50
        o.append(rect(bx, by, bw, bh, 9, GREEN) + text(bx + bw / 2, by + 30.5, s["place"], 15, 600, "#ffffff", "middle"))
        # The ring Mibo holds round what it waits on (mibo/web/pagejs.py HOLD_JS).
        ring = (rect(bx - 9.5, by - 9.5, bw + 19, bh + 19, 14.5, "none", "#1f1f22", 3, ' stroke-opacity=".25"')
                + rect(bx - 6.5, by - 6.5, bw + 13, bh + 13, 11.5, "none", "#ffffff", 3)
                + rect(bx - 3.5, by - 3.5, bw + 7, bh + 7, 8.5, "none", "#1f1f22", 3))
        o.append(g(ring, self.m.vis((RING, T, .3, 0))))
        o.append(text(rx + rw / 2, 420, s["tax"], 12, 400, SHOP_SEC, "middle"))
        for k, (a, b) in enumerate(s["perks"]):
            py = 452 + k * 50
            o += [rect(rx, py, 36, 36, 10, "#e4f3ec"), icon(rx + 8, py + 8, 20, PERK_ICONS[k], GREEN, 1.7),
                  text(rx + 48, py + 15, a, 13, 600, SHOP_INK), text(rx + 48, py + 32, b, 12, 400, SHOP_SEC)]
        o.append(rect(20, 668, PW - 40, 1, 0, SHOP_LINE))
        x = 20
        for c in s["foot"]:
            o.append(text(x, 696, c, 13, 400, SHOP_SEC))
            x += tw(c, 13) + 26
        sw_ = tw(s["secure"], 13)
        o.append(icon(PW - 20 - sw_ - 22, 683, 15, '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>', SHOP_SEC, 2))
        o.append(text(PW - 20, 696, s["secure"], 13, 400, SHOP_SEC, "end"))
        return "".join(o)

    def shop_header(self):
        s, m = self.s, self.m
        o = [rect(0, 0, PW, 62, 0, "#ffffff"), rect(0, 62, PW, 1, 0, SHOP_LINE), rect(20, 17, 28, 28, 8, GREEN),
             f'<path transform="translate(20 17)" d="{BAG}" fill="none" stroke="#fff" stroke-width="1.7" '
             'stroke-linejoin="round" stroke-linecap="round"/>', text(57, 37, s["shop"], 16, 700, SHOP_INK)]
        sx, sw_ = SEARCH_X, SEARCH_W
        o.append(rect(sx, 13, sw_, 36, 18, SHOP_BG, "#cfd6d2", 1.2))
        o.append(g(rect(sx - 2, 11, sw_ + 4, 40, 20, "none", GREEN, 2, ' stroke-opacity=".55"')
                   + rect(sx, 13, sw_, 36, 18, "none", GREEN, 1.4), m.vis((FOCUS, ENTER)), False))
        o.append(icon(sx + 13, 22, 18, '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>', SHOP_SEC, 2))
        tx = sx + 40
        o.append(text(tx, 36, s["query"], 14, 400, SHOP_INK))
        # Typed a letter at a time: a cover the colour of the box steps off the words, the caret with it.
        q = s["query"]
        stops = [(TYPE0 + (TYPE1 - TYPE0) * k / len(q), tw(q[:k], 14)) for k in range(1, len(q) + 1)]
        steps = m.move((0, 0), *[(t, t, (x, 0)) for t, x in stops], ease="linear")
        o.append(f'<clipPath id="sbox"><rect x="{tx - 1}" y="18" width="{sw_ - 52}" height="26"/></clipPath>')
        o.append('<g clip-path="url(#sbox)">'
                 + g(g(rect(tx - 1, 20, sw_ - 52, 22, 0, SHOP_BG), steps), m.vis((0, ENTER + .05)), False) + "</g>")
        o.append(g(text(tx, 36, s["search"], 14, 400, "#8a938e"), m.vis((0, TYPE0 + .05)), False))
        o.append(g(g(rect(tx, 23, 1.5, 17, 0, SHOP_INK), steps), "caret " + m.vis((FOCUS, ENTER)), False))
        m.raw("caret", "0%, 55% { visibility: visible; } 56%, 100% { visibility: hidden; }", "")
        # The cart, with its count once something is in it.
        cw = tw(s["cart"], 13, 500)
        o.append(g(rect(PW - 39, 21.5, 19, 19, 9.5, GREEN) + text(PW - 29.5, 35.5, "1", 12, 700, "#ffffff", "middle"),
                   m.vis((ADD + .08, T))))
        o.append(text(PW - 45, 36, s["cart"], 13, 500, SHOP_INK, "end"))
        o.append(icon(PW - 45 - cw - 27, 21, 20, '<path d="M3 4h2.5l2.2 11h10.6l2-8H7"/><circle cx="9.5" cy="19" r="1.4"/><circle cx="17" cy="19" r="1.4"/>', SHOP_INK, 1.7))
        return "".join(o)

    def pointer(self):
        """Mibo's pointer on the page and the ripple of each click."""
        m = self.m
        boxes = self.chip_boxes()
        tx, ty, tw_, _, _ = self.toast_box()
        (x0, y0) = slot(0)
        search = (SEARCH_X + SEARCH_W - 34, 34)
        # Each press lands past the control's words, so the pointer never rests on them.
        c1 = (boxes[0][0] + boxes[0][1] - 10, CHIP_Y + 21)
        c2 = (boxes[1][0] + boxes[1][1] - 10, CHIP_Y + 21)
        rest = (PW - 96, GRID_Y + CARD_H + 26)
        add = (x0 + CARD_W - 16 - 12, y0 + 343)
        go = (tx + tw_ - 12 - 10, ty + 36)
        o = []
        for (cx, cy), t, rings, last in ((search, FOCUS, 2, .65), (c1, CLICK1, 2, .65), (c2, CLICK2, 2, .65),
                                         (add, ADD, 2, .65), (go, GO, 1, .3)):
            for d in (0, 0.2)[:rings]:
                a, b = (t + d) / T * 100, (t + d + last) / T * 100
                n = self.nid("rp")
                o.append(f'<circle class="{n}" cx="{cx:.1f}" cy="{cy:.1f}" r="24" fill="none" stroke="#4f8ef7" '
                         f'stroke-width="2.5" opacity="0"/>')
                m.raw(n, f"0%, {a:.3f}% {{ opacity: 0; transform: scale(.2); }} {a + .02:.3f}% {{ opacity: .9; "
                         f"transform: scale(.2); }} {b:.3f}%, 100% {{ opacity: 0; transform: scale(1.15); }}",
                      f".{n} {{ transform-box: fill-box; transform-origin: center; animation: {n} {T:g}s ease-out infinite; }}")
        path = m.move((330, 470), (.35, FOCUS - .08, search), (STEP4, CLICK1 - .12, c1), (STEP5, CLICK2 - .12, c2),
                      (STEP6, STEP6 + .65, rest), (STEP6B, ADD - .12, add), (STEP7, GO - .12, go))
        arrow = ('<g filter="url(#curs)"><path transform="scale(1.3)" d="M0 0 L0 19.5 L5.2 15 L8.6 22.6 L11.8 21.2 '
                 f'L8.5 13.8 L15 13.8 Z" fill="{POINTER}" stroke="#ffffff" stroke-width="1.7" stroke-linejoin="round"/></g>')
        o.append(g(g(arrow, path), m.vis((.2, GO + .08, .3, .12)), False))
        return "".join(o)

    def browser(self):
        m = self.m
        o = [rect(PX0, 49, PX1 - PX0, H - 49, 0, "#ffffff"),
             f'<clipPath id="page"><rect x="{PGX}" y="{PGY}" width="{PW}" height="{PH}"/></clipPath>',
             f'<g clip-path="url(#page)"><g transform="translate({PGX} {PGY})">', self.checkout(),
             g(self.results(), m.vis((NAV1, NAV2)), False), g(self.home(), m.vis((0, NAV1)), False),
             # Each page change, and the loop's own turn, passes under a cover: one page is never seen through another.
             g(rect(0, 63, PW, PH - 63, 0, SHOP_BG),
               m.vis((0, 0, 0, .25), (NAV1 - .15, NAV1, .15, .22), (NAV2 - .17, NAV2, .17, .22), (T - .22, T, .22, 0)),
               False),
             self.shop_header(), self.pointer(), "</g></g>",
             # The accent edge the app keeps round the page while Mibo works in it (browse.css .op-live).
             rect(PX0 + 1, 50, PX1 - PX0 - 2, H - 51, 0, "none", ACC, 2)]
        return "".join(o)

    def titles(self, draw):
        """The page's title as it stands: the shop, the search, the checkout."""
        spans = (((0, NAV1),), ((NAV1, NAV2),), ((NAV2, T),))
        return "".join(g(draw(t), self.m.vis(*span), k == 2) for k, (t, span) in enumerate(zip(self.s["titles"], spans)))

    # -- the app round the page --
    def chrome(self):
        o = [rect(0, 0, W, H, 0, SUNK), rect(SB, 0, W - SB, H, 0, CANVAS), rect(SB, 0, 1, H, 0, LINE),
             icon(17, 15, 18, '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M9 3v18"/>', SEC, 1.75),
             rect(3, 47, 46, 46, 13, LINE) + rect(4, 48, 44, 44, 12, "#ffffff"), face(8, 52, 36, "avs"),
             rect(32, 76, 15, 15, 7.5, "#ffffff") + rect(34, 78, 11, 11, 5.5, "#48a165"),
             icon(17, H - 41, 18, GEAR, SEC, 1.75), rect(PX0, 48, PX1 - PX0, 1, 0, LINE),
             icon(64, 15, 18, '<path d="M15 18l-6-6 6-6"/>'),
             '<g opacity=".35">' + icon(96, 15, 18, '<path d="M9 18l6-6-6-6"/>') + "</g>",
             icon(128, 15, 18, '<path d="M20 12a8 8 0 1 1-2.34-5.66L20 8.5"/><path d="M20 3.5v5h-5"/>')]
        px, pw = 158, 283
        host = tw("shop.example", 13) + 8
        o.append(rect(px, 9, pw, 30, 15, SUNK))
        o.append(f'<clipPath id="addr"><rect x="{px + 13}" y="12" width="{pw - 26}" height="24"/></clipPath>'
                 f'<g clip-path="url(#addr)">' + text(px + 13, 29.5, "shop.example", 13, 400, INK)
                 + self.titles(lambda t: text(px + 13 + host, 29.5, t, 13, 400, SEC)) + "</g>")
        o.append(f'<rect x="{px + pw - 44}" y="10" width="34" height="28" fill="url(#addrfade)"/>')
        o += [icon(449, 15, 18, '<path d="M12 6v12M6 12h12"/>'), rect(479, 9, 30, 30, 8, ACCT),
              icon(485, 15, 18, '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M14.5 4v16"/><path d="M17 9h1.5M17 12h1.5"/>', "#30578b"),
              icon(517, 15, 18, '<circle cx="6" cy="12" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="18" cy="12" r="1.3"/>'),
              icon(549, 15, 18, '<path d="M6 18h12"/>'), icon(581, 15, 18, '<path d="M6 6l12 12M18 6 6 18"/>'),
              rect(PX1, 49, 1, H - 49, 0, LINE)]
        return "".join(o)

    def composer(self):
        a, x, y, w = self.a, CARD_X, COMP_Y, CARD_W2
        o = [rect(x, y + 3, w, 152, 24, "#141418", extra=' fill-opacity=".05" filter="url(#soft)"'),
             rect(x, y, w, 152, 24, "#ffffff", LINE2), rect(x + 13, y + 11, 212, 28, 14, "#f2f2f4", LINE),
             icon(x + 23, y + 17.5, 15, '<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M3.5 9h17"/>'),
             self.titles(lambda t: text(x + 44, y + 30.5, fit(t, 13, 152), 13, 400, INK)),
             icon(x + 204, y + 19, 12, '<path d="M6 6l12 12M18 6 6 18"/>', SEC, 2.2)]
        aw = tw(a["auto"], 13) + 44
        ax = x + w - 13 - aw
        o += [rect(ax, y + 11, aw, 28, 14, "#ffffff", LINE2), text(ax + 11, y + 30.5, a["auto"], 13, 400, INK),
              icon(ax + aw - 22, y + 18, 14, '<path d="m6 9 6 6 6-6"/>', "#86868d", 2),
              text(x + 21, y + 71, a["placeholder"], 15, 400, DIM),
              icon(x + 19, y + 113, 20, '<path d="M12 5v14M5 12h14"/>', SEC, 2),
              text(x + 61, y + 127.6, self.s["model"], 13, 400, SEC),
              icon(x + 61 + tw(self.s["model"], 13) + 6, y + 116, 14, '<path d="m6 9 6 6 6-6"/>', DIM, 1.75)]
        bx = x + w - 11 - 36
        o.append(rect(bx, y + 105, 36, 36, 18, INK) + rect(bx + 12.2, y + 117.2, 11.6, 11.6, 2.2, "#ffffff"))
        return "".join(o)

    def step(self, x, cy, words, state):
        if state == "done":
            return (rect(x + 15, cy, 18, 18, 9, "#f2f2f4") + icon(x + 18, cy + 3, 12, CHECK, SEC, 2.4)
                    + text(x + 43, cy + 14, words, 13, 400, MID))
        if state == "waiting":
            return (f'<circle cx="{x + 24}" cy="{cy + 9:.1f}" r="8" fill="{ACCT}" stroke="{ACC}" stroke-width="2"/>'
                    + text(x + 43, cy + 14, words, 13, 600, INK))
        return (f'<g class="spin"><circle cx="{x + 24}" cy="{cy + 9:.1f}" r="8" fill="none" stroke="{ACCT}" '
                f'stroke-width="2"/><path d="M{x + 18.34} {cy + 3.34:.2f}A8 8 0 0 1 {x + 29.66} {cy + 3.34:.2f}" '
                f'fill="none" stroke="{ACC}" stroke-width="2" stroke-linecap="round"/></g>'
                + text(x + 43, cy + 14, words, 13, 600, INK))

    def run_foot(self):
        a, x, w, bot = self.a, CARD_X, CARD_W2, RUN_BOTTOM
        sw_ = 13 + tw(a["stop"], 13, 600) + 9 + 24.6 + 13
        sx = x + w - 15 - sw_
        return "".join([
            text(sx - 21, bot - 22.5, a["take"], 13, 500, SEC, "end"), rect(sx, bot - 43, sw_, 30, 8, "#ffffff", LINE2),
            text(sx + 13, bot - 22.5, a["stop"], 13, 600, MID),
            rect(sx + sw_ - 37.6, bot - 36.5, 24.6, 17, 3.5, "none", LINE2),
            text(sx + sw_ - 33.1, bot - 24, "Esc", 11, 500, DIM)])

    def run_head(self, top, mode):
        x = CARD_X
        return (rect(x + 11, top + 14, 16, 16, 8, ACCT) + rect(x + 15, top + 18, 8, 8, 4, ACC)
                + text(x + 33, top + 27, mode, 13, 600, INK))

    def run_acting(self):
        """The run over the chat's box while Mibo works: its steps, one more at a time."""
        a, m, x, w, bot = self.a, self.m, CARD_X, CARD_W2, RUN_BOTTOM
        steps = a["steps"]
        top = bot - 91.14 - ROW * len(steps)
        rows = []
        # (when the row comes, when its step is done, what it says first while Mibo reads the page)
        plan = [(0, 0, None), (0, STEP3, None), (STEP3, STEP4, None), (STEP4, STEP5, None), (STEP5, STEP6, None),
                (STEP6, STEP7, (a["thinking"], STEP6B)), (STEP7, T, None)]
        for k, (words, (come, done, first)) in enumerate(zip(steps, plan)):
            cy = top + 45.14 + k * ROW
            line = rect(x + 23.5, cy - 11, 1, 8.14, 0, LINE2) if k else ""
            if done <= 0:
                rows.append(line + self.step(x, cy, words, "done"))
                continue
            start = first[1] if first else come
            row = line + g(self.step(x, cy, words, "doing"), m.vis((start, done)))
            if first:
                row += g(self.step(x, cy, first[0], "doing"), m.vis((come, start)))
            if done < T:
                row += g(self.step(x, cy, words, "done"), m.vis((done, T)))
            rows.append(g(row, m.vis((come + .1, T, .25, 0))) if come else row)
        grow = m.move((0, 5 * ROW), *[(t, t + .3, (0, (4 - k) * ROW)) for k, t in
                                      enumerate((STEP3, STEP4, STEP5, STEP6, STEP7))])
        cid = self.nid("c")
        o = [f'<clipPath id="{cid}"><rect x="{x - 2}" y="{top - 2:.1f}" width="{w + 4}" height="{bot - 46 - top + 2:.1f}"/></clipPath>',
             f'<g clip-path="url(#{cid})">' + g(rect(x, top, w, bot - top + 40, 16, "#ffffff", LINE2)
                                                + self.run_head(top, a["acting"]) + "".join(rows), grow) + "</g>",
             f'<path d="M{x} {bot - 46.5} V{bot - 16} a16 16 0 0 0 16 16 H{x + w - 16} a16 16 0 0 0 16 -16 V{bot - 46.5}" '
             f'fill="#ffffff" stroke="{LINE2}"/>', self.run_foot()]
        return "".join(o)

    def run_waiting(self):
        """The run while a question waits in the chat: a few of its steps stay (browse.css .op-waiting)."""
        a, x, w, bot = self.a, CARD_X, CARD_W2, RUN_BOTTOM
        top = bot - 91.14 - ROW * 3
        o = [rect(x, top, w, bot - top, 16, "#ffffff", LINE2), self.run_head(top, a["waiting"])]
        for k, (words, state) in enumerate(((a["steps"][5], "done"), (a["steps"][6], "done"), (a["wait"], "waiting"))):
            cy = top + 45.14 + k * ROW
            o.append((rect(x + 23.5, cy - 11, 1, 8.14, 0, LINE2) if k else "") + self.step(x, cy, words, state))
        return "".join(o) + self.run_foot(), top

    def chat(self):
        s, a, m = self.s, self.a, self.m
        lines = s["request"]
        bw = max(tw(ln, 15) for ln in lines) + 32
        by, bh = 22, 20 + 25.5 * len(lines)
        o = [rect(R - bw, by, bw, bh, 18, "#f0f0f2")]
        o += [text(R - bw + 16, by + 28 + k * 25.5, ln, 15, 400, INK) for k, ln in enumerate(lines)]
        y = by + bh + 14
        o += [face(AV_X, y, 28, "avc"), text(TX, y + 19, "Mibo", 13, 500, SEC),
              text(TX + tw("Mibo", 13, 500) + 8, y + 19, s["time"], 12, 400, DIM),
              icon(TX, y + 30, 15, '<path d="M4.5 4.5l6.4 15.4 2.3-6.7 6.7-2.3z"/>', DIM, 1.75),
              text(TX + 23, y + 42, a["working"], 13, 400, SEC)]
        ex = TX + 23 + tw(a["working"], 13) + 6
        for k, (t0, secs) in enumerate(ELAPSED):
            said = "· " + a["elapsed"](secs)
            t1 = ELAPSED[k + 1][0] if k + 1 < len(ELAPSED) else T
            o.append(g(text(ex, y + 42, said, 13, 400, DIM) + text(ex + tw(said, 13) + 6, y + 42, "shop.example", 13, 400, DIM),
                       m.vis((t0, t1)), t1 == T))
        # The page it works in, as the chat's card of it.
        cy, cw = y + 54, R - TX
        o += [rect(TX, cy, cw, 73, 12, "#ffffff", LINE), text(TX + 13, cy + 23, a["chip"], 12, 400, INK),
              rect(TX + 1, cy + 36, cw - 2, 1, 0, LINE), rect(TX + 13, cy + 45.5, 20, 20, 6, GREEN),
              f'<path transform="translate({TX + 13} {cy + 45.5}) scale(.714)" d="{BAG}" fill="none" stroke="#fff" '
              'stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>',
              self.titles(lambda t: text(TX + 41, cy + 60, fit(t, 13, cw - 41 - 26 - tw("shop.example", 12)), 13, 400, MID)),
              text(R - 13, cy + 60, "shop.example", 12, 400, DIM, "end")]
        # The question, a card with the act named on its button (chatthread.js askCard).
        ay = cy + 73 + 12
        said = wrap(a["question"], 15, cw - 32)
        ah = 14 + 24.75 * len(said) + 14 + 30 + 14
        ask = [rect(TX, ay, cw, ah, 16, "#ffffff", LINE2)]
        ask += [text(TX + 16, ay + 14 + 17.5 + k * 24.75, ln, 15, 400, INK) for k, ln in enumerate(said)]
        byy = ay + ah - 44
        pw_ = tw(a["pay"], 13, 600) + 24
        dw = tw(a["decline"], 13, 600) + 24
        ask += [rect(TX + 16, byy, pw_, 30, 8, INK), text(TX + 16 + pw_ / 2, byy + 20, a["pay"], 13, 600, "#ffffff", "middle"),
                rect(TX + 24 + pw_, byy, dw, 30, 8, "#ffffff", LINE2),
                text(TX + 24 + pw_ + dw / 2, byy + 20, a["decline"], 13, 600, MID, "middle")]
        waiting, wtop = self.run_waiting()
        assert ay + ah + 8 <= wtop, (self.lang, ay + ah, wtop, "the question runs into the run")
        # The working run goes before the question comes: the two are never seen at once.
        asked = m.vis((ASK + .2, T - .25, .3, .25))
        rise = m.move((0, 8), (ASK + .2, ASK + .55, (0, 0)))
        o.append(g(g("".join(ask), rise), asked) + g(waiting, asked))
        o.append(g(self.run_acting(), m.vis((0, ASK, .25, .18)), False))
        o.append(self.composer())
        return "".join(o)

    # -- the picture --
    def build(self):
        s = self.s
        robot, small = figure()
        cards = "".join(self.card_def(k) for k in "ABCDEF")
        body = self.chrome() + self.browser() + self.chat()
        mibo_css(self.m)
        css = "\n  ".join(self.m.css)
        ww, wh = W * SC, H * SC
        mx = RX + RW / 2
        cjk = '"Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", '
        code = {"en": "en", "zh": "zh-CN"}[self.lang]
        return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {CW} {CH}" role="img" lang="{code}" aria-label="{esc(s["alt"])}">
  <title>Mibo</title>
  <defs>
    <linearGradient id="night" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#151b3d"/><stop offset=".5" stop-color="#0c1026"/><stop offset="1" stop-color="#07080f"/>
    </linearGradient>
    <radialGradient id="cool" cx="{mx + 20}" cy="300" r="1000" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#7cc8fb" stop-opacity=".9"/><stop offset=".22" stop-color="#4f9bf0" stop-opacity=".6"/>
      <stop offset=".55" stop-color="#3f6fe0" stop-opacity=".22"/><stop offset="1" stop-color="#3f7be0" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="warm" cx="60" cy="{CH}" r="900" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#ffa070" stop-opacity=".85"/><stop offset=".3" stop-color="#d24a7c" stop-opacity=".42"/>
      <stop offset="1" stop-color="#6a3fd0" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="violet" cx="330" cy="40" r="620" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#6a5cf0" stop-opacity=".45"/><stop offset="1" stop-color="#6a5cf0" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="halo" cx="{mx}" cy="{WY + 10}" r="250" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#bfe6ff" stop-opacity=".3"/><stop offset="1" stop-color="#6cc4f5" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="sheen" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#fff" stop-opacity=".55"/><stop offset=".4" stop-color="#fff" stop-opacity=".12"/>
      <stop offset="1" stop-color="#fff" stop-opacity=".2"/>
    </linearGradient>
    <linearGradient id="addrfade" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{SUNK}" stop-opacity="0"/><stop offset=".7" stop-color="{SUNK}"/></linearGradient>
    <linearGradient id="scan" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="#4f8ef7" stop-opacity="0"/><stop offset=".85" stop-color="#4f8ef7" stop-opacity=".13"/>
      <stop offset=".985" stop-color="#9cc8ff" stop-opacity=".5"/><stop offset="1" stop-color="#4f8ef7" stop-opacity="0"/>
    </linearGradient>
    <filter id="grain" x="0" y="0" width="100%" height="100%">
      <feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="2" seed="7" result="n"/>
      <feColorMatrix in="n" type="matrix" values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  .9 0 0 0 -.38"/>
    </filter>
    <filter id="b70" x="-30%" y="-30%" width="160%" height="170%"><feGaussianBlur stdDeviation="70"/></filter>
    <filter id="b40" x="-30%" y="-30%" width="160%" height="170%"><feGaussianBlur stdDeviation="38"/></filter>
    <filter id="b8" x="-10%" y="-10%" width="120%" height="125%"><feGaussianBlur stdDeviation="9"/></filter>
    <filter id="soft" x="-20%" y="-30%" width="140%" height="180%"><feGaussianBlur stdDeviation="7"/></filter>
    <filter id="curs" x="-80%" y="-60%" width="260%" height="240%"><feDropShadow dx="0" dy="2" stdDeviation="2.2" flood-color="#0b1a3a" flood-opacity=".38"/></filter>
    <filter id="hand" x="-30%" y="-30%" width="160%" height="190%"><feDropShadow dx="0" dy="3" stdDeviation="3" flood-color="#0f172a" flood-opacity=".3"/></filter>
    <clipPath id="card"><rect width="{CW}" height="{CH}" rx="44"/></clipPath>
    <clipPath id="win"><rect width="{W}" height="{H}" rx="14"/></clipPath>
{ARTS}{cards}
    <symbol id="face" viewBox="0 0 400 475">{small}</symbol>
  </defs>
  <style>
  svg {{ font-family: "Segoe UI Variable Text", "Segoe UI", -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, {cjk}sans-serif; }}
  text {{ white-space: pre; }}
  .mibo, .mibo * {{ transform-box: view-box; }}
  .mibo .shadow {{ display: none; }}
  .spin {{ transform-box: fill-box; transform-origin: center; animation: spin .9s linear infinite; }}
  @keyframes spin {{ to {{ transform: rotate(360deg); }} }}
  .caret rect {{ animation: caret 1s step-end infinite; }}
  {css}
  @media (prefers-reduced-motion: reduce) {{ * {{ animation: none !important; }} }}
  </style>
  <g clip-path="url(#card)">
    <rect width="{CW}" height="{CH}" fill="url(#night)"/>
    <rect width="{CW}" height="{CH}" fill="url(#violet)"/>
    <rect width="{CW}" height="{CH}" fill="url(#warm)"/>
    <rect width="{CW}" height="{CH}" fill="url(#cool)"/>
    <g fill="none" stroke="#bfe0ff" stroke-width="1.5">
      <circle cx="{mx}" cy="54" r="150" stroke-opacity=".26"/><circle cx="{mx}" cy="54" r="260" stroke-opacity=".2"/>
      <circle cx="{mx}" cy="54" r="400" stroke-opacity=".15"/><circle cx="{mx}" cy="54" r="580" stroke-opacity=".11"/>
      <circle cx="{mx}" cy="54" r="800" stroke-opacity=".08"/>
    </g>
    <rect width="{CW}" height="{CH}" filter="url(#grain)" opacity=".5"/>
    <rect x="{RX - 100}" y="-80" width="{RW + 200}" height="440" fill="url(#halo)"/>
  </g>
  <rect x=".75" y=".75" width="{CW - 1.5}" height="{CH - 1.5}" rx="43.5" fill="none" stroke="#fff" stroke-opacity=".10" stroke-width="1.5"/>
  <svg class="mibo" x="{RX}" y="{RY:.1f}" width="{RW}" height="{RH:.1f}" viewBox="0 0 400 475" overflow="visible">{robot}</svg>
  <rect x="{WX + 30}" y="{WY + 130}" width="{ww - 60:.0f}" height="{wh - 80:.0f}" rx="40" fill="#3d8bff" fill-opacity=".75" filter="url(#b70)"/>
  <rect x="{WX + 20}" y="{WY + 60}" width="{ww - 40:.0f}" height="{wh - 20:.0f}" rx="30" fill="#02030a" fill-opacity=".62" filter="url(#b40)"/>
  <rect x="{WX + 4}" y="{WY + 12}" width="{ww - 8:.0f}" height="{wh:.0f}" rx="22" fill="#02030a" fill-opacity=".5" filter="url(#b8)"/>
  <g transform="translate({WX} {WY}) scale({SC})"><g clip-path="url(#win)">
{body}
  </g></g>
  <rect x="{WX - .75}" y="{WY - .75}" width="{ww + 1.5:.2f}" height="{wh + 1.5:.2f}" rx="{14 * SC + .75:.2f}" fill="none" stroke="url(#sheen)" stroke-width="1.5"/>
  <svg x="{RX}" y="{RY:.1f}" width="{RW}" height="{RH:.1f}" viewBox="0 0 400 475" overflow="visible"><g filter="url(#hand)">{HANDS}</g></svg>
</svg>
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--only", default="en,zh")
    for lang in parser.parse_args().only.split(","):
        svg = Scene(lang).build()
        path = OUT / f"mibo-{lang}.svg"
        path.write_text(svg, encoding="utf-8", newline="\n")
        print(path.relative_to(ROOT), len(svg.encode("utf-8")), "bytes")


if __name__ == "__main__":
    main()
