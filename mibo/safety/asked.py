"""The words of a question a step waits on (cardwait.py), as the chat shows it: one or two plain sentences in the
app's own reading of the step (what, where, how much), never the model's text, asked in one question; the step's
facts beside them as data; and for a card (cardwait.ALONE) the two buttons' words. All of it is built from the gate's
own card, in the interface's language, else English, else Chinese."""
from __future__ import annotations

import re
import unicodedata

from mibo import guards
from mibo.text import i18n, money
from mibo.text.chatlangs import CODES
from mibo.text.pagewords import clip

# What each kind of question shows beside its sentence: the step's own facts as the gate read them, as data, by their names
# on its card. Any other key of a card is its gate's own, whatever it is called, and never reaches the page.
DETAIL = {
    "command": ("lines", "review", "command", "whole", "cwd", "diff"),
    "folder": ("lines", "folder", "folders"),
    "character": ("lines", "picture"),
    **dict.fromkeys(("turn_on", "setting", "schedule", "forget", "helper"), ("lines",)),
    "memory": (),
    "desk_action": ("review", "window", "target", "text", "files", "picture"),
    "see_action": ("review", "window", "target", "text", "picture"),
    "see_key": ("review", "window", "text", "picture"),
    # The text of these is the sentence itself.
    "see_lease": ("target", "picture"),
    "see_grant": ("picture",),
    "mcp_tool": ("review", "tool", "args", "raw", "changed", "hard", "destructive"),
    "mcp_start": ("lines", "command", "cwd", "env"),
    "mcp_ask": ("message", "url"),
    "page": ("review", "text", "picture", "url", "button"),
}
# An amount a page shows beside a payment, as the question and the pay button may name it: a number with its
# currency sign (Unicode's Sc category) or ISO 4217 code and nothing else.
_AMOUNT = re.compile(r"(?:(?P<before>\D)\s?|[A-Z]{3}\s?)?\d[\d.,' ]{0,15}(?:\s?(?:(?P<after>\D)|[A-Z]{3}))?")
# CLDR's unit forms of CNY, JPY and KRW, written after the number ("{0}元", "{0}円", "{0}원").
_UNITS = ("元", "円", "원")
# Every language's full stop, which a sentence asked loses before its own.
_STOPS = "".join({i18n.t("steplog.fullStop", code) for code in CODES})
# A command's costly delete by what it takes (shell/panel.py `removes`): its own sentence; else the plain one. What
# neither the Recycle Bin took nor a copy keeps (shell/panel.py `_past_bin`): Windows' and VS Code's question.
FROM_FILES = {"delete": "binFull", "replace": "replace", "unbinned": "unbinned", None: "delete"}
# The acts a card is about, by the gate's structural kind or the cost the reviewer read: each has its words in the
# locales (browser.acts.<kind>, and browser.acts.<kind>To with whom or what it goes to), for when the reviewer did
# not name the act (act_of). The column's own lines are browser.steps.*.
ACTS = ("outward", "order", "delete", "account", "grant", "bind", "submit", "upload", "download", "dialog", "leave",
        "press")


def _code(card: dict, lang: str) -> str:
    """The language a card is read in, by RFC 4647 lookup as paI18n.pick: the interface's, its language alone, else
    English (a card kept by 0.4.x has Chinese and English alone)."""
    return next(code for code in (lang, lang.split("-")[0], "en", "zh") if code in card)


def _join(lang: str, *parts: str) -> str:
    return i18n.t("steplog.wordJoin", lang).join(p for p in parts if p)


def _asks(text: str) -> bool:
    """Whether `text` ends in a question mark of any width (NFKC folds the fullwidth one)."""
    return unicodedata.normalize("NFKC", text[-1:]) == "?"


def _capital(what: str) -> str:
    """The reviewer's words for an act, and a command's in a language that puts what it is done to first, begin a sentence here."""
    return what[:1].upper() + what[1:]


def _sentence(what: str, lang: str, where: str = "", page: bool = False) -> str:
    """`what` asked, in its place when one is named (on a site for a `page`): one question, in the language's own form."""
    if where:
        what = i18n.t(f"ask.{'onSite' if page else 'in'}", lang, what=what, where=where)
    what = what.strip()
    return what if _asks(what) else i18n.t("ask.asks", lang, what=what.rstrip(_STOPS))


def _said(card: dict, kind: str, lang: str) -> tuple[str, str, dict]:
    """(the language asked in, the sentence, facts the fold shows that the card keeps per language)."""
    if kind in ("command", "folder", "turn_on", "setting", "schedule", "forget", "memory", "helper", "character"):
        code = _code(card, lang)
        own = card[code]
        where = card["where"][code] if kind == "command" else ""
        return code, _sentence(_capital(own["title"]), code, where), {"lines": own.get("lines") or [],
                                                                       "review": own.get("review") or "",
                                                                       "about": own.get("about") or ""}
    if kind == "desk_action" or kind == "see_action":
        named = i18n.words("ask", lang)["deskKinds"].get(card.get("kind")) or str(card.get("kind") or "")
        return lang, i18n.t("ask.desk", lang, program=card.get("program") or card.get("window") or "",
                            kind=named), {}
    if kind in ("see_key", "see_lease", "see_grant"):
        # The window's own question, written in the task's language by see/words.py.
        return lang, card.get("said") or card["text"], {}
    if kind == "mcp_tool":
        return lang, _sentence(i18n.t("ask.mcpTool", lang, tool=card.get("title") or card["tool"]), lang,
                               card["server"]), {}
    if kind == "mcp_start":
        return lang, _sentence(i18n.t("ask.mcpStart", lang, server=card["server"]), lang), {}
    if kind == "mcp_ask":
        return lang, _sentence(i18n.t("ask.mcpLink", lang, server=card["server"], host=card.get("host") or ""), lang), {}
    return lang, _sentence(_capital(act_of(card, lang)), lang, str(card.get("site") or ""), page=True), {}


def act_of(card: dict, lang: str) -> str:
    """What a card asks about, as a person says it: the reviewer's reading of the act (like this video), else the gate's
    own words for its kind (Submit “Book an appointment”)."""
    kind = card.get("kind") if card.get("kind") in ACTS else "submit"
    to = clip(" ".join(str(card.get("to") or "").split()), 80)
    button = clip(" ".join(str(card.get("button") or "").split()), 60)
    # What the page saves by itself has no button to name, and its "to" is the fields it takes, nobody it goes to.
    itself = card.get("itself")
    own = "saves" if itself and kind == "press" else f"{kind}To" if to and (kind == "submit" or not itself) else kind
    said = " ".join(str(card.get("does") or "").split()) or i18n.t(f"browser.acts.{own}", lang, to=to, button=button)
    # What a payment costs, as the page shows it beside the control, when it reads as an amount.
    amount = amount_of(card)
    return i18n.t("browser.acts.withAmount", lang, act=said, amount=amount) if amount else said


def amount_of(card: dict) -> str:
    """The amount a page shows beside a payment when it reads as one, else ""."""
    amount = " ".join(str(card.get("amount") or "").split())
    if money.SUM.fullmatch(amount):
        return amount
    found = _AMOUNT.fullmatch(amount)
    if not found:
        return ""
    before, after = found["before"], found["after"]
    sign = before is None or unicodedata.category(before) == "Sc"
    unit = after is None or unicodedata.category(after) == "Sc" or after in _UNITS
    return amount if sign and unit else ""


def _act(card: dict, risk: str, lang: str) -> str:
    """The yes button's words for a costly step, named by what it does."""
    if risk == "order" and amount_of(card):
        return i18n.t("ask.acts.orderAmount", lang, amount=amount_of(card))
    if risk == "delete" and card.get("removes") == "replace":
        return i18n.t("ask.acts.replace", lang)
    if card.get("later"):
        # A change to the system, as the other set asks about it.
        return i18n.t("ask.acts.system", lang)
    if risk == "delete" and card.get("count"):
        return i18n.t("ask.acts.deleteCount", lang, count=card["count"])
    return i18n.t(f"ask.acts.{risk}", lang)


def tier(risk: str) -> str:
    """How a step's question shows in the chat: "card" for a very important one (ALONE), else "plain"."""
    return "card" if risk in guards.alone() else "plain"


def question(card: dict, risk: str, lang: str) -> dict:
    """The question for `card` asked as `risk`, in `lang` (the interface's language): {"text", "kind", "tier",
    "detail"}, for a card "act" and "decline", its "risk", what it costs, or what a scheduled task is, as `text` begins with it
    ("cost"), for a task that acts "once", and "always" (the reply's words) for a connector tool's or a page's question that
    offers it."""
    kind = str(card.get("type") or "page")
    code, text, own = _said(card, kind, lang)
    # What a scheduled task is, over its question: when it runs and what for, and on a line of its own what its runs do
    # unasked (panels/schedule.py).
    if about := own.pop("about", ""):
        text = f"{about}\n{text}"
    # What a page saves by itself has no button to name.
    detail = {k: card[k] for k in DETAIL[kind] if card.get(k) and not (k == "button" and card.get("itself"))} | {
        k: v for k, v in own.items() if v}
    if kind == "page" and tier(risk) != "card":
        # A page's question is its sentence and the page as the person sees it. Of its facts only the words that leave with
        # the press, or the page's own question, and why the review asked are shown, in sight under it; the address and the
        # item a like acts on are not.
        detail = {k: v for k, v in detail.items() if k in ("picture", "review")} | (
            {"quote": card["text"]} if card.get("sends") and card.get("text") else {})
    elif "window" in DETAIL[kind] and "text" in detail and "files" not in detail:
        # What is typed or sent in a window stands in sight too; beside files it is their new name.
        detail["quote"] = detail.pop("text")
    asked = {"kind": kind, "tier": tier(risk), "detail": detail, **({"cost": about} if about else {})}
    if asked["tier"] == "card":
        # The decisive facts in the sentence itself: what it cannot give back, before the question. A command's
        # delete is costly when the Recycle Bin cannot hold it, and its overwrite when no checkpoint keeps the file.
        # A delete of a critical place says how many files it takes and that the bin gives them back, as VS Code's
        # delete question says "You can restore these files from the Recycle Bin." (fileActions.ts).
        removing = card.get("removing") or {}
        if risk == "critical":
            costly = i18n.t("ask.costly.criticalUnknown" if removing.get("unknown") else "ask.costly.critical", code,
                            count=int(removing.get("files") or 0))
        else:
            costly = about or i18n.t(f"ask.costly.{FROM_FILES.get(card.get('removes')) if risk == 'delete' else 'later' if card.get('later') else risk}", code)
        if not about:
            text = _join(code, costly, text)
        asked.update(risk=risk, cost=costly, act=_act(card, risk, code), decline=i18n.t("ask.decline", code),
                     # A task that acts, tried with them there first (cardwait.OTHERS).
                     **({"once": i18n.t("schedulechat.once", code)} if card.get("once") else {}))
    elif kind in ("mcp_tool", "page") and risk == "act" and card.get("always") is True:
        # The reply only a press gives (cardwait.Asking.answer): the tool by the name its rule is kept under, never
        # the server's title, which could word the button as a narrower allow; a page's by its site.
        asked["always"] = (i18n.t("always.site", lang, site=card["site"]) if kind == "page"
                           else i18n.t("always.tool", lang, tool=card["tool"]))
    return {"text": text, **asked}
