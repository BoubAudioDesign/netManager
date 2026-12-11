"""Changement d'état des ports vu par le sondeur : port vidé à la déconnexion, découverte à la connexion."""
from netmanager_engine import jobs, poller
from netmanager_engine.poller import Memory, Poller
from netmanager_engine.sync import clear_ports


class Db:
    def __init__(self, pending=False):
        self.runs, self.jobs, self.pending = [], [], pending

    def run(self, sql, args=()):
        self.runs.append((sql, args))

    def enqueue(self, job_type, device_id=None, payload=None, user_id=None):
        self.jobs.append((job_type, device_id, payload))

    def has_pending_job(self, job_type, device_id, payload_like=None):
        return self.pending


def test_clear_ports_empties_port():
    db = Db()
    clear_ports(db, 25, ["GigabitEthernet1/0/47"])
    sqls = " | ".join(s for s, _ in db.runs)
    assert "DELETE FROM neighbors" in sqls and "mac_devices=NULL" in sqls and "UPDATE clients SET online=0" in sqls
    neighbors = next(a for s, a in db.runs if s.startswith("DELETE FROM neighbors"))
    assert neighbors == (25, "GigabitEthernet1/0/47", "%/GigabitEthernet1/0/47")  # « bridge/port » MikroTik
    db = Db()
    clear_ports(db, 25, [])
    assert db.runs == []


def test_link_down_clears_and_link_up_discovers_later(monkeypatch):
    p = Poller.__new__(Poller)
    dev, mem, db = {"id": 25, "name": "SW-MAIN-2"}, Memory(), Db()
    now = [1000.0]
    monkeypatch.setattr(poller.time, "time", lambda: now[0])

    p.link_events(db, dev, mem, ["GigabitEthernet1/0/13"])
    assert any(s.startswith("DELETE FROM neighbors") for s, _ in db.runs) and not db.jobs

    mem.linked_up.add("GigabitEthernet1/0/47")
    p.link_events(db, dev, mem, [])
    assert mem.discover_at == 1000.0 + poller.LINK_UP_DELAY and not db.jobs  # LLDP pas encore annoncé
    now[0] += 20
    mem.linked_up.add("GigabitEthernet1/0/48")
    p.link_events(db, dev, mem, [])
    assert not db.jobs
    now[0] += poller.LINK_UP_DELAY
    p.link_events(db, dev, mem, [])
    assert db.jobs == [("collect", 25, {"discover": True,
                                        "reason": "port connecté : GigabitEthernet1/0/47, GigabitEthernet1/0/48"})]
    assert mem.discover_at == 0 and not mem.linked_up


def test_link_up_waits_for_running_collect(monkeypatch):
    p = Poller.__new__(Poller)
    dev, mem, db = {"id": 25, "name": "SW-MAIN-2"}, Memory(), Db(pending=True)
    monkeypatch.setattr(poller.time, "time", lambda: 5000.0)
    mem.linked_up.add("GigabitEthernet1/0/47")
    mem.discover_at = 4000.0
    p.link_events(db, dev, mem, [])
    assert not db.jobs and mem.linked_up and mem.discover_at == 5010.0


def test_collect_with_discover_runs_mac_discovery(monkeypatch):
    class Plugin:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def collect(self):
            return State()

    monkeypatch.setattr(jobs, "open_plugin", lambda ctx, device: Plugin())
    monkeypatch.setattr(jobs, "store_state", lambda db, device, state: {"created_devices": [3]})
    monkeypatch.setattr(jobs, "discover_infra_clients", lambda db: [41])
    monkeypatch.setattr(jobs.progress, "info", lambda *a, **k: None)

    class Ctx:
        db = None

    class State:
        interfaces = vlans = macs = neighbors = wifi_clients = []

    assert jobs.handle_collect(Ctx(), {}, {"discover": True}, {"id": 25})["created_devices"] == [3, 41]
    assert jobs.handle_collect(Ctx(), {}, {}, {"id": 25})["created_devices"] == [3]
