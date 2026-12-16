"""The words of a question a step waits on (cardwait.py), as the chat shows it: one or two plain sentences in the
app's own reading of the step (what, where, how much), never the model's text, ending in a question; the step's
facts a fold shows beside them, as data; and for a step asked on a card (cardwait.ALONE) its decisive facts in the
sentence and the two buttons' words, built from the step's facts.

The words come from the gate's own card: the per-language title and lines of commands, files, folders, turning
acting on, settings, scheduled tasks and a forget typed in the chat (shell/words.py, engine/turnon.py, engine/appmap.py,
panels/schedule.py, recall/memory.py), the act of a page (act_of), the
sentence of a window worked by sight (see/words.py), a helper kept (engine/kepthelpers.py), and the locale's "ask" words for programs and MCP servers.
A card is read in the interface's language; one kept by an older version, in Chinese and English alone, in English
and else in Chinese."""
from __future__ import annotations

import re
import unicodedata

from mibo import guards
from mibo.text import i18n
from mibo.text.chatlangs import CODES

# What a fold may show beside the question: the step's own facts as the gate read them. The sentence names a few
# of them too (a page's recipient, button and amount, a window's program, a server's tool, a command's folder),
# clipped short and set into the app's own words; everything longer stays here, as data.
DETAIL = ("lines", "review", "skill", "command", "cwd", "diff", "folder", "program", "window", "target", "text",
          "files", "server", "tool", "args", "raw", "env", "url", "host", "site", "to", "button", "amount", "message",
          "picture", "changed", "hard", "destructive")
# An amount a page shows beside a payment, as the question and the pay button may name it: a number with its
# currency sign (Unicode's Sc category) or ISO 4217 code and nothing else.
_AMOUNT = re.compile(r"(?:(?P<before>\D)\s?|[A-Z]{3}\s?)?\d[\d.,' ]{0,15}(?:\s?(?:(?P<after>\D)|[A-Z]{3}))?")
# CLDR's unit forms of CNY, JPY and KRW, written after the number ("{0}元", "{0}円", "{0}원").
_UNITS = ("元", "円", "원")
# Every language's full stop, which a sentence asked loses before its own.
_STOPS = "".join({i18n.t("steplog.fullStop", code) for code in CODES})
# A command's costly delete by what it takes (shell/panel.py `removes`): its own sentence; else the plain one. What
# the Recycle Bin did not take (shell/panel.py `_past_bin`): Windows' and VS Code's question, with whether undo puts
# it back.
FROM_FILES = {"delete": "binFull", "replace": "replace", "unbinned": "unbinned", "unbinned_kept": "unbinnedKept",
              None: "delete"}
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


def _sentence(what: str, lang: str, where: str = "") -> str:
    """`what` asked: in its place when one is named, ending in a question."""
    if where:
        what = i18n.t("ask.in", lang, what=what, where=where)
    what = what.strip()
    # A question mark in any width (NFKC folds the fullwidth one).
    if unicodedata.normalize("NFKC", what[-1:]) == "?":
        return what
    return _join(lang, what.rstrip(_STOPS) + i18n.t("steplog.fullStop", lang), i18n.t("ask.goOn", lang))


def _said(card: dict, kind: str, lang: str) -> tuple[str, str, dict]:
    """(the language asked in, the sentence, facts the fold shows that the card keeps per language)."""
    if kind in ("command", "folder", "turn_on", "setting", "schedule", "forget", "memory", "helper"):
        code = _code(card, lang)
        own = card[code]
        where = card["where"][code] if kind == "command" else ""
        return code, _sentence(own["title"], code, where), {"lines": own.get("lines") or [],
                                                             "review": own.get("review") or ""}
    if kind == "desk_action" or kind == "see_action":
        named = i18n.words("ask", lang)["deskKinds"].get(card.get("kind")) or str(card.get("kind") or "")
        return lang, i18n.t("ask.desk", lang, program=card.get("program") or card.get("window") or "",
                            kind=named), {}
    if kind in ("see_key", "see_lease", "see_grant"):
        # The window's sentence, written in the task's language by see/words.py.
        return lang, _sentence(card.get("said") or card["text"], lang), {}
    if kind == "mcp_tool":
        return lang, _sentence(i18n.t("ask.mcpTool", lang, tool=card.get("title") or card["tool"]), lang,
                               card["server"]), {}
    if kind == "mcp_start":
        return lang, _sentence(i18n.t("ask.mcpStart", lang, server=card["server"]), lang), {}
    if kind == "mcp_ask":
        return lang, _sentence(i18n.t("ask.mcpLink", lang, server=card["server"]), lang, card.get("host") or ""), {}
    return lang, _sentence(act_of(card, lang), lang, str(card.get("site") or "")), {}


def act_of(card: dict, lang: str) -> str:
    """What a card asks about, as a person says it: the reviewer's reading of the act (like this video), else the gate's
    own words for its kind (Submit “Book an appointment”)."""
    kind = card.get("kind") if card.get("kind") in ACTS else "submit"
    to = " ".join(str(card.get("to") or "").split())[:40]
    button = " ".join(str(card.get("button") or "").split())[:30]
    said = " ".join(str(card.get("does") or "").split()) or i18n.t(
        f"browser.acts.{kind}To" if to else f"browser.acts.{kind}", lang, to=to, button=button)
    # What a payment costs, as the page shows it beside the control, when it reads as an amount.
    amount = amount_of(card)
    return i18n.t("browser.acts.withAmount", lang, act=said, amount=amount) if amount else said


def amount_of(card: dict) -> str:
    """The amount a page shows beside a payment when it reads as one, else ""."""
    amount = " ".join(str(card.get("amount") or "").split())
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
    if risk == "delete" and card.get("count"):
        return i18n.t("ask.acts.deleteCount", lang, count=card["count"])
    return i18n.t(f"ask.acts.{risk}", lang)


def tier(risk: str) -> str:
    """How a step's question shows in the chat: "card" for a very important one (ALONE), else "plain"."""
    return "card" if risk in guards.alone() else "plain"


def question(card: dict, risk: str, lang: str) -> dict:
    """The question for `card` asked as `risk`, in `lang` (the interface's language): {"text", "kind", "tier",
    "detail"}, "act" and "decline" for a card, and "always" (the reply's words) for a connector tool's question that
    offers it."""
    kind = str(card.get("type") or "page")
    code, text, own = _said(card, kind, lang)
    # A window's sentence is the question itself; any other text is what the step types or sends.
    shown = {"said", "text"} if kind in ("see_lease", "see_grant") else {"said"}
    detail = {k: card[k] for k in DETAIL if card.get(k) and k not in shown} | {k: v for k, v in own.items() if v}
    if kind == "page" and tier(risk) != "card":
        # A page's question is its sentence and the page as the person sees it. Of its facts only the words that
        # leave with the press, or the page's own question, are shown, in sight under it; the address, the item a
        # like acts on and why the review asked (said in the column beside the page) are not.
        detail = {k: v for k, v in detail.items() if k == "picture"} | (
            {"quote": card["text"]} if card.get("sends") and card.get("text") else {})
    asked = {"kind": kind, "tier": tier(risk), "detail": detail}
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
            costly = i18n.t(f"ask.costly.{FROM_FILES.get(card.get('removes')) if risk == 'delete' else risk}", code)
        text = _join(code, costly, text)
        asked.update(act=_act(card, risk, code), decline=i18n.t("ask.decline", code))
    elif kind == "mcp_tool" and risk == "act" and card.get("always") is True:
        # The reply only a press gives (cardwait.Asking.answer): the tool by the name its rule is kept under, never
        # the server's title, which could word the button as a narrower allow.
        asked["always"] = i18n.t("always.tool", lang, tool=card["tool"])
    return {"text": text, **asked}
