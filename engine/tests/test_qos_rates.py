"""Débit des files MikroTik relevé par le sondeur SNMP (MIKROTIK-MIB) : calcul entre deux relevés, table qos_rates."""
from datetime import datetime

from netmanager_engine.poller import MTX_QSIMPLE, MTX_QTREE, Memory, Poller


class Db:
    def __init__(self):
        self.runs = []

    def run(self, sql, args=()):
        self.runs.append((sql, args))


class Sess:
    def __init__(self, tables):
        self.tables = tables

    def walk(self, oid):
        return {f"{oid}.{k}": v for k, v in self.tables.get(oid, {}).items()}


def test_read_queues_simple_and_tree():
    sess = Sess({MTX_QSIMPLE + ".2": {"5": b"nm-qos-1"}, MTX_QSIMPLE + ".8": {"5": 1000}, MTX_QSIMPLE + ".9": {"5": 50},
                 MTX_QTREE + ".2": {"16777216": b"Q_Down"}, MTX_QTREE + ".7": {"16777216": 9000}})
    assert Poller.read_queues(sess) == {"simple:nm-qos-1": (1000, 50), "tree:Q_Down": (9000, None)}


def test_store_queues_rates_and_counter_reset():
    p, db, mem, dev = Poller.__new__(Poller), Db(), Memory(), {"id": 2}
    now = datetime(2026, 12, 19, 18, 0, 0)
    p.store_queues(db, dev, mem, {"simple:nm-qos-1": (1_000_000, 100_000), "tree:Q_Down": (0, None)}, 100.0, now)
    assert not any(s.startswith("INSERT") for s, _ in db.runs)  # premier relevé : pas encore de débit
    db.runs.clear()
    p.store_queues(db, dev, mem, {"simple:nm-qos-1": (751_000_000, 2_100_000), "tree:Q_Down": (125_000_000, None)}, 110.0, now)
    sql, args = next((s, a) for s, a in db.runs if s.startswith("INSERT INTO qos_rates"))
    assert "ON DUPLICATE KEY UPDATE" in sql
    assert args[:6] == [2, "simple", "nm-qos-1", 600_000_000, 1_600_000, now]
    assert args[6:12] == [2, "tree", "Q_Down", 100_000_000, None, now]
    db.runs.clear()
    # file recréée : compteur revenu en arrière, pas de débit aberrant ; file disparue oubliée
    p.store_queues(db, dev, mem, {"simple:nm-qos-1": (10, 10)}, 120.0, now)
    assert not any(s.startswith("INSERT") for s, _ in db.runs)
    assert list(mem.queues) == ["simple:nm-qos-1"]
