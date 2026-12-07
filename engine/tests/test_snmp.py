from __future__ import annotations

import pytest

from netmanager_engine.sdk import ConnectionInfo, GuardrailError, PluginError, UnsupportedOperation
from netmanager_engine.sdk.snmp import OID, bits_to_ports, ports_to_hex


class FakeSnmp:
    def __init__(self, values: dict[str, object]):
        self.values = dict(values)
        self.sets: list[list] = []
        self.fail_on: str | None = None

    def connect(self): ...
    def close(self): ...

    def get(self, oids):
        return {o: self.values.get(o) for o in oids}

    def walk(self, base):
        return {k: v for k, v in self.values.items() if k.startswith(base + ".")}

    def set(self, varbinds):
        if self.fail_on and any(self.fail_on in o for o, _k, _v in varbinds):
            raise PluginError("SNMP refusé (notWritable)")
        self.sets.append([o for o, _k, _v in varbinds])
        for oid, kind, value in varbinds:
            self.values[oid] = bytes.fromhex(value) if kind == "x" else int(value) if kind == "i" else str(value).encode()
            if oid.startswith(OID["vlanStaticRowStatus"] + ".") and int(value) == 4:
                vid = oid.rsplit(".", 1)[1]
                self.values.setdefault(f"{OID['vlanStaticEgress']}.{vid}", b"\x00\x00")
                self.values.setdefault(f"{OID['vlanStaticUntagged']}.{vid}", b"\x00\x00")


def bitmap(*ports: int) -> bytes:
    return bytes.fromhex(ports_to_hex(set(ports), 2))


def gs310tp() -> dict[str, object]:
    v: dict[str, object] = {
        OID["sysDescr"]: b"GS310TP 8-Port Gigabit Ethernet PoE+ Smart Managed Pro Switch with 2 SFP Ports",
        OID["sysObjectID"]: "1.3.6.1.4.1.4526.100.4.47",
        OID["sysUpTime"]: 360000,
        OID["sysName"]: b"SW-Netgear",
        OID["baseBridgeAddress"]: bytes.fromhex("3c3786aabb00"),
        f"{OID['entSoftwareRev']}.1": b"V1.0.0.10",
        f"{OID['entSerial']}.1": b"6LM1234567",
    }
    for i in range(1, 11):
        v[f"{OID['ifName']}.{i}"] = f"g{i}".encode()
        v[f"{OID['ifDescr']}.{i}"] = (b"Gigabit Fiber SFP" if i > 8 else b"Gigabit Copper")
        v[f"{OID['ifType']}.{i}"] = 6
        v[f"{OID['ifAdminStatus']}.{i}"] = 2 if i == 5 else 1
        v[f"{OID['ifOperStatus']}.{i}"] = 1 if i in (1, 3, 10) else 2
        v[f"{OID['ifHighSpeed']}.{i}"] = 1000
        v[f"{OID['ifPhysAddress']}.{i}"] = bytes.fromhex(f"3c3786aabb{i:02x}")
        v[f"{OID['ifHCInOctets']}.{i}"] = 1000 * i
        v[f"{OID['ifHCOutOctets']}.{i}"] = 500 * i
        v[f"{OID['basePortIfIndex']}.{i}"] = i
        v[f"{OID['pvid']}.{i}"] = 10 if i == 3 else 1
    v[f"{OID['ifName']}.100"] = b"vlan1"
    v[f"{OID['ifType']}.100"] = 136
    for vid, name, egress, untagged in [(1, b"default", (1, 2, 4, 5, 6, 7, 8, 9, 10), (1, 2, 4, 5, 6, 7, 8, 9, 10)),
                                        (10, b"Bureau", (3, 10), (3,)),
                                        (20, b"VoIP", (10,), ())]:
        v[f"{OID['vlanStaticName']}.{vid}"] = name
        v[f"{OID['vlanStaticEgress']}.{vid}"] = bitmap(*egress)
        v[f"{OID['vlanStaticUntagged']}.{vid}"] = bitmap(*untagged)
    for p in range(1, 9):
        v[f"{OID['pethAdmin']}.1.{p}"] = 2 if p == 4 else 1
        v[f"{OID['pethDetection']}.1.{p}"] = 3 if p == 1 else 2
    v[f"{OID['lldpRemSysName']}.0.10.1"] = b"core-rb4011"
    v[f"{OID['lldpRemChassisId']}.0.10.1"] = bytes.fromhex("000c42112233")
    v[f"{OID['lldpRemPortId']}.0.10.1"] = b"ether5"
    v[f"{OID['lldpRemSysDesc']}.0.10.1"] = b"MikroTik RouterOS 7.16.1 (stable) RB4011iGS+"
    v[f"{OID['lldpRemManAddrIfSubtype']}.0.10.1.1.4.192.168.1.1"] = 2
    v[f"{OID['qFdbPort']}.1.164.187.109.68.85.102"] = 1
    v[f"{OID['qFdbStatus']}.1.164.187.109.68.85.102"] = 3
    return v


@pytest.fixture
def netgear(registry):
    fake = FakeSnmp(gs310tp())
    return registry.get("netgear").cls(ConnectionInfo(host="sw"), session=fake), fake


def test_bitmaps():
    assert ports_to_hex({1, 9, 10}, 2) == "80c0"
    assert bits_to_ports(bytes.fromhex("80c0")) == {1, 9, 10}


def test_plugins_loaded(registry):
    assert {"netgear", "snmp"} <= set(registry.plugins), registry.errors


def test_netgear_facts(netgear):
    p, _ = netgear
    f = p.facts()
    assert f.identity == "SW-Netgear" and f.model == "GS310TP" and f.vendor == "Netgear"
    assert f.os_version == "V1.0.0.10" and f.serial == "6LM1234567" and f.uptime_seconds == 3600
    assert f.mac == "3C:37:86:AA:BB:00" and f.role == "switch"


def test_netgear_collect(netgear):
    p, _ = netgear
    s = p.collect()
    by = {i.name: i for i in s.interfaces}
    assert by["g3"].mode == "access" and by["g3"].pvid == 10 and by["g3"].oper_up and by["g3"].speed_mbps == 1000
    assert by["g10"].mode == "trunk" and by["g10"].tagged_vlans == [10, 20] and by["g10"].pvid == 1
    assert by["g10"].is_uplink and by["g10"].type == "sfp" and not by["g2"].is_uplink
    assert by["g1"].poe_supported and by["g1"].poe_status == "delivering-power" and by["g4"].poe_mode == "off"
    assert not by["g9"].poe_supported and not by["g5"].admin_up and by["g2"].rx_bytes == 2000
    assert not by["vlan1"].physical and by["vlan1"].type == "vlan"
    assert [(m.mac, m.interface, m.vlan) for m in s.macs] == [("A4:BB:6D:44:55:66", "g1", 1)]
    n = s.neighbors[0]
    assert n.interface == "g10" and n.address == "192.168.1.1" and n.board == "RB4011iGS+" and n.remote_interface == "ether5"
    assert n.mac == "00:0C:42:11:22:33"
    assert {v.vid: v.name for v in s.vlans} == {1: "default", 10: "Bureau", 20: "VoIP"}


def test_netgear_set_access_order_and_apply(netgear):
    p, fake = netgear
    changes = p.plan([{"op": "port.set_access", "interface": "g2", "vlan": 10}])
    assert [c.description.split(" :")[0] for c in changes] == ["VLAN 10", "Port g2", "VLAN 1"]  # ajout, PVID, retrait
    res = p.apply([{"op": "port.set_access", "interface": "g2", "vlan": 10}])
    assert res.applied, res.error
    assert bits_to_ports(fake.values[f"{OID['vlanStaticUntagged']}.10"]) == {2, 3}
    assert 2 not in bits_to_ports(fake.values[f"{OID['vlanStaticEgress']}.1"])
    assert fake.values[f"{OID['pvid']}.2"] == 10


def test_netgear_new_vlan_and_trunk(netgear):
    p, fake = netgear
    changes = p.plan([{"op": "port.set_access", "interface": "g2", "vlan": 30}])
    assert changes[0].params["set"][0] == [f"{OID['vlanStaticRowStatus']}.30", "i", 4]
    assert p.apply([{"op": "port.set_trunk", "interface": "g2", "vlans": [10, 20], "native": 1}]).applied
    assert 2 in bits_to_ports(fake.values[f"{OID['vlanStaticEgress']}.20"])
    assert 2 not in bits_to_ports(fake.values[f"{OID['vlanStaticUntagged']}.20"])
    assert 2 in bits_to_ports(fake.values[f"{OID['vlanStaticUntagged']}.1"])


def test_netgear_propagate(netgear):
    p, fake = netgear
    assert p.apply([{"op": "vlan.propagate", "vlans": [{"vid": 30, "name": "Invités"}]}]).applied
    assert fake.values[f"{OID['vlanStaticName']}.30"] == "Invités".encode()
    assert bits_to_ports(fake.values[f"{OID['vlanStaticEgress']}.30"]) == {10}


def test_netgear_guard_rollback_poe(netgear):
    p, fake = netgear
    with pytest.raises(GuardrailError):
        p.plan([{"op": "port.set_admin", "interface": "g10", "enabled": False}])
    fake.fail_on = OID["pvid"]
    res = p.apply([{"op": "port.set_access", "interface": "g2", "vlan": 10}])
    assert not res.applied and res.rolled_back
    assert bits_to_ports(fake.values[f"{OID['vlanStaticEgress']}.10"]) == {3, 10}  # restauré
    fake.fail_on = None
    assert p.apply([{"op": "poe.set", "interface": "g4", "mode": "auto-on"}]).applied
    assert fake.values[f"{OID['pethAdmin']}.1.4"] == 1
    with pytest.raises(PluginError):
        p.plan([{"op": "poe.set", "interface": "g9", "mode": "off"}])


def test_generic_snmp_read_only(registry):
    p = registry.get("snmp").cls(ConnectionInfo(host="sw"), session=FakeSnmp(gs310tp()))
    assert p.collect().interfaces
    with pytest.raises(UnsupportedOperation):
        p.plan([{"op": "port.set_admin", "interface": "g2", "enabled": False}])
