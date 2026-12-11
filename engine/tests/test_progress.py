"""Suivi d'avancement des tâches (sdk.progress) et journal en temps réel (capacité « log »)."""
from __future__ import annotations

from netmanager_engine.sdk import Change, ConnectionInfo, DevicePlugin, UnsupportedOperation, progress


class Dummy(DevicePlugin):
    name = "dummy"

    def __init__(self, fail: bool = False):
        super().__init__(ConnectionInfo(host="x"))
        self.fail = fail
        self.done: list[str] = []

    def connect(self) -> None: ...
    def close(self) -> None: ...
    def facts(self): ...
    def collect(self): ...

    def plan_op(self, op):
        return [Change(f"Port {op['port']}", "/interface", "set", {"disabled": "no"}, target_id=op["port"])]

    def execute(self, change):
        if self.fail and change.target_id == "2":
            raise RuntimeError("refusé")
        self.done.append(change.target_id)

    def revert(self, change):
        self.done.remove(change.target_id)


def capture():
    events: list[tuple[str, str]] = []
    progress.set_reporter(lambda level, msg: events.append((level, msg)))
    return events


def test_no_reporter_is_noop():
    progress.set_reporter(None)
    progress.step("rien")  # aucune erreur hors tâche


def test_apply_reports_steps_and_details():
    events = capture()
    try:
        Dummy().apply([{"port": "1"}, {"port": "3"}])
    finally:
        progress.set_reporter(None)
    levels = [lv for lv, _ in events]
    assert levels[0] == "step" and "2 opération" in events[0][1]
    assert ("info", "Port 1") in events and ("info", "Port 3") in events
    assert any(lv == "detail" and "/interface/set" in m for lv, m in events)
    assert events[-1] == ("info", "2 changement(s) appliqué(s)")


def test_apply_failure_reports_error_and_rollback():
    events = capture()
    try:
        res = Dummy(fail=True).apply([{"port": "1"}, {"port": "2"}])
    finally:
        progress.set_reporter(None)
    assert res.rolled_back
    assert any(lv == "error" and "refusé" in m for lv, m in events)
    assert any(lv == "warn" and "Annulation" in m for lv, m in events)


def test_dry_run_reports_planned_count():
    events = capture()
    try:
        Dummy().apply([{"port": "1"}], dry_run=True)
    finally:
        progress.set_reporter(None)
    assert events[-1] == ("info", "1 changement(s) prévu(s)")


def test_reporter_errors_never_break_job():
    def boom(level, msg):
        raise RuntimeError("base indisponible")
    progress.set_reporter(boom)
    try:
        assert Dummy().apply([{"port": "1"}]).applied
    finally:
        progress.set_reporter(None)


def test_read_log_unsupported_by_default():
    try:
        Dummy().read_log()
    except UnsupportedOperation:
        return
    raise AssertionError("read_log aurait dû être refusé")


LOG = [
    {".id": "*A", "time": "10:00:01", "topics": "system,info", "message": "router rebooted"},
    {".id": "*B", "time": "10:00:02", "topics": "interface,warning", "message": "ether2 link down"},
    {".id": "*C", "time": "10:00:03", "topics": "system,error,critical", "message": "login failure"},
]


def test_mikrotik_read_log_cursor(make_plugin):
    plugin, _ = make_plugin({"/log": LOG})
    first = plugin.read_log(limit=2)
    assert [e["message"] for e in first["entries"]] == ["ether2 link down", "login failure"]
    assert [e["level"] for e in first["entries"]] == ["warn", "error"]
    assert first["cursor"] == str(0xC)
    assert plugin.read_log(cursor=first["cursor"])["entries"] == []


def test_mikrotik_read_log_after_reboot(make_plugin):
    plugin, _ = make_plugin({"/log": LOG})
    # curseur plus grand que la dernière entrée : identifiants repartis de zéro, on relit les dernières
    out = plugin.read_log(cursor="9999")
    assert len(out["entries"]) == 3 and out["cursor"] == str(0xC)


def test_mikrotik_declares_log_capability(registry):
    assert "log" in registry.get("mikrotik").capabilities
