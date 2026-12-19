"""The connectors' words come from the locales in the interface's language: a card's notification in every language,
the start question's line on what the program can reach, a host named as the browser will reach it (an
internationalized one in both its forms; an address the browser would read another way is declined), the page the
browser shows after a server's sign-in with its own `<html lang>`, and the button an unanswered question names to
the model as the page shows it."""
from __future__ import annotations

import html
from pathlib import Path
from types import SimpleNamespace

import pytest

from mibo.connectors import mcp_hub
from mibo.engine import mcp_offer
from mibo.panels import tools
from mibo.text import i18n
from mibo.text.chatlangs import CODES


def _hub(tmp_path: Path, lang: str) -> mcp_hub.Hub:
    return mcp_hub.Hub(SimpleNamespace(home=tmp_path, config=lambda: {"UI_LANG": lang}))


async def test_a_cards_notification_is_said_in_every_interface_language(tmp_path):
    hub = _hub(tmp_path, "en")
    said: list = []

    async def ask(card, conversation, what, **kwargs):
        said.append(what)
        return "no"
    hub.cards.ask = ask
    await hub.ask({"type": "mcp_tool", "server": "notes", "tool": "add_note", "title": ""}, "c1")
    await hub.ask({"type": "mcp_ask", "server": "notes", "mode": "form"}, "c1")
    assert [set(what) for what in said] == [set(CODES)] * 2
    assert said[0]["ja"] == i18n.t("ask.mcpTool", "ja", tool="add_note")
    assert said[1]["de"] == i18n.t("toolcard.askTitle", "de", server="notes")


@pytest.mark.parametrize("lang", ["fr", "ko"])
def test_the_start_question_says_the_program_runs_with_the_persons_own_permissions(tmp_path, lang):
    runner = mcp_hub.Runner("notes", {"command": "python", "args": ["notes_server.py"]})
    card = _hub(tmp_path, lang)._start_card(runner)
    assert card["lines"] == [i18n.t("connectors.startReach", lang)]


def test_an_internationalized_host_is_named_in_both_forms_and_a_broken_one_not_at_all():
    shown = b"xn--bcher-kva.example".decode("idna")
    assert mcp_hub._host_shown("books.example", "en") == "books.example"
    for host in ("xn--bcher-kva.example", shown):
        assert mcp_hub._host_shown(host, "en") == i18n.t("connectors.hostForms", "en", ascii="xn--bcher-kva.example",
                                                         unicode=shown)
    assert mcp_hub._host_shown("xn--zz.example", "en") is None


@pytest.mark.parametrize(("host", "sent", "displayed"), [
    # Final sigma and sharp s: UTS #46 non-transitional keeps them, as browsers do (IDNA 2003 maps them away).
    ("ας.com", "xn--mxa8a.com", "ας.com"),
    ("faß.de", "xn--fa-hia.de", "faß.de"),
    ("xn--fa-hia.de", "xn--fa-hia.de", "faß.de"),
    # Percent-encoded, as the browser decodes it first: a Cyrillic letter that reads as a Latin one.
    ("%d0%b0pple.com", "xn--pple-43d.com", "аpple.com"),
    # An ASCII host stays as written, an underscore or a leading hyphen as a browser takes them.
    ("my_host.example", "my_host.example", "my_host.example"),
    ("-books.example", "-books.example", "-books.example"),
])
def test_a_host_is_named_as_the_browser_will_reach_it(host, sent, displayed):
    named = mcp_hub._host_shown(host, "en")
    assert named == (sent if sent == displayed else
                     i18n.t("connectors.hostForms", "en", ascii=sent, unicode=displayed))


async def test_an_address_a_browser_reads_another_way_than_this_app_is_declined_unseen(tmp_path):
    hub = _hub(tmp_path, "en")
    runner = mcp_hub.Runner("notes", {"url": "https://notes.example/mcp"})
    runner.calling = {"conversation": "c1", "name": "sign_in", "tool": "sign_in"}
    asked: list = []

    async def ask(card, conversation, risk="act"):
        asked.append(card)
        return "no"
    hub.ask = ask
    # A browser reads "\" as "/" in an https address, so it opens sign.example where urllib reads other.example.
    url = "https://sign.example\\@other.example/start"
    assert await hub._elicit(runner, {"mode": "url", "url": url}) == {"action": "decline"}
    assert asked == []


@pytest.mark.parametrize("lang", CODES)
def test_the_page_after_a_servers_sign_in_speaks_the_language_it_was_started_in(lang):
    done, refused = tools.return_page(lang, ""), tools.return_page(lang, "denied")
    assert f'<html lang="{"zh-CN" if lang == "zh" else lang}">' in done
    assert f"<h1>{html.escape(i18n.t('connectors.signin.title_ok', lang))}</h1>" in done
    assert html.escape(i18n.t("connectors.signin.denied", lang)) in refused
    # A way to end that has no words of its own is said as a failure.
    assert html.escape(i18n.t("connectors.signin.failed", lang)) in tools.return_page(lang, "registration")


@pytest.mark.parametrize("lang", ["ja", "de"])
def test_an_unanswered_question_names_the_button_under_the_reply_as_the_page_shows_it(monkeypatch, lang):
    monkeypatch.setenv("UI_LANG", lang)
    said = mcp_offer._said({"status": "unanswered"}, "notes", "add_note")
    assert said.startswith("Error:") and f"that {i18n.t('activity.goOn', lang)} under this reply" in said

