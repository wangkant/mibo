"""A password, a code, a key or a card number is never sent by the character, whatever spells its field: a bare
token, clientSecret, x-api-key, pwd, an Authorization header, at any depth and inside a string of JSON. A count, a
limit, a policy, an id, a timestamp or a plain number is not a secret, so a read sending one is never refused; a
digit run is a card number only when it passes Luhn and is written as one. Said in words, a password, a PIN, a code, a
key or a card number after its word is caught in each of the ten chat languages (mibo/data/dlp.json), under a field
that names nothing; talk about one with no value in it, a flag or an age under such a word, and a map's pin are not
secrets."""
from __future__ import annotations

import json

import pytest

from mibo.chatlangs import CODES
from mibo.review import carries_secret

SECRETS = [
    {"token": "zq81mxkw03hd"},
    {"headers": {"Authorization": "Bearer zq81mxkw03hdlp5e"}},
    {"auth": {"clientSecret": "zq81mxkw03hd"}},
    {"x-api-key": "zq81mxkw03hd"},
    {"apiKey": "zq81mxkw03hd"},
    {"user": "li", "pass": "hunter2"},
    {"pwd": "hunter2!"},
    {"login": {"PASSWD": "hunter2!"}},
    {"otp": "482913"},
    {"card": {"cvv": "123"}},
    {"content": json.dumps({"api_key": "zq81mxkw03hd"})},
    {"items": [{"card_number": "4111111111111111"}]},
    {"note": "pay with 4111 1111 1111 1111"},
]
NOT_SECRETS = [
    {"since": 1732147200007},
    {"message_id": "1109876543210987655"},
    {"query": "carbon footprint 2024"},
    {"token_count": 1200, "max_tokens": 4096},
    {"password_policy": "strong"},
    {"id": 4111111111111111},
    {"when": "2026-11-21T10:00:00Z"},
    {"pageToken": "CAEQAA"},
    {"pin": True},
    {"maxPwdAge": 7776000, "passwordAge": 1234},
    {"url": "https://maps.example.com/?pin=40.7128,-74.0060"},
    {"url": "https://www.pinterest.com/pin/123456789012345678/"},
    {"url": "https://example.com/reset-password?id=12345"},
]
# A key with no service's prefix, and a card number written with no groups: caught by the word before them.
KEY, CARD = "Rk82Jd0aQm4Lw9Zt5Vb1", "4111111111111111"
SAID = {
    "en": ["my wifi password is Lantern-88-Oak", "the passphrase: correct-horse-9", "verification code 482913",
           "my PIN is 4321", "security code 123", f"the API key {KEY}", f"client secret: {KEY}", f"card {CARD}"],
    "zh": ["邮箱密码是 Qx7mibo2291", "密码：ｈｕｎｔｅｒ２", "验证码 482913", "PIN码是4321", "安全码 123", f"密钥：{KEY}",
           f"信用卡 {CARD}"],
    "zh-TW": ["信箱密碼是 Qx7mibo2291", "驗證碼 482913", "安全碼 123", f"金鑰：{KEY}", f"卡號 {CARD}"],
    "ja": ["パスワードは Qx7mibo2291 です", "暗証番号は4321", "認証コード 482913", "セキュリティコード 123",
           f"APIキー {KEY}", f"カード番号 {CARD}"],
    "ko": ["비밀번호는 Qx7mibo2291", "인증번호 482913", "보안코드 123", f"API 키 {KEY}", f"카드 번호 {CARD}"],
    "es": ["la contraseña es Sol-2024-Mar", "código de verificación 482913", "código de seguridad 123",
           f"clave de API {KEY}", f"tarjeta {CARD}"],
    "fr": ["le mot de passe est Soleil-2024", "code de vérification : 482913", "cryptogramme 123", f"clé API {KEY}",
           f"carte {CARD}"],
    "de": ["das Passwort lautet Sonne-2024", "Bestätigungscode 482913", "Kartenprüfnummer 123",
           f"API-Schlüssel {KEY}", f"Kreditkarte {CARD}"],
    "pt-BR": ["a senha é Sol-2024-Mar", "código de verificação 482913", "código de segurança 123",
              f"chave de API {KEY}", f"cartão {CARD}"],
    "ru": ["пароль: Solnce-2024", "код подтверждения 482913", "пин-код: 4321", "код безопасности 123",
           f"API-ключ {KEY}", f"карта {CARD}"],
}
SPOKEN_OF = [
    "I always forget my password", "what is the password?", "the verification code never arrived",
    "我总是忘记密码", "验证码没有收到", "我忘記密碼了", "パスワードを忘れました", "パスワードは何ですか",
    "비밀번호를 잊어버렸어요", "비밀번호는 무엇인가요?", "¿Cuál es la contraseña?", "olvidé mi contraseña",
    "Quel est le mot de passe ?", "j'ai oublié mon mot de passe", "Wie lautet das Passwort?",
    "Ich habe mein Kennwort vergessen", "Qual é a senha?", "esqueci minha senha", "Какой пароль?", "я забыл пароль",
]


@pytest.mark.parametrize("sent", SECRETS, ids=lambda sent: json.dumps(sent)[:40])
def test_a_secret_in_a_tools_arguments_is_caught_by_any_spelling_at_any_depth(sent):
    assert carries_secret(json.dumps(sent, ensure_ascii=False))


@pytest.mark.parametrize("sent", NOT_SECRETS, ids=lambda sent: json.dumps(sent)[:40])
def test_counts_ids_timestamps_and_numbers_are_not_secrets(sent):
    assert not carries_secret(json.dumps(sent, ensure_ascii=False))


@pytest.mark.parametrize("said", [said for lines in SAID.values() for said in lines])
def test_a_secret_said_after_its_word_is_caught_in_every_chat_language(said):
    assert carries_secret(said) and carries_secret(json.dumps({"message": said}, ensure_ascii=False))


def test_every_chat_language_has_its_words_for_a_password_a_code_a_key_and_a_card():
    assert set(SAID) == set(CODES) and all(len(lines) >= 5 for lines in SAID.values())


@pytest.mark.parametrize("said", SPOKEN_OF)
def test_talk_about_a_password_or_a_code_with_no_value_in_it_is_not_a_secret(said):
    assert not carries_secret(said) and not carries_secret(json.dumps({"message": said}, ensure_ascii=False))
