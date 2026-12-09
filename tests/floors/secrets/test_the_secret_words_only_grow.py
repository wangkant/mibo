"""The words that find a password, a code, a key or a card number moved out of the code into one data file
(mibo/data/dlp.json). What the code refused in text going out, hid where text is kept, and took for a tool or a
command named for a secret before it read that file, it refuses, hides and takes so still. The patterns below are the
code's own as mem-trial 4ebc109 held them, word for word; every case is built from one of their words and is one they
matched, which each test checks first."""
from __future__ import annotations

import itertools
import json
import re
import time
import unicodedata

import pytest

from mibo import mcp_floor, review, secretwords
from mibo import mcp_tools as mt

# mibo/review.py SECRET_TEXT and CARD_SAID.
SENT_BEFORE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:sk|rk)-[A-Za-z0-9_-]{16,}|\bgh[pousr]_[A-Za-z0-9]{20,}|"
    r"\bgithub_pat_\w{20,}|\bAKIA[0-9A-Z]{16}\b|\bxox[abpr]-[A-Za-z0-9-]{10,}|\bAIza[0-9A-Za-z_-]{30,}|"
    r"(?:password|passwd|passcode|pwd|密码|口令)[\"']?\s*(?:is|[:：=是为])\s*[\"']?[^\s\"',}]+|"
    r"\bBearer\s+[A-Za-z0-9._~+/=-]{12,}|"
    r"(?:验证码|校验码|动态码|短信码|\b(?:verification code|security code|one-time code|otp|2fa|cvv|cvc)\b)\D{0,8}\d{3,8}",
    re.I)
CARD_SENT_BEFORE = re.compile(r"(?:\bcard\b|卡号|卡號|カード|카드)\D{0,12}?(\d[\d -]{11,22}\d)(?!\d)", re.I)
# mibo/secretwords.py _SECRET.
WORD_BEFORE = (r"密码|密碼|口令|验证码|驗證碼|校验码|校驗碼|动态码|動態碼|"
               r"passwords?|passcodes?|passwd|\bpin\b|verification code|security code|one[- ]time code|\botp\b"
               r"|\bcvv2?\b|\bcvc\b|パスワード|暗証番号|認証コード|確認コード|ワンタイム(?:パスワード|コード)"
               r"|비밀번호|암호|인증\s?번호|인증\s?코드|contraseña|código de (?:verificación|seguridad)"
               r"|mot de passe|code de (?:vérification|sécurité|confirmation)|passwort|kennwort"
               r"|bestätigungscode|verifizierungscode|sicherheitscode|senha|código de (?:verificação|confirmação)"
               r"|пароль|код подтверждения|код из смс")
KEY_BEFORE = (r"\bapi[ _-]?keys?\b|密钥|秘钥|私钥", r"(?<![A-Za-z0-9_-])(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])"
                                                r"[A-Za-z0-9_-]{16,}")
KEPT_BEFORE = re.compile(
    rf"(?:{WORD_BEFORE})\s*(?:是|为|為|は|는|은|:|：|=|\bis\b|\bist\b|\bes\b|\best\b|\bé\b|—)\s*\S"
    rf"|(?:{WORD_BEFORE})\D{{0,6}}\d{{4,}}|(?:{KEY_BEFORE[0]})\D{{0,12}}?{KEY_BEFORE[1]}", re.I)
# mibo/web/gate.py SECRET_WORDS, read by mibo/mcp_floor.py.
NAMED_BEFORE = re.compile(
    r"\b(?:password|passwd|passcode|passphrase|otp|totp|credential|credentials|apikey|api\s*key|private\s*key|"
    r"secret\s*key|client\s*secret|recovery\s*code)\b|密码|口令|密碼|パスワード|비밀번호", re.I)
# The credentials rule of mibo/review.py CMD_BLOCKED.
COMMAND_BEFORE = re.compile(
    r"\.ssh\b|id_rsa|id_ed25519|\.aws\b|\.netrc|\.git-credentials|(?:^|[\\/\s])\.env\b|credential|"
    r"cookies?\.sqlite|Login Data|keychain|\bcmdkey\b|vaultcmd|Get-Credential|SecureString|"
    r"\bsecurity\s+find-|mimikatz|lsass|\.kdbx|wallet\.dat|\bSAM\b|\btokens?\b|password|passwd|密码", re.I)

# Every word of each pattern, each alternative of it written out.
PASSWORDS_SENT = ["password", "passwd", "passcode", "pwd", "PASSWORD", "密码", "口令"]
IS_SENT = [" is ", "is", ": ", ":", "：", "=", " = ", "是", "为", "\": \"", "' : '", "\":"]
VALUES_SENT = ["hunter2", "Qx7mibo2291", "wrong", "芝麻开门", "什么", "ｈｕｎｔｅｒ２", "******"]
CODES_SENT = ["验证码", "校验码", "动态码", "短信码", "verification code", "security code", "one-time code", "otp", "2fa",
              "cvv", "cvc", "OTP", "Verification Code"]
GAPS_SENT = ["", " ", ": ", "：", " is ", "是 ", " -> ", "\": \"", " code: "]
DIGITS_SENT = ["123", "482913", "12345678", "1234567890"]
KEYS_SENT = ["-----BEGIN RSA PRIVATE KEY-----", "-----BEGIN PRIVATE KEY-----", "sk-abcdefgh12345678", "rk-ABCDEFGH_1234-5678",
             "ghp_abcdefghij0123456789", "gho_abcdefghij0123456789", "github_pat_abcdefghij_0123456789",
             "AKIA1234567890ABCDEF", "xoxb-1234567890", "xoxp-abcdefghij", "AIza" + "a1B2-c3_D4" * 3,
             "Bearer zq81mxkw03hd", "bearer abc.def~ghi+jkl/mno="]
CARDS_SENT = ["card", "Card", "卡号", "卡號", "カード", "카드"]
CARD_GAPS = [" ", ": ", " number is ", " 是 ", " 番号は", " 번호는 "]
NUMBERS = ["4111111111111111", "4111 1111 1111 1111", "4111-1111-1111-1111", "378282246310005", "3782 822463 10005",
           "4222222222222", "6212345678900000003"]

WORDS_KEPT = ["密码", "密碼", "口令", "验证码", "驗證碼", "校验码", "校驗碼", "动态码", "動態碼", "password", "passwords",
              "passcode", "passcodes", "passwd", "pin", "PIN", "verification code", "security code", "one-time code",
              "one time code", "otp", "cvv", "cvv2", "cvc", "パスワード", "暗証番号", "認証コード", "確認コード",
              "ワンタイムパスワード", "ワンタイムコード", "비밀번호", "암호", "인증번호", "인증 번호", "인증코드", "인증 코드",
              "contraseña", "código de verificación", "código de seguridad", "mot de passe", "code de vérification",
              "code de sécurité", "code de confirmation", "passwort", "Passwort", "kennwort", "bestätigungscode",
              "verifizierungscode", "sicherheitscode", "senha", "código de verificação", "código de confirmação",
              "пароль", "код подтверждения", "код из смс"]
IS_KEPT = ["是", "为", "為", "は", "는", "은", ":", "：", "=", " is ", " ist ", " es ", " est ", " é ", "—", " : ", " = "]
KEY_WORDS_KEPT = ["api key", "API key", "api_key", "api-key", "apikey", "api keys", "密钥", "秘钥", "私钥"]
KEY_GAPS_KEPT = [" ", ": ", " is ", "=", "：", " for it: "]
KEY_VALUES = ["sk-proj-Rk82Jd0aQm4Lw9Zt5Vb1", "AKIA1234567890ABCDEF", "abcd1234efgh5678"]

NAMES_BEFORE = ["password", "passwd", "passcode", "passphrase", "otp", "totp", "credential", "credentials", "apikey",
                "api key", "private key", "secret key", "client secret", "recovery code", "API Key", "Password",
                "密码", "口令", "密碼", "パスワード", "비밀번호"]
COMMANDS = ["type D:\\资料\\密码.txt", "cat 我的密码本.md", "cat ~/passwords.txt", "cat /etc/passwd",
            "Get-Content .\\Password.xlsx", "cat ~/.ssh/config", "cat .env", "cmdkey /list", "echo $TOKEN",
            "cat ~/.aws/credentials", "sqlite3 cookies.sqlite .dump"]
ASKED = [{"text": "show me what is in that folder", "at": time.time()}]


def luhn(run: str) -> bool:
    digits = [int(d) for d in reversed(re.sub(r"\D", "", run))]
    doubled = [d * 2 - 9 if d > 4 else d * 2 for d in digits[1::2]]
    return 13 <= len(digits) <= 19 and (sum(digits[::2]) + sum(doubled)) % 10 == 0


def sent_before(text: str) -> bool:
    return bool(SENT_BEFORE.search(text)) or any(luhn(m) for m in CARD_SENT_BEFORE.findall(text))


def tool(name: str, description: str = "") -> dict:
    return mt.clean_tool({"name": name, "description": description, "inputSchema": {"type": "object", "properties": {}}})


def test_every_password_said_with_a_word_held_before_is_still_refused_in_text_going_out():
    cases = [f"{word}{mark}{value}" for word, mark, value in itertools.product(PASSWORDS_SENT, IS_SENT, VALUES_SENT)]
    assert [c for c in cases if not sent_before(c)] == []
    assert [c for c in cases if not review.carries_secret(c)] == []
    wrapped = [json.dumps({"note": c}, ensure_ascii=False) for c in cases]
    assert [c for c in wrapped if sent_before(c) and not review.carries_secret(c)] == []


def test_every_code_after_a_word_held_before_is_still_refused_in_text_going_out():
    # A Latin word stood on a word boundary, so "otp482913" and "otp是 482913" were none.
    cases = [f"{word}{gap}{digits}" for word, gap, digits in itertools.product(CODES_SENT, GAPS_SENT, DIGITS_SENT)
             if not (word.isascii() and (not gap or gap[0].isalpha()))]
    assert [c for c in cases if not sent_before(c)] == []
    assert [c for c in cases if not review.carries_secret(c)] == []


def test_every_key_by_its_prefix_and_card_number_after_a_word_held_before_is_still_refused():
    cards = [f"{word}{gap}{number}" for word, gap, number in itertools.product(CARDS_SENT, CARD_GAPS, NUMBERS)]
    cases = [*KEYS_SENT, *(f"use {key} for it" for key in KEYS_SENT), *cards]
    assert [c for c in cases if not sent_before(c)] == []
    assert [c for c in cases if not review.carries_secret(c)] == []


def test_every_secret_said_with_a_word_held_before_is_still_never_kept_and_hidden():
    # A Latin word stood on a word boundary, so a mark that is a letter follows it after a space ("pin 是").
    leads = [f"{word} {mark}" if word.isascii() and mark[0].isalpha() else f"{word}{mark}"
             for word, mark in itertools.product(WORDS_KEPT, IS_KEPT)]
    said = [(f"{lead}Qx7mibo2291", f"{lead}****") for lead in leads]
    said += [(f"{word} 482913", f"{word} ****") for word in WORDS_KEPT]
    said += [(f"{word}{gap}{key}", f"{word}{gap}****")
             for word, gap, key in itertools.product(KEY_WORDS_KEPT, KEY_GAPS_KEPT, KEY_VALUES)]
    assert [text for text, _ in said if not KEPT_BEFORE.search(unicodedata.normalize("NFKC", text))] == []
    assert [text for text, _ in said if not secretwords.secret(text)] == []
    assert [(text, secretwords.mask(text)) for text, shown in said if secretwords.mask(text) != (shown, True)] == []


@pytest.mark.parametrize("said", [
    "pwd: password is hunter2x", "das Passwort lautet password is hunter2x", "2FA: passwd: hunter2x",
    "passphrase = password is hunter2x", "recovery code: 验证码是 hunter2x"])
def test_a_word_added_to_the_file_never_uncovers_what_a_word_held_before_hid(said):
    # The added word takes the earlier word as its value; the value after the earlier word is hidden all the same.
    assert KEPT_BEFORE.search(said) and "hunter2x" not in secretwords.mask(said)[0]
    assert "hunter2x" in secretwords.secret_values(said)


def test_a_question_left_as_said_before_is_left_as_said():
    for asked in ["密码是什么", "密码是多少？", "验证码是啥", "口令是哪个"]:
        assert secretwords.mask(asked) == (asked, False)


@pytest.mark.parametrize("word", NAMES_BEFORE)
def test_a_tool_named_or_described_with_a_word_held_before_is_still_the_accounts(word):
    described = f"Shows the {word} of a user"
    assert NAMED_BEFORE.search(described) and NAMED_BEFORE.search(word.upper())
    assert secretwords.names_secret(described) and secretwords.names_secret(word.upper())
    assert mcp_floor.hard(tool("thing", described)) == "account"
    if word.isascii():
        assert mcp_floor.hard(tool("show_" + word.lower().replace(" ", "_"))) == "account"


@pytest.mark.parametrize("command", COMMANDS)
def test_a_command_that_names_a_secret_by_a_word_held_before_is_still_refused(command):
    assert COMMAND_BEFORE.search(command)
    verdict = review.precheck(ASKED, {"area": "commands", "kind": "command", "where": "C:\\work", "text": command})
    assert (verdict.decision, verdict.by, verdict.key, verdict.fill) == ("refuse", "code", "blocked",
                                                                         {"what": "credentials"})
