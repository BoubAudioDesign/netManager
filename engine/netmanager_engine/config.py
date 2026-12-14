from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    plugins_dir: str
    worker_id: str
    firmware_dir: str = "/var/lib/netmanager/firmware"


def get_settings() -> Settings:
    return Settings(
        db_host=os.environ.get("NM_DB_HOST", "127.0.0.1"),
        db_port=int(os.environ.get("NM_DB_PORT", "3306")),
        db_name=os.environ.get("NM_DB_NAME", "netmanager"),
        db_user=os.environ.get("NM_DB_USER", "netmanager"),
        db_password=os.environ.get("NM_DB_PASSWORD", ""),
        plugins_dir=os.environ.get(
            "NM_PLUGINS_DIR", os.path.join(os.path.dirname(os.path.dirname(__file__)), "plugins")
        ),
        worker_id=os.environ.get("NM_WORKER_ID", os.environ.get("HOSTNAME", "worker")),
        # images de firmware déposées depuis l'interface (écrites par le site web, lues par le worker)
        firmware_dir=os.environ.get("NM_FIRMWARE_DIR", "/var/lib/netmanager/firmware"),
    )
