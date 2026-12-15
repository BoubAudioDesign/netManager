"""Filtre d'enregistrement du journal : réussites automatiques des types exclus non gardées."""
from __future__ import annotations

from netmanager_engine.worker import not_logged


class FakeDb:
    def __init__(self, value):
        self.value = value

    def setting(self, key, default=None):
        assert key == "journal_skip_success"
        return default if self.value is None else self.value


def test_skip_only_automatic_successes_of_listed_types():
    db = FakeDb(["collect", "presence"])
    assert not_logged(db, {"type": "collect", "user_id": None}, "done")
    assert not not_logged(db, {"type": "collect", "user_id": None}, "failed")  # échecs toujours gardés
    assert not not_logged(db, {"type": "collect", "user_id": 3}, "done")  # lancée par un utilisateur
    assert not not_logged(db, {"type": "discover", "user_id": None}, "done")  # type non exclu


def test_no_setting_keeps_everything():
    assert not not_logged(FakeDb(None), {"type": "collect", "user_id": None}, "done")
    assert not not_logged(FakeDb("collect"), {"type": "collect", "user_id": None}, "done")  # valeur invalide
