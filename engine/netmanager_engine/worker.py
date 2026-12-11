"""Worker : exécute les tâches de la file net_jobs.

Plusieurs tâches tournent en parallèle (NM_WORKERS, 4 par défaut), jamais deux pour un même équipement :
une longue modification sur un switch ne bloque plus la collecte ni les prévisualisations des autres.
"""
from __future__ import annotations

import logging
import os
import signal
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .config import get_settings
from .db import Database, jdump, utcnow
from .jobs import Context, run_job
from .plugins import Registry
from .sdk import progress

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
MAX_EVENTS = 3000  # par tâche : au-delà, les détails sont ignorés (étapes et erreurs toujours gardées)
_claim_lock = threading.Lock()  # une réservation à la fois : deux tâches d'un même équipement jamais en parallèle


def _stop(*_args: object) -> None:
    global _running
    _running = False


def claim(db: Database) -> dict | None:
    with _claim_lock:
        with db.transaction() as cur:
            cur.execute(CLAIM_SQL)
            job = cur.fetchone()
            if job:
                cur.execute("UPDATE net_jobs SET status='running', started_at=%s WHERE id=%s", (utcnow(), job["id"]))
            return job


class Runner:
    def __init__(self, settings, registry: Registry):
        self.settings = settings
        self.registry = registry
        self.local = threading.local()

    def ctx(self) -> Context:
        # une connexion à la base par fil d'exécution (pymysql n'est pas partageable entre threads)
        if not hasattr(self.local, "ctx"):
            self.local.ctx = Context(Database(self.settings), self.registry)
        return self.local.ctx

    def events_db(self) -> Database:
        # connexion séparée : les événements restent visibles même pendant une transaction de la tâche
        if not hasattr(self.local, "events"):
            self.local.events = Database(self.settings)
        return self.local.events

    def reporter(self, job_id: int) -> progress.Reporter:
        """Écrit l'avancement de la tâche dans net_job_events (lu par la fenêtre de suivi de l'interface)."""
        db = self.events_db()
        count = 0

        def write(level: str, message: str) -> None:
            nonlocal count
            count += 1
            if count > MAX_EVENTS and level == "detail":
                return
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            try:
                db.run("INSERT INTO net_job_events (job_id, level, message, created_at) VALUES (%s, %s, %s, %s)",
                       (job_id, level, message, now))
            except Exception:  # noqa: BLE001 - table absente (migration à venir) ou coupure : suivi ignoré
                db.conn = None

        return write

    def run(self, job: dict) -> None:
        ctx = self.ctx()
        log.info("Tâche #%s %s (équipement %s)", job["id"], job["type"], job["device_id"])
        # avancement enregistré pour les tâches lancées depuis l'interface (suivies dans la fenêtre de suivi) ;
        # les collectes automatiques du planificateur n'ont personne pour les regarder
        progress.set_reporter(self.reporter(job["id"]) if job.get("user_id") else None)
        try:
            status, result, error = run_job(ctx, job)
        except Exception as exc:  # noqa: BLE001 - la tâche ne doit jamais rester « running »
            status, result, error = "failed", None, f"Erreur interne : {exc}"
        finally:
            progress.set_reporter(None)
        try:
            ctx.db.run("UPDATE net_jobs SET status=%s, result=%s, error=%s, finished_at=%s WHERE id=%s",
                       (status, jdump(result), error, utcnow(), job["id"]))
        except Exception:  # noqa: BLE001 - connexion perdue : nouvelle tentative avec une connexion neuve
            ctx.db.conn = None
            ctx.db.run("UPDATE net_jobs SET status=%s, result=%s, error=%s, finished_at=%s WHERE id=%s",
                       (status, jdump(result), error, utcnow(), job["id"]))
        log.info("Tâche #%s → %s %s", job["id"], status, error or "")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    settings = get_settings()
    db = Database(settings)
    registry = Registry(settings.plugins_dir).load()
    workers = max(1, int(os.environ.get("NM_WORKERS", "4")))
    log.info("Plug-ins chargés : %s %s — %s tâche(s) en parallèle", list(registry.plugins), registry.errors or "", workers)
    runner = Runner(settings, registry)
    active: set = set()
    recovered = False

    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="job") as pool:
        while _running:
            active = {f for f in active if not f.done()}
            if len(active) >= workers:
                time.sleep(0.3)
                continue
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
            active.add(pool.submit(runner.run, job))


if __name__ == "__main__":
    main()
