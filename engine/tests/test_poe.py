"""PoE Comware 7 (HP 5130) : cas réel « PoE is disabled », options globales et par port."""
from __future__ import annotations

import pytest

from netmanager_engine.sdk import PluginError

from test_hp import CW, CW_INVALID, make


def poe_disabled_switch() -> dict[str, str]:
    """Switch neuf : aucun port avec « poe enable », les affichages PoE répondent « PoE is disabled »."""
    out = dict(CW)
    out["display current-configuration"] = out["display current-configuration"].replace(" poe enable\n", "")
    for cmd in ("display poe interface", "display poe pse"):
        out[cmd] = " PoE is disabled."
    return out


def test_poe_disabled_ports_still_detected(registry):
    p, _ = make(registry, "comware", poe_disabled_switch(), CW_INVALID)
    by = {i.name: i for i in p.interfaces()}
    g1 = by["GigabitEthernet1/0/1"]
    assert g1.poe_supported and g1.poe_mode == "off" and g1.poe_priority == "low"
    assert not by["Ten-GigabitEthernet1/0/49"].poe_supported  # ports SFP+ : pas de PoE
    info = p.facts().extra["poe"]
    assert info["supported"] and info["enabled_ports"] == 0 and info["ports"] == 4
    assert info["global"]["utilization_threshold"] == 80 and info["global"]["priority_policy"] is False
    assert {o["key"] for o in info["options"]} >= {"utilization_threshold", "priority_policy", "legacy"}
    # activation d'un port : n'échoue plus avec « PoE non disponible »
    [ch] = p.plan([{"op": "poe.set", "interface": "GigabitEthernet1/0/1", "mode": "auto-on"}])
    assert ch.params["commands"] == ["interface GigabitEthernet1/0/1", "poe enable", "quit"]


def test_poe_global_options_and_enable_all(registry):
    p, fake = make(registry, "comware", poe_disabled_switch(), CW_INVALID)
    changes = p.plan([{"op": "poe.global", "enable_all": True,
                       "settings": {"utilization_threshold": 90, "priority_policy": True, "legacy": False}}])
    assert changes[0].params["commands"] == ["poe utilization-threshold 90", "poe pd-policy priority"]
    assert changes[0].before["commands"] == ["undo poe utilization-threshold", "undo poe pd-policy priority"]
    assert changes[1].description == "PoE activé sur 4 port(s)"
    assert changes[1].params["commands"][:3] == ["interface GigabitEthernet1/0/1", "poe enable", "quit"]
    res = p.apply([{"op": "poe.global", "enable_all": True, "settings": {"priority_policy": True}}])
    assert res.applied and fake.saved == 1
    with pytest.raises(PluginError):
        p.plan([{"op": "poe.global", "settings": {"utilization_threshold": 150}}])


def test_poe_global_reads_current_config(registry):
    out = dict(CW)
    out["display current-configuration"] = out["display current-configuration"].replace(
        " sysname SW-5130\n", " sysname SW-5130\n poe utilization-threshold 70\n poe legacy enable\n")
    p, _ = make(registry, "comware", out, CW_INVALID)
    g = p.poe_info()["global"]
    assert g["utilization_threshold"] == 70 and g["legacy"] is True
    [ch] = p.plan([{"op": "poe.global", "settings": {"utilization_threshold": 80, "legacy": False}}])
    assert ch.params["commands"] == ["poe utilization-threshold 80", "undo poe legacy enable"]
    assert ch.before["commands"] == ["poe utilization-threshold 70", "poe legacy enable"]


def test_poe_port_priority_and_max_power(registry):
    out = dict(CW)
    out["display current-configuration"] = out["display current-configuration"].replace(
        "interface GigabitEthernet1/0/2\n shutdown\n poe enable\n",
        "interface GigabitEthernet1/0/2\n shutdown\n poe enable\n poe priority high\n poe max-power 15400\n")
    p, _ = make(registry, "comware", out, CW_INVALID)
    by = {i.name: i for i in p.interfaces()}
    assert by["GigabitEthernet1/0/2"].poe_priority == "high" and by["GigabitEthernet1/0/2"].poe_max_w == 15.4
    [ch] = p.plan([{"op": "poe.set", "interface": "GigabitEthernet1/0/1", "priority": "critical", "max_power_w": 25.5}])
    assert ch.params["commands"] == ["interface GigabitEthernet1/0/1", "poe priority critical", "poe max-power 25500", "quit"]
    assert ch.before["commands"] == ["interface GigabitEthernet1/0/1", "undo poe max-power", "undo poe priority", "quit"]
    [ch] = p.plan([{"op": "poe.set", "interface": "GigabitEthernet1/0/2", "priority": "low", "max_power_w": 30}])
    assert ch.before["commands"] == ["interface GigabitEthernet1/0/2", "poe max-power 15400", "poe priority high", "quit"]
    assert p.plan([{"op": "poe.set", "interface": "GigabitEthernet1/0/2", "priority": "high"}]) == []
    with pytest.raises(PluginError):
        p.plan([{"op": "poe.set", "interface": "GigabitEthernet1/0/1", "max_power_w": 45}])
