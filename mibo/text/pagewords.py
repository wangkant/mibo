"""The words of a page as a look prints them and the model reads them: one way to space, fold, clip and quote
text, and the patterns that make a field secret. For the window reader (system/uia.py) and the hands (mibo/desk)."""
from __future__ import annotations

import json
import re
from typing import Any

from mibo.home import PACKAGE_DIR

# The roles of controls the model acts on.
CONTROLS = {"button", "link", "textbox", "searchbox", "combobox", "listbox", "option", "checkbox", "radio", "switch",
            "slider", "spinbutton", "tab", "menuitem", "menuitemcheckbox", "menuitemradio", "treeitem"}
SURROGATE = re.compile("[\ud800-\udfff]")
SECRET_FIELDS = PACKAGE_DIR / "data" / "secret_fields.json"


def _secret_label() -> re.Pattern:
    """One pattern, for Python and for the page's JavaScript alike, of every row of SECRET_FIELDS but the ones it
    leaves out."""
    data = json.loads(SECRET_FIELDS.read_text(encoding="utf-8"))
    # Chromium's negative_pattern: the whole of the words, read from their start, holds no `unless`.
    parts = [rf"^(?![\s\S]*(?:{row['unless']}))[\s\S]*?(?:{row['pattern']})" if row.get("unless")
             else f"(?:{row['pattern']})" for row in data["chromium"] + data["kept"]["rows"]]
    return re.compile("|".join(parts), re.I)


# A field's own words that make it secret whatever its type says (a password, a card number, a card's code, a
# one-time code): Chromium's patterns (BSD-3-Clause; chromium/src 87fef6d53d9010cf15e5342f895d65d82e64ad02,
# components/autofill/core/browser/form_parsing/resources/legacy_regex_patterns.json and
# components/password_manager/core/common/password_manager_constants.h), and the words this app held before.
SECRET_LABEL = _secret_label()

def norm(s: Any) -> str:
    if isinstance(s, bool):
        s = "true" if s else "false"
    return re.sub(r"[ \t\n\r\f﻿]+", " ", "" if s is None else str(s)).strip()


def fold(s: str) -> str:
    return re.sub(r"[\s﻿]+", " ", s).lower()


def clip(s: str, n: int) -> str:
    return f"{s[:n]}…" if len(s) > n else s


def quote(s: str) -> str:
    return SURROGATE.sub(lambda m: f"\\u{ord(m.group()):04x}", json.dumps(s, ensure_ascii=False))


def well_formed(s: str) -> str:
    return SURROGATE.sub("�", s)
