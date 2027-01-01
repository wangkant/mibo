"""Windows' rule for a command held to the network filter (shell/netguard.py `specs`, confine.PROXIED_SID): with the hardening
on, its token reaches the filter's port on loopback and nothing else, as Codex's sandbox account reaches only its proxy's
ports. The filters are read as they would be written; none is added to this computer."""
from __future__ import annotations

from mibo.shell import confine, netguard, netproxy
from mibo.shell import run as running

USER = "S-1-5-21-1004336348-1177238915-682003330-1001"


def _evaluated(specs: dict, layer: str, sids: set[str], address: int, port: int) -> str:
    """The first filter of a layer that matches a token carrying `sids` and connecting to `address` and `port`, weight first,
    as Windows' filter engine picks it in one sublayer: its action."""
    for (name, _), spec in sorted(specs.items(), key=lambda item: -item[1]["weight"]):
        if name != layer:
            continue
        entries = spec["sddl"].removeprefix("D:").strip("()").split(")(")
        denied = any(entry.startswith("D;;CC;;;") and entry.rsplit(";", 1)[1] in sids for entry in entries)
        granted = any(entry.startswith("A;;CC;;;") and entry.rsplit(";", 1)[1] in sids for entry in entries)
        given = {netguard.CONDITION_REMOTE_ADDRESS: address, netguard.CONDITION_REMOTE_PORT: port}
        if granted and not denied and all(given[field] == value for field, _, value in spec["conditions"]):
            return "permit" if spec["permit"] else "block"
    return "none"


def test_a_token_held_to_the_filter_reaches_its_port_on_loopback_alone():
    specs = netguard.specs(USER)
    port = netproxy.port_for(USER)
    proxied = {USER, *confine.sids("change", True, proxied=True)}
    assert _evaluated(specs, "connect4", proxied, netguard.LOOPBACK, port) == "permit"
    assert _evaluated(specs, "connect4", proxied, netguard.LOOPBACK, port + 1) == "block"
    assert _evaluated(specs, "connect4", proxied, 0x5DB8D70E, 443) == "block"
    for layer in ("connect6", "accept4", "accept6"):
        assert _evaluated(specs, layer, proxied, netguard.LOOPBACK, port) == "block", layer


def test_a_command_offline_stays_off_even_the_filter_s_port_and_one_online_not_held_reaches_everything():
    specs = netguard.specs(USER)
    port = netproxy.port_for(USER)
    offline = {USER, *confine.sids("change", False)}
    assert _evaluated(specs, "connect4", offline, netguard.LOOPBACK, port) == "block"
    online = {USER, *confine.sids("change", True)}
    assert _evaluated(specs, "connect4", online, 0x5DB8D70E, 443) == "permit"
    assert _evaluated(specs, "connect6", online, 0, 443) == "permit"


def test_the_filter_s_rule_is_the_account_s_own_and_earlier_keys_have_none():
    assert (*netguard.PROXY,) in netguard.keys(USER)
    assert netguard.PROXY not in netguard.FIRST
    proxy = netguard.specs(USER)[netguard.PROXY]
    assert proxy["conditions"] == [(netguard.CONDITION_REMOTE_ADDRESS, netguard.FWP_UINT32, netguard.LOOPBACK),
                                   (netguard.CONDITION_REMOTE_PORT, netguard.FWP_UINT16, netproxy.port_for(USER))]
    other = "S-1-5-21-1004336348-1177238915-682003330-1004"
    assert netguard.keys(other)[netguard.PROXY] != netguard.keys(USER)[netguard.PROXY]


def test_which_tokens_carry_the_filter_s_sid():
    held = confine.PROXIED_SID
    assert held in confine.sids("change", True, proxied=True)
    assert held in confine.sids("install", True, proxied=True)
    for tier, online in (("read", False), ("scratch", True), ("change", False), ("program", True)):
        assert held not in confine.sids(tier, online, proxied=True), tier
    assert held not in confine.sids("change", True) and held not in confine.sids("change", True, server=True)
    assert [running.Spare.kind(*given) for given in (("change", True, True), ("install", True, True), ("change", True),
                                                     ("install", True), ("read", False, True))] == [
        "online-proxied", "install-proxied", "online", "install", "read"]
    assert {kind for kind, (_, _, proxied) in running.Spare.KINDS.items() if proxied} == {"online-proxied", "install-proxied"}
