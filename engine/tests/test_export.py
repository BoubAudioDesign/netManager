"""Export de configuration : CLI (Comware, ProCurve), MikroTik (/export via fichier temporaire), SNMP (instantané)."""
from __future__ import annotations

import json

from test_hp import CW, CW_INVALID, PC, make
from test_mikrotik import rb4011
from test_snmp import NetgearFake, gs310tp

from netmanager_engine.sdk import ConnectionInfo


def test_cli_exports(registry):
    p, _ = make(registry, "comware", CW, CW_INVALID)
    exp = p.export_config()
    assert exp["format"] == "text" and exp["extension"] == "cfg" and "sysname" in exp["content"]
    p, _ = make(registry, "procurve", PC)
    exp = p.export_config()
    assert exp["content"].strip() == PC["show running-config"].strip()


def test_mikrotik_export_via_temp_file(make_plugin, monkeypatch):
    import nm_plugins.mikrotik.plugin as mt
    monkeypatch.setattr(mt.time, "sleep", lambda _s: None)
    t = rb4011()
    t["/file"] = []
    p, fake = make_plugin(t)
    text = "# RouterOS 7.16\n/interface bridge\nadd name=bridge\n" * 50
    orig_call = fake.call

    def call(path, command, **params):
        if command == "execute":  # l'export crée le fichier
            fake.tables["/file"].append({".id": "*F1", "name": "nm-export.rsc", "size": str(len(text))})
            return []
        if path == "/file" and command == "read":
            off, size = int(params["offset"]), int(params["chunk-size"])
            return [{"data": text[off:off + size]}]
        return orig_call(path, command, **params)

    fake.call = call
    exp = p.export_config()
    assert exp["extension"] == "rsc" and exp["content"] == text
    assert fake.tables["/file"] == []  # fichier temporaire supprimé


def test_snmp_snapshot_export(registry):
    p = registry.get("netgear").cls(ConnectionInfo(host="sw"), session=NetgearFake(gs310tp()))
    exp = p.export_config()
    data = json.loads(exp["content"])
    assert exp["format"] == "json" and data["format"] == "netmanager-snapshot"
    assert {v["vid"] for v in data["vlans"]} >= {1, 10}
    assert all("rx_bytes" not in i for i in data["interfaces"])  # pas de compteurs : configuration uniquement
