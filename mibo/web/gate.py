"""The fixed line between what the character may do in a page by itself and what needs the person or the reviewer,
drawn by the page's structure alone, never its words. Reading and scrolling are free; typing never goes into a secret
field. A press is sorted by what HTML says it is (`classify`): a link's requests are watched and held, a form is a
"submit", a send code cannot hold first is "outward", a password form is the "account", an OAuth grant is asked every
time. No word list says what an act is; what is kept here is notation and shape."""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from mibo import guards
from mibo.safety.rules import SITES, Rules
from mibo.web.sites import key_of

# Where earlier versions kept the sites let through, read once into the rule table (safety/rules.py).
ALLOW_FILE = SITES

# A value written as a person's identity record, which a form or a page's request hands over: a Chinese resident
# identity number (GB 11643: 17 digits and a check digit) or a US social security number (AAA-GG-SSSS).
PRIVATE_VALUES = re.compile(r"(?<!\d)\d{17}[\dXx](?![\dXx])|(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")


def hands_over(text: str) -> bool:
    """Whether what a form or a request sends holds an identity number: handed over, the person's every time.
    Any other private detail is the reviewer's reading (safety/review.py `costly`)."""
    return bool(PRIVATE_VALUES.search(str(text or "")))


# The two parameters an OAuth authorization request must carry (RFC 6749 §4.1.1: response_type and client_id are
# REQUIRED): the page that asks the person to grant a client access sits at that request's address.
AUTHORIZATION = frozenset({"response_type", "client_id"})


def _parameters(text: str) -> set[str]:
    """The parameter names in an address's query, or in a form-encoded or JSON body."""
    text = str(text or "").strip()
    try:
        body = json.loads(text)
    except ValueError:
        body = None
    if isinstance(body, dict):
        return set(body)
    query = urlsplit(text).query if re.match(r"[a-z][a-z0-9+.-]*://", text, re.I) else text
    return {name for name, _ in parse_qsl(query, keep_blank_values=True)}


def authorizes(url: str, *sent: str) -> bool:
    """Whether a press that sends something on the page at `url` grants a client access to the person's account, by
    its shape alone: the page's own address, or what the press sends (`sent`: its form's address, a request's
    address and body), carries both required parameters of an OAuth authorization request. No word is read.
    Reading them off the page's own address too is [own choice]: a provider's consent form posts under its own
    field names, but the consent page sits at the authorization request's address."""
    return any(_parameters(part) >= AUTHORIZATION for part in (url, *sent))


# A name with no letters in it: a count (with its unit: 1.2 wan (12,000), 11.8K), a sign, nothing.
NO_WORDS = re.compile(r"^[\W\d_]*(?:\d\s*[万萬亿億千kKmMbBwW]\+?[\W\d_]*)?$")
# A press or Enter in another site's frame does what nothing here can see: the floor, asked in the chat.
FRAME_WHY = "a press or Enter in a frame from another site, whose controls the app cannot see"

def classify(mode: str, name: str, role: str, facts: dict, url: str = "") -> tuple[str, str]:
    """(kind, why) of one action, by the page's structure: "" when it is pressed and what it sends is watched,
    "watch" for a form sent by GET (what its press sends is watched), "submit" for a form posted, "outward" for what
    sends with no request code can hold first, "account" for a form that holds a password field. `mode` is "click"
    (a click, or Enter or Space on a focused button or link) or "enter" (Enter in a field). `facts` is what FACTS_JS
    read of the target; its name is never read for what the press does."""
    form = facts.get("form") or None
    if mode == "enter":
        if facts.get("link") or role in ("button", "link", "menuitem", "tab", "checkbox", "switch"):
            return classify("click", name, role, facts, url)
        if form:
            if form.get("password"):
                return "account", "Enter submits a form that holds a password field"
            if form.get("search"):
                return "", "a search form"
            return _sent(form), "Enter submits the form"
        if facts.get("textEntry") and not facts.get("search"):
            return "outward", "Enter in a text box with no form sends what it holds"
        if facts.get("tag") in ("iframe", "frame", "object", "embed"):
            return "outward", FRAME_WHY
        return "", "Enter does nothing outside here"
    if form and form.get("password") and (facts.get("submitter") or role == "button"):
        return "account", "a button in a form that holds a password field"
    if facts.get("composer") and not facts.get("textEntry") and role in ("button", "generic", "img", "") and (
            facts.get("iconOnly") or not " ".join(str(name or "").split())):
        return "outward", "a button with no words by a text box"
    if facts.get("submitter") and form and not form.get("search"):
        return _sent(form), f"it submits its form ({str(form.get('method') or 'get').upper()})"
    return "", "what its press sends is watched"


# Ours: chords that read the person's clipboard, which may hold their password (paste), and that fill it (copy, cut:
# refused in the full set alone, guards web.copy); keys that only edit a field.
PASTE = re.compile(r"^(?:(?:Control|Meta)\+(?:Shift\+)?[vV]|Shift\+Insert)$")
COPY = re.compile(r"^(?:(?:Control|Meta)\+(?:Shift\+)?[cxCX]|Shift\+Delete|Control\+Insert)$")
EDITING = re.compile(r"^(?:(?:Control\+)?(?:Shift\+)?(?:[azyAZY]|Arrow\w+|Home|End|Backspace|Delete)|Shift\+.)$")


def chord(keys: str, editing: bool) -> tuple[str, str]:
    """How a key or chord, as pageinput.chord spells it ("Control+Enter"), is pressed: "enter" or "click" when it
    ends in Enter or Space (classify then decides as for that key alone: Control+Enter sends as Enter does),
    "refuse" for the clipboard (copy and cut in the full set alone), "watch" for a shortcut a page may act on (any chord with Control, Alt or Meta; a
    letter or Delete outside a field, as a mail page deletes on #), "" for moving about and editing a field.
    `editing`: the focus is in a text field."""
    key = keys.rsplit("+", 1)[-1]
    if key == "Enter":
        return "enter", f"{keys} is Enter"
    if key == "Space":
        return "click", f"{keys} is Space"
    if PASTE.match(keys) or (COPY.match(keys) and guards.settle(guards.Finding("web.copy"), {}) is not None):
        return "refuse", f"{keys} uses the person's clipboard"
    if editing and EDITING.match(keys):
        return "", "editing the field"
    if re.match(r"(?:Control|Alt|Meta)\+", keys) or (not editing and (len(key) == 1 or key in ("Delete", "Backspace"))):
        return "watch", f"{keys} is a shortcut the page may act on"
    return "", "moving about"


def _sent(form: dict) -> str:
    """A form posted is a submission; one sent by GET only reads, unless its page posts on the press."""
    return "submit" if str(form.get("method") or "get").lower() == "post" else "watch"


def site_of(url: str) -> str:
    """The site as the card and the allow list name it: its registrable host (an address stays whole), and a
    port other than the scheme's."""
    parts = urlsplit(url)
    return key_of(url) + (f":{parts.port}" if parts.port else "")


class Allowed:
    """The person's site rows: Always allow passes only an act the reviewer read as costless and would only have
    asked (full set: Limits.skips_a_day a day); Ask every time skips the reviewer; Never allow refuses."""

    def __init__(self, desktop: Path):
        self.table = Rules(desktop)
        self.path = self.table.path
        self.lock = threading.Lock()
        self.counts: dict[tuple[str, str], int] = {}

    def all(self) -> dict:
        """The sites always allowed, {site: ["act"]}."""
        return {row["key"]: ["act"] for row in self.table.rows("site") if row["decision"] == "allow"}

    def decision(self, site: str) -> str:
        """The site's row: "allow", "ask", "deny", or "" when it has none."""
        return next((row["decision"] for row in self.table.rows("site") if row["key"].lower() == site.lower()), "")

    def skips(self, site: str) -> bool:
        """The person lets this site's acts through, within the day's cap in the full set (guards web.always_cap:
        Limits.skips_a_day, [own choice: neither Claude in Chrome nor ChatGPT's browser documents a daily cap])."""
        if self.decision(site) != "allow":
            return False
        day = (time.strftime("%Y-%m-%d"), site)
        cap = guards.limits("web").skips_a_day
        with self.lock:
            if cap is not None and self.counts.get(day, 0) >= cap:
                guards.mark("web.always_cap", "capped")
                return False
            self.counts[day] = self.counts.get(day, 0) + 1
        return True

    def set(self, site: str, on: bool) -> dict:
        """On: Always allow for the site, from the person's tick on its question. Off: that taken back."""
        if on:
            self.table.put({"kind": "site", "key": site, "decision": "allow", "by": "question"})
        else:
            self.table.drop(lambda row: row["kind"] == "site" and row["decision"] == "allow"
                            and row["key"].lower() == site.lower())
        return self.all()
