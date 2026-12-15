from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from netmanager_engine.plugins import Registry  # noqa: E402
from netmanager_engine.sdk import ConnectionInfo  # noqa: E402


class FakeRos:
    """RouterOS simulé en mémoire : {chemin: [lignes]}."""

    def __init__(self, tables: dict[str, list[dict[str, Any]]], monitors: dict[str, list[dict]] | None = None):
        self.tables = copy.deepcopy(tables)
        self.monitors = monitors or {}
        self.calls: list[tuple] = []
        self.fail_on: tuple[str, str] | None = None
        self._next = 100
        for rows in self.tables.values():
            for i, r in enumerate(rows):
                r.setdefault(".id", f"*{i + 1}")

    def connect(self) -> None: ...
    def close(self) -> None: ...

    def print(self, path: str, **where: Any) -> list[dict[str, Any]]:
        if path not in self.tables:
            raise RuntimeError(f"no such command: {path}")
        return [dict(r) for r in self.tables[path]]

    def _check(self, path: str, action: str) -> None:
        if self.fail_on == (path, action):
            raise RuntimeError(f"simulated failure on {path} {action}")

    def add(self, path: str, **params: Any) -> str:
        self._check(path, "add")
        self._next += 1
        rid = f"*{self._next:X}"
        self.tables.setdefault(path, []).append({".id": rid, **params})
        return rid

    def set(self, path: str, item_id: str | None, **params: Any) -> None:
        self._check(path, "set")
        rows = self.tables[path]
        row = rows[0] if item_id is None else next(r for r in rows if r[".id"] == item_id)
        empty = [k for k, v in params.items() if v == "" and k not in ("comment", "log-prefix")]
        if item_id and empty and path.startswith("/ip/firewall/"):  # comme RouterOS : une adresse, un port… vide est refusé (utiliser unset)
            raise RuntimeError(f"value of {empty[0]} expects a value")
        row.update(params)

    def remove(self, path: str, item_id: str) -> None:
        self._check(path, "remove")
        self.tables[path] = [r for r in self.tables[path] if r[".id"] != item_id]

    def call(self, path: str, command: str, **params: Any) -> list[dict[str, Any]]:
        self.calls.append((path, command, params))
        if command == "unset":
            row = next(r for r in self.tables[path] if r[".id"] == params["numbers"])
            row.pop(params["value-name"], None)
            return []
        return self.monitors.get(f"{path}:{command}", [])

    def row(self, path: str, **match: Any) -> dict[str, Any] | None:
        return next((r for r in self.tables.get(path, []) if all(r.get(k) == v for k, v in match.items())), None)


@pytest.fixture(scope="session")
def registry() -> Registry:
    return Registry(ROOT / "plugins").load()


@pytest.fixture
def make_plugin(registry: Registry):
    def _make(tables: dict, monitors: dict | None = None, options: dict | None = None):
        cls = registry.get("mikrotik").cls
        fake = FakeRos(tables, monitors)
        return cls(ConnectionInfo(host="test"), options=options, client=fake), fake

    return _make
