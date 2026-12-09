"""Joignabilité des équipements (ping, repli TCP).

Un équipement qui ne répond plus est marqué hors ligne après plusieurs échecs consécutifs : la collecte et le
sondage SNMP le laissent alors de côté (plus une tâche en échec toutes les 5 minutes dans le journal) et seuls les
changements d'état « hors ligne » / « de nouveau en ligne » sont journalisés. Au retour : collecte immédiate.
"""
from __future__ import annotations

import logging
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any

from .db import Database, jdump, utcnow

log = logging.getLogger("netmanager.reachability")

CHECK_EVERY = 30      # secondes entre deux tours
DOWN_AFTER = 3        # échecs consécutifs avant « hors ligne » (~1 min 30)
TCP_PORTS = (22, 443, 80, 8728, 23, 8291)  # repli si l'ICMP est filtré : une connexion refusée prouve aussi la présence


def ping(host: str, timeout: float = 1.0) -> bool:
    try:
        return subprocess.run(["ping", "-c", "1", "-W", str(max(1, int(timeout))), "-n", host],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout + 2).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def tcp_alive(host: str, ports: tuple[int, ...] = TCP_PORTS, timeout: float = 0.8) -> bool:
    for port in ports:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except ConnectionRefusedError:
            return True  # l'équipement a répondu (RST)
        except OSError:
            continue
    return False


def probe(host: str) -> bool:
    return ping(host) or ping(host) or tcp_alive(host)


def _duration(since: datetime | None, now: datetime) -> str:
    if not since:
        return ""
    s = int((now - since).total_seconds())
    if s < 3600:
        return f"{max(1, s // 60)} min"
    if s < 86400:
        return f"{s // 3600} h {s % 3600 // 60:02d}"
    return f"{s // 86400} j {s % 86400 // 3600} h"


def log_transition(db: Database, dev: dict[str, Any], up: bool, now: datetime) -> None:
    """Une seule entrée de journal par changement d'état (type « presence »)."""
    since = dev.get("reachable_changed_at")
    if up:
        message = "De nouveau en ligne" + (f" (hors ligne pendant {_duration(since, now)})" if since else "")
        db.run("INSERT INTO net_jobs (type, device_id, payload, status, result, created_at, started_at, finished_at) "
               "VALUES ('presence', %s, %s, 'done', %s, %s, %s, %s)",
               (dev["id"], jdump({"state": "up"}), jdump({"message": message}), now, now, now))
    else:
        message = "Hors ligne : ne répond plus (ping, ports d'administration)"
        db.run("INSERT INTO net_jobs (type, device_id, payload, status, error, created_at, started_at, finished_at) "
               "VALUES ('presence', %s, %s, 'failed', %s, %s, %s, %s)",
               (dev["id"], jdump({"state": "down"}), message, now, now, now))
    log.info("%s (%s) : %s", dev["name"], dev["host"], message)


class Reachability:
    def __init__(self) -> None:
        self.fails: dict[int, int] = {}
        self.last = 0.0
        self.pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="ping")

    def targets(self, db: Database) -> list[dict[str, Any]]:
        return [d for d in db.all(
            "SELECT id, name, host, role, managed_by_device_id, reachable, reachable_changed_at FROM devices "
            "WHERE adoption_state='managed' AND host IS NOT NULL AND host <> ''") if not d["host"].startswith("127.")]

    def tick(self, db: Database, force: bool = False) -> None:
        if not force and time.time() - self.last < CHECK_EVERY:
            return
        self.last = time.time()
        devices = self.targets(db)
        results = dict(zip([d["id"] for d in devices], self.pool.map(lambda d: probe(d["host"]), devices)))
        now = utcnow()
        for dev in devices:
            alive = results[dev["id"]]
            if alive:
                self.fails[dev["id"]] = 0
                if dev["reachable"] != 1:
                    if dev["reachable"] == 0:  # vraie transition (et non premier relevé)
                        log_transition(db, dev, True, now)
                        db.enqueue("collect", dev["id"])  # de retour : collecte complète sans attendre
                    db.run("UPDATE devices SET reachable=1, reachable_changed_at=%s, status='online', last_seen_at=%s, "
                           "last_error=NULL WHERE id=%s", (now, now, dev["id"]))
                continue
            n = self.fails[dev["id"]] = self.fails.get(dev["id"], 0) + 1
            if n >= DOWN_AFTER and dev["reachable"] != 0:
                log_transition(db, dev, False, now)
                # borne CAPsMAN : l'état radio vient du contrôleur, on ne touche qu'à la joignabilité
                status = "" if dev["role"] == "ap" and dev["managed_by_device_id"] else ", status='offline'"
                db.run(f"UPDATE devices SET reachable=0, reachable_changed_at=%s{status}, "
                       "last_error='Hors ligne : ne répond plus au ping' WHERE id=%s", (now, dev["id"]))
