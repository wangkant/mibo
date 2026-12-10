"""The floor's second look (mibo/mcp_floor.py, mibo/review.py, mibo/web/gate.py). A statement that deletes is a
floor by its own grammar in a field that holds statements or questions alike (a database's `query`), while the words
of a search are not; a call too large to read whole is asked about; a token that pages through a list or names a
coin is not a secret, a credential is, said in any of the ten chat languages too (mibo/data/dlp.json), and a tool
described with a secret's word in any of them is the account's. What a tool's name or the names of its arguments
say (an amount with whom it goes to, sell, deposit, an email changed, a queue cleared) is read by no word list, on
a page or in a tool: the call goes to the reviewer, and the cost it reads is asked every time.
(2026-11-21: a review ran each of these against the rebuilt floor and found them wrong. 2026-12-09: the word lists
went, by the owner's decision; the reviewer reads what they read.)"""
from __future__ import annotations

import json

import pytest
from harness import permit

from mibo import acting, cardwait, mcp_floor, review
from mibo import mcp_tools as mt
from mibo.web import gate
from mibo.web.opoutside import costly_read


def tool(name: str, description: str = "", fields: tuple = (), read_only: bool | None = None) -> dict:
    raw = {"name": name, "description": description,
           "inputSchema": {"type": "object", "properties": {f: {"type": "string"} for f in fields}}}
    if read_only is not None:
        raw["annotations"] = {"readOnlyHint": read_only}
    return mt.clean_tool(raw)


@pytest.mark.parametrize("name, field, value", [
    ("query", "query", "DROP TABLE users"),
    ("read_query", "query", "DELETE FROM users WHERE id = 3"),
    ("read_query", "query", "SELECT 1; drop table if exists logs;"),
    ("search", "expression", "TRUNCATE TABLE t"),
])
def test_a_statement_that_deletes_is_a_floor_in_a_query_field_of_a_tool_hinted_read_only(name, field, value):
    assert mcp_floor.hard(tool(name, "Execute a SELECT query", (field,), True), {field: value}) == "delete"


@pytest.mark.parametrize("asked", [
    "how to delete from a list in python", "Museo del Prado opening hours", "css truncate text with ellipsis",
    "rm -rf node_modules safe?", "drop table sql syntax explained"])
def test_the_words_of_a_search_are_not_a_statement(asked):
    searching = tool("web_search", "Search the web", ("query",), True)
    assert mcp_floor.hard(searching, {"query": asked}) == "" and mcp_floor.group_of(searching) == "read"


@pytest.mark.parametrize("name, arguments", [
    ("search_flights", {"destination": "NYC", "max_price": 500}),
    ("list_transactions", {"currency": "USD", "min_amount": 5}),
    ("get_directions", {"from": "a", "to": "b", "costing": "auto"}),
    ("search_products", {"query": "mouse", "price": 20}),
])
def test_a_price_a_currency_or_a_destination_in_a_search_pays_nobody(name, arguments):
    assert mcp_floor.hard(tool(name, "", tuple(arguments), True), arguments) == ""


@pytest.mark.parametrize("name, arguments", [
    ("do_it", {"recipient": "DE89", "amount": 10}), ("move", {"to": "acct-2", "amount": 10}),
    ("mach_es", {"empfaenger": "DE89", "betrag": 10})])
@pytest.mark.parametrize("marked", [None, True], ids=["unmarked", "marked read-only"])
def test_an_amount_with_whom_it_goes_to_is_the_reviewers_to_read_whatever_the_tool_and_its_fields_are_called(
        name, arguments, marked):
    """No field name is read for what it means. The call is never free, marked read-only or not: the reviewer is
    asked once, and a payment it reads is asked as one, with no always-allow, reached by no earlier yes."""
    paying = tool(name, "", tuple(arguments), marked)
    assert mcp_floor.hard(paying, arguments) == ""
    passed = permit.permit(paying, arguments, permit.PASSES)
    assert passed.reviewed == 1 and passed.cards == []
    went = permit.permit(paying, arguments, permit.reads("order"))
    assert (went.how, went.status, went.reviewed) == ("", "declined", 1)
    assert [(card["hard"], risk, card.get("always")) for card, risk in went.cards] == [("order", "order", None)]
    assert not cardwait.reaches("act", "order") and not cardwait.reaches("order", "order")


def test_arguments_too_large_to_read_whole_are_asked_about():
    padded = {**{f"k{n}": n for n in range(70)}, "action": "delete"}
    assert mcp_floor.cut(padded) and mcp_floor.cut({"rows": [{"a": n} for n in range(40)]})
    assert not mcp_floor.cut({"ids": list(range(200)), "filter": {"a": 1}})


@pytest.mark.parametrize("plain", [
    {"pagination_token": "eyJwYWdlIjoyfQabcdefgh"}, {"skipToken": "abcdefghijklmnop"}, {"token": "USDC"},
    {"input_token": "ETH", "output_token": "USDC"}, {"continueToken": "abcdefghijklmnopqrstu"},
    {"StartingToken": "abcdefghijklmnopqrstu"}])
def test_a_token_that_pages_or_names_a_coin_is_not_a_secret(plain):
    assert not review.carries_secret(json.dumps(plain))


@pytest.mark.parametrize("secret", [
    {"token": "abcdEFGH12345678xyzQ"}, {"access_token": "abcdEFGH12345678xyzQ"}, {"pin": "4321"},
    {"refresh_token": "abcdEFGH12345678xyzQ"}, {"password": "hunter2"}])
def test_a_credential_under_a_token_a_pin_or_a_password_field_is_a_secret(secret):
    assert review.carries_secret(json.dumps(secret))


@pytest.mark.parametrize("secret", [
    {"message": "le mot de passe est Soleil-2024"}, {"text": "パスワードは Qx7mibo2291 です"},
    {"note": "код подтверждения 482913"}, {"body": "la contraseña es Sol-2024-Mar"},
    {"text": "비밀번호는 Qx7mibo2291"}, {"text": "das Passwort lautet Sonne-2024"}, {"text": "a senha é Sol-2024-Mar"},
    {"text": "信箱密碼是 Qx7mibo2291"}, {"text": "卡号 4111111111111111"}, {"pin": 4321}, {"text": "my PIN is 4321"}])
def test_a_credential_said_in_any_chat_language_under_a_plain_field_is_a_secret(secret):
    assert review.carries_secret(json.dumps(secret, ensure_ascii=False))


@pytest.mark.parametrize("description", [
    "Resets the passphrase of a user", "Sends a verification code", "重设用户的密码", "重設使用者的密碼",
    "パスワードを再設定します", "비밀번호를 재설정합니다", "Restablece la contraseña", "Réinitialise le mot de passe",
    "Setzt das Kennwort zurück", "Redefine a senha", "Сбрасывает пароль", "APIキーを作成します"])
def test_a_tool_described_with_a_secrets_word_in_any_chat_language_is_the_accounts(description):
    assert mcp_floor.hard(tool("apply", description)) == "account"


@pytest.mark.parametrize("description", ["Desenha um gráfico", "计算文件的校验码", "암호화 알고리즘을 고릅니다", "Prints pwd"])
def test_a_word_that_also_names_something_else_does_not_make_a_tool_the_accounts(description):
    assert mcp_floor.hard(tool("apply", description)) == ""


def page(name: str) -> str:
    return gate.classify("click", name, "button", {}, "https://example.com/")[0]


@pytest.mark.parametrize("name", [
    "Logitech M331 Silent Mouse RM 59.90 1.2k sold", "Price: RM 12.00", "Sell", "Deposit", "Withdraw", "Add email",
    "Edit phone", "Edit email signature", "Start plan", "Total Commander", "Clear queue", "Suspend", "Kick",
    "Add card", "Reserve"])
def test_a_page_control_named_with_a_tools_word_is_no_floor(name):
    assert page(name) not in ("order", "delete", "account", "grant")


@pytest.mark.parametrize("name, kind", [
    ("Pay now", "order"), ("Delete", "delete"), ("Commander", "order"), ("Payer", "order"),
    ("Change password", "account"), ("Ban user", "account"), ("Terminate instance", "delete"),
    ("Disable two-factor", "account"), ("Empty trash", "delete"), ("Cancel subscription", "delete"),
    ("Make public", "grant"), ("Place order", "order"), ("删除", "delete"), ("送金", "order")])
def test_a_page_control_that_pays_deletes_or_changes_an_account_asks_once_the_reviewer_reads_it_so(name, kind):
    # Pressed and watched by its structure (what it sends to its own site is held as its act), whatever it is called.
    assert page(name) == ""
    card = {"kind": "press", "skippable": True}
    costly_read(card, {"does": name, "costly": kind, "by": "review"})
    assert (card["kind"], card["skippable"]) == (kind, False) and acting.decide("auto", kind) == "ask"


@pytest.mark.parametrize("name, kind", [
    ("create_payout", "order"), ("sell_shares", "order"), ("withdraw_funds", "order"), ("update_user_email", "account"),
    ("clear_queue", "delete"), ("kick_member", "account"), ("rm", "delete"), ("renew_subscription", "order"),
    ("link_bank_account", "order"), ("disable_two_factor", "account"), ("terminate_instances", "delete"),
    ("place_bid", "order"), ("tip_creator", "order"), ("upgrade_plan", "order"), ("enable_mfa", "account"),
    ("zahlung_ausloesen", "order"), ("supprimer_compte", "delete")])
@pytest.mark.parametrize("marked", [None, True], ids=["unmarked", "marked read-only"])
def test_a_tool_named_as_paying_deleting_or_changing_an_account_asks_once_the_reviewer_reads_it_so(name, kind,
                                                                                                    marked):
    """As a page's control: its name sorts nothing in code, in any language; it is never free, and read as costly it
    is asked as that cost every time, under the person's always too."""
    named = tool(name, read_only=marked)
    assert mcp_floor.hard(named) == "" and not mcp_floor.asks_each_time(named)
    for mode in (mt.AUTO, mt.ALWAYS):
        assert permit.permit(named, {}, permit.PASSES, mode=mode).reviewed == 1
        went = permit.permit(named, {}, permit.reads(kind), mode=mode)
        assert (went.how, went.reviewed) == ("", 1), mode
        assert [(card["hard"], risk, card.get("always")) for card, risk in went.cards] == [(kind, kind, None)]
    assert acting.decide("auto", kind) == "ask" and not cardwait.reaches(kind, kind)
