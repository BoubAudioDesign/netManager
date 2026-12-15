"""Historique du trafic des interfaces : agrégation par paliers et purge.

Points bruts (`interface_stats`) : un par sondage (SNMP, 10 s à 5 min) ou par collecte, pour chaque interface
connectée. Ils sont agrégés dans `interface_stats_rollup` (moyenne et maximum par tranche), puis effacés après
leur durée de conservation. Plus les données sont anciennes, plus la tranche est large, sans jamais dépasser
une heure sur le dernier mois :

    brut     → réglage `stats_raw_hours` (24 h par défaut)
    5 min    → 8 jours
    1 heure  → 90 jours
    1 jour   → 2 ans

Les tranches sont repérées par leur début en secondes Unix (colonne `t`), indépendamment du fuseau de la session
SQL ; les tranches d'un jour commencent à minuit UTC. Chaque passage recalcule la dernière tranche de chaque palier
(tranche en cours comprise) : les graphiques restent à jour à la minute près, et un arrêt du planificateur
est rattrapé au passage suivant.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from .db import Database

log = logging.getLogger("netmanager.stats")

DAY = 86400
# (tranche en secondes, palier source (0 = brut), conservation en secondes)
TIERS: list[tuple[int, int, int]] = [
    (300, 0, 8 * DAY),  # 8 j : la vue « 7 j » reste en tranches de 5 min
    (3600, 300, 90 * DAY),
    (DAY, 3600, 730 * DAY),
]
RAW_HOURS_DEFAULT = 24
EVERY = 60  # s entre deux passages
PURGE_CHUNK = 20000


def raw_hours(db: Database) -> int:
    try:
        return min(168, max(1, int(db.setting("stats_raw_hours", RAW_HOURS_DEFAULT) or RAW_HOURS_DEFAULT)))
    except (TypeError, ValueError):
        return RAW_HOURS_DEFAULT


def bucket(t: float, res: int) -> int:
    return int(t // res * res)


def rollup_sql(res: int, source: int) -> str:
    """Requête d'agrégation d'un palier depuis sa source, à partir de la tranche `t >= %s` (secondes Unix)."""
    upsert = (" ON DUPLICATE KEY UPDATE rx_avg=VALUES(rx_avg), tx_avg=VALUES(tx_avg), rx_max=VALUES(rx_max), "
              "tx_max=VALUES(tx_max), samples=VALUES(samples)")
    cols = "INSERT INTO interface_stats_rollup (interface_id, res, t, rx_avg, tx_avg, rx_max, tx_max, samples) "
    if source == 0:
        return (cols + f"SELECT interface_id, {res}, FLOOR(UNIX_TIMESTAMP(ts) / {res}) * {res} AS b, "
                "ROUND(AVG(rx_bps)), ROUND(AVG(tx_bps)), MAX(rx_bps), MAX(tx_bps), COUNT(*) "
                "FROM interface_stats WHERE ts >= FROM_UNIXTIME(%s) GROUP BY interface_id, b" + upsert)
    # moyenne pondérée par le nombre de points bruts de chaque tranche source
    return (cols + f"SELECT interface_id, {res}, FLOOR(t / {res}) * {res} AS b, "
            "ROUND(SUM(rx_avg * samples) / SUM(samples)), ROUND(SUM(tx_avg * samples) / SUM(samples)), "
            "MAX(rx_max), MAX(tx_max), LEAST(SUM(samples), 65535) "
            f"FROM interface_stats_rollup WHERE res = {source} AND t >= %s GROUP BY interface_id, b" + upsert)


def start_of(db: Database, res: int, source: int) -> int | None:
    """Première tranche à (re)calculer : la dernière déjà enregistrée, sinon le plus ancien point source."""
    row = db.one("SELECT MAX(t) AS t FROM interface_stats_rollup WHERE res=%s", (res,))
    if row and row["t"] is not None:
        return int(row["t"])
    if source == 0:
        row = db.one("SELECT UNIX_TIMESTAMP(MIN(ts)) AS t FROM interface_stats")
    else:
        row = db.one("SELECT MIN(t) AS t FROM interface_stats_rollup WHERE res=%s", (source,))
    return bucket(float(row["t"]), res) if row and row["t"] is not None else None


def rollup(db: Database) -> None:
    for res, source, _keep in TIERS:
        start = start_of(db, res, source)
        if start is not None:
            db.run(rollup_sql(res, source), (start,))


def purge(db: Database, now: float) -> int:
    """Efface les points sortis de leur durée de conservation, par lots (pas de longue transaction)."""
    removed = 0
    jobs: list[tuple[str, Any]] = [("DELETE FROM interface_stats WHERE ts < FROM_UNIXTIME(%s) LIMIT " + str(PURGE_CHUNK),
                                    (int(now) - raw_hours(db) * 3600,))]
    for res, _source, keep in TIERS:
        jobs.append((f"DELETE FROM interface_stats_rollup WHERE res = {res} AND t < %s LIMIT {PURGE_CHUNK}", (int(now) - keep,)))
    for sql, args in jobs:
        while True:
            n = db.run(sql, args)
            removed += n
            if n < PURGE_CHUNK:
                break
    return removed


def maintain(db: Database, state: dict) -> None:
    """Appelé par le planificateur : agrégation chaque minute, purge chaque heure."""
    now = time.time()
    if now - state.get("stats_rollup", 0) < EVERY:
        return
    state["stats_rollup"] = now
    try:
        rollup(db)
        if now - state.get("stats_purge", 0) >= 3600:
            state["stats_purge"] = now
            removed = purge(db, now)
            if removed:
                log.info("Historique du trafic : %s point(s) expiré(s) effacé(s)", removed)
    except Exception as exc:  # noqa: BLE001 - table absente avant la migration, base indisponible…
        log.warning("Historique du trafic : agrégation en échec : %s", exc)
