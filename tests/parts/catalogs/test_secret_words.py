"""The words that find a secret are data (mibo/data/dlp.json), read by mibo/text/secretwords.py: every chat language has
its words for a password, a one-time code, a card's code, a key and a card number; each row names a kind the file
describes and where it came from; the sources are cited; a word that also names something else is never read alone;
a PIN going out is four to twelve digits; an identity number is hidden where text is kept and asked about, not
refused, going out; and the code holds no word of its own in another script."""
from __future__ import annotations

import ast
import io
import json
import re
import tokenize
from pathlib import Path

import pytest

from mibo.safety import review
from mibo.text import pagewords, secretwords
from mibo.text.chatlangs import CODES
from mibo.web import gate

DATA = json.loads(secretwords.DLP.read_text(encoding="utf-8"))
ROWS = [(code, row) for code, rows in DATA["languages"].items() for row in rows]
# Han, kana, Hangul, Cyrillic, and the full-width and ideographic marks.
OTHER_SCRIPT = re.compile(r"[Ѐ-ӿ　-〿぀-ヿ㐀-鿿가-힯＀-￯]")


def written(path: str, names: set[str] | None = None) -> list[str]:
    """The strings and comments of a module (of its assignments to `names` only) that hold another script."""
    source = Path(path).read_text(encoding="utf-8")
    spans = {}
    for node in ast.parse(source).body:
        targets = [t.id for t in getattr(node, "targets", []) if isinstance(t, ast.Name)]
        spans.update(dict.fromkeys(range(node.lineno, node.end_lineno + 1), targets[0] if targets else ""))
    return [tok.string for tok in tokenize.generate_tokens(io.StringIO(source).readline)
            if tok.type in (tokenize.STRING, tokenize.COMMENT) and OTHER_SCRIPT.search(tok.string)
            and (names is None or spans.get(tok.start[0]) in names)]


def test_every_chat_language_has_its_words_for_each_kind_of_secret():
    assert list(DATA["languages"]) == list(CODES)
    for code, rows in DATA["languages"].items():
        kinds = {row["kind"] for row in rows}
        assert kinds >= {"password", "one-time-code", "card-verification-code", "key", "card-number"}, code


@pytest.mark.parametrize("code, row", ROWS, ids=[f"{code}:{row['pattern'][:24]}" for code, row in ROWS])
def test_a_row_names_a_kind_the_file_describes_and_where_it_came_from(code, row):
    assert set(row) <= {"kind", "pattern", "from", "also"} and row["kind"] in DATA["kinds"]
    re.compile(row["pattern"], re.IGNORECASE)
    cited = [part.split()[0] for part in re.split(r"[;,]", re.sub(r"\([^)]*\)", "", row["from"])) if part.strip()]
    assert cited and set(cited) <= set(DATA["sources"]), row["from"]


def test_the_sources_are_cited_and_chromiums_revision_is_the_one_the_field_labels_pin():
    purview, chromium = DATA["sources"]["purview"], DATA["sources"]["chromium"]
    assert purview["definitions"].startswith("https://learn.microsoft.com/en-us/purview/")
    assert purview["definitions"].removeprefix("https://") in Path(secretwords.__file__).read_text(encoding="utf-8")
    fields = json.loads(pagewords.SECRET_FIELDS.read_text(encoding="utf-8"))["source"]
    assert chromium["revision"] == fields["revision"] and chromium["repository"] == fields["repository"]
    assert all(any(path in cited for cited in chromium["files"]) for path in fields["files"])


@pytest.mark.parametrize("said", ["run pwd", "암호화 알고리즘", "ela desenha um gráfico", "文件的校验码"])
def test_a_word_that_also_names_something_else_is_never_read_alone(said):
    held = [row["pattern"] for _, row in ROWS if "also" in row and re.search(row["pattern"], said, re.IGNORECASE)]
    assert held, "the case holds a row marked `also`"
    assert not secretwords.names_secret(said) and not re.search(secretwords.password_pattern(), said, re.IGNORECASE)
    assert not dict(review.CMD_BLOCKED)["credentials"].search(said)


@pytest.mark.parametrize("said, held", [
    ("PIN: 123", False), ("PIN: 1234", True), ("the PIN is 123456789012", True), ("PIN: 1234567890123", False),
    ("pin=40.7128,-74.0060", False), ("pin: true", False), ("PIN码是4321", True), ("пин-код: 4321", True)])
def test_a_pin_going_out_is_four_to_twelve_digits_after_its_word(said, held):
    assert secretwords.said_secret(said) is held


def test_an_identity_number_is_hidden_where_text_is_kept_and_asked_about_not_refused_going_out():
    said = "my ID number is 110101199003071233"
    assert secretwords.secret(said) and secretwords.mask(said) == ("my ID number is 11****33", True)
    assert not secretwords.said_secret(said) and not review.carries_secret(said) and gate.hands_over(said)


def test_a_value_after_an_is_word_counts_going_out_when_it_holds_a_digit_or_an_ascii_letter():
    assert secretwords.said_secret("パスワードは abc123 です") and not secretwords.said_secret("パスワードは必須です")
    assert secretwords.said_secret("пароль: qwerty12") and not secretwords.said_secret("пароль: обязателен")
    # What the reviewer's code refused before stays refused, whatever the value is written in (the file's `kept`).
    assert secretwords.said_secret("密码是芝麻开门") and secretwords.said_secret("password: ******")


@pytest.mark.parametrize("said, held", [
    ("verification code is: 482913", True), ("the verification code is on its way", False),
    ("認証コードは 482913", True), ("認証コードは 届きました", False), ("код подтверждения: отправлен", False),
    ("パスワードは: abc123", True), ("Passwort ist: Sonne-2024", True), ("the PIN is: 4321", True),
    ("pin=4321", False)])
def test_a_code_going_out_holds_a_digit_and_a_word_may_stand_before_its_mark(said, held):
    assert secretwords.said_secret(said) is held


def test_the_code_holds_no_word_of_its_own_in_another_script():
    assert written(secretwords.__file__) == []
    assert written(review.__file__, {"SECRET_PREFIXES", "SECRET_TEXT", "CARD_GROUPED", "CMD_BLOCKED"}) == []
    assert not hasattr(review, "CARD_SAID") and not hasattr(gate, "SECRET_WORDS")


@pytest.mark.parametrize("said, secret", [
    ("Pay with 4111 1111 1111 1111 today.", "4111 1111 1111 1111"),
    ("Pay with 4111111111111111 today.", "4111111111111111"),
    ("卡号是4111-1111-1111-1111，今天付。", "4111-1111-1111-1111"),
    ("身份证11010519491231002X，已登记。", "11010519491231002X"),
    ("Your password is hunter2x, keep it.", "hunter2x"),
    ("密码是hunter2x，请保管。", "hunter2x"),
    ("Your verification code 482913 is valid.", "482913"),
    ("验证码：４８２９１３，五分钟内有效。", "４８２９１３"),
    ("The API key sk-abcdef0123456789abcd works.", "sk-abcdef0123456789abcd"),
])
def test_no_part_of_a_secret_shows_in_a_text_still_being_written(said, secret):
    whole = secretwords.mask(said)[0]
    assert secret not in whole
    begins = said.index(secret)
    shown = [secretwords.mask(secretwords.without_growing(said[:n]))[0] for n in range(len(said) + 1)]
    # Nothing of it beyond what the finished text shows of it, at any moment.
    assert all(whole.startswith(one) or one[begins:].strip("*") == "" for one in shown)
    assert shown[-1] == whole
