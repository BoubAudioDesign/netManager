"""Netgear S350 en ligne de commande SSH (écriture, export, enregistrement) ; lecture toujours en SNMP."""
from __future__ import annotations

import pytest

from netmanager_engine.sdk import ConnectionInfo, GuardrailError, PluginError
from test_snmp import NetgearFake, gs310tp

RUNNING = """SYSTEM CONFIG FILE ::= BEGIN
! Model: GS310TP
! System Up Time: 0 days, 20 hours, 23 mins, 21 secs
system name "SW04"
interface g2
 switchport hybrid pvid 10
!
"""


class FakeCli:
    def __init__(self):
        self.configs: list[list[str]] = []
        self.saved = 0
        self.fail_on: str | None = None

    def connect(self): ...
    def close(self): ...

    def run(self, command, timeout=60):
        return RUNNING if command == "show running-config" else ""

    def configure(self, commands):
        if self.fail_on and any(self.fail_on in c for c in commands):
            raise PluginError(f"Commande refusée par le switch : « {self.fail_on} »")
        self.configs.append(list(commands))

    def save(self):
        self.saved += 1
        return ""


@pytest.fixture
def ng(registry, monkeypatch):
    import nm_plugins.netgear.plugin as ngmod
    monkeypatch.setattr(ngmod.time, "sleep", lambda _s: None)
    cli = FakeCli()
    conn = ConnectionInfo(host="sw", username="admin", password="pw", options={"community": "public"})
    p = registry.get("netgear").cls(conn, session=NetgearFake(gs310tp()), cli=cli)
    return p, cli


def test_snmp_uses_community_not_ssh_password(registry):
    conn = ConnectionInfo(host="sw", username="admin", password="secret-ssh", port=22, options={"community": "nmcom"})
    p = registry.get("netgear").cls(conn)
    assert p.snmp.conn.password == "nmcom" and p.snmp.conn.port == 161 and p.cli is not None
    legacy = registry.get("netgear").cls(ConnectionInfo(host="sw", password="public"))
    assert legacy.cli is None and legacy.snmp.conn.password == "public"  # identifiant SNMP seul : comme avant


def test_facts_and_export(ng):
    p, _ = ng
    f = p.facts()
    assert f.extra["cli"] and f.extra["config_save"]
    exp = p.export_config()
    assert exp["extension"] == "cfg" and "system name" in exp["content"] and "Up Time" not in exp["content"]


def test_set_access_cli(ng):
    p, cli = ng
    [ch] = p.plan([{"op": "port.set_access", "interface": "g2", "vlan": 10}])  # g2 : VLAN 1 non taggé
    assert ch.params["commands"] == ["interface g2", "switchport hybrid allowed vlan add 10 untagged",
                                     "switchport hybrid pvid 10", "switchport hybrid allowed vlan remove 1", "exit"]
    assert ch.before["commands"] == ["interface g2", "switchport hybrid allowed vlan add 1 untagged",
                                     "switchport hybrid pvid 1", "switchport hybrid allowed vlan remove 10", "exit"]
    res = p.apply([{"op": "port.set_access", "interface": "g2", "vlan": 10}])
    assert res.applied and cli.saved == 1 and len(cli.configs) == 1


def test_new_vlan_trunk_poe_admin(ng):
    p, cli = ng
    changes = p.plan([{"op": "port.set_access", "interface": "g2", "vlan": 30}])
    assert changes[0].params["commands"] == ["vlan 30", 'name "VLAN30"', "exit"]
    assert changes[0].before["commands"] == ["no vlan 30"]
    [tr] = p.plan([{"op": "port.set_trunk", "interface": "g2", "vlans": [10, 20], "native": 1}])
    assert "switchport hybrid allowed vlan add 10,20 tagged" in tr.params["commands"]
    [poe] = p.plan([{"op": "poe.set", "interface": "g4", "mode": "auto-on"}])
    assert poe.params["commands"] == ["interface g4", "power inline auto", "exit"]
    [adm] = p.plan([{"op": "port.set_admin", "interface": "g2", "enabled": False}])
    assert adm.params["commands"] == ["interface g2", "shutdown", "exit"]
    with pytest.raises(GuardrailError):
        p.plan([{"op": "port.set_admin", "interface": "g10", "enabled": False}])


def test_failure_rolls_back_and_does_not_save(ng):
    p, cli = ng
    cli.fail_on = "pvid 30"
    res = p.apply([{"op": "port.set_access", "interface": "g2", "vlan": 30}])
    assert not res.applied and res.rolled_back and cli.saved == 0
    assert cli.configs[-1] == ["no vlan 30"]  # le VLAN créé est retiré


def test_save_on_demand(ng):
    p, cli = ng
    res = p.apply([{"op": "config.save"}])
    assert res.applied and cli.saved == 1 and cli.configs == []


def test_vid_list():
    from nm_plugins.netgear.plugin import vid_list
    assert vid_list({1, 2, 3, 7, 10, 11}) == "1-3,7,10-11" and vid_list([5]) == "5"
