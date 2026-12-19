"""Sauvegarde préalable : export complet avant toute écriture d'une opération du routeur (page Routeur)."""
import pytest

from netmanager_engine import jobs
from netmanager_engine.sdk.plugin import ApplyResult


class _Plugin:
    def __init__(self, export_error=None):
        self.export_error = export_error
        self.calls: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def export_config(self, section=None):
        self.calls.append("export")
        if self.export_error:
            raise self.export_error
        return {"content": "/queue simple\n", "format": "text", "extension": "rsc"}

    def apply(self, ops, dry_run=False):
        self.calls.append("apply-dry" if dry_run else "apply")
        return ApplyResult(changes=[], applied=not dry_run)


def _run(monkeypatch, plugin, op, dry_run):
    monkeypatch.setattr(jobs, "open_plugin", lambda ctx, device: plugin)
    monkeypatch.setattr(jobs, "_inject_manager", lambda ctx, ops: ops)
    monkeypatch.setattr(jobs, "store_export", lambda ctx, device, exp, user: {"export_id": 52})
    return jobs.handle_apply(None, {"user_id": 1}, {"ops": [op], "dry_run": dry_run}, {"id": 2})


def test_router_op_backed_up_before_apply(monkeypatch):
    plugin = _Plugin()
    out = _run(monkeypatch, plugin, {"op": "qos.policy.set", "id": 7}, dry_run=False)
    assert plugin.calls == ["export", "apply"] and out["backup_id"] == 52


def test_preview_and_port_ops_not_backed_up(monkeypatch):
    plugin = _Plugin()
    _run(monkeypatch, plugin, {"op": "qos.policy.set", "id": 7}, dry_run=True)
    _run(monkeypatch, plugin, {"op": "port.set_admin", "interface": "ether2"}, dry_run=False)
    assert plugin.calls == ["apply-dry", "apply"]


def test_failed_backup_blocks_the_change(monkeypatch):
    plugin = _Plugin(export_error=RuntimeError("délai dépassé"))
    with pytest.raises(jobs.JobError, match="aucune modification faite"):
        _run(monkeypatch, plugin, {"op": "route.set", "dst": "10.9.0.0/24"}, dry_run=False)
    assert plugin.calls == ["export"]
