"""Signalement des erreurs internes à BugTrack : ce qui part, et surtout ce qui ne part jamais."""
import json

import pytest

from netmanager_engine import bugreport, bugtrack, jobs


@pytest.fixture
def sent(monkeypatch):
    requests = []

    class Now:
        """Fil d'exécution remplacé par un appel direct."""
        def __init__(self, target, args, kwargs, **_):
            self.call = lambda: target(*args, **kwargs)

        def start(self):
            self.call()

    class Response:
        def close(self):
            pass

    monkeypatch.setattr(bugreport.threading, "Thread", Now)
    monkeypatch.setattr(bugtrack.urllib.request, "urlopen", lambda r, timeout: requests.append(r) or Response())
    monkeypatch.setenv("BUGTRACK_URL", "https://bugtrack.test")
    monkeypatch.setenv("BUGTRACK_SECRET", "cle-de-test")
    return requests


def run(error):
    def handler(*_):
        try:
            raise KeyError("phrase-de-passe")
        except KeyError as cause:
            raise error from cause

    job = {"id": 1, "type": "collect"}
    return jobs._run_handler(None, job, handler, {"password": "phrase-de-passe"}, {"name": "SW-CLIENT"})


def test_internal_error_reported_without_message_or_value(sent):
    status, _, error = run(ValueError("snmp community phrase-de-passe sur SW-CLIENT"))
    assert status == "failed" and "phrase-de-passe" in error  # l'interface garde le détail
    [request] = sent
    body = request.data.decode()
    assert "phrase-de-passe" not in body and "SW-CLIENT" not in body and "community" not in body
    data = json.loads(body)
    assert data["type"] == "ValueError" and data["context"] == {"job": "collect"}
    assert data["message"] == "dans test_bugreport.py, handler (cause : KeyError)"


@pytest.mark.parametrize("error", [
    jobs.JobError("refusé"), jobs.PluginError("refusé"), jobs.DeviceUnreachable("hors ligne"), TimeoutError("lent"), EOFError(),
])
def test_expected_failures_not_reported(sent, monkeypatch, error):
    monkeypatch.setattr(jobs, "_mark_offline", lambda *_: None)
    assert run(error)[0] == "failed"
    assert sent == []


def test_nothing_sent_without_configuration(sent, monkeypatch):
    monkeypatch.delenv("BUGTRACK_SECRET")
    assert run(ValueError("x"))[0] == "failed"
    assert sent == []
