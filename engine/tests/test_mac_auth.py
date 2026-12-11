"""Authentification MAC (RADIUS) : opérations port.set_mac_auth et macvlan.sync sur chaque plug-in."""
from __future__ import annotations

import pytest

from netmanager_engine.sdk import GuardrailError, PluginError

from test_hp import CW, CW_INVALID, PC, make
from test_mikrotik import crs118, rb4011

RADIUS = {"server": "192.168.130.105", "secret": "S3cr3t-Radius"}
ENDPOINTS = [{"mac": "AA:BB:CC:00:00:01", "vlan": 30}, {"mac": "AA:BB:CC:00:00:02", "vlan": 10}]


def op(iface, enabled=True, **kw):
    return {"op": "port.set_mac_auth", "interface": iface, "enabled": enabled, "radius": RADIUS, "endpoints": ENDPOINTS, **kw}


# ------------------------------------------------------------------ MikroTik RouterOS 7 (dot1x)
def test_mikrotik_dot1x_mac_auth(make_plugin):
    t = rb4011()
    t.update({"/radius": [], "/interface/dot1x/server": []})
    p, fake = make_plugin(t)
    assert p.facts().extra["mac_auth_supported"]
    changes = p.plan([op("ether4")])
    assert [c.path for c in changes] == ["/radius", "/interface/dot1x/server"]
    assert "S3cr3t" not in " ".join(c.command_text() for c in changes)  # secret masqué
    assert p.apply([op("ether4")]).applied
    srv = fake.row("/interface/dot1x/server", interface="ether4")
    assert srv["auth-types"] == "mac-auth" and srv["mac-auth-mode"] == "mac-as-username-and-password"
    assert fake.row("/radius", address="192.168.130.105")["service"] == "dot1x"
    p2 = type(p)(p.conn, client=fake)
    assert {i.name for i in p2.collect().interfaces if i.mac_auth} == {"ether4"}
    assert p2.plan([op("ether4")]) == []  # déjà actif
    assert p2.apply([op("ether4", enabled=False)]).applied
    assert fake.row("/interface/dot1x/server", interface="ether4") is None


def test_mikrotik_mac_auth_guard_and_missing_radius(make_plugin):
    t = rb4011()
    t.update({"/radius": [], "/interface/dot1x/server": []})
    p, _ = make_plugin(t)
    with pytest.raises(GuardrailError):
        p.plan([op("ether1")])  # trunk montant
    with pytest.raises(PluginError):
        p.plan([{"op": "port.set_mac_auth", "interface": "ether4", "enabled": True}])


# ------------------------------------------------------------------ CRS1xx (RouterOS 6) : émulation
def test_crs_mac_auth_emulated_by_macvlan(make_plugin):
    t = crs118()
    t["/interface/ethernet/switch/mac-based-vlan"] = [
        {"src-mac-address": "AA:BB:CC:00:00:02", "new-customer-vid": 20, "comment": "netManager"},
        {"src-mac-address": "AA:BB:CC:00:00:99", "new-customer-vid": 20, "comment": "netManager"},
        {"src-mac-address": "11:11:11:11:11:11", "new-customer-vid": 20},  # entrée manuelle : conservée
    ]
    p, fake = make_plugin(t)
    assert p.facts().extra["mac_auth_supported"]
    assert p.apply([op("ether2")]).applied
    mbv = {r["src-mac-address"]: r["new-customer-vid"] for r in fake.tables["/interface/ethernet/switch/mac-based-vlan"]}
    assert mbv == {"AA:BB:CC:00:00:01": 30, "AA:BB:CC:00:00:02": 10, "11:11:11:11:11:11": 20}
    assert fake.row("/interface/ethernet/switch/port", name="ether2")["allow-fdb-based-vlan-translate"] is True
    assert p.apply([{"op": "macvlan.sync", "entries": []}]).applied  # plus aucun device autorisé
    assert [r["src-mac-address"] for r in fake.tables["/interface/ethernet/switch/mac-based-vlan"]] == ["11:11:11:11:11:11"]


# ------------------------------------------------------------------ ProCurve
def test_procurve_mac_auth(registry):
    p, fake = make(registry, "procurve", PC)
    [ch] = p.plan([op("3")])
    assert ch.params["commands"] == ['radius-server host 192.168.130.105 key "S3cr3t-Radius"', "aaa port-access mac-based 3"]
    assert "S3cr3t" not in ch.command_text() and ch.before["commands"][0] == "no aaa port-access mac-based 3"
    with pytest.raises(GuardrailError):
        p.plan([op("24")])
    outputs = dict(PC)
    outputs["show running-config"] += "radius-server host 192.168.130.105 key \"x\"\naaa port-access mac-based 3-4\n"
    p, _ = make(registry, "procurve", outputs)
    assert {i.name for i in p.interfaces() if i.mac_auth} == {"3", "4"}
    assert p.plan([op("3")]) == []
    [ch] = p.plan([op("6")])
    assert ch.params["commands"] == ["aaa port-access mac-based 6"]  # serveur RADIUS déjà déclaré


# ------------------------------------------------------------------ Comware 7
def test_comware_mac_auth(registry):
    p, fake = make(registry, "comware", CW, CW_INVALID)
    assert p.facts().extra["mac_auth_supported"]
    [ch] = p.plan([op("GigabitEthernet1/0/1")])
    cmds = ch.params["commands"]
    assert cmds[:4] == ["radius scheme netmanager", "primary authentication 192.168.130.105 key simple S3cr3t-Radius",
                        "user-name-format without-domain", "quit"]
    assert "mac-authentication domain netmanager" in cmds and "mac-authentication" in cmds
    assert cmds[-3:] == ["interface GigabitEthernet1/0/1", "mac-authentication", "quit"]
    assert ch.before["commands"][:3] == ["interface GigabitEthernet1/0/1", "undo mac-authentication", "quit"]
    assert ch.before["commands"][-1] == "undo radius scheme netmanager"
    assert "S3cr3t" not in ch.command_text()
    with pytest.raises(PluginError):
        p.plan([op("GigabitEthernet1/0/3", force=True)])  # trunk


def test_comware_mac_auth_already_configured(registry):
    outputs = dict(CW)
    outputs["display current-configuration"] = outputs["display current-configuration"].replace(
        "#\nreturn", "#\n mac-authentication\n mac-authentication domain netmanager\n#\nradius scheme netmanager\n"
        " primary authentication 192.168.130.105\n#\ndomain netmanager\n authentication lan-access radius-scheme netmanager\n#\n"
        "interface GigabitEthernet1/0/4\n mac-authentication\n#\nreturn")
    p, _ = make(registry, "comware", outputs, CW_INVALID)
    assert {i.name for i in p.interfaces() if i.mac_auth} == {"GigabitEthernet1/0/4"}
    [ch] = p.plan([op("GigabitEthernet1/0/1")])
    assert ch.params["commands"] == ["interface GigabitEthernet1/0/1", "mac-authentication", "quit"]


def _cw_configured(global_on: bool):
    """Comware avec schéma, domaine et port GE1/0/4 en authentification MAC ; activation globale au choix."""
    outputs = dict(CW)
    glob = " mac-authentication\n" if global_on else ""
    outputs["display current-configuration"] = outputs["display current-configuration"].replace(
        "#\nreturn", f"#\n{glob} mac-authentication domain netmanager\n#\nradius scheme netmanager\n"
        " primary authentication 192.168.130.105\n#\ndomain netmanager\n authentication lan-access radius-scheme netmanager\n#\n"
        "interface GigabitEthernet1/0/4\n mac-authentication\n#\nreturn")
    return outputs


def test_comware_mac_auth_global_lost(registry):
    """Activation globale perdue (redémarrage sans enregistrement) : diagnostic dans facts, réparation par
    mac_auth.ensure ou en réappliquant l'authentification MAC sur un port déjà configuré."""
    p, _ = make(registry, "comware", _cw_configured(False), CW_INVALID)
    issue = p.facts().extra["mac_auth_issue"]
    assert issue and "désactivée globalement" in issue
    [ch] = p.plan([{"op": "mac_auth.ensure", "radius": RADIUS}])
    assert ch.params["commands"] == ["mac-authentication"]
    assert ch.before["commands"] == ["undo mac-authentication"]
    [ch] = p.plan([op("GigabitEthernet1/0/4")])  # port déjà configuré : seuls les réglages globaux
    assert ch.params["commands"] == ["mac-authentication"]


def test_comware_mac_auth_global_ok(registry):
    p, _ = make(registry, "comware", _cw_configured(True), CW_INVALID)
    assert p.facts().extra["mac_auth_issue"] is None
    assert p.plan([{"op": "mac_auth.ensure", "radius": RADIUS}]) == []
    assert p.plan([op("GigabitEthernet1/0/4")]) == []


def test_comware_mac_auth_no_port_no_issue(registry):
    p, _ = make(registry, "comware", CW, CW_INVALID)
    assert p.facts().extra["mac_auth_issue"] is None  # aucun port en authentification MAC


# ------------------------------------------------------------------ Comware : VLAN actif des sessions
MA_CONNECTIONS = """ Total connections: 2
Slot ID: 1
User MAC address: 807b-1e03-b639
Access interface: GigabitEthernet1/0/3
Username: 807b1e03b639
User access state: Successful
Initial VLAN: 1
Authorization untagged VLAN: 130
Authorization tagged VLAN: N/A
Slot ID: 1
User MAC address: 2ccf-67d9-1d61
Access interface: GigabitEthernet1/0/5
User access state: Successful
Initial VLAN: 20
Authorization untagged VLAN: N/A
"""


def test_comware_mac_auth_sessions_and_auth_macs():
    from nm_plugins.comware.parsers import parse_mac_auth_connections, parse_mac_table
    assert parse_mac_auth_connections(MA_CONNECTIONS) == {"GigabitEthernet1/0/3": [130], "GigabitEthernet1/0/5": [20]}
    assert parse_mac_auth_connections(" Total connections: 0\n") == {}
    table = (" MAC Address      VLAN ID    State            Port/Nickname            Aging\n"
             "807b-1e03-b639   130        AUTH             GE1/0/3                  N\n")
    assert parse_mac_table(table) == [("80:7B:1E:03:B6:39", 130, "GigabitEthernet1/0/3")]


# ------------------------------------------------------------------ Comware : mode multi-VLAN (VLAN par MAC)
def _cw_with(extra_cfg: str):
    outputs = dict(CW)
    outputs["display current-configuration"] = outputs["display current-configuration"].replace(
        "#\nreturn", "#\n mac-authentication\n mac-authentication domain netmanager\n#\nradius scheme netmanager\n"
        " primary authentication 192.168.130.105\n#\ndomain netmanager\n authentication lan-access radius-scheme netmanager\n#\n"
        + extra_cfg + "#\nreturn")
    return outputs


MULTI_CFG = ("interface GigabitEthernet1/0/4\n port link-type hybrid\n undo port hybrid vlan 1\n"
             " port hybrid vlan 10 untagged\n port hybrid pvid vlan 10\n mac-vlan enable\n mac-authentication\n")


def test_comware_mac_auth_multi_vlan_enable(registry):
    p, _ = make(registry, "comware", _cw_with(""), CW_INVALID)
    assert p.facts().extra["mac_auth_multi_vlan_supported"]
    [ch] = p.plan([op("GigabitEthernet1/0/1", multi_vlan=True)])  # accès VLAN 10
    assert ch.params["commands"] == [
        "interface GigabitEthernet1/0/1", "port link-type hybrid", "port hybrid vlan 10 untagged",
        "port hybrid pvid vlan 10", "undo port hybrid vlan 1", "mac-vlan enable", "mac-authentication", "quit"]
    assert ch.before["commands"] == [
        "interface GigabitEthernet1/0/1", "undo mac-authentication", "undo mac-vlan enable",
        "port link-type access", "port access vlan 10", "quit"]
    assert "multi-VLAN" in ch.description


def test_comware_mac_auth_multi_vlan_state_and_changes(registry):
    p, _ = make(registry, "comware", _cw_with(MULTI_CFG), CW_INVALID)
    itf = next(i for i in p.interfaces() if i.name == "GigabitEthernet1/0/4")
    assert (itf.mode, itf.pvid, itf.mac_auth, itf.mac_auth_multi_vlan, itf.is_uplink) == ("access", 10, True, True, False)
    assert p.plan([op("GigabitEthernet1/0/4", multi_vlan=True)]) == []
    assert p.plan([op("GigabitEthernet1/0/4")]) == []  # multi_vlan absent : mode inchangé
    # retour au mode VLAN unique : la MAC-auth est coupée le temps de changer le type de lien
    [ch] = p.plan([op("GigabitEthernet1/0/4", multi_vlan=False)])
    assert ch.params["commands"] == [
        "interface GigabitEthernet1/0/4", "undo mac-authentication", "undo mac-vlan enable",
        "port link-type access", "port access vlan 10", "mac-authentication", "quit"]
    assert ch.before["commands"][-3:] == ["mac-vlan enable", "mac-authentication", "quit"]
    # désactivation complète
    [ch] = p.plan([op("GigabitEthernet1/0/4", enabled=False)])
    assert ch.params["commands"][1:3] == ["undo mac-authentication", "undo mac-vlan enable"]
    assert "mac-authentication" not in ch.params["commands"][3:]
    # VLAN par défaut : reste hybride
    [ch] = p.plan([{"op": "port.set_access", "interface": "GigabitEthernet1/0/4", "vlan": 20}])
    assert ch.params["commands"][-4:] == ["port hybrid vlan 20 untagged", "port hybrid pvid vlan 20",
                                          "undo port hybrid vlan 10", "quit"]
    with pytest.raises(PluginError):
        p.plan([{"op": "port.set_trunk", "interface": "GigabitEthernet1/0/4", "vlans": [10, 20]}])


MA_CONNECTIONS_R31 = """ Total connections: 1

Slot ID: 1
User MAC address: 2ccf-67d9-1d61
Access interface: GigabitEthernet1/0/26
Username: 2ccf67d91d61
Authentication domain: netmanager
Initial VLAN: 1
Authorization untagged VLAN: 4
Authorization tagged VLAN: N/A
Online from: 2026/12/08 15:45:23
"""


def test_comware_mac_auth_sessions_old_firmware():
    """Comware 7.1.045 R3113 : pas de ligne « User access state »."""
    from nm_plugins.comware.parsers import parse_mac_auth_connections
    assert parse_mac_auth_connections(MA_CONNECTIONS_R31) == {"GigabitEthernet1/0/26": [4]}
    failed = MA_CONNECTIONS.replace("User access state: Successful", "User access state: Failed", 1)
    assert "GigabitEthernet1/0/3" not in parse_mac_auth_connections(failed)
