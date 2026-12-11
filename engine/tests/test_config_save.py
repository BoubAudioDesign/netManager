"""Réglage « ne pas enregistrer automatiquement la configuration » : option save des plug-ins et indicateur."""
from types import SimpleNamespace

from netmanager_engine.jobs import mark_config_saved


class Db:
    def __init__(self):
        self.runs = []

    def run(self, sql, args=()):
        self.runs.append((sql, args))


def ctx():
    return SimpleNamespace(db=Db())


def test_unsaved_after_apply_without_save():
    c = ctx()
    plugin = SimpleNamespace(options={"save": False})
    mark_config_saved(c, {"id": 4, "facts": '{"config_save": true}'}, plugin, [{"op": "port.set_access"}])
    [(sql, args)] = c.db.runs
    assert "config_unsaved" in sql and args == ("true", 4)


def test_saved_after_explicit_save_and_untouched_otherwise():
    c = ctx()
    mark_config_saved(c, {"id": 4, "facts": "{}"}, SimpleNamespace(options={"save": False}), [{"op": "config.save"}])
    assert c.db.runs[0][1] == ("false", 4)
    c = ctx()
    # enregistrement automatique actif, ou équipement sans enregistrement (MikroTik) : rien à marquer
    mark_config_saved(c, {"id": 4, "facts": '{"config_save": true}'}, SimpleNamespace(options={}), [{"op": "poe.set"}])
    mark_config_saved(c, {"id": 5, "facts": "{}"}, SimpleNamespace(options={"save": False}), [{"op": "poe.set"}])
    assert c.db.runs == []
