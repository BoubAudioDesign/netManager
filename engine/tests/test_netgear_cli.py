"""Netgear S350 avec compte SSH : configuration lue et écrite en ligne de commande, SNMP pour l'état de
fonctionnement. Le faux switch applique réellement les commandes, avec les comportements relevés sur
GS308T / GS310TP 1.0.5.12 (SW-Info, SW04) : `add … untagged` change aussi un VLAN déjà taggé, le PVID peut
désigner un VLAN où le port est taggé, et certaines commandes sont acceptées sans message ni effet."""
from __future__ import annotations

import pytest

from netmanager_engine.sdk import ConnectionInfo, GuardrailError, PluginError
from test_snmp import NetgearFake, gs310tp

LLDP_HEADER = """ Port |   Device ID       |     Port ID      |      SysName      |  Capabilities  |  TTL
 ---- + ----------------- + ---------------- + ----------------- + -------------- + -----"""
LLDP_UPLINK = LLDP_HEADER + "\n  g10 | 00:0C:42:11:22:33 |           ether5 |       core-rb4011 | Bridge, Router |   120"


def expand(vids: str) -> list[int]:
    out = []
    for part in vids.split(","):
        a, _, b = part.partition("-")
        out += list(range(int(a), int(b or a) + 1))
    return out


def port_list(ports: list[int]) -> str:
    """[1, 2, 4, 5, 6] → « g1-2,g4-6 » (comme le switch)."""
    out, run = [], []
    for p in sorted(ports) + [None]:
        if run and p == run[-1] + 1:
            run.append(p)
            continue
        if run:
            out.append(f"g{run[0]}-{run[-1]}" if len(run) > 1 else f"g{run[0]}")
        run = [p] if p is not None else []
    return ",".join(out) or "---"


class FakeSwitchCli:
    """CLI S350 simulée : état (VLAN, appartenance, PVID, nom, désactivation, PoE) modifié par les commandes."""

    def __init__(self):
        self.vlans = {1: "default", 10: "Bureau", 20: "VoIP", 130: "DMZ"}
        self.members: dict[int, dict[int, str]] = {p: {1: "u"} for p in range(1, 11)}
        self.members[1] = self.members[2] = {130: "u"}
        self.members[3] = {10: "u"}
        self.members[7] = {1: "t", 10: "t", 130: "t"}  # cas de SW-Info g7 : PVID 130 taggé
        self.members[8] = {1: "u", 10: "t", 20: "t"}
        self.members[10] = {1: "u", 10: "t", 20: "t"}
        self.pvid = {p: 1 for p in range(1, 11)} | {1: 130, 2: 130, 3: 10, 7: 130}
        self.desc = {p: "" for p in range(1, 11)} | {3: "Bureau 12"}
        self.shut = {p: False for p in range(1, 11)} | {5: True}
        self.poe_off = {p: False for p in range(1, 11)} | {4: True}
        self.lldp = LLDP_UPLINK
        self.configs: list[list[str]] = []
        self.commands: list[str] = []
        self.saved = 0
        self.fail_on: str | None = None    # commande refusée avec un message
        self.ignore_on: str | None = None  # commande acceptée sans message ni effet

    def connect(self): ...
    def close(self): ...

    def run(self, command, timeout=60):
        self.commands.append(command)
        if command == "show running-config":
            return self.running()
        if command == "show vlan 1-4094":
            rows = [" VID  |  VLAN Name  |  Untagged Ports  |  Tagged Ports  |  Type",
                    "------+-------------+------------------+----------------+------"]
            for vid in sorted(self.vlans):
                u = [p for p, m in self.members.items() if m.get(vid) == "u"]
                t = [p for p, m in self.members.items() if m.get(vid) == "t"]
                rows.append(f"  {vid:4d} | {self.vlans[vid]:>11s} | {port_list(u):>16s} | {port_list(t):>14s} | Static")
            return "\n".join(rows)
        if command == "show lldp neighbor":
            return self.lldp
        return "Unknown command"

    def running(self) -> str:
        out = ["SYSTEM CONFIG FILE ::= BEGIN", "! Model: GS310TP", "! System Up Time: 0 days, 1 hours", "!",
               'system name "SW04"', "!"]
        for vid, name in sorted(self.vlans.items()):
            if vid != 1:
                out += [f"vlan {vid}", "", f' name "{name}"']  # ligne vide comme sur le switch réel
        out.append("!")
        for p in range(1, 11):
            out.append(f"interface g{p}")
            if self.pvid[p] != 1:
                out.append(f" switchport hybrid pvid {self.pvid[p]}")
            if self.shut[p]:
                out += [" shutdown", ""]
            if self.desc[p]:
                out.append(f' description "{self.desc[p]}"')
            if self.poe_off[p]:
                out.append(" power inline never")
            out.append("!")
        return "\n".join(out) + "\n"

    def configure(self, commands):
        self.configs.append(list(commands))
        port = vlan = None
        for cmd in commands:
            if self.fail_on and self.fail_on in cmd:
                raise PluginError(f"Commande refusée par le switch : « {cmd} »")
            if self.ignore_on and self.ignore_on in cmd:
                continue
            words = cmd.split()
            if cmd.startswith("interface g"):
                port, vlan = int(cmd[11:]), None
            elif words[0] == "vlan":
                vlan = int(words[1])
                self.vlans.setdefault(vlan, f"VLAN{vlan:04d}")
            elif cmd.startswith("no vlan "):
                vid = int(words[2])
                self.vlans.pop(vid, None)
                for m in self.members.values():
                    m.pop(vid, None)
            elif words[0] == "name" and vlan:
                self.vlans[vlan] = cmd[5:].strip('"')
            elif cmd.startswith("switchport hybrid allowed vlan add "):
                for vid in expand(words[5]):
                    if vid in self.vlans:  # VLAN absent : ignoré sans message
                        self.members[port][vid] = "t" if words[6] == "tagged" else "u"
            elif cmd.startswith("switchport hybrid allowed vlan remove "):
                for vid in expand(words[5]):
                    self.members[port].pop(vid, None)
            elif cmd.startswith("switchport hybrid pvid "):
                self.pvid[port] = int(words[3])  # accepté même si le VLAN n'existe pas
            elif cmd in ("shutdown", "no shutdown"):
                self.shut[port] = cmd == "shutdown"
            elif cmd.startswith("description "):
                self.desc[port] = cmd[12:].strip('"')
            elif cmd == "no description":
                self.desc[port] = ""
            elif cmd.startswith("power inline "):
                self.poe_off[port] = words[2] == "never"
            elif cmd in ("exit", "end"):
                port = vlan = None

    def save(self):
        self.saved += 1
        return ""


@pytest.fixture
def ng(registry, monkeypatch):
    import nm_plugins.netgear.plugin as ngmod
    monkeypatch.setattr(ngmod.time, "sleep", lambda _s: None)
    cli = FakeSwitchCli()
    conn = ConnectionInfo(host="sw", username="admin", password="pw", options={"community": "public"})
    p = registry.get("netgear").cls(conn, session=NetgearFake(gs310tp()), cli=cli)
    return p, cli


def port(p, name):
    return next(i for i in p.interfaces() if i.name == name)


def test_snmp_uses_community_not_ssh_password(registry):
    conn = ConnectionInfo(host="sw", username="admin", password="secret-ssh", port=22, options={"community": "nmcom"})
    p = registry.get("netgear").cls(conn)
    assert p.snmp.conn.password == "nmcom" and p.snmp.conn.port == 161 and p.cli is not None
    legacy = registry.get("netgear").cls(ConnectionInfo(host="sw", password="public"))
    assert legacy.cli is None and legacy.snmp.conn.password == "public"  # identifiant SNMP seul : comme avant


def test_facts_and_export(ng):
    p, _ = ng
    f = p.facts()
    assert f.extra["cli"] and f.extra["config_save"] and f.extra["trunk_tagged_pvid"]
    exp = p.export_config()
    assert exp["extension"] == "cfg" and "system name" in exp["content"] and "Up Time" not in exp["content"]


def test_configuration_read_from_cli(ng):
    """VLAN, PVID, nom, activation et PoE viennent de la CLI, même quand le SNMP dit autre chose."""
    p, _ = ng
    g7 = port(p, "g7")
    assert (g7.mode, g7.pvid, g7.tagged_vlans) == ("trunk", 130, [1, 10, 130])
    g3 = port(p, "g3")
    assert (g3.mode, g3.pvid, g3.comment) == ("access", 10, "Bureau 12")
    assert port(p, "g1").pvid == 130  # SNMP : PVID 1
    assert port(p, "g4").poe_mode == "off" and port(p, "g1").poe_mode == "auto-on"
    assert port(p, "g5").admin_up is False
    assert {v.vid: v.name for v in p.vlans()}[130] == "DMZ"
    assert port(p, "g10").is_uplink  # voisin LLDP lu en CLI


def test_trunk_tagged_pvid_kept(ng):
    """Cas de SW-Info g7 : PVID 130 également coché en taggé → rien à changer (130 n'est plus détaggé)."""
    p, cli = ng
    assert p.plan([{"op": "port.set_trunk", "interface": "g7", "vlans": [1, 10, 130], "native": 130, "force": True}]) == []
    # natif non coché en taggé : il passe non taggé
    [ch] = p.plan([{"op": "port.set_trunk", "interface": "g7", "vlans": [1, 10], "native": 130, "force": True}])
    assert "switchport hybrid allowed vlan add 130 untagged" in ch.params["commands"]
    res = p.apply([{"op": "port.set_trunk", "interface": "g7", "vlans": [1, 10], "native": 130, "force": True}])
    assert res.applied and cli.members[7] == {1: "t", 10: "t", 130: "u"} and cli.saved == 1


def test_trunk_native_becomes_tagged_pvid(ng):
    p, cli = ng
    [ch] = p.plan([{"op": "port.set_trunk", "interface": "g8", "vlans": [1, 10, 20], "native": 1, "force": True}])
    assert "PVID 1 taggé" in ch.description
    assert ch.params["commands"] == ["interface g8", "switchport hybrid allowed vlan add 1,10,20 tagged",
                                     "switchport hybrid pvid 1", "exit"]
    res = p.apply([{"op": "port.set_trunk", "interface": "g8", "vlans": [1, 10, 20], "native": 1, "force": True}])
    assert res.applied and cli.members[8] == {1: "t", 10: "t", 20: "t"} and cli.pvid[8] == 1


def test_trunk_change_native(ng):
    p, cli = ng
    res = p.apply([{"op": "port.set_trunk", "interface": "g8", "vlans": [10, 130], "native": 20, "force": True}])
    assert res.applied and cli.members[8] == {10: "t", 130: "t", 20: "u"} and cli.pvid[8] == 20


def test_set_access_cli(ng):
    p, cli = ng
    [ch] = p.plan([{"op": "port.set_access", "interface": "g2", "vlan": 10}])  # g2 : VLAN 130 non taggé
    assert ch.params["commands"] == ["interface g2", "switchport hybrid allowed vlan add 10 untagged",
                                     "switchport hybrid pvid 10", "switchport hybrid allowed vlan remove 130", "exit"]
    assert ch.before["commands"] == ["interface g2", "switchport hybrid allowed vlan add 130 untagged",
                                     "switchport hybrid pvid 130", "switchport hybrid allowed vlan remove 10", "exit"]
    res = p.apply([{"op": "port.set_access", "interface": "g2", "vlan": 10}])
    assert res.applied and cli.saved == 1 and len(cli.configs) == 1
    assert cli.members[2] == {10: "u"} and cli.pvid[2] == 10


def test_new_vlan_trunk_poe_admin(ng):
    p, cli = ng
    changes = p.plan([{"op": "port.set_access", "interface": "g2", "vlan": 30}])
    assert changes[0].params["commands"] == ["vlan 30", 'name "VLAN30"', "exit"]
    assert changes[0].before["commands"] == ["no vlan 30"]
    [poe] = p.plan([{"op": "poe.set", "interface": "g4", "mode": "auto-on"}])  # g4 : PoE coupé (CLI)
    assert poe.params["commands"] == ["interface g4", "power inline auto", "exit"]
    assert p.plan([{"op": "poe.set", "interface": "g1", "mode": "auto-on"}]) == []
    [adm] = p.plan([{"op": "port.set_admin", "interface": "g2", "enabled": False}])
    assert adm.params["commands"] == ["interface g2", "shutdown", "exit"]
    assert p.plan([{"op": "port.set_admin", "interface": "g5", "enabled": False}]) == []
    [desc] = p.plan([{"op": "port.set_description", "interface": "g3", "description": "Accueil"}])
    assert desc.params["commands"] == ["interface g3", 'description "Accueil"', "exit"]
    assert desc.before["commands"] == ["interface g3", 'description "Bureau 12"', "exit"]
    with pytest.raises(GuardrailError):
        p.plan([{"op": "port.set_admin", "interface": "g10", "enabled": False}])
    res = p.apply([{"op": "port.set_access", "interface": "g2", "vlan": 30}])
    assert res.applied and cli.vlans[30] == "VLAN30" and cli.members[2] == {30: "u"}


def test_failure_rolls_back_and_does_not_save(ng):
    p, cli = ng
    cli.fail_on = "pvid 30"
    res = p.apply([{"op": "port.set_access", "interface": "g2", "vlan": 30}])
    assert not res.applied and res.rolled_back and cli.saved == 0
    assert cli.configs[-1] == ["no vlan 30"] and 30 not in cli.vlans  # le VLAN créé est retiré


def test_silently_ignored_command_is_detected(ng):
    """Le switch accepte la commande sans l'appliquer : relecture, échec signalé, annulation, rien d'enregistré."""
    p, cli = ng
    cli.ignore_on = "pvid 10"
    res = p.apply([{"op": "port.set_access", "interface": "g2", "vlan": 10}])
    assert not res.applied and res.rolled_back and cli.saved == 0
    assert "sans les appliquer" in res.error
    assert cli.members[2] == {130: "u"} and cli.pvid[2] == 130  # état d'origine rétabli


def test_save_on_demand(ng):
    p, cli = ng
    res = p.apply([{"op": "config.save"}])
    assert res.applied and cli.saved == 1 and cli.configs == []


def test_vid_list():
    from nm_plugins.netgear.plugin import vid_list
    assert vid_list({1, 2, 3, 7, 10, 11}) == "1-3,7,10-11" and vid_list([5]) == "5"


def test_parsers_on_real_output():
    from nm_plugins.netgear.plugin import parse_port_list, parse_running_config, parse_show_vlan
    assert parse_port_list("g3-6,lag1-2") == [("g", 3), ("g", 4), ("g", 5), ("g", 6), ("lag", 1), ("lag", 2)]
    assert parse_port_list("---") == []
    table = parse_show_vlan("""  VID  |     VLAN Name    |        Untagged Ports        |        Tagged Ports          |  Type
-------+------------------+------------------------------+------------------------------+---------
     1 |          default |                  g3-6,lag1-8 |                         g7-8 | Default
   130 |              DMZ |                         g1-2 |                         g7-8 | Static
       |                  |                              |                          g10 |
  4089 |       Auto-Video |                          --- |                          --- | Auto-Video """)
    assert table[1][1][:4] == [("g", 3), ("g", 4), ("g", 5), ("g", 6)] and table[1][2] == [("g", 7), ("g", 8)]
    assert table[130] == ("DMZ", [("g", 1), ("g", 2)], [("g", 7), ("g", 8), ("g", 10)])  # suite sur 2 lignes
    assert table[4089][1:] == ([], [])
    cfg = parse_running_config("""SYSTEM CONFIG FILE ::= BEGIN
vlan 2

 name "vlan2-Public"
vlan 3
 name "vlan3-Audio"
interface g3

 switchport hybrid pvid 4
 switchport hybrid allowed vlan add 4 untagged
!
interface g7
 switchport hybrid pvid 130
 shutdown

 description "nm test"
 power inline never
!
""")
    assert cfg.vlan_names == {2: "vlan2-Public", 3: "vlan3-Audio"}
    assert cfg.port(("g", 3)).pvid == 4 and cfg.port(("g", 1)).pvid == 1
    g7 = cfg.port(("g", 7))
    assert (g7.pvid, g7.shutdown, g7.description, g7.poe_off) == (130, True, "nm test", True)


def test_lldp_neighbors_from_cli(ng):
    """GS308T / GS310TP : LLDP-MIB absente en SNMP, voisins lus en ligne de commande."""
    p, cli = ng
    cli.lldp = LLDP_HEADER + """
   g7 | 4C:AE:A3:39:90:78 |4C:AE:A3:39:90:D0 |         SW-MAIN-3 |          Other |   107
   g8 | 78:9A:18:16:6F:C0 |           ether9 |           MAIN-GW | Bridge, Router |   120
   g8 | 78:9A:18:16:6F:C0 |      vlan130-DMZ |           MAIN-GW | Bridge, Router |   120
   g9 | 54:14:A7:4E:B5:A4 |54:14:A7:4E:B5:A4 |            PS308G |                |   113"""
    ns = p.neighbors()
    assert [(n.interface, n.identity, n.mac, n.remote_interface) for n in ns] == [
        ("g7", "SW-MAIN-3", "4C:AE:A3:39:90:78", "4C:AE:A3:39:90:D0"),
        ("g8", "MAIN-GW", "78:9A:18:16:6F:C0", "ether9"),  # une ligne par interface VLAN : gardé une fois
        ("g9", "PS308G", "54:14:A7:4E:B5:A4", "54:14:A7:4E:B5:A4"),
    ]
    assert ns[1].platform == "MikroTik" and ns[0].platform is None and ns[0].address is None
    p.neighbors()
    assert cli.commands.count("show lldp neighbor") == 1  # lu une fois par collecte


def test_legacy_snmp_only_unchanged(registry):
    """Sans compte SSH : lecture SNMP (Q-BRIDGE, LLDP-MIB) comme avant."""
    p = registry.get("netgear").cls(ConnectionInfo(host="sw", password="public"), session=NetgearFake(gs310tp()))
    assert [n.identity for n in p.neighbors()] == ["core-rb4011"]
    assert port(p, "g3").pvid == 10 and port(p, "g1").pvid == 1
    assert not p.facts().extra["trunk_tagged_pvid"]


def test_missing_community_explained(registry):
    from netmanager_engine.sdk import DeviceUnreachable

    class Silent(NetgearFake):
        def connect(self):
            raise DeviceUnreachable("SNMP sw : No SNMP response received before timeout")

    conn = ConnectionInfo(host="sw", username="admin", password="pw")  # compte SSH, communauté oubliée
    p = registry.get("netgear").cls(conn, session=Silent(gs310tp()), cli=FakeSwitchCli())
    with pytest.raises(DeviceUnreachable, match="Communauté SNMP"):
        p.connect()
