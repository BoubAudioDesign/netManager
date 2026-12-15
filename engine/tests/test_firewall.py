"""Pare-feu MikroTik : bloc de règles netManager placé après les règles d'état, sans toucher aux règles
par défaut, du hotspot ni manuelles ; groupes d'adresses / de ports ; anti-verrouillage ; ordre."""
from __future__ import annotations

import pytest

from conftest import FakeRos
from test_mikrotik import rb4011

from netmanager_engine.sdk import ConnectionInfo, PluginError

# extrait des règles réelles de MainGW (hotspot dynamique, defconf, règles manuelles)
MAINGW_FILTER = [
    {"chain": "forward", "action": "passthrough", "comment": "special dummy rule to show fasttrack counters", "dynamic": "true"},
    {"chain": "forward", "action": "jump", "hotspot": "from-client,!auth", "jump-target": "hs-unauth", "dynamic": "true"},
    {"chain": "input", "action": "jump", "hotspot": "from-client", "jump-target": "hs-input", "dynamic": "true"},
    {"chain": "hs-unauth", "action": "reject", "dynamic": "true"},
    {"chain": "input", "action": "accept", "in-interface": "ether1-WAN", "protocol": "udp", "dst-port": "13232"},
    {"chain": "input", "action": "accept", "connection-state": "established,related,untracked", "comment": "defconf: accept established,related,untracked"},
    {"chain": "input", "action": "drop", "connection-state": "invalid", "comment": "defconf: drop invalid"},
    {"chain": "input", "action": "accept", "protocol": "icmp", "comment": "defconf: accept ICMP"},
    {"chain": "input", "action": "drop", "in-interface-list": "!LAN", "comment": "defconf: drop all not coming from LAN"},
    {"chain": "forward", "action": "accept", "in-interface": "vlan-BOEUF", "disabled": "true"},
    {"chain": "forward", "action": "fasttrack-connection", "connection-state": "established,related", "comment": "defconf: fasttrack"},
    {"chain": "forward", "action": "accept", "connection-state": "established,related,untracked", "comment": "defconf: accept established,related, untracked"},
    {"chain": "forward", "action": "drop", "connection-state": "invalid", "comment": "defconf: drop invalid"},
    {"chain": "forward", "action": "drop", "connection-state": "new", "in-interface-list": "WAN", "comment": "defconf: drop all from WAN not DSTNATed"},
]


class OrderedRos(FakeRos):
    """FakeRos respectant place-before et move (ordre des règles)."""

    def add(self, path, **params):
        place = params.pop("place-before", None)
        rid = super().add(path, **params)
        if place:
            rows = self.tables[path]
            row = rows.pop()
            idx = next(i for i, r in enumerate(rows) if r[".id"] == place)
            rows.insert(idx, row)
        return rid

    def call(self, path, command, **params):
        if command == "move":
            rows = self.tables[path]
            row = next(r for r in rows if r[".id"] == params["numbers"])
            rows.remove(row)
            dest = params.get("destination")
            idx = next((i for i, r in enumerate(rows) if r[".id"] == dest), len(rows))
            rows.insert(idx, row)
            return []
        return super().call(path, command, **params)


@pytest.fixture
def router(registry):
    t = rb4011()
    t["/ip/firewall/filter"] = [{".id": f"*{i + 1:X}", **r} for i, r in enumerate(MAINGW_FILTER)]
    t["/ip/firewall/address-list"] = [{".id": "*A1", "list": "ProxmoxSRV", "address": "10.0.0.5"}]
    t["/interface/list"] = [{".id": "*L1", "name": "WAN"}, {".id": "*L2", "name": "LAN"}]
    t["/interface/list/member"] = [{".id": "*M1", "list": "WAN", "interface": "ether1-WAN"}]
    fake = OrderedRos(t, {})
    p = registry.get("mikrotik").cls(ConnectionInfo(host="r"), client=fake)
    return p, fake


def op(rules, manager="192.168.130.105"):
    base = {"rules": rules, "manager": manager}
    return [{"op": "firewall.sync", **base}, {"op": "firewall.order", **base}]


RULE_DROP = {"id": 7, "chain": "forward", "action": "drop", "enabled": True, "in_interface": "vlan6-Wifi-Public",
             "src": {"type": "any"}, "dst": {"type": "list", "value": "ProxmoxSRV"}, "protocol": "tcp-udp", "ports": "22,3389",
             "comment": "Wifi public : pas d'accès admin"}
RULE_OK = {"id": 8, "chain": "forward", "action": "accept", "enabled": True, "in_interface": "vlan130-DMZ",
           "src": {"type": "address", "value": "192.168.130.0/24"}, "dst": {"type": "any"}, "protocol": "any", "comment": ""}


def chain_view(fake, chain):
    return [(r.get("comment") or r.get("action")) for r in fake.tables["/ip/firewall/filter"] if r["chain"] == chain]


def test_state_origins(router):
    p, _ = router
    st = p.firewall_state()
    origins = {r["origin"] for r in st["rules"]}
    assert {"hotspot", "dynamic", "defconf", "manual"} <= origins
    assert p.facts().extra["firewall"] is True


def test_block_placed_after_state_rules_and_untouched_others(router):
    p, fake = router
    before = [dict(r) for r in fake.tables["/ip/firewall/filter"]]
    res = p.apply(op([RULE_DROP, RULE_OK]))
    assert res.applied, res.error
    fwd = chain_view(fake, "forward")
    i_inv, i_wan = fwd.index("defconf: drop invalid"), fwd.index("defconf: drop all from WAN not DSTNATed")
    block = fwd[i_inv + 1:i_wan]
    assert block == ["nm#7/tcp Wifi public : pas d'accès admin", "nm#7/udp Wifi public : pas d'accès admin", "nm#8"]
    # règles hotspot / defconf / manuelles intactes
    for r in before:
        assert r in fake.tables["/ip/firewall/filter"]
    lists = [(e["list"], e["address"]) for e in fake.tables["/ip/firewall/address-list"]]
    assert lists == [("ProxmoxSRV", "10.0.0.5")]  # liste du routeur citée, pas modifiée
    drop = next(r for r in fake.tables["/ip/firewall/filter"] if r.get("comment", "").startswith("nm#7/tcp"))
    assert drop["dst-address-list"] == "ProxmoxSRV" and drop["dst-port"] == "22,3389" and drop["protocol"] == "tcp"
    # idempotent
    assert p.plan(op([RULE_DROP, RULE_OK])) == []


def test_update_remove_and_reorder(router):
    p, fake = router
    assert p.apply(op([RULE_DROP, RULE_OK])).applied
    # ordre inversé, règle 7 désactivée
    disabled = {**RULE_DROP, "enabled": False}
    assert p.apply(op([RULE_OK, disabled])).applied
    fwd = chain_view(fake, "forward")
    i = fwd.index("nm#8")
    assert fwd[i + 1].startswith("nm#7/tcp") and fwd[i + 3] == "defconf: drop all from WAN not DSTNATed"
    assert next(r for r in fake.tables["/ip/firewall/filter"] if r.get("comment", "").startswith("nm#7/tcp"))["disabled"] == "yes"
    # suppression : seules les règles netManager disparaissent
    assert p.apply(op([])).applied
    assert not any(str(r.get("comment", "")).startswith("nm#") for r in fake.tables["/ip/firewall/filter"])
    assert len(fake.tables["/ip/firewall/filter"]) == len(MAINGW_FILTER)


def test_input_block_gets_management_protection(router):
    p, fake = router
    deny = {"id": 9, "chain": "input", "action": "drop", "enabled": True, "in_interface": "vlan6-Wifi-Public",
            "src": {"type": "any"}, "dst": {"type": "any"}, "protocol": "any"}
    assert p.apply(op([deny])).applied
    inp = chain_view(fake, "input")
    i = inp.index("defconf: drop invalid")
    assert inp[i + 1].startswith("nm#mgmt") and inp[i + 2] == "nm#9" and inp[i + 3] == "defconf: accept ICMP"
    mgmt = next(r for r in fake.tables["/ip/firewall/filter"] if r.get("comment", "").startswith("nm#mgmt"))
    assert mgmt["src-address"] == "192.168.130.105" and mgmt["dst-port"] == "8728,8729"


def test_ports_require_protocol(router):
    p, _ = router
    bad = {**RULE_OK, "protocol": "any", "ports": "80"}
    with pytest.raises(PluginError):
        p.plan(op([bad])[:1])


def test_comments_are_latin1_safe(router):
    from nm_plugins.mikrotik.firewall import ros_text
    assert ros_text("Accès réservé – 5 € “VIP” 🙂") == 'Accès réservé - 5 EUR "VIP" ?'
    p, _ = router
    rule = {**RULE_OK, "comment": "Règle œuvre → test"}
    [ch] = [c for c in p.plan(op([rule])[:1]) if c.action == "add"]
    ch.params["comment"].encode("latin-1")  # envoyable sans erreur
    mgmt_rule = {"id": 9, "chain": "input", "action": "drop", "enabled": True, "src": {"type": "any"}, "dst": {"type": "any"}, "protocol": "any"}
    for c in p.plan(op([mgmt_rule])[:1]):
        str(c.params.get("comment", "")).encode("latin-1")


def test_reorder_only_is_previewed(router):
    """Réorganisation seule : firewall.sync ne voit rien, firewall.order propose les déplacements."""
    p, fake = router
    assert p.apply(op([RULE_DROP, RULE_OK], {"3": ["10.0.0.0/24"]})).applied
    ops = op([RULE_OK, RULE_DROP], {"3": ["10.0.0.0/24"]})
    assert p.plan(ops[:1]) == []
    moves = p.plan(ops[1:])
    assert moves and all(c.command == "move" for c in moves)


def test_zones_as_interface_lists(router):
    """Zones (façon UniFi) : listes d'interfaces nm-z<id>, règles in/out-interface-list ; WAN/LAN intacts."""
    p, fake = router
    zones = {"1": {"name": "Invités", "interfaces": ["vlan11-guest", "vlan6-Wifi-Public"]},
             "2": {"name": "Internet", "interfaces": ["ether1-WAN"]}}
    block_guest_to_lan = {"id": 20, "chain": "forward", "action": "drop", "enabled": True, "src_zone": 1, "dst_zone": 3,
                          "src": {"type": "any"}, "dst": {"type": "any"}, "protocol": "any"}
    allow_guest_web = {"id": 21, "chain": "forward", "action": "accept", "enabled": True, "src_zone": 1, "dst_zone": 2,
                       "src": {"type": "any"}, "dst": {"type": "any"}, "protocol": "tcp", "ports": "80,443"}
    guest_to_router = {"id": 22, "chain": "input", "action": "drop", "enabled": True, "src_zone": 1,
                       "src": {"type": "any"}, "dst": {"type": "any"}, "protocol": "any"}
    zones["3"] = {"name": "LAN", "interfaces": ["bridge"]}
    base = {"rules": [allow_guest_web, block_guest_to_lan, guest_to_router], "zones": zones, "manager": "192.168.130.105"}
    res = p.apply([{"op": "firewall.sync", **base}, {"op": "firewall.order", **base}])
    assert res.applied, res.error
    names = {r["name"] for r in fake.tables["/interface/list"]}
    assert {"nm-z1", "nm-z2", "nm-z3", "WAN", "LAN"} <= names
    members = {(m["list"], m["interface"]) for m in fake.tables["/interface/list/member"]}
    assert ("nm-z1", "vlan11-guest") in members and ("WAN", "ether1-WAN") in members
    r20 = next(r for r in fake.tables["/ip/firewall/filter"] if r.get("comment") == "nm#20")
    assert r20["in-interface-list"] == "nm-z1" and r20["out-interface-list"] == "nm-z3"
    r22 = next(r for r in fake.tables["/ip/firewall/filter"] if r.get("comment") == "nm#22")
    assert r22["chain"] == "input" and r22["in-interface-list"] == "nm-z1" and "out-interface-list" not in r22
    # zone vidée puis supprimée : ses membres et sa liste disparaissent, après les règles qui l'utilisaient
    base2 = {"rules": [], "zones": {}, "manager": "192.168.130.105"}
    assert p.apply([{"op": "firewall.sync", **base2}]).applied
    assert {r["name"] for r in fake.tables["/interface/list"]} == {"WAN", "LAN"}
    assert {(m["list"], m["interface"]) for m in fake.tables["/interface/list/member"]} == {("WAN", "ether1-WAN")}


def test_limited_zone_policy(router):
    """Politique « limitée » : une autorisation par service (ICMP sans port, TCP+UDP dédoublé), puis blocage du reste."""
    from netmanager_engine.jobs import _limited_policy
    p, fake = router
    zones_db = {1: {"id": 1, "name": "Invités", "kind": "custom"}, 9: {"id": 9, "name": "Routeur", "kind": "gateway"}}
    services = {3: {"id": 3, "name": "DNS", "protocol": "tcp-udp", "ports": "53"},
                4: {"id": 4, "name": "Ping", "protocol": "icmp", "ports": ""}}
    policy = {"id": 30, "is_zone_default": 1, "action": "limited", "enabled": 1, "chain": "input",
              "src_zone_id": 1, "dst_zone_id": 9, "services": "[3, 4]"}
    rules = _limited_policy(policy, zones_db, services)
    assert [r["id"] for r in rules] == ["30s3", "30s4", 30]
    assert all(r["chain"] == "input" and r["dst_zone"] is None for r in rules)
    base = {"rules": rules, "zones": {"1": {"name": "Invités", "interfaces": ["vlan11-guest"]}}, "manager": "192.168.130.105"}
    res = p.apply([{"op": "firewall.sync", **base}, {"op": "firewall.order", **base}])
    assert res.applied, res.error
    mine = [r for r in fake.tables["/ip/firewall/filter"] if str(r.get("comment", "")).startswith("nm#")]
    keys = [r["comment"].split()[0] for r in mine]
    assert keys == ["nm#mgmt", "nm#30s3/tcp", "nm#30s3/udp", "nm#30s4", "nm#30"]
    icmp = mine[3]
    assert icmp["protocol"] == "icmp" and "dst-port" not in icmp and icmp["action"] == "accept"
    assert mine[-1]["action"] == "drop" and mine[-1]["in-interface-list"] == "nm-z1"
    # nouvelle application identique : rien à changer
    assert not p.apply([{"op": "firewall.sync", **base}, {"op": "firewall.order", **base}], dry_run=True).changes


def test_router_address_list_in_rule(router):
    """Source / destination = liste d'adresses du routeur (par son nom), sans groupe netManager."""
    p, fake = router
    rule = {**RULE_OK, "id": 9, "src": {"type": "list", "value": "ProxmoxSRV"}, "dst": {"type": "list", "value": "Serveurs"}}
    res = p.apply(op([rule]))
    assert res.error is None, res.error
    mine = next(r for r in fake.tables["/ip/firewall/filter"] if str(r.get("comment", "")).startswith("nm#9"))
    assert mine["src-address-list"] == "ProxmoxSRV" and mine["dst-address-list"] == "Serveurs"
    assert not any(str(e.get("list", "")).startswith("nm-g") for e in fake.tables["/ip/firewall/address-list"])
    with pytest.raises(PluginError, match="réservée"):
        p.plan(op([{**rule, "src": {"type": "list", "value": "nm-g3"}}])[:1])


def test_old_address_groups_removed(router):
    """Anciens groupes d'adresses netManager (listes nm-g<id>) : retirés ; les autres listes restent."""
    p, fake = router
    fake.tables["/ip/firewall/address-list"] += [{".id": "*G1", "list": "nm-g3", "address": "10.0.0.0/24"},
                                                 {".id": "*G2", "list": "nm-g3", "address": "10.9.9.9", "dynamic": "true"}]
    changes = p.plan(op([RULE_OK])[:1])
    assert [(c.action, c.target_id) for c in changes if c.path == "/ip/firewall/address-list"] == [("remove", "*G1")]
    assert changes[-1].target_id == "*G1"  # après les règles
