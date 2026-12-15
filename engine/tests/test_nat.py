"""NAT MikroTik : bloc de règles netManager en fin de chaîne, reprise d'une règle manuelle sans
doublon, règles dynamiques / hotspot / defconf / manuelles intactes, garde-fous."""
from __future__ import annotations

import pytest

from test_firewall import OrderedRos
from test_mikrotik import rb4011

from netmanager_engine.sdk import ConnectionInfo, PluginError


def _nat():
    import nm_plugins.mikrotik.nat as nat  # chargé par le registre (fixture registry)
    return nat


NAT = "/ip/firewall/nat"
# extrait des règles réelles de MainGW (hotspot dynamique, defconf, redirections manuelles, boucle locale)
MAINGW_NAT = [
    {"chain": "dstnat", "action": "jump", "jump-target": "hotspot", "hotspot": "from-client", "dynamic": "true"},
    {"chain": "hotspot", "action": "redirect", "to-ports": "64872", "protocol": "udp", "dst-port": "53", "dynamic": "true"},
    {"chain": "unused-hs-chain", "action": "passthrough", "disabled": "true", "comment": "place hotspot rules here"},
    {"chain": "srcnat", "action": "masquerade", "out-interface-list": "WAN", "ipsec-policy": "out,none", "comment": "defconf: masquerade"},
    {"chain": "srcnat", "action": "masquerade", "src-address": "10.5.50.0/24", "comment": "masquerade hotspot network"},
    {"chain": "dstnat", "action": "dst-nat", "to-addresses": "192.168.130.129", "to-ports": "80", "protocol": "tcp",
     "in-interface": "ether1-WAN-KNET", "dst-port": "80", "log": "false", "log-prefix": "", "comment": "Public Web Server"},
    {"chain": "dstnat", "action": "dst-nat", "to-addresses": "192.168.130.121", "protocol": "tcp",
     "src-address-list": "ProxmoxSRV", "in-interface": "ether1-WAN-KNET", "dst-port": "137", "log": "false", "log-prefix": ""},
    {"chain": "dstnat", "action": "dst-nat", "to-addresses": "192.168.130.119", "dst-address": "185.215.14.104",
     "comment": "Internal Web server (Local loop)"},
    {"chain": "srcnat", "action": "src-nat", "to-addresses": "185.215.14.104", "src-address": "192.168.130.119"},
]


@pytest.fixture
def router(registry):
    t = rb4011()
    t[NAT] = [{".id": f"*{i + 1:X}", **r} for i, r in enumerate(MAINGW_NAT)]
    t["/interface/list"] = [{".id": "*L1", "name": "WAN"}, {".id": "*L2", "name": "LAN"}]
    t["/ip/firewall/filter"] = []
    t["/ip/firewall/address-list"] = []
    t["/interface/list/member"] = []
    fake = OrderedRos(t, {})
    p = registry.get("mikrotik").cls(ConnectionInfo(host="r"), client=fake)
    return p, fake


def ops(rules):
    return [{"op": "nat.sync", "rules": rules}, {"op": "nat.order", "rules": rules}]


def view(fake, chain):
    return [(r.get("comment") or r.get("action")) for r in fake.tables[NAT] if r.get("chain") == chain]


FORWARD = {"id": 4, "action": "dst-nat", "enabled": True, "in_interface": "ether1-WAN-KNET", "protocol": "tcp-udp",
           "dst_port": "3389", "to_addresses": "192.168.130.50", "to_ports": None, "comment": "Bureau à distance"}
MASQ = {"id": 5, "action": "masquerade", "enabled": True, "out_interface": "ether2-WAN-FREE", "src_address": "192.168.7.0/24",
        "protocol": "any", "comment": ""}


def test_state_origins_and_adoptable(router):
    p, _fake = router
    nat = p.firewall_state()["nat"]
    by = {r["id"]: r for r in nat}
    assert by["*1"]["origin"] == "hotspot" and by["*2"]["origin"] == "hotspot"
    assert by["*4"]["origin"] == "defconf" and not by["*4"]["adoptable"]  # ipsec-policy non géré
    assert "ipsec-policy" in by["*4"]["reason"]
    assert by["*5"]["origin"] == "hotspot"
    assert by["*6"]["adoptable"] and by["*6"]["rule"]["to_ports"] == "80"
    assert by["*7"]["adoptable"] and by["*7"]["rule"]["src_address_list"] == "ProxmoxSRV"
    assert by["*9"]["adoptable"] and by["*9"]["rule"]["action"] == "src-nat"
    assert p.firewall_state()["interface_lists"] == ["LAN", "WAN"]


def test_block_at_end_of_chain_others_untouched(router):
    p, fake = router
    before = {r[".id"]: dict(r) for r in fake.tables[NAT]}
    res = p.apply(ops([FORWARD, MASQ]))
    assert res.error is None, res.error
    # dstnat : hotspot dynamique et règles manuelles d'abord (priorité inchangée), puis le bloc netManager (tcp/udp)
    assert view(fake, "dstnat") == ["jump", "Public Web Server", "dst-nat", "Internal Web server (Local loop)",
                                    "nm#n4/tcp Bureau à distance", "nm#n4/udp Bureau à distance"]
    assert view(fake, "srcnat")[-1] == "nm#n5"
    for rid, row in before.items():  # aucune règle existante modifiée
        assert next(r for r in fake.tables[NAT] if r[".id"] == rid) == row
    added = next(r for r in fake.tables[NAT] if r.get("comment") == "nm#n4/udp Bureau à distance")
    assert added["to-addresses"] == "192.168.130.50" and added["dst-port"] == "3389" and added["protocol"] == "udp"
    # idempotent
    assert p.plan(ops([FORWARD, MASQ])) == []


def test_adopt_manual_rule_without_duplicate(router):
    p, fake = router
    rule = {"id": 9, "enabled": True, "adopt": "*6", **_nat().import_rule(fake.tables[NAT][5])}
    count = len(fake.tables[NAT])
    changes = p.plan(ops([rule])[:1])
    assert [c.action for c in changes] == ["set"] and changes[0].target_id == "*6"
    assert changes[0].params == {"comment": "nm#n9 Public Web Server"}
    assert "placée après 2 règle(s) manuelle(s)" in changes[0].description
    res = p.apply(ops([rule]))
    assert res.error is None, res.error
    assert len(fake.tables[NAT]) == count
    assert view(fake, "dstnat") == ["jump", "dst-nat", "Internal Web server (Local loop)", "nm#n9 Public Web Server"]
    # une fois reprise, la règle est reconnue par son commentaire (plus besoin de la référence)
    assert p.plan(ops([{**rule, "adopt": None}])) == []


def test_update_and_remove(router):
    p, fake = router
    p.apply(ops([FORWARD, MASQ]))
    changed = {**FORWARD, "protocol": "tcp", "to_ports": "3390", "enabled": False}
    changes = p.plan(ops([changed])[:1])
    # n4/tcp + n4/udp → n4 (deux suppressions, un ajout) ; n5 retirée de la liste → supprimée
    assert sorted(c.action for c in changes) == ["add", "remove", "remove", "remove"]
    res = p.apply(ops([changed]))
    assert res.error is None, res.error
    mine = [r for r in fake.tables[NAT] if str(r.get("comment", "")).startswith("nm#")]
    assert [r["comment"] for r in mine] == ["nm#n4 Bureau à distance"]
    assert mine[0]["to-ports"] == "3390" and mine[0]["disabled"] == "yes"


@pytest.mark.parametrize("bad, msg", [
    ({**FORWARD, "in_interface": None}, "interface d'entrée"),
    ({**FORWARD, "to_addresses": ""}, "adresse de traduction"),
    ({**MASQ, "out_interface": None}, "interface de sortie"),
    ({**FORWARD, "protocol": "any"}, "protocole"),
    ({"id": 6, "action": "redirect", "in_interface_list": "LAN", "protocol": "udp", "dst_port": "53"}, "port du routeur"),
])
def test_guards(router, bad, msg):
    p, _fake = router
    with pytest.raises(PluginError, match=msg):
        p.plan(ops([bad])[:1])


def test_adoptable_rules(registry):
    assert _nat().adoptable({"chain": "dstnat", "action": "dst-nat", "to-addresses": "1.2.3.4", "in-interface": "x", "log": "true"}) \
        == "journalisation activée"
    assert _nat().adoptable({"chain": "srcnat", "action": "dst-nat"}).startswith("action")
    assert _nat().adoptable({"chain": "dstnat", "action": "dst-nat", "dynamic": "true"}) == "règle dynamique ou du hotspot"
    assert _nat().adoptable({"chain": "dstnat", "action": "dst-nat", "to-addresses": "1.2.3.4", "in-interface": "x",
                      "connection-mark": "m"}) == "paramètre non géré : connection-mark"


def test_adopt_whole_chain_keeps_order(router):
    """Reprendre toutes les règles manuelles d'une chaîne, dans l'ordre du routeur : ordre et comportement inchangés."""
    p, fake = router
    rows = {r[".id"]: r for r in fake.tables[NAT]}
    rules = [{"id": 20 + i, "enabled": True, "adopt": rid, **_nat().import_rule(rows[rid])} for i, rid in enumerate(["*6", "*7", "*8"])]
    changes = p.plan(ops(rules)[:1])
    assert all(c.action == "set" and "placée après" not in c.description for c in changes)
    res = p.apply(ops(rules))
    assert res.error is None, res.error
    assert view(fake, "dstnat") == ["jump", "nm#n20 Public Web Server", "nm#n21", "nm#n22 Internal Web server (Local loop)"]
    assert not [c for c in fake.calls if c[1] == "move"]  # aucun déplacement


# ---------------------------------------------------------------- listes d'adresses
ADDR = "/ip/firewall/address-list"


@pytest.fixture
def lists_router(router):
    p, fake = router
    fake.tables[ADDR] = [
        {".id": "*3", "list": "ProxmoxSRV", "address": "51.159.20.83", "dynamic": "false", "disabled": "false"},
        {".id": "*4", "list": "ProxmoxSRV", "address": "51.159.20.77", "dynamic": "false", "disabled": "false"},
        {".id": "*5", "list": "ProxmoxSRV", "address": "51.159.20.90", "dynamic": "true", "timeout": "1h"},
        {".id": "*6", "list": "Autre", "address": "10.0.0.1", "dynamic": "false"},
    ]
    return p, fake


def lop(lists):
    return [{"op": "address_list.sync", "lists": lists}]


def test_address_list_state(lists_router):
    p, _fake = lists_router
    st = p.firewall_state()["address_list_entries"]
    assert st["ProxmoxSRV"]["total"] == 3 and st["ProxmoxSRV"]["dynamic"] == 1
    assert [e["address"] for e in st["ProxmoxSRV"]["entries"]] == ["51.159.20.83", "51.159.20.77", "51.159.20.90"]


def test_address_list_adopted_unchanged_then_edited(lists_router):
    p, fake = lists_router
    same = {"ProxmoxSRV": [{"address": "51.159.20.83/32", "comment": "", "enabled": True},
                           {"address": "51.159.20.77", "comment": "", "enabled": True}]}
    assert p.plan(lop(same)) == []  # reprise : rien à changer ; l'entrée dynamique est ignorée
    edited = {"ProxmoxSRV": [{"address": "51.159.20.83", "comment": "Proxmox 1", "enabled": True},
                             {"address": "51.159.20.100", "comment": "Proxmox 3", "enabled": False}]}
    changes = p.plan(lop(edited))
    assert sorted((c.action, c.target_id) for c in changes) == [("add", None), ("remove", "*4"), ("set", "*3")]
    assert changes[-1].action == "remove"  # retraits en dernier
    res = p.apply(lop(edited))
    assert res.error is None, res.error
    rows = {r["address"]: r for r in fake.tables[ADDR]}
    assert "51.159.20.77" not in rows and rows["51.159.20.83"]["comment"] == "Proxmox 1"
    assert rows["51.159.20.100"]["disabled"] == "yes" and rows["51.159.20.90"]["dynamic"] == "true"
    assert rows["10.0.0.1"]["list"] == "Autre"  # liste non gérée intacte
    assert p.plan(lop(edited)) == []


def test_address_list_reserved_names(lists_router):
    p, _fake = lists_router
    with pytest.raises(PluginError, match="refusé"):
        p.plan(lop({"nm-g3": []}))


def test_clear_field_uses_unset_and_revert_restores(router):
    """Adresse de destination retirée d'une règle : RouterOS refuse `dst-address=""` → `unset` ; en cas d'échec
    plus loin, l'annulation remet l'adresse (cas « Public NAS » de MainGW)."""
    p, fake = router
    nas = {"id": 15, "action": "dst-nat", "enabled": True, "in_interface": "ether1-WAN-KNET", "dst_address": "185.215.14.104",
           "protocol": "tcp", "dst_port": "5000", "to_addresses": "192.168.130.121", "to_ports": "5000", "comment": "Public NAS"}
    assert p.apply(ops([nas])).error is None
    cleared = {**nas, "dst_address": None}
    changes = p.plan(ops([cleared])[:1])
    assert "/ip/firewall/nat/unset numbers=" in changes[0].command_text() and "value-name=dst-address" in changes[0].command_text()
    res = p.apply(ops([cleared]))
    assert res.error is None, res.error
    row = fake.row(NAT, comment="nm#n15 Public NAS")
    assert "dst-address" not in row and row["in-interface"] == "ether1-WAN-KNET"
    assert any(c[1] == "unset" and c[2]["value-name"] == "dst-address" for c in fake.calls)

    # échec après l'effacement : l'adresse est remise
    p.apply(ops([nas]))
    fake.fail_on = (NAT, "add")
    res = p.apply(ops([cleared, FORWARD]))
    assert res.error and res.rolled_back
    assert fake.row(NAT, comment="nm#n15 Public NAS")["dst-address"] == "185.215.14.104"
