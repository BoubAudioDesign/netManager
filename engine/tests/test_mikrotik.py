from __future__ import annotations

import pytest

from netmanager_engine.sdk import GuardrailError, PluginError


def base_tables(board: str, version: str) -> dict:
    return {
        "/system/resource": [{"board-name": board, "version": version, "uptime": "1w2d3h4m5s", "cpu-load": 7}],
        "/system/identity": [{"name": board.lower()}],
        "/system/routerboard": [{"serial-number": "ABC123", "model": board}],
        "/interface": [
            {"name": f"ether{i}", "type": "ether", "running": i <= 3, "disabled": False,
             "mac-address": f"AA:00:00:00:00:0{i}", "rx-byte": 1000 * i, "tx-byte": 500 * i}
            for i in range(1, 6)
        ] + [{"name": "bridge", "type": "bridge", "running": True, "disabled": False}],
        "/interface/ethernet": [{"name": f"ether{i}", "disabled": False} for i in range(1, 6)],
        "/ip/neighbor": [
            {"interface": "ether1,bridge", "identity": "core-sw", "address": "10.0.0.2",
             "mac-address": "bb:00:00:00:00:01", "platform": "MikroTik", "board": "CRS118-8P-4S"},
            {"interface": "ether3", "identity": "cap-salon", "mac-address": "cc:00:00:00:00:01",
             "platform": "MikroTik", "board": "cAP ac"},
        ],
    }


def rb4011() -> dict:
    t = base_tables("RB4011iGS+", "7.16.1 (stable)")
    t.update({
        "/interface/bridge": [{"name": "bridge", "vlan-filtering": True}],
        "/interface/bridge/port": [
            {"interface": f"ether{i}", "bridge": "bridge", "pvid": 1, "frame-types": "admit-all"} for i in range(1, 6)
        ],
        "/interface/bridge/vlan": [
            {"bridge": "bridge", "vlan-ids": "10,20,30", "tagged": "bridge,ether1,ether3"},
        ],
        "/interface/ethernet/poe": [{"name": "ether5", "poe-out": "auto-on"}],
        "/interface/bridge/host": [
            {"mac-address": "de:ad:be:ef:00:01", "on-interface": "ether4", "vid": 10},
            {"mac-address": "AA:00:00:00:00:01", "on-interface": "bridge", "local": True},
        ],
        "/ip/route": [{"dst-address": "0.0.0.0/0", "active": True, "immediate-gw": "192.0.2.1%ether2"}],
        "/caps-man/manager": [{"enabled": True}],
        "/caps-man/remote-cap": [{"identity": "cap-salon", "address": "CC:00:00:00:00:01/7/0",
                                  "board": "cAP ac", "serial": "S1", "version": "6.49.10", "state": "Run"}],
        "/caps-man/radio": [{"interface": "cap1", "remote-cap-identity": "cap-salon", "radio-mac": "CC:00:00:00:00:02"}],
        "/caps-man/interface": [{"name": "cap1", "master-interface": "none", "configuration": "cfg-main"},
                                {"name": "cap3", "master-interface": "cap1", "configuration": "nm-guest"}],
        "/caps-man/registration-table": [{"interface": "cap3", "ssid": "Invités", "mac-address": "11:22:33:44:55:66",
                                          "rx-signal": -61, "tx-rate": "144Mbps", "uptime": "10m"}],
        "/caps-man/configuration": [{"name": "cfg-main", "ssid": "Maison", "security.passphrase": "secret123",
                                     "datapath.vlan-id": 10}],
        "/caps-man/provisioning": [{"action": "create-dynamic-enabled", "master-configuration": "cfg-main",
                                    "slave-configurations": ""}],
        "/caps-man/access-list": [],
        "/system/scheduler": [],
        "/system/clock": [{"gmt-offset": "+01:00"}],
    })
    return t


def crs118() -> dict:
    t = base_tables("CRS118-8P-4S", "6.49.10 (long-term)")
    t.update({
        "/interface/ethernet/switch/port": [{"name": f"ether{i}", "vlan-header": "leave-as-is"} for i in range(1, 6)]
        + [{"name": "switch1-cpu"}],
        "/interface/ethernet/switch/vlan": [{"vlan-id": 10, "ports": "ether1,ether2,switch1-cpu"},
                                            {"vlan-id": 20, "ports": "ether1,ether3"}],
        "/interface/ethernet/switch/egress-vlan-tag": [{"vlan-id": 10, "tagged-ports": "ether1"},
                                                       {"vlan-id": 20, "tagged-ports": "ether1"}],
        "/interface/ethernet/switch/ingress-vlan-translation": [
            {"ports": "ether2", "customer-vid": 0, "new-customer-vid": 10},
            {"ports": "ether3", "customer-vid": 0, "new-customer-vid": 20},
        ],
        "/interface/ethernet/switch/mac-based-vlan": [],
        "/interface/ethernet/switch/unicast-fdb": [{"mac-address": "de:ad:be:ef:00:02", "port": "ether2", "vlan-id": 10}],
        "/interface/ethernet/poe": [{"name": f"ether{i}", "poe-out": "auto-on"} for i in range(1, 6)],
    })
    return t


# ----------------------------------------------------------------- chargement
def test_registry_loads_mikrotik(registry):
    assert "mikrotik" in registry.plugins, registry.errors
    assert "vlans" in registry.get("mikrotik").capabilities


# ----------------------------------------------------------------- lecture
def test_facts_and_driver_selection(make_plugin):
    p, _ = make_plugin(rb4011())
    f = p.facts()
    assert f.driver == "bridge" and f.role == "router" and f.os_major == 7
    assert f.uptime_seconds == 7 * 86400 + 2 * 86400 + 3 * 3600 + 4 * 60 + 5
    p2, _ = make_plugin(crs118())
    assert p2.facts().driver == "crs1xx" and p2.facts().role == "switch"


def test_collect_rb4011(make_plugin):
    p, _ = make_plugin(rb4011(), monitors={
        "/interface/ethernet:monitor": [{"name": "ether1", "rate": "1Gbps"}, {"name": "ether2", "rate": "100Mbps"}],
        "/interface/ethernet/poe:monitor": [{"name": "ether5", "poe-out-status": "powered-on", "poe-out-power": "3.4W"}],
    })
    s = p.collect()
    by = {i.name: i for i in s.interfaces}
    assert by["ether1"].speed_mbps == 1000 and by["ether2"].speed_mbps == 100
    assert by["ether1"].mode == "trunk" and by["ether1"].tagged_vlans == [10, 20, 30]
    assert by["ether1"].is_uplink  # trunk + voisin switch
    assert by["ether4"].mode == "access" and not by["ether4"].is_uplink
    assert by["ether5"].poe_supported and by["ether5"].poe_power_w == 3.4
    assert s.wan_interface == "ether2"
    assert [m.mac for m in s.macs] == ["DE:AD:BE:EF:00:01"]
    assert s.capsman and s.wifi_aps[0].identity == "cap-salon" and s.wifi_aps[0].mac == "CC:00:00:00:00:01"
    assert s.wifi_clients[0].ap_identity == "cap-salon"  # via l'interface maître
    assert s.wifi_ssids[0].vlan == 10 and s.wifi_ssids[0].security == "wpa2-psk"


def test_collect_crs118(make_plugin):
    p, _ = make_plugin(crs118())
    s = p.collect()
    by = {i.name: i for i in s.interfaces}
    assert by["ether1"].mode == "trunk" and by["ether1"].tagged_vlans == [10, 20]
    assert by["ether2"].mode == "access" and by["ether2"].pvid == 10
    assert by["ether3"].pvid == 20
    assert s.macs[0].interface == "ether2"
    assert {v.vid for v in s.vlans} == {10, 20}


# ----------------------------------------------------------------- écriture bridge
def test_bridge_set_access_splits_nothing_and_untags(make_plugin):
    p, fake = make_plugin(rb4011())
    res = p.apply([{"op": "port.set_access", "interface": "ether4", "vlan": 20}])
    assert res.applied, res.error
    port = fake.row("/interface/bridge/port", interface="ether4")
    assert port["pvid"] == 20 and port["frame-types"] == "admit-only-untagged-and-priority-tagged"


def test_bridge_trunk_splits_multi_vlan_entry(make_plugin):
    p, fake = make_plugin(rb4011())
    changes = p.plan([{"op": "port.set_trunk", "interface": "ether4", "vlans": [20], "native": 1}])
    texts = [c.command_text() for c in changes]
    assert any("vlan-ids=10,30" in t for t in texts), texts
    assert any("add" in t and "vlan-ids=20" in t and "ether4" in t for t in texts), texts
    res = p.apply([{"op": "port.set_trunk", "interface": "ether4", "vlans": [20], "native": 1}])
    assert res.applied
    rows = fake.tables["/interface/bridge/vlan"]
    v20 = next(r for r in rows if str(r["vlan-ids"]) == "20")
    assert "ether4" in v20["tagged"] and "ether1" in v20["tagged"]


def test_guardrail_on_uplink(make_plugin):
    p, _ = make_plugin(rb4011())
    with pytest.raises(GuardrailError):
        p.plan([{"op": "port.set_admin", "interface": "ether1", "enabled": False}])
    assert p.plan([{"op": "port.set_admin", "interface": "ether1", "enabled": False, "force": True}])
    assert p.plan([{"op": "port.set_admin", "interface": "ether4", "enabled": False}])


def test_rollback_on_failure(make_plugin):
    p, fake = make_plugin(rb4011())
    fake.fail_on = ("/interface/bridge/vlan", "set")
    res = p.apply([{"op": "port.set_access", "interface": "ether3", "vlan": 20, "force": True}])
    assert not res.applied and res.rolled_back
    assert fake.row("/interface/bridge/port", interface="ether3")["pvid"] == 1  # restauré


def test_propagate_vlan_on_trunks(make_plugin):
    p, fake = make_plugin(rb4011())
    res = p.apply([{"op": "vlan.propagate", "vlans": [{"vid": 40, "name": "IoT"}]}])
    assert res.applied
    v40 = next(r for r in fake.tables["/interface/bridge/vlan"] if str(r["vlan-ids"]) == "40")
    assert set(v40["tagged"].split(",")) == {"ether1", "ether3"} and v40["comment"] == "IoT"


def test_poe(make_plugin):
    p, fake = make_plugin(rb4011())
    assert p.apply([{"op": "poe.set", "interface": "ether5", "mode": "off"}]).applied
    assert fake.row("/interface/ethernet/poe", name="ether5")["poe-out"] == "off"
    with pytest.raises(PluginError):
        p.plan([{"op": "poe.set", "interface": "ether1", "mode": "off"}])
    p.apply([{"op": "poe.cycle", "interface": "ether5"}])
    assert fake.calls[-1][1] == "power-cycle"


# ----------------------------------------------------------------- écriture CRS1xx
def test_crs_set_access(make_plugin):
    p, fake = make_plugin(crs118())
    res = p.apply([{"op": "port.set_access", "interface": "ether2", "vlan": 20}])
    assert res.applied, res.error
    it = fake.tables["/interface/ethernet/switch/ingress-vlan-translation"]
    assert not any("ether2" in r["ports"] and r["new-customer-vid"] == 10 for r in it)
    assert any("ether2" in r["ports"] and r["new-customer-vid"] == 20 for r in it)
    v20 = fake.row("/interface/ethernet/switch/vlan", **{"vlan-id": 20})
    assert "ether2" in v20["ports"]
    assert fake.row("/interface/ethernet/switch/port", name="ether2")["vlan-header"] == "always-strip"


def test_crs_trunk_and_propagate(make_plugin):
    p, fake = make_plugin(crs118())
    assert p.apply([{"op": "port.set_trunk", "interface": "ether4", "vlans": [10, 20], "force": True}]).applied
    assert p.apply([{"op": "vlan.propagate", "vlans": [30]}]).applied
    eg30 = fake.row("/interface/ethernet/switch/egress-vlan-tag", **{"vlan-id": 30})
    assert set(eg30["tagged-ports"].split(",")) == {"ether1", "ether4"}


def test_crs_macvlan(make_plugin):
    p, fake = make_plugin(crs118())
    assert p.apply([{"op": "macvlan.set", "mac": "de:ad:be:ef:00:09", "vlan": 20, "interfaces": ["ether2"]}]).applied
    assert fake.row("/interface/ethernet/switch/mac-based-vlan", **{"src-mac-address": "DE:AD:BE:EF:00:09"})
    assert fake.row("/interface/ethernet/switch/port", name="ether2")["allow-fdb-based-vlan-translate"] is True


# ----------------------------------------------------------------- wifi
def test_temp_ssid_lifecycle(make_plugin):
    p, fake = make_plugin(rb4011())
    ops = [
        {"op": "wifi.ssid.upsert", "name": "nm-guest", "ssid": "Invités", "passphrase": "bienvenue", "vlan": 30},
        {"op": "wifi.ssid.expiry", "name": "nm-guest", "ssid": "Invités", "at": "2026-12-01T17:00:00Z"},
    ]
    res = p.apply(ops)
    assert res.applied, res.error
    cfg = fake.row("/caps-man/configuration", name="nm-guest")
    assert cfg["datapath.vlan-id"] == 30 and cfg["security.passphrase"] == "bienvenue"
    assert fake.tables["/caps-man/provisioning"][0]["slave-configurations"] == "nm-guest"
    prov = fake.row("/system/scheduler", name="nm-provision")
    assert prov["interval"] == "1s" and "remote-cap provision" in prov["on-event"]  # asynchrone
    assert not any(c[1] == "provision" for c in fake.calls)  # plus d'appel bloquant
    sched = fake.row("/system/scheduler", name="nm-expire-nm-guest")
    assert sched["start-date"] == "2026-12-01" and sched["start-time"] == "18:00:00"  # GMT+1
    ev = sched["on-event"]
    assert "access-list add" in ev  # blocage immédiat
    assert "slave-configurations=$keep" in ev and "remote-cap provision" in ev  # retrait + re-provisioning
    assert 'configuration remove [find name=$n]' in ev and ':local n "nm-guest"' in ev  # destruction
    assert ev.count("{") == ev.count("}")  # script RouterOS équilibré
    # masquage du secret dans la prévisualisation
    assert "bienvenue" not in " ".join(c.command_text() for c in res.changes)

    p2 = type(p)(p.conn, client=fake)
    p2.execute = lambda ch, _orig=p2.execute: None if ch.action == "wait" else _orig(ch)
    res = p2.apply([{"op": "wifi.ssid.delete", "name": "nm-guest"}])
    assert res.applied, res.error
    assert fake.row("/caps-man/configuration", name="nm-guest") is None
    assert fake.row("/system/scheduler", name="nm-expire-nm-guest") is None
    assert fake.tables["/caps-man/provisioning"][0]["slave-configurations"] == ""
    assert fake.row("/caps-man/interface", name="cap3") is None  # interface virtuelle statique retirée
    assert fake.row("/caps-man/interface", name="cap1") is not None  # radio principale intacte


def test_cap_enable(make_plugin):
    t = base_tables("cAP ac", "6.49.10")
    t.update({"/interface/wireless": [{"name": "wlan1"}, {"name": "wlan2"}],
              "/interface/bridge": [{"name": "bridgeLocal"}],
              "/interface/wireless/cap": [{"enabled": False}]})
    p, fake = make_plugin(t)
    assert p.facts().role == "ap"
    assert p.apply([{"op": "cap.enable", "controller": "10.0.0.1"}]).applied
    cap = fake.tables["/interface/wireless/cap"][0]
    assert cap["enabled"] is True and cap["interfaces"] == "wlan1,wlan2" and cap["bridge"] == "bridgeLocal"


def test_capsman_numeric_passphrase_is_text():
    from nm_plugins.mikrotik.capsman import _txt
    assert _txt(12345678) == "12345678" and _txt(None) is None and _txt("") is None


def test_arp_active():
    from nm_plugins.mikrotik.plugin import arp_active
    assert arp_active({"status": "reachable"}) and arp_active({"status": "delay"})
    assert not arp_active({"status": "stale"}) and not arp_active({"status": "failed"})
    assert arp_active({"complete": "true", "dynamic": "true"})          # RouterOS 6
    assert not arp_active({"complete": "false", "dynamic": "true"})
    assert not arp_active({"complete": "true", "dynamic": "false"})     # entrée statique : ne prouve rien


def test_ssid_delete_refuses_master_configuration(make_plugin):
    """Configuration principale du provisioning : refus clair avant toute modification."""
    p, fake = make_plugin(rb4011())
    assert p.apply([{"op": "wifi.ssid.upsert", "name": "nm-guest", "ssid": "Invités", "passphrase": "bienvenue"}]).applied
    fake.tables["/caps-man/provisioning"][0]["master-configuration"] = "nm-guest"
    res = p.apply([{"op": "wifi.ssid.delete", "name": "nm-guest"}])
    assert not res.applied and "configuration principale" in (res.error or "")
    assert fake.row("/caps-man/configuration", name="nm-guest") is not None


def test_vlan_name_ignores_dynamic_entries(make_plugin):
    t = rb4011()
    t["/interface/bridge/vlan"] = [
        {"bridge": "bridge", "vlan-ids": "8", "dynamic": True, "comment": "added by wifi",
         "current-tagged": "bridge,cap3"},
        {"bridge": "bridge", "vlan-ids": "8", "comment": "VLAN Domotique", "tagged": "bridge,ether1"},
        {"bridge": "bridge", "vlan-ids": "9", "comment": "added by caps-man", "tagged": "bridge"},
    ]
    t["/interface/vlan"] = [{"name": "vlan9-iot", "vlan-id": 9, "interface": "bridge"}]
    p, _ = make_plugin(t)
    vl = {v.vid: v for v in p.collect().vlans}
    assert vl[8].name == "VLAN Domotique"
    assert set(vl[8].tagged) == {"bridge", "cap3", "ether1"}
    assert vl[9].name == "vlan9-iot"


def test_bridge_selective_propagate_and_rename(make_plugin):
    t = rb4011()
    t["/interface/bridge/vlan"] = [{".id": "*1", "bridge": "bridge", "vlan-ids": "10", "comment": "Bureau", "tagged": "bridge,ether1"}]
    p, _ = make_plugin(t)
    chs = p.plan([{"op": "vlan.propagate", "ports": ["ether3"], "rename": True, "include_cpu": True,
                   "vlans": [{"vid": 10, "name": "Bureaux"}, {"vid": 40, "name": "IoT"}]}])
    texts = [c.command_text() for c in chs]
    assert any("comment=Bureaux" in x for x in texts), texts
    assert any("vlan-ids=40" in x and "ether3" in x and "bridge" in x and "ether1" not in x for x in texts), texts
    with pytest.raises(PluginError):
        p.plan([{"op": "vlan.propagate", "ports": ["ether9"], "vlans": [{"vid": 40}]}])


def test_l3_vlan_dhcp_create_then_idempotent(make_plugin):
    t = rb4011()
    t.update({"/interface/vlan": [], "/ip/address": [{"address": "192.168.1.1/24", "interface": "bridge"}],
              "/ip/pool": [], "/ip/dhcp-server": [], "/ip/dhcp-server/network": []})
    p, fake = make_plugin(t)
    op = {"op": "vlan.l3", "vid": 40, "name": "VLAN IoT", "address": "192.168.40.1/24",
          "dhcp": {"enabled": True, "ranges": "192.168.40.100-192.168.40.200", "dns": "192.168.40.1, 1.1.1.1",
                   "domain": "iot.lan", "lease_time": "12h"}}
    chs = p.plan([op])
    assert [c.path for c in chs] == ["/interface/vlan", "/ip/address", "/ip/pool", "/ip/dhcp-server", "/ip/dhcp-server/network"]
    assert chs[0].params["name"] == "vlan40-IoT" and chs[0].params["interface"] == "bridge"
    assert chs[4].params["dns-server"] == "192.168.40.1,1.1.1.1" and chs[4].params["gateway"] == "192.168.40.1"
    assert p.apply([op]).applied
    assert p.plan([op]) == []  # déjà conforme
    st = {e["vid"]: e for e in p.collect().facts.extra["l3"]}
    assert st[40]["address"] == "192.168.40.1/24" and st[40]["dhcp"]["ranges"] == "192.168.40.100-192.168.40.200"
    assert st[40]["dhcp"]["dns"] == "192.168.40.1,1.1.1.1"


def test_l3_refuses_overlap_and_gateway_in_pool(make_plugin):
    t = rb4011()
    t.update({"/interface/vlan": [], "/ip/address": [{"address": "192.168.40.1/24", "interface": "ether2"}],
              "/ip/pool": [], "/ip/dhcp-server": [], "/ip/dhcp-server/network": []})
    p, _ = make_plugin(t)
    with pytest.raises(PluginError):
        p.plan([{"op": "vlan.l3", "vid": 40, "name": "IoT", "address": "192.168.40.254/24"}])
    with pytest.raises(PluginError):
        p.plan([{"op": "vlan.l3", "vid": 41, "name": "X", "address": "192.168.41.1/24",
                 "dhcp": {"enabled": True, "ranges": "192.168.41.1-192.168.41.50"}}])


def test_multi_bridge_router_uses_bridge_of_ports(make_plugin):
    t = rb4011()
    t["/interface/bridge"] = [{"name": "bridge-Audio", "vlan-filtering": True}, {"name": "bridge", "vlan-filtering": True}]
    t["/interface/bridge/port"][3]["bridge"] = "bridge-Audio"  # ether4
    t.update({"/interface/vlan": [{".id": "*9", "name": "vlan8-Domo", "vlan-id": 8, "interface": "bridge"}],
              "/ip/address": [{".id": "*A", "address": "192.168.134.1/24", "interface": "vlan8-Domo"}],
              "/ip/pool": [], "/ip/dhcp-server": [], "/ip/dhcp-server/network": []})
    p, _ = make_plugin(t)
    chs = p.plan([{"op": "vlan.l3", "vid": 8, "name": "VLAN Domotique", "address": "192.168.134.1/24", "ports": ["ether3"]},
                  {"op": "vlan.propagate", "vlans": [{"vid": 8, "name": "VLAN Domotique"}], "ports": ["ether3"], "include_cpu": True}])
    texts = [c.command_text() for c in chs]
    assert not any("/interface/vlan/add" in x or "/ip/address" in x for x in texts), texts  # interface reconnue
    assert any("bridge=bridge " in x + " " and "ether3" in x for x in texts), texts
    with pytest.raises(PluginError):
        p.plan([{"op": "vlan.propagate", "vlans": [{"vid": 8}], "ports": ["ether3", "ether4"]}])


def test_multi_bridge_default_and_chosen_bridge(make_plugin):
    """Sans port : bridge par défaut = celui qui porte le plus de ports (pas le premier listé) ; bridge choisi respecté."""
    t = rb4011()
    t["/interface/bridge"] = [{"name": "bridge-Audio", "vlan-filtering": True}, {"name": "bridge", "vlan-filtering": True}]
    t["/interface/bridge/port"][3]["bridge"] = "bridge-Audio"  # ether4
    p, _ = make_plugin(t)
    texts = [c.command_text() for c in p.plan([{"op": "vlan.propagate", "vlans": [{"vid": 200, "name": "BMD"}], "include_cpu": True}])]
    assert any("vlan-ids=200" in x and "bridge=bridge " in x + " " for x in texts), texts
    texts = [c.command_text() for c in p.plan([{"op": "vlan.propagate", "vlans": [{"vid": 200}], "bridge": "bridge-Audio",
                                                "include_cpu": True}])]
    assert any("vlan-ids=200" in x and "bridge=bridge-Audio" in x for x in texts), texts
    with pytest.raises(PluginError):  # port hors du bridge choisi
        p.plan([{"op": "vlan.propagate", "vlans": [{"vid": 200}], "bridge": "bridge-Audio", "ports": ["ether3"]}])
    with pytest.raises(PluginError):
        p.plan([{"op": "vlan.propagate", "vlans": [{"vid": 200}], "bridge": "bridge-X"}])
    assert [b["name"] for b in p.driver().bridges_info()] == ["bridge", "bridge-Audio"]


def test_port_description_renames_interface(make_plugin):
    """Nom du port porté par le nom de l'interface (« ether4-Bureau-4 »), plus par le commentaire."""
    t = rb4011()
    for r in t["/interface/ethernet"]:
        r["default-name"] = r["name"]
    p, fake = make_plugin(t)
    op = {"op": "port.set_description", "interface": "ether4", "description": "Bureau 4"}
    [ch] = p.plan([op])
    assert ch.path == "/interface/ethernet" and ch.params == {"name": "ether4-Bureau-4"} and "comment" not in ch.params
    assert p.apply([op]).applied
    assert fake.row("/interface/ethernet", **{"default-name": "ether4"})["name"] == "ether4-Bureau-4"
    # déjà nommé ainsi (préfixe compris) : rien à faire ; vide : retour au nom d'usine
    fake.tables["/interface"][3]["name"] = "ether4-Bureau-4"
    assert p.plan([{**op, "interface": "ether4-Bureau-4", "description": "ether4-Bureau-4"}]) == []
    [back] = p.plan([{**op, "interface": "ether4-Bureau-4", "description": ""}])
    assert back.params == {"name": "ether4"}
    # nom déjà pris par une autre interface
    fake.tables["/interface"][4]["name"] = "ether4-Imprimante"
    with pytest.raises(PluginError):
        p.plan([{**op, "interface": "ether4-Bureau-4", "description": "Imprimante"}])


def test_port_name():
    from plugins.mikrotik.drivers.base import port_name
    assert port_name("ether8", "SW MAIN") == "ether8-SW-MAIN"
    assert port_name("ether8", "ether8-SW-MAIN") == "ether8-SW-MAIN"
    assert port_name("ether8", "") == "ether8"
    assert port_name("sfp-sfpplus1", "Lien/SW04") == "sfp-sfpplus1-Lien-SW04"


def test_default_name_collected(make_plugin):
    t = rb4011()
    for r in t["/interface/ethernet"]:
        r["default-name"] = r["name"]
    p, _ = make_plugin(t)
    by = {i.name: i for i in p.collect().interfaces}
    assert by["ether4"].default_name == "ether4" and by["bridge"].default_name is None


def test_routing_state_addresses_and_routes(make_plugin):
    t = rb4011()
    t.update({
        "/ip/address": [
            {"address": "192.0.2.10/24", "network": "192.0.2.0", "interface": "ether1", "dynamic": True},
            {"address": "10.0.0.1/24", "network": "10.0.0.0", "interface": "bridge", "comment": "LAN", "dynamic": False},
            {"address": "10.9.0.1/24", "network": "10.9.0.0", "interface": "ether5", "disabled": True, "invalid": True},
        ],
        "/ip/dhcp-client": [{"interface": "ether1", "status": "bound"}],
        "/ip/route": [  # RouterOS 7
            {"dst-address": "0.0.0.0/0", "gateway": "192.0.2.1", "immediate-gw": "192.0.2.1%ether1", "distance": "1",
             "routing-table": "main", "active": True, "dynamic": True, "dhcp": True},
            {"dst-address": "10.0.0.0/24", "gateway": "bridge", "immediate-gw": "bridge", "distance": "0",
             "routing-table": "main", "active": True, "dynamic": True, "connect": True},
            {"dst-address": "172.16.0.0/16", "gateway": "10.0.0.254", "immediate-gw": "10.0.0.254%bridge", "distance": "1",
             "routing-table": "main", "active": True, "dynamic": False, "static": True, "comment": "Site B"},
            {"dst-address": "198.51.100.0/24", "gateway": "10.0.0.253", "distance": "2", "active": False, "dynamic": False,
             "disabled": True},
        ],
    })
    p, _ = make_plugin(t)
    ip = p.collect().facts.extra["ip"]
    addrs = {a["address"]: a for a in ip["addresses"]}
    assert addrs["192.0.2.10/24"]["source"] == "dhcp" and addrs["192.0.2.10/24"]["dynamic"]
    assert addrs["10.0.0.1/24"]["source"] == "static" and addrs["10.0.0.1/24"]["comment"] == "LAN"
    assert addrs["10.9.0.1/24"]["disabled"] and addrs["10.9.0.1/24"]["invalid"]
    routes = {r["dst"]: r for r in ip["routes"]["items"]}
    assert routes["0.0.0.0/0"]["source"] == "dhcp" and routes["0.0.0.0/0"]["interface"] == "ether1"
    assert routes["10.0.0.0/24"]["source"] == "connected" and routes["10.0.0.0/24"]["interface"] == "bridge"
    assert routes["172.16.0.0/16"]["source"] == "static" and routes["172.16.0.0/16"]["interface"] == "bridge"
    assert routes["172.16.0.0/16"]["distance"] == 1 and routes["172.16.0.0/16"]["comment"] == "Site B"
    assert routes["198.51.100.0/24"]["disabled"] and not routes["198.51.100.0/24"]["active"]
    assert routes["198.51.100.0/24"]["table"] == "main" and routes["198.51.100.0/24"]["interface"] is None
    assert ip["routes"]["total"] == 4 and not ip["routes"]["truncated"]


def test_routing_route_ros6_interface_from_gateway_status():
    from plugins.mikrotik.routing import route_interface, route_source

    row = {"dst-address": "0.0.0.0/0", "gateway": "203.0.113.1", "gateway-status": "203.0.113.1 reachable via  ether1",
           "static": "true", "dynamic": "false", "routing-mark": "wan2"}
    assert route_interface(row) == "ether1" and route_source(row) == "static"
    assert route_source({"dynamic": "true", "ospf": "true"}) == "ospf"
    assert route_source({"dynamic": "true"}) == "dynamic"


def _routing_router():
    t = rb4011()
    t.update({
        "/ip/address": [
            {".id": "*A1", "address": "10.0.0.1/24", "network": "10.0.0.0", "interface": "bridge", "dynamic": False},
            {".id": "*A2", "address": "192.0.2.10/24", "network": "192.0.2.0", "interface": "ether1", "dynamic": True},
        ],
        "/ip/route": [
            {".id": "*R1", "dst-address": "0.0.0.0/0", "gateway": "192.0.2.1", "distance": "1", "routing-table": "main",
             "static": True, "dynamic": False, "active": True},
            {".id": "*R2", "dst-address": "10.0.0.0/24", "gateway": "bridge", "routing-table": "main", "dynamic": True,
             "connect": True, "active": True},
            {".id": "*R3", "dst-address": "172.16.0.0/16", "gateway": "10.0.0.254", "distance": "1",
             "routing-table": "main", "static": True, "dynamic": False, "active": True, "comment": "Site B",
             "immediate-gw": "10.0.0.254%bridge"},
        ],
    })
    return t


def test_address_add_modify_remove_and_rollback(make_plugin):
    from netmanager_engine.sdk import GuardrailError

    p, fake = make_plugin(_routing_router())
    add = {"op": "ip.address.set", "address": "10.9.0.1/24", "interface": "ether5", "comment": "Labo"}
    chs = p.plan([add])
    assert len(chs) == 1 and chs[0].action == "add" and chs[0].params == {
        "address": "10.9.0.1/24", "interface": "ether5", "comment": "Labo", "disabled": "no"}
    assert p.apply([add]).applied
    assert any(r["address"] == "10.9.0.1/24" for r in fake.tables["/ip/address"])
    # refus : réseau / diffusion, chevauchement sur une autre interface, interface inconnue, adresse dynamique
    for bad in ({"address": "10.9.1.0/24", "interface": "ether4"}, {"address": "10.0.0.50/25", "interface": "ether4"},
                {"address": "10.8.0.1/24", "interface": "ether9"}):
        with pytest.raises(PluginError):
            p.plan([{"op": "ip.address.set", **bad}])
    with pytest.raises(PluginError):
        p.plan([{"op": "ip.address.remove", "id": "*A2", "match": "192.0.2.10/24"}])
    # modification : retrouvée par son adresse si l'identifiant a changé ; commentaire seul = pas de garde-fou
    p.conn.host = "10.0.0.1"
    chs = p.plan([{"op": "ip.address.set", "id": "*ZZ", "match": "10.0.0.1/24", "address": "10.0.0.1/24",
                   "interface": "bridge", "comment": "LAN"}])
    assert [(c.action, c.target_id, c.params) for c in chs] == [("set", "*A1", {"comment": "LAN"})]
    # adresse d'accès de netManager : modification et suppression sous confirmation renforcée
    with pytest.raises(GuardrailError):
        p.plan([{"op": "ip.address.set", "id": "*A1", "match": "10.0.0.1/24", "address": "10.0.0.2/24", "interface": "bridge"}])
    with pytest.raises(GuardrailError):
        p.plan([{"op": "ip.address.remove", "id": "*A1", "match": "10.0.0.1/24"}])
    chs = p.plan([{"op": "ip.address.remove", "id": "*A1", "match": "10.0.0.1/24", "force": True}])
    assert chs[0].action == "remove" and chs[0].before == {"address": "10.0.0.1/24", "interface": "bridge"}
    # suppression annulée par une erreur : l'adresse est remise
    fake.fail_on = ("/ip/route", "add")
    res = p.apply([{"op": "ip.address.remove", "id": "*A1", "match": "10.0.0.1/24", "force": True},
                   {"op": "route.set", "dst": "10.50.0.0/16", "gateway": "10.0.0.254"}])
    assert res.error and res.rolled_back
    assert any(r["address"] == "10.0.0.1/24" and r["interface"] == "bridge" for r in fake.tables["/ip/address"])


def test_route_add_modify_remove_and_guards(make_plugin):
    from netmanager_engine.sdk import GuardrailError

    p, fake = make_plugin(_routing_router())
    add = {"op": "route.set", "dst": "10.20.5.7/16", "gateway": "10.0.0.253", "distance": 2, "comment": "Site C",
           "manager": "10.0.0.5"}
    chs = p.plan([add])
    assert chs[0].action == "add" and chs[0].params == {
        "dst-address": "10.20.0.0/16", "gateway": "10.0.0.253", "distance": "2", "comment": "Site C",
        "disabled": "no", "routing-table": "main"}
    assert p.apply([add]).applied
    # doublon, passerelle invalide, distance hors limites, route connectée
    for bad in ({"dst": "10.20.0.0/16", "gateway": "10.0.0.253", "distance": 2}, {"dst": "10.30.0.0/16", "gateway": "pas-une-itf"},
                {"dst": "10.30.0.0/16", "gateway": "10.0.0.253", "distance": 300}):
        with pytest.raises(PluginError):
            p.plan([{"op": "route.set", **bad}])
    with pytest.raises(PluginError):
        p.plan([{"op": "route.remove", "id": "*R2", "match": "10.0.0.0/24"}])
    # modification : seuls les champs changés ; passerelle sous forme d'interface acceptée
    chs = p.plan([{"op": "route.set", "id": "*R3", "match": "172.16.0.0/16", "dst": "172.16.0.0/16",
                   "gateway": "10.0.0.254", "distance": 5, "comment": "Site B"}])
    assert [(c.action, c.params, c.before) for c in chs] == [("set", {"distance": "5"}, {"distance": "1"})]
    assert p.plan([{"op": "route.set", "dst": "10.40.0.0/16", "gateway": "ether5"}])[0].params["gateway"] == "ether5"
    # route par défaut et route qui couvre le serveur netManager : confirmation renforcée
    with pytest.raises(GuardrailError):
        p.plan([{"op": "route.set", "id": "*R1", "match": "0.0.0.0/0", "dst": "0.0.0.0/0", "gateway": "192.0.2.254"}])
    with pytest.raises(GuardrailError):
        p.plan([{"op": "route.remove", "id": "*R1", "match": "0.0.0.0/0"}])
    with pytest.raises(GuardrailError):
        p.plan([{"op": "route.set", "dst": "10.0.0.0/28", "gateway": "10.0.0.254", "manager": "10.0.0.5"}])
    assert p.plan([{"op": "route.set", "dst": "10.0.0.0/28", "gateway": "10.0.0.254", "manager": "10.0.0.5", "force": True}])
    # suppression : propriétés modifiables seulement, remises si annulation
    chs = p.plan([{"op": "route.remove", "id": "*R3", "match": "172.16.0.0/16"}])
    assert chs[0].before == {"dst-address": "172.16.0.0/16", "gateway": "10.0.0.254", "distance": "1",
                             "routing-table": "main", "comment": "Site B"}
    assert p.apply([{"op": "route.remove", "id": "*R3", "match": "172.16.0.0/16"}]).applied
    assert not any(r.get("dst-address") == "172.16.0.0/16" for r in fake.tables["/ip/route"])


def test_route_ros6_uses_routing_mark(make_plugin):
    t = _routing_router()
    t["/system/resource"][0]["version"] = "6.49.10 (long-term)"
    for r in t["/ip/route"]:
        r.pop("routing-table", None)
    p, fake = make_plugin(t)
    assert "routing-table" not in p.plan([{"op": "route.set", "dst": "10.60.0.0/16", "gateway": "10.0.0.254"}])[0].params
    chs = p.plan([{"op": "route.set", "dst": "10.60.0.0/16", "gateway": "10.0.0.254", "table": "wan2"}])
    assert chs[0].params["routing-mark"] == "wan2"
    # retour à la table principale : routing-mark effacé (unset)
    fake.tables["/ip/route"].append({".id": "*R9", "dst-address": "10.70.0.0/16", "gateway": "10.0.0.254",
                                     "routing-mark": "wan2", "static": True, "dynamic": False})
    op = {"op": "route.set", "id": "*R9", "match": "10.70.0.0/16", "dst": "10.70.0.0/16", "gateway": "10.0.0.254"}
    assert p.plan([op])[0].params == {"routing-mark": ""}
    assert p.apply([op]).applied
    assert any("unset" in map(str, c) for c in fake.calls), fake.calls


def _dhcp_router():
    t = _routing_router()
    t.update({
        "/ip/dhcp-server": [{"name": "dhcp-lan", "interface": "bridge", "address-pool": "pool-lan"},
                            {"name": "dhcp-iot", "interface": "ether5", "address-pool": "pool-iot"}],
        "/ip/dhcp-server/lease": [
            {".id": "*L1", "address": "10.0.0.50", "mac-address": "aa:bb:cc:dd:ee:01", "server": "dhcp-lan",
             "dynamic": True, "status": "bound", "host-name": "pc-01", "active-address": "10.0.0.50"},
            {".id": "*L2", "address": "10.0.0.20", "mac-address": "AA:BB:CC:DD:EE:02", "server": "dhcp-lan",
             "dynamic": False, "comment": "Imprimante", "status": "bound"},
        ],
    })
    t["/ip/address"].append({".id": "*A3", "address": "10.9.0.1/24", "interface": "ether5", "dynamic": False})
    return t


def test_dhcp_leases_read(make_plugin):
    p, _ = make_plugin(_dhcp_router())
    ip = p.collect().facts.extra["ip"]
    servers = {s["name"]: s for s in ip["dhcp_servers"]}
    assert servers["dhcp-lan"]["addresses"] == ["10.0.0.1/24"] and servers["dhcp-iot"]["addresses"] == ["10.9.0.1/24"]
    leases = {x["mac"]: x for x in ip["leases"]["items"]}
    assert leases["AA:BB:CC:DD:EE:01"]["dynamic"] and leases["AA:BB:CC:DD:EE:01"]["host"] == "pc-01"
    assert not leases["AA:BB:CC:DD:EE:02"]["dynamic"] and leases["AA:BB:CC:DD:EE:02"]["comment"] == "Imprimante"


def test_dhcp_lease_add_reserve_modify_remove(make_plugin):
    p, fake = make_plugin(_dhcp_router())
    # ajout : serveur déduit de l'adresse
    add = {"op": "dhcp.lease.set", "mac": "aa-bb-cc-dd-ee-03", "address": "10.9.0.30", "comment": "Capteur"}
    chs = p.plan([add])
    assert [(c.action, c.params) for c in chs] == [("add", {"address": "10.9.0.30", "mac-address": "AA:BB:CC:DD:EE:03",
                                                            "server": "dhcp-iot", "comment": "Capteur", "disabled": "no"})]
    assert p.apply([add]).applied
    # refus : hors réseau, adresse du routeur, adresse prise, MAC déjà réservée, MAC invalide, serveur inconnu
    for bad in ({"mac": "AA:BB:CC:DD:EE:04", "address": "10.9.0.40", "server": "dhcp-lan"},
                {"mac": "AA:BB:CC:DD:EE:04", "address": "10.0.0.1"},
                {"mac": "AA:BB:CC:DD:EE:04", "address": "10.0.0.50"},
                {"mac": "AA:BB:CC:DD:EE:02", "address": "10.0.0.21"},
                {"mac": "AA:BB:CC", "address": "10.0.0.21"},
                {"mac": "AA:BB:CC:DD:EE:04", "address": "10.0.0.21", "server": "dhcp-x"}):
        with pytest.raises(PluginError):
            p.plan([{"op": "dhcp.lease.set", **bad}])
    # réservation d'un bail dynamique (depuis la fiche client : sans identifiant) : make-static puis commentaire
    chs = p.plan([{"op": "dhcp.lease.set", "mac": "AA:BB:CC:DD:EE:01", "address": "10.0.0.50", "comment": "PC accueil"}])
    assert [(c.action, c.command, c.target_id) for c in chs] == [("call", "make-static", None), ("set", None, "*L1")]
    assert chs[0].params == {"numbers": "*L1"} and chs[1].params == {"comment": "PC accueil"}
    # réservation à une autre adresse
    chs = p.plan([{"op": "dhcp.lease.set", "id": "*L1", "match": "AA:BB:CC:DD:EE:01", "mac": "AA:BB:CC:DD:EE:01",
                   "address": "10.0.0.60", "server": "dhcp-lan"}])
    assert chs[1].params == {"address": "10.0.0.60"} and chs[1].before == {"address": "10.0.0.50"}
    # modification d'un bail statique, retrouvé par sa MAC
    chs = p.plan([{"op": "dhcp.lease.set", "id": "*ZZ", "match": "AA:BB:CC:DD:EE:02", "mac": "AA:BB:CC:DD:EE:02",
                   "address": "10.0.0.21", "server": "dhcp-lan", "comment": "Imprimante"}])
    assert [(c.action, c.target_id, c.params) for c in chs] == [("set", "*L2", {"address": "10.0.0.21"})]
    # suppression : statique seulement, propriétés remises en cas d'annulation
    with pytest.raises(PluginError):
        p.plan([{"op": "dhcp.lease.remove", "id": "*L1", "match": "AA:BB:CC:DD:EE:01"}])
    chs = p.plan([{"op": "dhcp.lease.remove", "id": "*L2", "match": "AA:BB:CC:DD:EE:02"}])
    assert chs[0].before == {"address": "10.0.0.20", "mac-address": "AA:BB:CC:DD:EE:02", "server": "dhcp-lan",
                             "comment": "Imprimante"}
    assert p.apply([{"op": "dhcp.lease.remove", "id": "*L2", "match": "AA:BB:CC:DD:EE:02"}]).applied
    assert not any(r.get(".id") == "*L2" for r in fake.tables["/ip/dhcp-server/lease"])


# ---------------------------------------------------------------- liaisons Internet (liste WAN, détection)
def _internet_router(detect="none"):
    t = _routing_router()
    t.update({
        "/interface/detect-internet": [{"detect-interface-list": detect, "lan-interface-list": "none",
                                        "wan-interface-list": "WAN", "internet-interface-list": "WAN"}],
        "/interface/detect-internet/state": [{"name": "ether1", "state": "internet", "cloud-rtt": "12ms"},
                                             {"name": "vlan10", "state": "wan"}],
        "/interface/list": [{"name": "all", "builtin": True}, {"name": "WAN"}, {"name": "LAN"}],
        "/interface/list/member": [
            {".id": "*M1", "list": "WAN", "interface": "ether1", "dynamic": False},
            {".id": "*M2", "list": "LAN", "interface": "bridge", "dynamic": False},
            {".id": "*M3", "list": "WAN", "interface": "ether5", "dynamic": True, "comment": "WAN detected"},
        ],
        "/ip/dhcp-server": [{"name": "dhcp-lan", "interface": "bridge", "address-pool": "pool1"}],
    })
    return t


def test_internet_state_links_modes(make_plugin):
    from plugins.mikrotik.internet import Internet

    p, _fake = make_plugin(_internet_router())
    st = Internet(p).state()
    assert st["supported"] and st["detect"]["enabled"] is False and st["list"] == "WAN"
    assert [(x["interface"], x["mode"], x["state"]) for x in st["links"]] == [("ether1", "manual", "internet"), ("ether5", "auto", None)]
    assert st["states"]["vlan10"]["state"] == "wan" and "WAN" in st["interface_lists"]
    # RouterOS sans détection : liste WAN seule
    t = _internet_router()
    del t["/interface/detect-internet"]
    st = Internet(make_plugin(t)[0]).state()
    assert not st["supported"] and st["detect"] is None and [x["interface"] for x in st["links"]] == ["ether1", "ether5"]


def test_internet_detect_switch_and_guard(make_plugin):
    from netmanager_engine.sdk import GuardrailError

    p, fake = make_plugin(_internet_router(detect="all"))
    chs = p.plan([{"op": "internet.detect.set", "enabled": False}])
    assert [(c.path, c.action, c.params, c.before) for c in chs] == [
        ("/interface/detect-internet", "set", {"detect-interface-list": "none"}, {"detect-interface-list": "all"})]
    assert p.apply([{"op": "internet.detect.set", "enabled": False}]).applied
    assert fake.tables["/interface/detect-internet"][0]["detect-interface-list"] == "none"
    assert p.plan([{"op": "internet.detect.set", "enabled": False}]) == []
    # réactivation sur toutes les interfaces : confirmation renforcée ; sur une liste limitée : libre
    with pytest.raises(GuardrailError):
        p.plan([{"op": "internet.detect.set", "enabled": True, "detect_list": "all"}])
    assert p.plan([{"op": "internet.detect.set", "enabled": True, "detect_list": "all", "force": True}])
    chs = p.plan([{"op": "internet.detect.set", "enabled": True, "detect_list": "WAN"}])
    assert chs[0].params == {"detect-interface-list": "WAN"}
    with pytest.raises(PluginError):
        p.plan([{"op": "internet.detect.set", "enabled": True, "detect_list": "inconnue"}])
    # listes de sortie vides : WAN (créée si absente)
    fake.tables["/interface/detect-internet"][0].update({"wan-interface-list": "none", "internet-interface-list": "none"})
    fake.tables["/interface/list"] = [{".id": "*L1", "name": "all", "builtin": True}]
    chs = p.plan([{"op": "internet.detect.set", "enabled": True, "detect_list": "all", "force": True}])
    assert [(c.path, c.action) for c in chs] == [("/interface/list", "add"), ("/interface/detect-internet", "set")]
    assert chs[1].params == {"detect-interface-list": "all", "wan-interface-list": "WAN", "internet-interface-list": "WAN"}
    # RouterOS sans détection : refus
    t = _internet_router()
    del t["/interface/detect-internet"]
    with pytest.raises(PluginError):
        make_plugin(t)[0].plan([{"op": "internet.detect.set", "enabled": False}])


def test_internet_link_add_remove_and_guards(make_plugin):
    from netmanager_engine.sdk import GuardrailError

    p, fake = make_plugin(_internet_router())
    add = {"op": "internet.link.set", "interface": "ether2", "enabled": True}
    chs = p.plan([add])
    assert [(c.path, c.action, c.params) for c in chs] == [
        ("/interface/list/member", "add", {"list": "WAN", "interface": "ether2", "comment": "Liaison Internet (netManager)"})]
    assert p.apply([add]).applied and fake.row("/interface/list/member", interface="ether2", list="WAN")
    assert p.plan([add]) == []  # déjà manuelle
    # membre statique désactivé : réactivé, pas doublé
    fake.tables["/interface/list/member"].append({".id": "*M9", "list": "WAN", "interface": "ether3", "dynamic": False, "disabled": True})
    chs = p.plan([{"op": "internet.link.set", "interface": "ether3", "enabled": True}])
    assert [(c.action, c.target_id, c.params) for c in chs] == [("set", "*M9", {"disabled": "no"})]
    # interface interne (serveur DHCP) ou inconnue
    with pytest.raises(GuardrailError):
        p.plan([{"op": "internet.link.set", "interface": "bridge", "enabled": True}])
    assert p.plan([{"op": "internet.link.set", "interface": "bridge", "enabled": True, "force": True}])
    with pytest.raises(PluginError):
        p.plan([{"op": "internet.link.set", "interface": "ether9", "enabled": True}])
    # liaison automatique : non retirable à la main
    with pytest.raises(PluginError):
        p.plan([{"op": "internet.link.set", "interface": "ether5", "enabled": False}])
    # interface de la route par défaut : retrait sous confirmation renforcée, remis en cas d'annulation
    p.wan_interface = lambda: "ether1"
    with pytest.raises(GuardrailError):
        p.plan([{"op": "internet.link.set", "interface": "ether1", "enabled": False}])
    fake.fail_on = ("/ip/route", "add")
    res = p.apply([{"op": "internet.link.set", "interface": "ether1", "enabled": False, "force": True},
                   {"op": "route.set", "dst": "10.50.0.0/16", "gateway": "10.0.0.254"}])
    assert res.error and res.rolled_back and fake.row("/interface/list/member", interface="ether1", list="WAN")
