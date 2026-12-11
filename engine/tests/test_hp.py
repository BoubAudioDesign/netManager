from __future__ import annotations

import pytest

from netmanager_engine.sdk import ConnectionInfo, GuardrailError, PluginError
from netmanager_engine.sdk.cli import parse_kv

INVALID = "Invalid input: {cmd}"


class FakeCli:
    def __init__(self, outputs: dict[str, str], invalid: str = INVALID):
        self.outputs = outputs
        self.invalid = invalid
        self.configs: list[list[str]] = []
        self.saved = 0
        self.fail_on: str | None = None

    def connect(self): ...
    def close(self): ...

    def send_command(self, command: str) -> str:
        return self.outputs.get(command, self.invalid.format(cmd=command))

    def send_config(self, commands: list[str]) -> str:
        if self.fail_on and any(self.fail_on in c for c in commands):
            raise PluginError(f"Commande refusée : {self.fail_on}")
        self.configs.append(list(commands))
        return ""

    def save(self) -> str:
        self.saved += 1
        return ""


def make(registry, name, outputs, invalid=INVALID, verify=False, fake=None):
    # vérification après application désactivée par défaut : la fausse CLI ne modifie pas la configuration affichée
    fake = fake or FakeCli(outputs, invalid)
    return registry.get(name).cls(ConnectionInfo(host="sw"), options={"verify": verify}, session=fake), fake


# =============================================================== ProCurve 2510G
PC = {
    "show system": """
 Status and Counters - General System Information

  System Name        : SW-2510G
  System Contact     :
  System Location    : Baie 1

  MAC Age Time (sec) : 300

  Software revision  : Y.11.52        Base MAC Addr      : 001b3f-a1b2c3
  ROM Version        : Y.11.03        Serial Number      : CN812ABCDE

  Up Time            : 35 days        Memory   - Total   : 21,215,488
  CPU Util (%)       : 4                         Free    : 13,045,000
""",
    "show lldp info local-device": """
 LLDP Local Device Information

  Chassis Type : mac-address
  Chassis Id   : 00 1b 3f a1 b2 c3
  System Name  : SW-2510G
  System Description : ProCurve J9279A Switch 2510G-24, revision Y.11.52, ROM Y.11.03
""",
    "show running-config": """
Running configuration:

; J9279A Configuration Editor; Created on release #Y.11.52

hostname "SW-2510G"
interface 5
   name "Imprimante"
   disable
   exit
vlan 1
   name "DEFAULT_VLAN"
   untagged 1-4,6
   ip address 192.168.1.10 255.255.255.0
   no untagged 5,24
   exit
vlan 10
   name "Bureau"
   untagged 5
   tagged 24
   exit
vlan 20
   name "VoIP"
   tagged 1,24
   exit
""",
    "show interfaces brief": """
 Status and Counters - Port Status

                  | Intrusion                           MDI   Flow  Bcast
  Port   Type      | Alert     Enabled Status Mode       Mode  Ctrl  Limit
  ------ --------- + --------- ------- ------ ---------- ----- ----- ------
  1      100/1000T | No        Yes     Up     1000FDx    MDIX  off   0
  2      100/1000T | No        Yes     Down   1000FDx    Auto  off   0
  3      100/1000T | No        Yes     Up     100FDx     MDI   off   0
  4      100/1000T | No        Yes     Down   1000FDx    Auto  off   0
  5      100/1000T | No        No      Down   1000FDx    Auto  off   0
  6      100/1000T | No        Yes     Down   1000FDx    Auto  off   0
  24     1000SX    | No        Yes     Up     1000FDx          off   0
""",
    "show interfaces 1-6,24": """
 Status and Counters - Port Counters for port 1

  Name  :
  MAC Address      : 001b3f-a1b2ff
  Link Status      : Up
  Totals (Since boot or last clear) :
   Bytes Rx        : 1,234,567         Bytes Tx        : 7,654,321

 Status and Counters - Port Counters for port 24

  Name  :
  MAC Address      : 001b3f-a1b2e8
  Link Status      : Up
  Totals (Since boot or last clear) :
   Bytes Rx        : 99,000            Bytes Tx        : 88,000
""",
    "show mac-address": """
 Status and Counters - Port Address Table

  MAC Address   Located on Port
  ------------- ---------------
  000c42-112233 24
  a4bb6d-445566 3
""",
    "show lldp info remote-device": """
 LLDP Remote Devices Information

  LocalPort | ChassisId                 PortId PortDescr SysName
  --------- + ------------------------- ------ --------- ----------------------
  24        | 00 0c 42 11 22 33         ether3 ether3    core-rb4011
""",
    "show lldp info remote-device 24": """
 LLDP Remote Device Information Detail

  Local Port   : 24
  ChassisType  : mac-address
  ChassisId    : 00 0c 42 11 22 33
  PortType     : interface-name
  PortId       : ether3
  SysName      : core-rb4011
  System Descr : MikroTik RouterOS 7.16.1 (stable) RB4011iGS+
  PortDescr    : ether3

  Remote Management Address
     Type    : ipv4
     Address : 192.168.1.1
""",
}


def test_parse_kv_two_columns():
    kv = parse_kv(PC["show system"])
    assert kv["Software revision"] == "Y.11.52" and kv["Base MAC Addr"] == "001b3f-a1b2c3"
    assert kv["Serial Number"] == "CN812ABCDE" and kv["CPU Util (%)"] == "4" and kv["System Contact"] == ""


def test_port_lists(registry):
    from nm_plugins.procurve.parsers import compress_ports, expand_ports
    assert expand_ports("1-3,5,A1-A2,Trk1") == ["1", "2", "3", "5", "A1", "A2", "Trk1"]
    assert compress_ports(["5", "1", "2", "3", "24", "A1", "A2"]) == "1-3,5,24,A1-A2"


def test_procurve_facts(registry):
    p, _ = make(registry, "procurve", PC)
    f = p.facts()
    assert f.identity == "SW-2510G" and f.model == "2510G-24 (J9279A)" and f.os_version == "Y.11.52"
    assert f.serial == "CN812ABCDE" and f.uptime_seconds == 35 * 86400 and f.mac == "00:1B:3F:A1:B2:C3"
    assert f.cpu_load == 4 and f.role == "switch"


def test_procurve_collect(registry):
    p, _ = make(registry, "procurve", PC)
    s = p.collect()
    by = {i.name: i for i in s.interfaces}
    assert by["1"].mode == "trunk" and by["1"].pvid == 1 and by["1"].tagged_vlans == [20]
    assert by["1"].rx_bytes == 1234567 and by["1"].speed_mbps == 1000 and by["1"].mac == "00:1B:3F:A1:B2:FF"
    assert by["3"].speed_mbps == 100 and by["3"].mode == "access" and by["3"].pvid == 1
    assert not by["5"].admin_up and by["5"].pvid == 10 and by["5"].comment == "Imprimante"
    assert by["24"].type == "sfp" and by["24"].pvid is None and by["24"].tagged_vlans == [10, 20] and by["24"].is_uplink
    assert not by["3"].is_uplink and not by["3"].poe_supported
    assert [(m.mac, m.interface) for m in s.macs] == [("00:0C:42:11:22:33", "24"), ("A4:BB:6D:44:55:66", "3")]
    n = s.neighbors[0]
    assert n.interface == "24" and n.identity == "core-rb4011" and n.board == "RB4011iGS+" and n.address == "192.168.1.1"
    assert {v.vid: v.name for v in s.vlans} == {1: "DEFAULT_VLAN", 10: "Bureau", 20: "VoIP"}


def test_procurve_set_access_and_rollback_text(registry):
    p, _ = make(registry, "procurve", PC)
    [ch] = p.plan([{"op": "port.set_access", "interface": "3", "vlan": 10}])
    assert ch.params["commands"] == ["vlan 10 untagged 3"]
    assert ch.before["commands"] == ["vlan 1 untagged 3"]


def test_procurve_guardrails(registry):
    p, _ = make(registry, "procurve", PC)
    with pytest.raises(GuardrailError):
        p.plan([{"op": "port.set_access", "interface": "1", "vlan": 10}])
    [ch] = p.plan([{"op": "port.set_access", "interface": "1", "vlan": 10, "force": True}])
    assert ch.params["commands"] == ["vlan 10 untagged 1", "vlan 20 no tagged 1"]
    with pytest.raises(GuardrailError):
        p.plan([{"op": "port.set_admin", "interface": "24", "enabled": False}])
    assert p.plan([{"op": "port.set_admin", "interface": "3", "enabled": False}])[0].params["commands"] == ["interface 3 disable"]
    assert p.plan([{"op": "port.set_admin", "interface": "5", "enabled": True}])[0].params["commands"] == ["interface 5 enable"]


def test_procurve_trunk_and_propagate(registry):
    p, _ = make(registry, "procurve", PC)
    [ch] = p.plan([{"op": "port.set_trunk", "interface": "3", "vlans": [10, 20, 30], "native": 1}])
    assert ch.params["commands"] == ['vlan 30 name "VLAN30"', "vlan 10 tagged 3", "vlan 20 tagged 3", "vlan 30 tagged 3"]
    assert ch.before["commands"][-1] == "no vlan 30"
    ch30, ch10 = p.plan([{"op": "vlan.propagate", "vlans": [{"vid": 30, "name": "Invités"}, {"vid": 10}]}])
    assert ch30.params["commands"] == ['vlan 30 name "Invités"', "vlan 30 tagged 1,24"]
    assert ch10.params["commands"] == ["vlan 10 tagged 1"]  # 24 déjà taggé dans le VLAN 10


def test_procurve_apply_saves_or_rolls_back(registry):
    p, fake = make(registry, "procurve", PC)
    res = p.apply([{"op": "port.set_access", "interface": "3", "vlan": 10}])
    assert res.applied and fake.saved == 1 and fake.configs == [["vlan 10 untagged 3"]]

    p, fake = make(registry, "procurve", PC)
    fake.fail_on = "vlan 20 tagged 3"
    res = p.apply([{"op": "port.set_access", "interface": "3", "vlan": 10},
                   {"op": "port.set_trunk", "interface": "3", "vlans": [20], "native": 10}])
    assert not res.applied and res.rolled_back and fake.saved == 0
    assert fake.configs[-1] == ["vlan 1 untagged 3"]  # retour arrière de la 1re opération


def test_procurve_poe_absent(registry):
    p, _ = make(registry, "procurve", PC)
    with pytest.raises(PluginError):
        p.plan([{"op": "poe.set", "interface": "3", "mode": "off"}])


# =============================================================== Comware 7 (HP 5130)
CW_INVALID = "                ^\n % Unrecognized command found at '^' position."
CW = {
    "display version": """HPE Comware Software, Version 7.1.070, Release 3506P10
Copyright (c) 2010-2021 Hewlett Packard Enterprise Development LP
HPE 5130-48G-PoE+-4SFP+ (370W) EI Switch uptime is 0 weeks, 4 days, 2 hours, 23 minutes
Last reboot reason : Cold reboot
""",
    "display device manuinfo": """Slot 1 CPU 0:
DEVICE_NAME          : HPE 5130-48G-PoE+-4SFP+ (370W) EI JG937A
DEVICE_SERIAL_NUMBER : CN89FXXXXX
MAC_ADDRESS          : 3822-D6AA-BB00
""",
    "display current-configuration": """#
 version 7.1.070, Release 3506P10
#
 sysname SW-5130
#
vlan 1
#
vlan 10
 name Bureau
#
vlan 20
 name VoIP
#
interface Vlan-interface1
 ip address 192.168.1.20 255.255.255.0
#
interface GigabitEthernet1/0/1
 port access vlan 10
 poe enable
#
interface GigabitEthernet1/0/2
 shutdown
 poe enable
#
interface GigabitEthernet1/0/3
 description Borne-salon
 port link-type trunk
 port trunk permit vlan 1 10 20
 poe enable
#
interface GigabitEthernet1/0/4
#
interface Ten-GigabitEthernet1/0/49
 port link-type trunk
 port trunk permit vlan 1 10 20
#
return
""",
    "display interface brief": """Brief information on interfaces in route mode:
Link: ADM - administratively down; Stby - standby
Protocol: (s) - spoofing
Interface            Link Protocol Primary IP      Description
InLoop0              UP   UP(s)    --
Vlan1                UP   UP       192.168.1.20

Brief information on interfaces in bridge mode:
Link: ADM - administratively down; Stby - standby
Speed: (a) - auto
Duplex: (a)/A - auto; H - half; F - full
Type: A - access; T - trunk; H - hybrid
Interface            Link Speed   Duplex Type PVID Description
GE1/0/1              UP   1G(a)   F(a)   A    10
GE1/0/2              ADM  auto    A      A    1
GE1/0/3              UP   1G(a)   F(a)   T    1    Borne-salon
GE1/0/4              DOWN auto    A      A    1
XGE1/0/49            UP   10G(a)  F(a)   T    1
""",
    "display interface": """GigabitEthernet1/0/1
Current state: UP
Line protocol state: UP
IP packet frame type: Ethernet II, hardware address: 3822-d6aa-bb01
Description: GigabitEthernet1/0/1 Interface
 Input (total):  118 packets, 15126 bytes
 Output (total): 2200 packets, 300000 bytes
Ten-GigabitEthernet1/0/49
Current state: UP
IP packet frame type: Ethernet II, hardware address: 3822-d6aa-bb31
 Input (total):  5 packets, 640 bytes
 Output (total): 7 packets, 900 bytes
""",
    "display mac-address": """MAC Address      VLAN ID    State            Port/NickName            Aging
a4bb-6d44-5566   10         Learned          GE1/0/1                  Y
000c-4211-2233   1          Learned          XGE1/0/49                Y
""",
    "display poe interface": """Interface   Status   Priority  CurPower  Operating  IEEE   Detection
                               (W)       Status     Class  Status
GE1/0/1     enabled  low       4.4       on         2      delivering-power
GE1/0/2     enabled  low       0.0       off        0      detecting
GE1/0/3     enabled  low       6.1       on         4      delivering-power
GE1/0/4     disabled low       0.0       off        0      disabled
""",
    "display lldp neighbor-information verbose": """LLDP neighbor-information of port 3[GigabitEthernet1/0/3]:
LLDP agent nearest-bridge:
 LLDP neighbor index : 1
 Chassis type        : MAC address
 Chassis ID          : cc2d-e011-2233
 Port ID             : ether1
 System name         : cap-salon
 System description  : MikroTik RouterOS 6.49.10 (long-term) RBcAPGi-5acD2nD
LLDP neighbor-information of port 49[Ten-GigabitEthernet1/0/49]:
LLDP agent nearest-bridge:
 LLDP neighbor index : 1
 Chassis type        : MAC address
 Chassis ID          : 000c-4211-2233
 Port ID             : sfp-sfpplus1
 System name         : core-rb4011
 System description  : MikroTik RouterOS 7.16.1 (stable) RB4011iGS+
 Management address type           : IPv4
 Management address                : 192.168.1.1
""",
}


def test_comware_vid_lists(registry):
    from nm_plugins.comware.parsers import format_vid_lists, parse_vid_list
    assert parse_vid_list("1 10 20 to 22") == {1, 10, 20, 21, 22}
    assert format_vid_lists({1, 10, 20, 21, 22}) == ["1 10 20 to 22"]
    assert len(format_vid_lists(set(range(2, 50, 2)))) == 3  # 24 éléments → 3 lignes de 10 max


def test_comware_facts(registry):
    p, _ = make(registry, "comware", CW, CW_INVALID)
    f = p.facts()
    assert f.identity == "SW-5130" and f.model == "5130-48G-PoE+-4SFP+ (370W) EI"
    assert f.os_version == "7.1.070 R3506P10" and f.os_major == 7 and f.vendor == "HPE"
    assert f.uptime_seconds == 4 * 86400 + 2 * 3600 + 23 * 60 and f.serial == "CN89FXXXXX" and f.mac == "38:22:D6:AA:BB:00"


def test_comware_collect(registry):
    p, _ = make(registry, "comware", CW, CW_INVALID)
    s = p.collect()
    by = {i.name: i for i in s.interfaces}
    g1 = by["GigabitEthernet1/0/1"]
    assert g1.mode == "access" and g1.pvid == 10 and g1.oper_up and g1.speed_mbps == 1000
    assert g1.poe_power_w == 4.4 and g1.poe_mode == "auto-on" and g1.rx_bytes == 15126 and g1.mac == "38:22:D6:AA:BB:01"
    assert not by["GigabitEthernet1/0/2"].admin_up
    g3 = by["GigabitEthernet1/0/3"]
    # liste exacte « port trunk permit vlan 1 10 20 », PVID 1 compris
    assert g3.mode == "trunk" and g3.tagged_vlans == [1, 10, 20] and g3.pvid == 1 and g3.comment == "Borne-salon"
    x = by["Ten-GigabitEthernet1/0/49"]
    assert x.type == "sfp-plus" and x.speed_mbps == 10000 and x.is_uplink
    assert by["GigabitEthernet1/0/4"].poe_mode == "off" and not by["GigabitEthernet1/0/4"].is_uplink
    assert not by["Vlan-interface1"].physical
    assert ("A4:BB:6D:44:55:66", "GigabitEthernet1/0/1") in [(m.mac, m.interface) for m in s.macs]
    rb = next(n for n in s.neighbors if n.identity == "core-rb4011")
    assert rb.interface == "Ten-GigabitEthernet1/0/49" and rb.address == "192.168.1.1" and rb.board == "RB4011iGS+"
    assert {v.vid: v.name for v in s.vlans} == {1: None, 10: "Bureau", 20: "VoIP"}


def test_comware_access(registry):
    p, _ = make(registry, "comware", CW, CW_INVALID)
    [ch] = p.plan([{"op": "port.set_access", "interface": "GigabitEthernet1/0/1", "vlan": 20}])
    assert ch.params["commands"] == ["interface GigabitEthernet1/0/1", "port access vlan 20", "quit"]
    assert ch.before["commands"] == ["interface GigabitEthernet1/0/1", "port link-type access", "port access vlan 10", "quit"]
    [ch] = p.plan([{"op": "port.set_access", "interface": "GE1/0/4", "vlan": 30}])
    assert ch.params["commands"][:2] == ["vlan 30", "quit"] and ch.before["commands"][-1] == "undo vlan 30"


def test_comware_trunk(registry):
    p, _ = make(registry, "comware", CW, CW_INVALID)
    [ch] = p.plan([{"op": "port.set_trunk", "interface": "GigabitEthernet1/0/1", "vlans": [1, 10, 20], "native": 1}])
    assert ch.params["commands"] == ["interface GigabitEthernet1/0/1", "port link-type trunk",
                                     "port trunk permit vlan 1 10 20", "port trunk pvid vlan 1", "quit"]
    # PVID non coché : non autorisé, comme dans la configuration (trames non taggées rejetées)
    [ch] = p.plan([{"op": "port.set_trunk", "interface": "GigabitEthernet1/0/1", "vlans": [10, 20], "native": 1}])
    assert ch.params["commands"] == ["interface GigabitEthernet1/0/1", "port link-type trunk", "undo port trunk permit vlan 1",
                                     "port trunk permit vlan 10 20", "port trunk pvid vlan 1", "quit"]
    assert "PVID 1 non autorisé" in ch.description
    with pytest.raises(GuardrailError):
        p.plan([{"op": "port.set_trunk", "interface": "GigabitEthernet1/0/3", "vlans": [1, 10, 30], "native": 1}])
    # en application aussi (sans prévisualisation) : le résultat porte le drapeau, l'interface propose la confirmation
    res = p.apply([{"op": "port.set_trunk", "interface": "GigabitEthernet1/0/3", "vlans": [1, 10, 30], "native": 1}])
    assert res.error and res.to_dict().get("guardrail") is True
    [ch] = p.plan([{"op": "port.set_trunk", "interface": "GigabitEthernet1/0/3", "vlans": [1, 10, 30], "native": 1, "force": True}])
    assert ch.params["commands"] == ["vlan 30", "quit", "interface GigabitEthernet1/0/3", "port trunk permit vlan 30",
                                     "undo port trunk permit vlan 20", "quit"]
    # cas de SW-MAIN-2 g48 : PVID 130 également autorisé dans la liste
    [ch] = p.plan([{"op": "port.set_trunk", "interface": "GigabitEthernet1/0/3", "vlans": [1, 10, 20, 130], "native": 130,
                    "force": True}])
    assert ch.params["commands"][-4:] == ["interface GigabitEthernet1/0/3", "port trunk permit vlan 130",
                                          "port trunk pvid vlan 130", "quit"]
    assert p.plan([{"op": "port.set_trunk", "interface": "GigabitEthernet1/0/3", "vlans": [1, 10, 20], "native": 1,
                    "force": True}]) == []  # déjà dans cet état : rien à faire


def test_comware_propagate_and_poe(registry):
    p, fake = make(registry, "comware", CW, CW_INVALID)
    chs = p.plan([{"op": "vlan.propagate", "vlans": [{"vid": 30, "name": "Invités"}]}])
    assert chs[0].params["commands"] == ["vlan 30", "name Invités", "quit"]
    assert [c.params["commands"][0] for c in chs[1:]] == ["interface GigabitEthernet1/0/3", "interface Ten-GigabitEthernet1/0/49"]
    res = p.apply([{"op": "poe.set", "interface": "GigabitEthernet1/0/1", "mode": "off"}])
    assert res.applied and fake.configs[-1] == ["interface GigabitEthernet1/0/1", "undo poe enable", "quit"] and fake.saved == 1


def test_comware3_vlan_view_ports(registry):
    from nm_plugins.comware.parsers import parse_current_config
    cfg = parse_current_config("""#
 sysname SW-4500
#
vlan 1
#
vlan 30
 port Ethernet1/0/1 to Ethernet1/0/3
#
interface Ethernet1/0/24
 port link-type trunk
 port trunk permit vlan all
#
""")
    assert cfg.sysname == "SW-4500" and cfg.iface("Ethernet1/0/2").access_vlan == 30
    assert len(cfg.iface("Ethernet1/0/24").trunk_permit) == 4094


# =============================================================== application groupée (CLI)
def test_comware_batches_port_changes_in_one_session(registry):
    p, fake = make(registry, "comware", CW, CW_INVALID)
    ops = [{"op": "poe.set", "interface": "GigabitEthernet1/0/1", "mode": "off"},
           {"op": "poe.set", "interface": "GigabitEthernet1/0/4", "mode": "auto-on"},
           {"op": "port.set_admin", "interface": "GigabitEthernet1/0/4", "enabled": False}]  # même port, indépendant
    res = p.apply(ops)
    assert res.applied, res.error
    # PoE et admin sont indépendants : tout part dans une seule session
    assert fake.configs == [["interface GigabitEthernet1/0/1", "undo poe enable", "quit",
                             "interface GigabitEthernet1/0/4", "poe enable", "quit",
                             "interface GigabitEthernet1/0/4", "shutdown", "quit"]]
    assert fake.saved == 1  # une seule sauvegarde


def test_comware_global_change_flushes_batch(registry):
    from test_mac_auth import op as mac_op
    p, fake = make(registry, "comware", CW, CW_INVALID)
    ops = [{"op": "poe.set", "interface": "GigabitEthernet1/0/4", "mode": "auto-on"},
           mac_op("GigabitEthernet1/0/1")]  # crée le schéma RADIUS : configuration globale
    res = p.apply(ops)
    assert res.applied, res.error
    assert fake.configs[0] == ["interface GigabitEthernet1/0/4", "poe enable", "quit"]  # lot envoyé d'abord
    assert fake.configs[1][0] == "radius scheme netmanager"


def test_batch_failure_rolls_back_everything(registry):
    p, fake = make(registry, "comware", CW, CW_INVALID)
    fake.fail_on = "GigabitEthernet1/0/4"
    ops = [{"op": "poe.set", "interface": "GigabitEthernet1/0/1", "mode": "off"},
           {"op": "poe.set", "interface": "GigabitEthernet1/0/4", "mode": "auto-on"}]
    res = p.apply(ops)
    assert not res.applied and fake.saved == 0
    # le port 1, envoyé dans le même lot, est remis dans son état d'origine
    assert ["interface GigabitEthernet1/0/1", "poe enable", "quit"] in fake.configs


def test_config_save_on_demand(registry):
    for name, outputs, invalid, cmd in (("comware", CW, CW_INVALID, "save force"), ("procurve", PC, None, "write memory")):
        p, fake = make(registry, name, outputs, invalid) if invalid else make(registry, name, outputs)
        assert p.facts().extra["config_save"]
        [ch] = p.plan([{"op": "config.save"}])
        assert ch.action == "save" and ch.command_text() == cmd
        res = p.apply([{"op": "config.save"}])
        assert res.applied and fake.saved == 1 and fake.configs == []  # un seul enregistrement, aucune config


def test_port_bounce_never_saves(registry):
    """Redémarrage de port : désactivation puis réactivation, sans enregistrer l'état intermédiaire."""
    p, fake = make(registry, "comware", CW, CW_INVALID)
    p.options["save"] = False
    down = p.apply([{"op": "port.set_admin", "interface": "GigabitEthernet1/0/1", "enabled": False, "force": True}])
    assert down.applied and down.changes
    p.invalidate()
    assert fake.configs[-1] == ["interface GigabitEthernet1/0/1", "shutdown", "quit"] and fake.saved == 0


def test_procurve_selective_propagate_and_rename(registry):
    p, _ = make(registry, "procurve", PC)
    # seulement le port 24 (liaison vers le routeur) ; VLAN 10 renommé, VLAN 40 créé
    ch10, ch40 = p.plan([{"op": "vlan.propagate", "ports": ["24"], "rename": True,
                          "vlans": [{"vid": 10, "name": "Bureaux"}, {"vid": 40, "name": "IoT"}]}])
    assert ch10.params["commands"] == ['vlan 10 name "Bureaux"']  # 24 déjà taggé
    assert ch10.before["commands"] == ['vlan 10 name "Bureau"']
    assert ch40.params["commands"] == ['vlan 40 name "IoT"', "vlan 40 tagged 24"]
    with pytest.raises(PluginError):
        p.plan([{"op": "vlan.propagate", "ports": ["99"], "vlans": [{"vid": 40}]}])


def test_comware_selective_propagate(registry):
    p, _ = make(registry, "comware", CW, CW_INVALID)
    chs = p.plan([{"op": "vlan.propagate", "ports": ["Ten-GigabitEthernet1/0/49"], "rename": True,
                   "vlans": [{"vid": 30, "name": "Invités"}, {"vid": 10, "name": "Bureaux"}]}])
    cmds = [c.params["commands"] for c in chs]
    assert ["vlan 30", "name Invités", "quit"] in cmds
    assert ["vlan 10", "name Bureaux", "quit"] in cmds
    assert sum(1 for c in cmds if c[0].startswith("interface ")) == 1  # 1/0/3 (trunk) non concerné
    with pytest.raises(PluginError):  # port d'accès : refus explicite
        p.plan([{"op": "vlan.propagate", "ports": ["GigabitEthernet1/0/1"], "vlans": [{"vid": 30}]}])


class ApplyingCli(FakeCli):
    """Fausse CLI qui reflète les commandes dans la configuration affichée (remplacements fournis)."""

    def __init__(self, outputs, invalid, key, replacements):
        super().__init__(dict(outputs), invalid)
        self.key, self.replacements = key, replacements

    def send_config(self, commands):
        out = super().send_config(commands)
        for old, new in self.replacements:
            self.outputs[self.key] = self.outputs[self.key].replace(old, new)
        return out


def test_cli_apply_detects_silently_ignored_command(registry):
    # le switch « accepte » les commandes mais la configuration ne change pas (refus au message non reconnu)
    p, fake = make(registry, "comware", CW, CW_INVALID, verify=True)
    res = p.apply([{"op": "port.set_access", "interface": "GigabitEthernet1/0/1", "vlan": 20}])
    assert not res.applied and res.rolled_back and "pas appliqué" in res.error
    assert fake.saved == 0


def test_cli_apply_verified_when_config_changes(registry):
    fake = ApplyingCli(CW, CW_INVALID, "display current-configuration",
                       [("interface GigabitEthernet1/0/1\n port access vlan 10", "interface GigabitEthernet1/0/1\n port access vlan 20")])
    p, _ = make(registry, "comware", CW, CW_INVALID, verify=True, fake=fake)
    res = p.apply([{"op": "port.set_access", "interface": "GigabitEthernet1/0/1", "vlan": 20}])
    assert res.applied, res.error
    assert fake.saved == 1


def test_comware_trunk_on_mac_auth_port_disables_it(registry):
    cw = dict(CW)
    cw["display current-configuration"] = cw["display current-configuration"].replace(
        "interface GigabitEthernet1/0/1\n port access vlan 10\n", "interface GigabitEthernet1/0/1\n port access vlan 10\n mac-authentication\n")
    p, _ = make(registry, "comware", cw, CW_INVALID)
    [ch] = p.plan([{"op": "port.set_trunk", "interface": "GigabitEthernet1/0/1", "vlans": [10, 20], "native": 1}])
    assert ch.params["commands"][:3] == ["interface GigabitEthernet1/0/1", "undo mac-authentication", "port link-type trunk"]
    assert "mac-authentication" in ch.before["commands"] and "authentification MAC désactivée" in ch.description


def test_port_description_procurve_and_comware(registry):
    p, _ = make(registry, "procurve", PC)
    [ch] = p.plan([{"op": "port.set_description", "interface": "5", "description": "Imprimante RDC"}])
    assert ch.params["commands"] == ['interface 5 name "Imprimante RDC"'] and ch.before["commands"] == ['interface 5 name "Imprimante"']
    assert p.plan([{"op": "port.set_description", "interface": "5", "description": "Imprimante"}]) == []
    p, _ = make(registry, "comware", CW, CW_INVALID)
    [ch] = p.plan([{"op": "port.set_description", "interface": "GigabitEthernet1/0/3", "description": "Borne salon"}])
    assert ch.params["commands"] == ["interface GigabitEthernet1/0/3", "description Borne salon", "quit"]
    assert ch.before["commands"] == ["interface GigabitEthernet1/0/3", "description Borne-salon", "quit"]
    [ch] = p.plan([{"op": "port.set_description", "interface": "GigabitEthernet1/0/1", "description": "Bureau 1"}])
    assert ch.before["commands"] == ["interface GigabitEthernet1/0/1", "undo description", "quit"]


def test_comware_trunk_to_access_then_mac_auth(registry):
    # l'auth MAC exige un port en access : le lot est envoyé, la config relue, puis l'auth MAC planifiée
    fake = ApplyingCli(CW, CW_INVALID, "display current-configuration",
                       [(" port link-type trunk\n port trunk permit vlan 1 10 20\n poe enable", " port access vlan 10\n poe enable")])
    p, _ = make(registry, "comware", CW, CW_INVALID, fake=fake)
    res = p.apply([{"op": "port.set_access", "interface": "GigabitEthernet1/0/3", "vlan": 10, "force": True},
                   {"op": "port.set_mac_auth", "interface": "GigabitEthernet1/0/3", "enabled": True, "multi_vlan": False, "force": True,
                    "radius": {"server": "192.168.130.105", "secret": "x"}}])
    assert res.applied, res.error
    assert len(fake.configs) >= 2 and "port link-type access" in fake.configs[0]
    assert any("mac-authentication" in c for c in fake.configs[-1])
    assert fake.saved == 1
