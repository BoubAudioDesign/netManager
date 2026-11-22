"""Planificateur : collecte périodique, découverte, SSID temporaires, ménage."""
from __future__ import annotations

import logging
import signal
import time
from datetime import timedelta

from .config import get_settings
from .db import Database, utcnow

log = logging.getLogger("netmanager.scheduler")
TICK = 20
_running = True


def _stop(*_args: object) -> None:
    global _running
    _running = False


def schedule_collects(db: Database) -> None:
    interval = int(db.setting("poll_interval", 300))
    default_cred = db.setting("default_credential_id")
    limit = utcnow() - timedelta(seconds=interval)
    devices = db.all(
        "SELECT id, credential_id, role, managed_by_device_id FROM devices "
        "WHERE adoption_state='managed' AND plugin IS NOT NULL AND host IS NOT NULL "
        "AND (last_sync_at IS NULL OR last_sync_at < %s) "
        "AND id NOT IN (SELECT device_id FROM net_jobs WHERE type IN ('collect','discover') "
        "               AND status IN ('queued','running') AND device_id IS NOT NULL)",
        (limit,),
    )
    for d in devices:
        if d["role"] == "ap" and d["managed_by_device_id"] and not d["credential_id"]:
            continue  # borne suivie via son contrôleur CAPsMAN
        if not d["credential_id"] and not default_cred:
            continue
        db.enqueue("collect", d["id"])


def schedule_discovery(db: Database, state: dict) -> None:
    interval = int(db.setting("discovery_interval", 3600))
    if interval <= 0 or time.time() - state.get("last_discovery", 0) < interval:
        return
    seed = db.one("SELECT id FROM devices WHERE is_seed=1 LIMIT 1")
    if seed and not db.has_pending_job("discover", seed["id"]):
        db.enqueue("discover", seed["id"])
    state["last_discovery"] = time.time()


def schedule_wifi(db: Database) -> None:
    now = utcnow()
    for net in db.all("SELECT id, controller_device_id FROM wifi_networks "
                      "WHERE is_temporary=1 AND state='scheduled' AND starts_at <= %s", (now,)):
        db.run("UPDATE wifi_networks SET state='activating' WHERE id=%s", (net["id"],))
        db.enqueue("wifi_apply", net["controller_device_id"], {"network_id": net["id"], "action": "upsert"})
        log.info("Activation du SSID temporaire #%s", net["id"])
    for net in db.all("SELECT id, controller_device_id FROM wifi_networks "
                      "WHERE is_temporary=1 AND state IN ('active','error') AND ends_at IS NOT NULL AND ends_at <= %s",
                      (now,)):
        if db.one("SELECT id FROM net_jobs WHERE type='wifi_apply' AND status IN ('queued','running') "
                  "AND JSON_EXTRACT(payload, '$.network_id') = %s LIMIT 1", (net["id"],)):
            continue
        db.run("UPDATE wifi_networks SET state='expiring' WHERE id=%s", (net["id"],))
        db.enqueue("wifi_apply", net["controller_device_id"], {"network_id": net["id"], "action": "delete"})
        log.info("Expiration du SSID temporaire #%s", net["id"])


def housekeeping(db: Database, state: dict) -> None:
    if time.time() - state.get("last_housekeeping", 0) < 3600:
        return
    now = utcnow()
    interval = int(db.setting("poll_interval", 300))
    db.run("UPDATE clients SET online=0 WHERE online=1 AND last_seen_at < %s", (now - timedelta(seconds=interval * 3),))
    db.run("DELETE FROM interface_stats WHERE ts < %s", (now - timedelta(days=7),))
    db.run("DELETE FROM net_jobs WHERE finished_at < %s", (now - timedelta(days=30),))
    state["last_housekeeping"] = time.time()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    db = Database(get_settings())
    state: dict = {}
    while _running:
        try:
            schedule_collects(db)
            schedule_wifi(db)
            schedule_discovery(db, state)
            housekeeping(db, state)
        except Exception as exc:  # noqa: BLE001
            log.warning("Cycle du planificateur en échec : %s", exc)
            db.conn = None
        for _ in range(TICK):
            if not _running:
                break
            time.sleep(1)


if __name__ == "__main__":
    main()
