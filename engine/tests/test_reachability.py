"""Joignabilité : transitions journalisées une seule fois, collecte relancée au retour."""
from netmanager_engine import reachability as rc


class FakeDb:
    def __init__(self, devices):
        self.devices = devices
        self.sql: list[tuple[str, tuple]] = []
        self.jobs: list[tuple[str, int]] = []

    def all(self, sql, args=()):
        return [dict(d) for d in self.devices]

    def run(self, sql, args=()):
        self.sql.append((sql, args))
        dev = next((d for d in self.devices if d["id"] == args[-1]), None)
        if dev and "reachable=1" in sql:
            dev["reachable"] = 1
        elif dev and "reachable=0" in sql:
            dev["reachable"] = 0
        return 1

    def enqueue(self, job_type, device_id=None, payload=None, user_id=None):
        self.jobs.append((job_type, device_id))

    def logs(self):
        return [a for s, a in self.sql if "INSERT INTO net_jobs" in s]


def test_down_then_up(monkeypatch):
    alive = {"10.0.0.1": True, "10.0.0.2": False}
    monkeypatch.setattr(rc, "probe", lambda host: alive[host])
    db = FakeDb([{"id": 1, "name": "GW", "host": "10.0.0.1", "role": "router", "managed_by_device_id": None, "reachable": None, "reachable_changed_at": None},
                 {"id": 2, "name": "SW", "host": "10.0.0.2", "role": "switch", "managed_by_device_id": None, "reachable": 1, "reachable_changed_at": None},
                 {"id": 3, "name": "lo", "host": "127.0.0.1", "role": "ap", "managed_by_device_id": 1, "reachable": None, "reachable_changed_at": None}])
    r = rc.Reachability()
    for _ in range(rc.DOWN_AFTER - 1):
        r.tick(db, force=True)
    assert db.devices[1]["reachable"] == 1 and not db.logs()  # pas encore hors ligne
    assert db.devices[0]["reachable"] == 1  # premier relevé : pas d'entrée de journal
    for _ in range(5):
        r.tick(db, force=True)
    assert db.devices[1]["reachable"] == 0
    assert len(db.logs()) == 1  # une seule entrée « hors ligne », pas une par tentative
    alive["10.0.0.2"] = True
    r.tick(db, force=True)
    r.tick(db, force=True)
    assert db.devices[1]["reachable"] == 1 and len(db.logs()) == 2
    assert db.jobs == [("collect", 2)]
    assert all(a[0] != 3 for _s, a in db.sql if a)  # 127.x ignoré


def test_tcp_refused_means_alive(monkeypatch):
    import socket

    def refuse(*a, **k):
        raise ConnectionRefusedError

    monkeypatch.setattr(socket, "create_connection", refuse)
    assert rc.tcp_alive("10.9.9.9", ports=(22,))
