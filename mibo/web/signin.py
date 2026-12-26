"""The big platforms as data (signin_sites.json): how people call them, their front page and their sign-in, and which
addresses are a sign-in flow's own."""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

SITES = Path(__file__).with_name("signin_sites.json")
# A sign-in flow's own address (a host or a path), left once the person is in.
SIGNIN_HOST = frozenset({"login", "signin", "passport", "sso", "auth", "accounts", "account", "id", "idp"})
SIGNIN_PATH = re.compile(r"/(log-?in|sign-?in|sso|oauth\d?|authorize|auth|passport|session|challenge|2fa|mfa|otp|"
                         r"verify|checkpoint)(/|$|\?|\.)", re.IGNORECASE)


def in_flow(url: str) -> bool:
    """The address is a sign-in flow's own (its host or its path says so)."""
    parts = urlsplit(url)
    return (parts.hostname or "").split(".")[0] in SIGNIN_HOST or bool(SIGNIN_PATH.search(parts.path or "/"))


@functools.lru_cache(maxsize=1)
def hints() -> tuple[dict, ...]:
    return tuple(row for row in json.loads(SITES.read_text(encoding="utf-8"))["sites"] if isinstance(row, dict))


def find(words: str) -> dict:
    """The hinted site the person named ("Douyin", "Bilibili", "Gmail", "douyin.com"), or {}."""
    said = " ".join(str(words or "").lower().split())
    if not said:
        return {}
    for row in hints():
        names = [row["name"].get("zh", ""), row["name"].get("en", ""), *row.get("also", [])]
        if any(said == n.lower() or said.replace(" ", "") == n.lower().replace(" ", "") for n in names if n):
            return row
    host = urlsplit(said if "://" in said else f"https://{said}").hostname or ""
    return next((row for row in hints() if host and (host == row["site"] or host.endswith("." + row["site"]))
                 and urlsplit(row["home"]).hostname == host), {}) or next(
        (row for row in hints() if host and (host == row["site"] or host.endswith("." + row["site"]))), {})
