"""API interne du moteur (non exposée publiquement) : santé et catalogue des plug-ins."""
from __future__ import annotations

from fastapi import FastAPI

from . import __version__
from .config import get_settings
from .db import Database
from .plugins import Registry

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
