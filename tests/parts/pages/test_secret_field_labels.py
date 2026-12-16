"""The words that make a field secret whatever its type says (web/pagewords.SECRET_LABEL) are Chromium's patterns
for a password, a one-time code, a card number and a card's code, in the languages Chromium writes them, kept as data
(mibo/data/secret_fields.json) at a pinned revision under Chromium's licence, plus every word the app held before:
the set only grows. A row Chromium passes over when its exception is there is passed over here too."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from mibo.text import pagewords
from mibo.text.pagewords import SECRET_FIELDS, SECRET_LABEL

# SECRET_LABEL as mem-trial f48feaf held it, before Chromium's rows: every label it matched stays secret.
HELD_BEFORE = re.compile(r"password|passcode|passwd|\b(?:card|cc|acct)[\s._-]?(?:number|num|no\b|#)|cvv|cvc|cvn|csc|"
                         r"security\s*code|one[-\s]?time|\botp\b|\botc\b|totp|\b2fa\b|two[-\s]?factor|\bpin\b|"
                         r"verification\s*code|sms\s*code|\benter\s+(?:the\s+)?code\b|\d[-\s]?digit\s+code|"
                         r"密码|口令|验证码|校验码|动态码|卡号|银行卡|信用卡|安全码|支付密码",
                         re.I)
# Labels of each part of HELD_BEFORE, line breaks and separators included where it allowed them.
SECRET_BEFORE = ["Password", "Passcode", "passwd", "Card number", "card\nnumber", "cc_num", "Acct #", "Card no.",
                 "CVV", "CVC", "CVN", "CSC", "Security code", "Security\n\ncode", "One-time code", "one\ntime",
                 "OTP", "Enter OTC", "TOTP", "2FA", "Two-factor", "two\nfactor", "PIN", "Verification code",
                 "verification\ncode", "SMS code", "sms\ncode", "Enter the code", "6-digit code", "6\ndigit code",
                 "密码", "支付密码", "口令", "验证码", "校验码", "动态码", "卡号", "银行卡", "信用卡", "安全码"]
# Chromium's labels in the languages it names.
CHROMIUM = ["Mot de passe", "Passwort", "Wachtwoord", "Contrasenya", "Heslo", "Salasana", "Senha", "Haslo",
            "Kata sandi", "Lozinka", "Adgangskode", "Kartennr.", "No. Kartu", "カード番号", "카드 번호", "Номер карты",
            "信用卡号码", "信用卡卡號", "Kartenprüfnummer", "Código de seguridad", "Código de segurança", "mfa_code",
            "Second factor", "email_code", "Six digit code"]


def test_every_label_held_before_is_still_secret() -> None:
    assert all(HELD_BEFORE.search(label) for label in SECRET_BEFORE)
    assert [label for label in SECRET_BEFORE if not SECRET_LABEL.search(label)] == []


def test_chromiums_labels_in_its_languages_are_secret() -> None:
    assert [label for label in CHROMIUM if not SECRET_LABEL.search(label)] == []


@pytest.mark.parametrize("label", ["SIM-Kartennr", "Kundenkartennr", "Geschenkkartennr"])
def test_a_row_is_passed_over_where_chromiums_exception_stands(label: str) -> None:
    assert SECRET_LABEL.search("Kartennr") and not SECRET_LABEL.search(label)


@pytest.mark.parametrize("label", ["Name", "Email", "Message", "Order number", "Bestellnummer", "Numéro de commande"])
def test_a_label_that_names_no_secret_is_not_one(label: str) -> None:
    # Chromium's bare "nummer" and "numero" rows hold only beside a card's expiry, which one field cannot show.
    assert not SECRET_LABEL.search(label)


def test_the_rows_name_their_source_revision_and_licence() -> None:
    data = json.loads(SECRET_FIELDS.read_text(encoding="utf-8"))
    source = data["source"]
    assert re.fullmatch(r"[0-9a-f]{40}", source["revision"]) and source["license"] == "BSD-3-Clause"
    assert source["revision"] in Path(pagewords.__file__).read_text(encoding="utf-8")
    assert all(path in Path(pagewords.__file__).read_text(encoding="utf-8") for path in source["files"])
    assert "Redistribution and use in source and binary forms" in "\n".join(source["license_text"])
    assert all(row["from"].split()[0] in {Path(f).name for f in source["files"]} for row in data["chromium"])
