"""A site's Never allow row (safety/rules.py) is read before anything a gate would do there, whatever other row of theirs
names the site: it outweighs Always allow on every site, and Always allow for that site never outweighs a row that closes
every one. A no from an earlier version stands as such a row (tests/floors/asked/test_general_site_switches.py)."""
from __future__ import annotations

import pytest

from mibo.rules import EVERY, Rules
from mibo.web import gate

SITE = "example.com"


@pytest.mark.parametrize("every, one, holds", [
    ("", "deny", "deny"), ("allow", "deny", "deny"), ("deny", "allow", "deny"), ("deny", "", "deny"), ("ask", "allow", "ask"),
    ("allow", "ask", "ask"), ("", "allow", "allow"), ("", "", "")])
def test_the_stricter_row_holds_and_a_closed_site_is_let_through_by_none(tmp_path, every, one, holds, guard_set):
    table = Rules(tmp_path)
    for key, decision in ((EVERY, every), (SITE, one)):
        if decision:
            table.put({"kind": "site", "key": key, "decision": decision, "by": "settings"})
    allowed = gate.Allowed(tmp_path)
    assert allowed.decision(SITE) == holds
    assert allowed.skips(SITE) is (holds == "allow")


def test_a_row_put_after_a_yes_holds_from_the_next_look(tmp_path):
    allowed = gate.Allowed(tmp_path)
    allowed.set(SITE, True)
    assert allowed.decision(SITE) == "allow"
    Rules(tmp_path).put({"kind": "site", "key": SITE, "decision": "deny", "by": "settings"})
    assert allowed.decision(SITE) == "deny" and not allowed.skips(SITE)
