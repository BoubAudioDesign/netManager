"""API interne du moteur (non exposée publiquement : 127.0.0.1) : santé, catalogue des plug-ins et journal
en temps réel des équipements (lu par l'interface web, qui fait le contrôle des droits)."""
from __future__ import annotations

import threading
import time
from typing import Any

from fastapi import FastAPI, HTTPException

from . import __version__
from .config import get_settings
from .db import Database
from .plugins import Registry
from .sdk import DevicePlugin, PluginError

settings = get_settings()
registry = Registry(settings.plugins_dir).load()
app = FastAPI(title="netManager engine", version=__version__)


@app.get("/health")
def health() -> dict:
    db_ok = True
    try:
        Database(settings).one("SELECT 1 AS ok")
    except Exception:  # noqa: BLE001
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "database": db_ok, "version": __version__}


@app.get("/plugins")
def plugins() -> dict:
    return registry.describe()


@app.post("/plugins/reload")
def reload_plugins() -> dict:
    registry.load()
    return registry.describe()


# --------------------------------------------------------------------- journal en temps réel
# Une connexion par équipement, gardée ouverte entre deux lectures (la fenêtre interroge toutes les 2 s) et
# fermée après LOG_IDLE secondes sans lecture.
LOG_IDLE = 60
_log_sessions: dict[int, dict[str, Any]] = {}
_log_lock = threading.Lock()


def _close_idle_sessions() -> None:
    while True:
        time.sleep(15)
        now = time.monotonic()
        with _log_lock:
            idle = [k for k, v in _log_sessions.items() if now - v["used"] > LOG_IDLE and not v["lock"].locked()]
            stale = [_log_sessions.pop(k) for k in idle]
        for sess in stale:
            try:
                sess["plugin"].close()
            except Exception:  # noqa: BLE001
                pass


threading.Thread(target=_close_idle_sessions, daemon=True, name="log-idle").start()


def _open_log_plugin(device_id: int) -> DevicePlugin:
    from .jobs import Context, JobError, open_plugin

    db = Database(settings)
    try:
        device = db.one("SELECT * FROM devices WHERE id=%s", (device_id,))
        if device is None:
            raise HTTPException(404, "Équipement introuvable")
        info = registry.get(device.get("plugin") or "")
        if info is None or "log" not in info.capabilities:
            raise HTTPException(400, "Cet équipement ne propose pas de journal en temps réel")
        try:
            plugin = open_plugin(Context(db, registry), device)
        except JobError as exc:
            raise HTTPException(400, str(exc)) from exc
    finally:
        if db.conn is not None:
            db.conn.close()
    plugin.connect()
    return plugin


@app.get("/devices/{device_id}/log")
def device_log(device_id: int, cursor: str | None = None, limit: int = 200) -> dict:
    limit = max(1, min(limit, 1000))
    with _log_lock:
        sess = _log_sessions.get(device_id)
        if sess is None:
            sess = _log_sessions[device_id] = {"plugin": None, "lock": threading.Lock(), "used": time.monotonic()}
    with sess["lock"]:
        sess["used"] = time.monotonic()
        for attempt in (1, 2):
            try:
                if sess["plugin"] is None:
                    sess["plugin"] = _open_log_plugin(device_id)
                return sess["plugin"].read_log(cursor=cursor, limit=limit)
            except HTTPException:
                raise
            except Exception as exc:  # noqa: BLE001 - connexion coupée : une reconnexion, puis erreur
                try:
                    if sess["plugin"] is not None:
                        sess["plugin"].close()
                except Exception:  # noqa: BLE001
                    pass
                sess["plugin"] = None
                if attempt == 2:
                    status = 400 if isinstance(exc, PluginError) else 502
                    raise HTTPException(status, f"Lecture du journal impossible : {exc}") from exc
    raise HTTPException(502, "Lecture du journal impossible")
