"""Garde-fou du plug-in signalé à l'interface (case « confirmation renforcée »)."""
from netmanager_engine import jobs
from netmanager_engine.sdk import GuardrailError, PluginError
from netmanager_engine.sdk.plugin import ApplyResult


def test_apply_result_guardrail_flag():
    assert ApplyResult(changes=[], applied=False, error="x", guardrail=True).to_dict()["guardrail"] is True
    assert "guardrail" not in ApplyResult(changes=[], applied=False, error="x").to_dict()


class _Plugin:
    def __init__(self, exc):
        self.exc = exc

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def apply(self, ops, dry_run=False):
        raise self.exc


def _run(monkeypatch, exc):
    monkeypatch.setattr(jobs, "open_plugin", lambda ctx, device: _Plugin(exc))
    try:
        jobs.handle_apply(None, {}, {"ops": [{"op": "port.set_trunk"}], "dry_run": True}, {"id": 1})
    except jobs.JobError as err:
        return err
    raise AssertionError("JobError attendue")


def test_preview_guardrail_marks_result(monkeypatch):
    err = _run(monkeypatch, GuardrailError("GigabitEthernet1/0/47 est un port montant / trunk : confirmation renforcée requise"))
    assert err.result == {"guardrail": True}
    assert _run(monkeypatch, PluginError("autre erreur")).result is None
