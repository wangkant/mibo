"""The person's words for the steps operate.Hands takes: each step as the column beside the page shows it before
it happens, and why a step did not work."""
from __future__ import annotations

import re

from mibo.text import i18n
from mibo.text.chatlangs import CODES

# Why a step did not work, as the column beside the page tells the person; the first pattern found in the line.
WHY = [("covered", r"covered by another element"), ("hidden", r"Target hidden|outside viewport"),
       ("disabled", r"Target disabled"), ("other", r" is not \".*: nothing was done"),
       ("picker", r"opens a picker|does not take"),
       ("changed", r"^\[changed\]"), ("gone", r"detached|not on the (latest )?page|drawn anew"), ("back", r"no page before")]

# Why a step did not work, and what a person reads in the step log for each action before it happens, by
# interface language (the locales' lines.webWhy and lines.web).
WHY_SAID = {code: i18n.words("lines", code)["webWhy"] for code in CODES}
SAID = {code: i18n.words("lines", code)["web"] for code in CODES}


def reason(line: str, lang: str) -> str:
    """Why a step failed, in the person's words; "" where the line gives no reason they could use."""
    return next((WHY_SAID[lang][key] for key, pattern in WHY if re.search(pattern, line)), "")
