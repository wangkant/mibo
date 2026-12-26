"""Find colloquial Chinese in the app's interface text: python tools/copy_check.py

The app's own text is written, plain Chinese, the way a mainstream product
writes: no spoken verbs or particles, no "I will ask you first", "what was done" or "finished it", and
the app does not speak as "I". This lists every string of the Chinese catalog
(locales/zh.json) and every Chinese string in the modules that hold text a
person sees which carries one of the spoken forms below, so it can be
rewritten. What the character itself says (its persona, its prompts, its lines)
and what the person says (suggested messages) is not interface text: in the
catalog it sits under VOICE_KEYS, in a module it is marked with `copy: voice`
in a comment on it or on the line above, and it is not read here.

It also lists retired shorthand: the plain-word coinages the interface once used where the industry has an
established term (guardrail levels, auto-review, approval statuses, untrusted external content, command sandbox,
background browsing...). RETIRED_EN is read over the English catalog, RETIRED_ZH over the Chinese catalog and its
module labels, and RETIRED_LOCALE over the other catalogs; EXEMPT names keys whose wording is right in its own sense.

And it lists officialese (OFFICIAL, over the Chinese catalog): the words of a notice on a wall, which nobody says
aloud. The words' rules: a verb and a thing; what the person gets; a question asks and its button repeats the verb.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "mibo"
# Where interface text lives; prompts and persona files are the character's voice.
PLACES = ("static/welcome", "panels", "web", "desk", "shell", "see", "skills", "safety/review.py", "app/pastbrowser.py",
          "window/__init__.py", "window/fullscreen.py", "window/native.py", "window/pet.py", "window/petmenu.py",
          "window/petmoves.py", "window/winforms.py", "model/endpoints.py", "model/abilities.py", "model/spend.py",
          "snip.py", "safety/cmdwords.py", "safety/opcarry.py", "feed/reactions.py")
# Not interface text: marks, and the modules whose Chinese is words for the model or patterns that match what a
# person types. The built-in skills' titles are in the catalog; the sites' own names are in web/platforms.py.
# panels/page.py and panels/rules.py were outside the scan before they joined panels/.
SKIP = ("providermarks.js", "desk/tool.py", "shell/tool.py", "skills/tool.py", "web/platforms.py", "panels/page.py",
        "panels/rules.py")
SPOKEN = (
    # Particles, and verbs of speech rather than of writing.
    r"[吧啦呀哦嘛呗]", r"呢[。？！”\"]", r"一下", r"看看|试试|瞧瞧|问问", r"看一眼|看不出|看不懂|读不懂", r"做了什么|干了什么|干什么|干嘛",
    r"[搞弄]", r"啥|咋", r"没找到|找不到", r"打不开|连不上|用不了|看不清|看不明白|看不见", r"没法", r"没有?做成|做完了?|做好了",
    r"记下|停下|留着|改回来|找回|忘掉", r"接着[做来]|再试", r"好了", r"照样|压根|反正", r"过一会儿|一会儿|这会儿",
    r"东西", r"不碰|碰到", r"亲口", r"(?<![识区类告级特性分个差辨])别[^人的名处墅]", r"要不要|行不行|好不好|有没有|都行", r"没问题", r"够多|很多|太[多大]",
    r"就(?:停|行|好)", r"不算", r"少看|想看|看过|看的(?:网页|内容)", r"画出来|说法|原样|自己挑|你自己", r"[说聊]点什么|回消息|刚回来",
    r"没有回应|不通", r"没有?人回答|没人", r"没有(?:做|成功|同意|允许|打开|等到)", r"还没有?", r"一小段|一两[条个]", r"来了几",
    r"口味",
    # The app speaking as a person to a person.
    r"(?<!访)问你", r"替你|帮你", r"等你", r"不用问|不用管", r"交给你|交还给你", r"我来|我[能在]", r"想在|想让", r"你在用|在用这个",
    r"它[会们]|给它|等它", r"点下面|下面的按钮|点这里", r"怎么对待",
    # Spoken pointing words where a written form exists.
    r"这台电脑", r"这(?:张|条|项|一栏)", r"这个(?:网站|程序|文件夹|网页|窗口)", r"(?:聊天|文件夹|浏览器|记事本|记录|设置|程序)里", r"这里|那里",
    r"收回", r"(?<![更修])改(?:名|账号|设置)", r"停在了|运行了|做了一次", r"做事|要做的事",
    # The product's name, and no Latin word glued to Chinese.
    r"觅波|覓波", r"(?:Mibo|OpenRouter|DeepSeek|Windows|PowerShell)[一-鿿]|[一-鿿](?:Mibo|OpenRouter|DeepSeek|Windows|PowerShell)",
)
OFFICIAL = (
    r"(?<!应)该", r"均(?!匀)", r"(?<!所)需(?!要|求)", r"进行(?!中)", r"相关|对应", r"以便", r"是否[^。]*？|^是否",
    r"将(?=[在于被会自再停暂继随])", r"予以|不予|亦|及其(?!他)|若(?!干)", r"抱歉|对不起", r"您|(?<!当前)用户(?!名)",
)
CATALOG = ROOT / "locales" / "zh.json"
# Catalog keys the character or the person says, and the namespaces of the command line, which is not interface text here.
VOICE_KEYS = ("activity.goOnSaid", "chat.ideas", "chat.ideasPlain", "petbox.asks")
NOT_PAGES = ("cli", "start", "tray", "petshot", "catalog")
# Officialese stays in the terms of a model's licence, and in what goes away with the in-app browser.
OFFICIAL_KEEPS = ("licences.vrm.", "browse.", "browser.", "sites.", "signin.col.", "lines.webWhy.", "setup_about.waiting.",
                  "setup_privacy.clear", "review.said.page_words", "review.said.frame", "review.said.read_pace",
                  "review.said.leave", "review.said.dialog", "review.said.copy")
# Retired shorthand: coined plain words where an established term exists (auto-review, Awaiting approval, block list,
# command sandbox, subagent, recommendation, background browsing, model provider, API key...).
RETIRED_EN = (
    # security
    r"\blean set\b", r"\bfull set\b", r"\bin both sets\b", r"\bFull for every model\b", r"^By model$",
    r"\b(list of )?strong models\b", r"\bsafety review model\b", r"\breview model\b(?<!auto-review model)",
    r"\b(outside|only) material\b", r"\b(is|are) material\b",
    r"\b[Tt]he review\b", r"\b[Tt]he reviewer\b", r"\bReview (asks you|turned it down|unavailable)\b",
    r"\b[Pp]assed by (the )?review\b", r"\b[Tt]urned (it )?down\b",
    r"\bso it asks( you| again)?\b", r"\bNeeds you\b", r"\bNeeds your OK\b", r"\byour yes\b",
    r"\bWaiting for you\b(?! to take over)", r"\bYou said no\b", r"\bsaid no\b", r"\bNobody answered\b",
    r"\bNo answer came\b",
    r"\bstanding (rule|limit)s?\b", r"\bSteps that need not ask\b", r"^Your words$", r"\byour own words\b",
    r"\bnever list\b", r"\bWindows limits\b", r"\bstronger limits\b", r"\bplaces closed to commands\b",
    r"\bweb mark\b", r"\b[Ss]afety check\b",
    r"\bfor good\b", r"\bhand(s|ing)? over\b", r"\bprivate details\b", r"\bcostly\b",
    r"\bsomething code could not sort\b", r"\bhides what it (really )?does\b",
    r"\bcannot be (read|seen|told) first\b", r"\bcould not be read first\b", r"\breviewed in advance\b",
    r"^How it works$", r"^How it acts in pages$",
    # product
    r"\b[Hh]elpers?\b", r"\bfinds\b|\b(?:a|new|recent|bring a) find\b",
    r"\b[Ww]alks?\b|\b[Gg]o(?:es|ing)? out\b|\blooked into\b",
    r"\bpictures?\b(?<!Pictures)", r"\bmodel service\b|\bservice(?:'s)? (?:address|key)\b",
    r"\b(?:saved|model) key\b", r"\bbackup model\b", r"\bmodel for quick decisions\b",
    r"\bthis computer\b|\bthe computer Mibo runs on\b", r"\bold copy\b|\banother copy\b",
    r"\bmarket\b", r"\bchosen connectors?\b", r"\bput away\b",
    r"\bover to you\b|\bhanded to you\b|\bI'll take over\b", r"\bI'll\b|\bI'm\b|\bmy own\b|\bI go by\b",
    r"\bThat did not work\b|\bTry once more\b|\bDid not work\b", r"(?:^|\. )Empty:", r"\b(?:un)?tick(?:ed)?\b",
    r"\bright-click menu\b", r"\bby picture\b|\bby sight\b|\bby looking\b|\bworked by its picture\b",
    r"\bthe pet\b|\bdesktop figure\b", r"\blicence(s)?\b|\bcancelled\b|\borganis|\bcatalogue\b",
    r"\bremarks of its own\b|\bmemory work\b|\bspeaks up on its own\b", r"\b(?:call |the |Activity )record\b",
    r"\bwhat the model can do\b", r"\bsystem setup\b|\bbasic setup\b", r"\blonger than (?:this|the) model can read\b",
    r"\bMade\b|\bMake it\b|\bNot made\b", r"\bservice address\b|\baddress of a repository\b",
    r"\bscratch folder\b", r"\bits maker marks\b|\btheir maker marks\b",
)
RETIRED_ZH = (
    r"精简护栏", r"完整护栏", r"强模型名单", r"按模型决定", r"安全审查模型",
    r"素材", r"仅作为资料", r"外部素材",
    r"(?<![动])审查", r"审核判断",
    r"免确认规则", r"限制规则", r"原话",
    r"禁止清单", r"阻止名单", r"Windows 限制", r"增强限制", r"对命令关闭的位置", r"重新开放",
    r"安全检查", r"关键操作", r"未能归类", r"无法撤销的本机更改", r"无法预先审查",
    r"隐藏了?真实用途", r"隐藏或编码", r"代您", r"这台电脑|此电脑|电脑上",
    r"无人响应", r"确认超时",
    r"外出|带回|出门", r"看图操作|按画面|看图", r"模型服务(?!商)|服务地址", r"模型密钥",
    r"无痕对话", r"信息区", r"留存|(?<![视作])为你", r"图片识别", r"系统设定|基本设定", r"右键菜单",
    r"主动发言", r"快速判断模型", r"(?<!保存)副本", r"已忘记", r"临时区",
)
# The other catalogs: the literal metaphors their translations carried. Stale until each is translated.
RETIRED_LOCALE = {
    "zh-TW": r"外出|看圖|無痕對話|精簡護欄|完整護欄|強模型|這台電腦|此電腦|(?<![動])審查|帶回|原話|素材|禁止清單|安全檢查",
    "de": r"Streifzüge|Helfer|Weglegen|Per Bild|schlank|Prüfmodell",
    "es": r"Paseos|Ayudante|mediante imagen|conjunto reducido",
    "fr": r"Balades|Ranger|par l['’]image|jeu allégé",
    "pt-BR": r"Passeios|pela imagem|conjunto reduzido|modelos fortes",
    "ru": r"Прогулки|Помощник|по изображению|сокращённый набор|сильных моделей",
    "ja": r"外出|しまう|画像で操作|簡易セット|高性能モデル",
    "ko": r"외출|넣어 두기|화면 이미지로|간소 세트|고성능 모델",
}
# Wording that is correct in its own sense.
EXEMPT = {
    "setup_privacy.modeTexts.auto": "其余先审查 stands under the name 自动审查",
    "setup_skills.subs.code": "编码与审查 is code review",
    "setup_skills.viewOnly": "View only is the skill verdict",
    "setup_programs.tiers.view": "View only is the per-program tier",
}
# Keys the character or the person says besides VOICE_KEYS.
RETIRED_VOICE = ("schedulechat.askText", "app.now.")
CJK = re.compile(r"[一-鿿]")
VOICE = "copy: voice"
RULES = [re.compile(p) for p in SPOKEN]
OFFICIALESE = [re.compile(p) for p in OFFICIAL]
RETIRED = {"en": [re.compile(p) for p in RETIRED_EN], "zh": [re.compile(p) for p in RETIRED_ZH],
           **{code: [re.compile(p)] for code, p in RETIRED_LOCALE.items()}}
QUOTES = "\"'`"


def files():
    for place in PLACES:
        path = ROOT / place
        found = [path] if path.is_file() else sorted(path.rglob("*")) if path.is_dir() else []
        for f in found:
            rel = f.relative_to(ROOT).as_posix()
            if f.suffix in (".js", ".py") and not any(s in rel for s in SKIP):
                yield f, rel


def strings(text: str):
    """(line number, literal) for each quoted literal with Chinese in it. One pass over the text, character by
    character: no pattern that can back up. A quote opens a literal; a backslash takes the next character with it;
    a single or double quote ends at its line's end at the latest, a backtick may run over lines."""
    lines = text.splitlines()
    line, i, n = 1, 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "\n":
            line += 1
        elif text.startswith(('"""', "'''"), i):
            # A Python docstring or a long text for the model: not a label on a page.
            end = text.find(text[i:i + 3], i + 3)
            end = n if end < 0 else end + 2
            line += text.count("\n", i, end)
            i = end
        elif ch in QUOTES:
            start_line, j, out = line, i + 1, []
            while j < n and text[j] != ch and (ch == "`" or text[j] != "\n"):
                if text[j] == "\\" and j + 1 < n:
                    out.append(text[j:j + 2])
                    j += 1
                else:
                    out.append(text[j])
                if text[j] == "\n":
                    line += 1
                j += 1
            literal = "".join(out)
            here = lines[start_line - 1] if start_line <= len(lines) else ""
            above = lines[start_line - 2] if start_line > 1 else ""
            comment = here.lstrip().startswith(("#", "//", "*", "/*"))
            if CJK.search(literal) and not comment and VOICE not in here and VOICE not in above:
                yield start_line, literal
            # An unclosed quote (an apostrophe in a comment) stops at the line's end: leave that newline to be counted.
            i = j - 1 if j < n and text[j] == chr(10) and ch != "`" else j
        i += 1


def catalog(tree, key=""):
    """(key, text) for each string of the catalog; a list's items share its key."""
    if isinstance(tree, dict):
        for name, value in tree.items():
            yield from catalog(value, f"{key}.{name}" if key else name)
    elif isinstance(tree, list):
        for value in tree:
            yield from catalog(value, key)
    elif isinstance(tree, str):
        yield key, tree


def interface(key: str) -> bool:
    """Whether a catalog key is interface text: not a voice line, not the command line's."""
    return key.split(".")[0] not in NOT_PAGES and not key.startswith(VOICE_KEYS)


def retired(code: str) -> list[tuple[str, list[str], str]]:
    """(key, retired words, text) for each interface string of locales/<code>.json that holds retired shorthand."""
    tree = json.loads((ROOT / "locales" / f"{code}.json").read_text(encoding="utf-8"))
    out = []
    for key, text in catalog(tree):
        if not interface(key) or key in EXEMPT or key.startswith(RETIRED_VOICE):
            continue
        found = [m.group(0) for rule in RETIRED[code] for m in [rule.search(text)] if m]
        if found:
            out.append((key, found, text))
    return out


def officialese() -> list[tuple[str, list[str], str]]:
    """(key, words, text) for each interface string of locales/zh.json that reads like a notice on a wall."""
    out = []
    for key, text in catalog(json.loads(CATALOG.read_text(encoding="utf-8"))):
        found = [m.group(0) for rule in OFFICIALESE for m in [rule.search(text)] if m]
        if found and interface(key) and not key.startswith(OFFICIAL_KEEPS):
            out.append((key, found, text))
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    hits = 0
    for key, text in catalog(json.loads(CATALOG.read_text(encoding="utf-8"))):
        if not interface(key):
            continue
        found = [m.group(0) for rule in RULES for m in [rule.search(text)] if m]
        if found:
            hits += 1
            print(f"locales/zh.json:{key}: [{' '.join(found)}] {' '.join(text.split())[:110]}")
    for f, rel in files():
        for number, literal in strings(f.read_text(encoding="utf-8", errors="replace")):
            found = [m.group(0) for rule in RULES + RETIRED["zh"] for m in [rule.search(literal)] if m]
            if found:
                hits += 1
                print(f"{rel}:{number}: [{' '.join(found)}] {' '.join(literal.split())[:110]}")
    for code in RETIRED:
        for key, found, text in retired(code):
            hits += 1
            print(f"locales/{code}.json:{key}: retired [{' '.join(found)}] {' '.join(text.split())[:110]}")
    for key, found, text in officialese():
        hits += 1
        print(f"locales/zh.json:{key}: officialese [{' '.join(found)}] {' '.join(text.split())[:110]}")
    print(f"\n{hits} strings to rewrite")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
