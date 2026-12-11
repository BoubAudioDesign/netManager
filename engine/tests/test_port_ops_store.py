"""Modification de port : base mise à jour sans relecture complète de l'équipement (sync.store_port_ops)."""
import json

from netmanager_engine.sync import store_port_ops


class Db:
    def __init__(self, default_name=None):
        self.runs, self.default_name = [], default_name

    def one(self, sql, args=()):
        return {"default_name": self.default_name}

    def run(self, sql, args=()):
        self.runs.append((sql, args))


COMWARE = {"id": 26, "facts": json.dumps({"trunk_permit_list": True}), "snmp_state": "ok"}
MIKROTIK = {"id": 1, "facts": "{}", "snmp_state": None}


def updates(db):
    return [(sql, args) for sql, args in db.runs if sql.startswith("UPDATE interfaces")]


def test_trunk_on_comware_keeps_permit_list_with_pvid():
    db = Db()
    assert store_port_ops(db, COMWARE, [{"op": "port.set_trunk", "interface": "Ten-GigabitEthernet1/0/51",
                                         "vlans": [130, 1, 2], "native": 130}])
    [(sql, args)] = updates(db)
    assert "mode=%s" in sql and args[:3] == ("trunk", 130, "[1, 2, 130]") and args[-1] == "Ten-GigabitEthernet1/0/51"
    assert any("poll_requested_at" in sql for sql, _ in db.runs)


def test_trunk_elsewhere_drops_native_from_tagged():
    db = Db()
    assert store_port_ops(db, MIKROTIK, [{"op": "port.set_trunk", "interface": "ether4", "vlans": [10, 20], "native": 10}])
    assert updates(db)[0][1][2] == "[20]"


def test_full_sync_needed():
    # opération hors port, renommage MikroTik, port rallumé sans sondage SNMP
    assert not store_port_ops(Db(), COMWARE, [{"op": "vlan.propagate", "vlans": []}])
    assert not store_port_ops(Db("ether4"), MIKROTIK, [{"op": "port.set_description", "interface": "ether4", "description": "x"}])
    assert not store_port_ops(Db(), MIKROTIK, [{"op": "port.set_admin", "interface": "ether4", "enabled": True}])
    db = Db()
    assert store_port_ops(db, COMWARE, [{"op": "port.set_admin", "interface": "g1", "enabled": True},
                                        {"op": "port.set_description", "interface": "g1", "description": "Bureau"},
                                        {"op": "config.save"}])
    assert [a[0] for _, a in updates(db)] == [True, "Bureau"]
