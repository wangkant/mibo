"""What a site is to the character: which addresses are never read or acted on by themselves, what makes an act there the
person's every time by its shape alone (an identity number handed over, an OAuth grant), and the person's rows for a
site. No word list says what an act is; what is kept here is notation and shape."""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from mibo import guards
from mibo.safety.rules import EVERY, SITES, Rules, strongest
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


def site_of(url: str) -> str:
    """The site as the card and the allow list name it: its registrable host (an address stays whole), and a
    port other than the scheme's."""
    parts = urlsplit(url)
    return key_of(url) + (f":{parts.port}" if parts.port else "")


def host_of(url: str) -> str:
    """The whole host of an address, which may be another's place than its site's (crossing.others_pages)."""
    return urlsplit(url.removeprefix("blob:")).hostname or ""


# Sign-in, account and payment pages: never read on their own. Each kind by its hosts, its host's first label and its path.
_SECRET = {
    "sign in": (("accounts.google.com", "login.microsoftonline.com", "login.live.com", "appleid.apple.com", "idmsa.apple.com",
                 "passport.bilibili.com", "passport.baidu.com", "passport.weibo.com", "login.taobao.com", "login.tmall.com",
                 "passport.jd.com", "auth0.com", "okta.com", "github.com/login", "github.com/session"),
                frozenset({"login", "signin", "sign-in", "auth", "sso", "passport", "accounts", "id"}),
                re.compile(r"/(log-?in|sign-?in|sign-?up|register|oauth\d?|authorize|auth|sso|session|password)(/|$|\?)", re.I)),
    "payment": (("paypal.com", "checkout.stripe.com", "pay.google.com", "alipay.com", "pay.weixin.qq.com", "wx.tenpay.com",
                 "tenpay.com", "unionpay.com"),
                frozenset({"checkout", "pay", "payment", "payments", "billing", "wallet"}),
                re.compile(r"/(checkout|payment|pay|billing|wallet|cart/checkout)(/|$|\?)", re.I)),
    "account": (("account.microsoft.com",), frozenset({"account", "secure"}), re.compile(r"/(account)(/|$|\?)", re.I))}


def web(address: str) -> bool:
    return urlsplit(str(address)).scheme in ("http", "https")


def secret(address: str) -> bool:
    """A sign-in, account or payment address, by its host or its path."""
    return bool(secret_kind(address))


def secret_kind(address: str) -> str:
    """"sign in", "payment" or "account" for a secret address (`secret`), by its host first, then its path; "" for any other."""
    parts = urlsplit(str(address))
    host = (parts.hostname or "").lower()
    where = host + parts.path.lower()
    for kind, (hosts, labels, _path) in _SECRET.items():
        if host.split(".")[0] in labels or any(where == known or where.startswith(known + "/") or host == known
                                               or host.endswith("." + known) for known in hosts):
            return kind
    return next((kind for kind, (_hosts, _labels, path) in _SECRET.items() if path.search(parts.path or "/")), "")


def decision_among(rows, *names: str) -> str:
    """The strictest site row naming one of `names` or every site: how the browser and the network filter
    (shell/netproxy.py) both look a site up."""
    wanted = {name.lower() for name in names if name} | {EVERY}
    return strongest(row["decision"] for row in rows if row["key"].lower() in wanted)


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
        """The site's row, or the one for every site where that is stricter: "allow", "ask", "deny", or "" with neither."""
        return decision_among(self.table.rows("site"), site)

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
