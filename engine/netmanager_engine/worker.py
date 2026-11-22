"""Worker : exécute les tâches de la file net_jobs (une seule tâche à la fois par équipement)."""
from __future__ import annotations

import logging
import signal
import time

from .config import get_settings
from .db import Database, jdump, utcnow
from .jobs import Context, run_job
from .plugins import Registry

log = logging.getLogger("netmanager.worker")

CLAIM_SQL = """
SELECT * FROM net_jobs
WHERE status = 'queued'
  AND (device_id IS NULL OR device_id NOT IN (
        SELECT device_id FROM (SELECT device_id FROM net_jobs WHERE status = 'running' AND device_id IS NOT NULL) AS busy))
ORDER BY id
LIMIT 1
FOR UPDATE SKIP LOCKED
"""

_running = True


def _stop(*_args: object) -> None:
    global _running
    _running = False


def claim(db: Database) -> dict | None:
    with db.transaction() as cur:
        cur.execute(CLAIM_SQL)
        job = cur.fetchone()
        if job:
            cur.execute("UPDATE net_jobs SET status='running', started_at=%s WHERE id=%s", (utcnow(), job["id"]))
        return job


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    settings = get_settings()
    db = Database(settings)
    registry = Registry(settings.plugins_dir).load()
    log.info("Plug-ins chargés : %s %s", list(registry.plugins), registry.errors or "")
    ctx = Context(db, registry)
    recovered = False

    while _running:
        try:
            if not recovered:
                db.run("UPDATE net_jobs SET status='failed', error='Interrompue (redémarrage du worker)', "
                       "finished_at=%s WHERE status='running'", (utcnow(),))
                recovered = True
            job = claim(db)
        except Exception as exc:  # noqa: BLE001 - base pas encore prête, coupure...
            log.warning("Base indisponible : %s", exc)
            db.conn = None
            time.sleep(5)
            continue
        if not job:
            time.sleep(1)
            continue
        log.info("Tâche #%s %s (équipement %s)", job["id"], job["type"], job["device_id"])
        status, result, error = run_job(ctx, job)
        db.run("UPDATE net_jobs SET status=%s, result=%s, error=%s, finished_at=%s WHERE id=%s",
               (status, jdump(result), error, utcnow(), job["id"]))
        log.info("Tâche #%s → %s %s", job["id"], status, error or "")


if __name__ == "__main__":
    main()
