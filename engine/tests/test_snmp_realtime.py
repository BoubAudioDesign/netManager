"""Supervision temps réel : opération snmp.configure (agent SNMP + traps) et parseurs associés."""
from __future__ import annotations

import pytest

from netmanager_engine.sdk import PluginError

from test_hp import CW, CW_INVALID, PC, make
from test_mikrotik import rb4011

SNMP = {"community": "nmc0ffee1234", "trap_host": "192.168.130.105"}
OP = {"op": "snmp.configure", "snmp": SNMP}

SNMP_TABLES = {
    "/snmp": [{"enabled": False, "trap-target": "", "trap-community": "public", "trap-version": 1,
               "trap-generators": "temp-exception"}],
    "/snmp/community": [{".id": "*0", "name": "public", "addresses": "::/0", "read-access": True, "write-access": False}],
}


def test_requires_settings(registry):
    p, _ = make(registry, "comware", CW, CW_INVALID)
    with pytest.raises(PluginError):
        p.plan([{"op": "snmp.configure"}])


def test_comware_snmp_configure(registry):
    p, _ = make(registry, "comware", CW, CW_INVALID)
    assert p.facts().extra["snmp_configurable"]
    [ch] = p.plan([OP])
    assert ch.params["commands"] == [
        "snmp-agent", "snmp-agent sys-info version v2c v3", "snmp-agent community read simple nmc0ffee1234",
        "snmp-agent target-host trap address udp-domain 192.168.130.105 params securityname nmc0ffee1234 v2c"]
    assert ch.before["commands"][0].startswith("undo snmp-agent target-host")
    assert ch.before["commands"][-1] == "undo snmp-agent"
    assert "nmc0ffee1234" not in ch.command_text()


def test_comware_snmp_already_configured(registry):
    outputs = dict(CW)
    outputs["display current-configuration"] = outputs["display current-configuration"].replace(
        "#\nreturn", "#\n snmp-agent\n snmp-agent community read cipher $c$3$abc\n snmp-agent sys-info version v2c v3\n"
        " snmp-agent target-host trap address udp-domain 192.168.130.105 params securityname nmc0ffee1234 v2c\n#\nreturn")
    p, _ = make(registry, "comware", outputs, CW_INVALID)
    assert p.plan([OP]) == []


SHOW_SNMP = """
 SNMP Communities

  Community Name   MIB View Write Access
  ---------------- -------- ------------
  public           Manager  Unrestricted
  nmc0ffee1234     Operator Restricted

 Trap Receivers

  Link-Change Traps Enabled on Ports [All] : All

  Address               Community       Events Sent Notify Type Retry Timeout
  --------------------- --------------- ----------- ----------- ----- -------
  192.168.130.105       nmc0ffee1234    None        traps       3     15
"""


def test_procurve_snmp_configure(registry):
    from nm_plugins.procurve.parsers import parse_snmp_server
    assert parse_snmp_server(SHOW_SNMP) == ({"public", "nmc0ffee1234"}, {("192.168.130.105", "nmc0ffee1234")})
    p, _ = make(registry, "procurve", PC)
    [ch] = p.plan([OP])
    assert ch.params["commands"] == ['snmp-server community "nmc0ffee1234" operator restricted',
                                     'snmp-server host 192.168.130.105 "nmc0ffee1234"']
    outputs = {**PC, "show snmp-server": SHOW_SNMP}
    p2, _ = make(registry, "procurve", outputs)
    assert p2.plan([OP]) == []


def test_mikrotik_snmp_configure(make_plugin):
    t = rb4011()
    t.update({k: [dict(r) for r in v] for k, v in SNMP_TABLES.items()})
    p, fake = make_plugin(t)
    assert p.facts().extra["snmp_configurable"]
    changes = p.plan([OP])
    assert [c.path for c in changes] == ["/snmp/community", "/snmp"]
    assert "nmc0ffee1234" not in " ".join(c.command_text() for c in changes)
    assert p.apply([OP]).applied
    com = fake.row("/snmp/community", name="nmc0ffee1234")
    assert com["addresses"] == "192.168.130.105/32" and com["write-access"] == "no" and "mask" not in com
    snmp = fake.tables["/snmp"][0]
    assert (snmp["enabled"], snmp["trap-target"], snmp["trap-generators"], snmp["trap-version"]) == \
        ("yes", "192.168.130.105", "interfaces", "2")
    assert "mask" not in snmp
    assert type(p)(p.conn, client=fake).plan([OP]) == []
