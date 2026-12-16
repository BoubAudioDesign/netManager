"""Planificateur : collecte périodique, découverte, SSID temporaires, ménage."""
from __future__ import annotations

import logging
import signal
import time
from datetime import timedelta

from .config import get_settings
from .db import Database, utcnow
from . import stats
from .reachability import Reachability
from .sync import cleanup_infra_clients, merge_duplicates

log = logging.getLogger("netmanager.scheduler")
TICK = 20
_running = True


def _stop(*_args: object) -> None:
    global _running
    _running = False


def schedule_collects(db: Database) -> None:
    interval = int(db.setting("poll_interval", 300))
    # équipements suivis en temps réel par le sondeur SNMP : collecte complète (configuration) plus espacée
    snmp_interval = max(interval, int(db.setting("poll_interval_snmp", 900)))
    default_cred = db.setting("default_credential_id")
    ap_default_cred = db.setting("ap_default_credential_id")
    now = utcnow()
    limit = now - timedelta(seconds=interval)
    devices = db.all(
        "SELECT id, credential_id, role, managed_by_device_id, snmp_state, snmp_polled_at, last_sync_at FROM devices "
        "WHERE adoption_state='managed' AND plugin IS NOT NULL AND host IS NOT NULL "
        "AND (last_sync_at IS NULL OR last_sync_at < %s) "
        # hors ligne (ping) : pas de tentative à chaque intervalle, la collecte repart au retour de l'équipement
        "AND (reachable IS NULL OR reachable=1) "
        # une seule tentative par intervalle, y compris en cas d'échec (équipement injoignable)
        "AND id NOT IN (SELECT device_id FROM net_jobs WHERE type IN ('collect','discover') "
        "               AND device_id IS NOT NULL AND (status IN ('queued','running') OR created_at >= %s))",
        (limit, limit),
    )
    for d in devices:
        # bornes CAPsMAN comprises : le contrôleur donne l'état, la collecte directe ajoute uptime, ports, CPU…
        # (identifiant de la borne, sinon identifiant des bornes, sinon identifiant par défaut)
        ap_cred = d["role"] == "ap" and ap_default_cred
        if not d["credential_id"] and not default_cred and not ap_cred:
            continue
        live = d["snmp_state"] == "ok" and d["snmp_polled_at"] and (now - d["snmp_polled_at"]).total_seconds() < 120
        if live and d["last_sync_at"] and (now - d["last_sync_at"]).total_seconds() < snmp_interval:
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


def clients_presence(db: Database) -> None:
    """À chaque cycle : client « hors ligne » s'il n'a été vu nulle part (wifi, table MAC, ARP active) depuis
    `client_offline_minutes` (10 min par défaut) ET que l'équipement où il était vu a été relu depuis sans le revoir
    (ou est injoignable). Un switch interrogé en SNMP toutes les 15 min retire donc un client débranché dès la
    collecte suivante, sans attendre deux collectes complètes.
    Filet de sécurité : hors ligne dans tous les cas après deux collectes complètes sans être revu.
    Client wifi rattaché à une borne CAPsMAN : il n'est revu que par la collecte du contrôleur (table
    d'enregistrement), pas par celle de la borne — c'est donc la relecture du contrôleur qui compte. Sinon la
    collecte directe de la borne, plus fréquente, éteint tous les clients wifi entre deux collectes du contrôleur."""
    now = utcnow()
    timeout = now - timedelta(seconds=max(2, int(db.setting("client_offline_minutes", 10) or 10)) * 60)
    db.run(
        "UPDATE clients c LEFT JOIN devices d ON d.id = c.device_id "
        "LEFT JOIN devices ctl ON ctl.id = d.managed_by_device_id AND c.connection = 'wifi' SET c.online = 0 "
        "WHERE c.online = 1 AND (c.last_seen_at IS NULL OR (c.last_seen_at < %s AND ("
        "c.device_id IS NULL OR d.id IS NULL OR d.reachable = 0 OR ctl.reachable = 0 "
        "OR COALESCE(ctl.last_sync_at, d.last_sync_at) > c.last_seen_at)))",
        (timeout,),
    )
    collect = int(db.setting("poll_interval", 300))
    if db.one("SELECT id FROM devices WHERE snmp_state='ok' LIMIT 1"):
        collect = max(collect, int(db.setting("poll_interval_snmp", 900)))
    cap = now - timedelta(seconds=max(2 * collect + 60, (now - timeout).total_seconds()))
    db.run("UPDATE clients SET online=0 WHERE online=1 AND last_seen_at < %s", (cap,))


def purge_clients(db: Database) -> int:
    """Supprime les clients hors ligne depuis plus de `client_retention_days` jours (7 par défaut ; 0 = jamais).
    Les clients renommés (alias) sont conservés."""
    days = int(db.setting("client_retention_days", 7) or 0)
    if days <= 0:
        return 0
    cutoff = utcnow() - timedelta(days=days)
    # jamais vu actif (adresse connue par une entrée ARP périmée ou un bail) : compté depuis sa première apparition
    return db.run("DELETE FROM clients WHERE online=0 AND alias IS NULL AND (last_seen_at < %s OR "
                  "(last_seen_at IS NULL AND (first_seen_at IS NULL OR first_seen_at < %s)))", (cutoff, cutoff))


def housekeeping(db: Database, state: dict) -> None:
    if time.time() - state.get("last_housekeeping", 0) < 3600:
        return
    now = utcnow()
    purged = purge_clients(db)
    if purged:
        log.info("%s client(s) hors ligne depuis longtemps supprimé(s)", purged)
    merge_duplicates(db)  # même équipement enregistré deux fois (autre adresse IP / interface)
    removed = cleanup_infra_clients(db)  # adresses d'équipements comptées comme clients
    if removed:
        log.info("%s adresse(s) d'équipement retirée(s) des clients", removed)
    db.run("DELETE FROM net_jobs WHERE finished_at < %s", (now - timedelta(days=30),))
    try:  # avancement des tâches : utile pendant et juste après la tâche seulement
        db.run("DELETE FROM net_job_events WHERE created_at < %s", (now - timedelta(days=2),))
    except Exception:  # noqa: BLE001 - table absente avant la migration
        pass
    state["last_housekeeping"] = time.time()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    db = Database(get_settings())
    state: dict = {}
    reach = Reachability()
    while _running:
        try:
            reach.tick(db)
            schedule_collects(db)
            schedule_wifi(db)
            schedule_discovery(db, state)
            clients_presence(db)
            housekeeping(db, state)
            stats.maintain(db, state)  # historique du trafic : agrégation et purge
        except Exception as exc:  # noqa: BLE001
            log.warning("Cycle du planificateur en échec : %s", exc)
            db.conn = None
        for _ in range(TICK):
            if not _running:
                break
            time.sleep(1)


if __name__ == "__main__":
    main()
