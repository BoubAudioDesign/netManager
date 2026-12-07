"""Traitement des tâches (table net_jobs) créées par l'interface web ou le planificateur."""
from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Any, Callable

from . import crypto
from .db import Database, jload, utcnow
from .plugins import Registry
from .sdk import ConnectionInfo, DevicePlugin, DeviceUnreachable, PluginError
from .sync import merge_duplicates, store_state

log = logging.getLogger(__name__)


class JobError(Exception):
    def __init__(self, message: str, result: dict[str, Any] | None = None):
        super().__init__(message)
        self.result = result


class Context:
    def __init__(self, db: Database, registry: Registry):
        self.db = db
        self.registry = registry


Handler = Callable[[Context, dict[str, Any], dict[str, Any], "dict[str, Any] | None"], dict[str, Any]]


# --------------------------------------------------------------------- helpers
def _credential(ctx: Context, device: dict[str, Any], override_id: int | None = None) -> dict[str, Any]:
    cid = (override_id or device.get("credential_id")
           or (device.get("role") == "ap" and ctx.db.setting("ap_default_credential_id"))
           or ctx.db.setting("default_credential_id"))
    if not cid:
        raise JobError("Aucun identifiant associé à l'équipement (ni identifiant par défaut)")
    cred = ctx.db.one("SELECT * FROM credentials WHERE id=%s", (cid,))
    if not cred:
        raise JobError(f"Identifiant #{cid} introuvable")
    return cred


def open_plugin(ctx: Context, device: dict[str, Any], credential: dict[str, Any] | None = None) -> DevicePlugin:
    name = device.get("plugin")
    if not name:
        raise JobError("Aucun plug-in associé à l'équipement")
    info = ctx.registry.get(name)
    if info is None:
        raise JobError(f"Plug-in « {name} » non installé")
    if not device.get("host"):
        raise JobError("Adresse de l'équipement inconnue")
    cred = credential or _credential(ctx, device)
    conn = ConnectionInfo(
        host=device["host"],
        username=cred.get("username") or "",
        password=crypto.decrypt(cred.get("secret")),
        port=cred.get("port"),
        use_tls=bool(cred.get("use_tls")),
        options=jload(cred.get("options"), {}) or {},
    )
    options = {"driver": device["driver"]} if device.get("driver") else {}
    return info.cls(conn, options=options)


def _mark_offline(ctx: Context, device: dict[str, Any] | None, error: str) -> None:
    if device and device.get("role") == "ap" and device.get("managed_by_device_id"):
        # borne CAPsMAN : son état vient du contrôleur ; un échec de connexion directe n'en fait pas une borne éteinte
        ctx.db.run("UPDATE devices SET last_error=%s, updated_at=%s WHERE id=%s", (error[:2000], utcnow(), device["id"]))
        return
    if device:
        ctx.db.run("UPDATE devices SET status='offline', last_error=%s, updated_at=%s WHERE id=%s",
                   (error[:2000], utcnow(), device["id"]))


def _require(device: dict[str, Any] | None) -> dict[str, Any]:
    if device is None:
        raise JobError("Équipement introuvable")
    return device


def _reload(ctx: Context, device_id: int) -> dict[str, Any]:
    return _require(ctx.db.one("SELECT * FROM devices WHERE id=%s", (device_id,)))


# --------------------------------------------------------------------- handlers
def handle_test(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    device = _require(device)
    with open_plugin(ctx, device) as plugin:
        return {"facts": asdict(plugin.facts())}


def handle_collect(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    device = _require(device)
    with open_plugin(ctx, device) as plugin:
        state = plugin.collect()
    return store_state(ctx.db, device, state)


def handle_discover(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    device = device or ctx.db.one("SELECT * FROM devices WHERE is_seed=1 ORDER BY id LIMIT 1")
    if device is None:
        raise JobError("Aucun routeur principal défini (Paramètres → Découverte)")
    summary = handle_collect(ctx, job, payload, device)
    created = summary.get("created_devices", [])
    # les voisins (LLDP / MNDP / CDP) de chaque switch / routeur adopté révèlent les équipements situés
    # derrière eux : on relance leur collecte pour que la découverte couvre tout le réseau
    others = ctx.db.all(
        "SELECT id FROM devices WHERE adoption_state='managed' AND plugin IS NOT NULL AND host IS NOT NULL "
        "AND role IN ('router','switch') AND id<>%s", (device["id"],))
    for d in others:
        if not ctx.db.has_pending_job("collect", d["id"]):
            ctx.db.enqueue("collect", d["id"])
    summary["merged_duplicates"] = merge_duplicates(ctx.db)
    summary["message"] = (f"{len(created)} nouvel(s) équipement(s) découvert(s) depuis le routeur principal ; "
                          f"collecte en cours sur {len(others)} autre(s) switch(es) / routeur(s)")
    return summary


RADIUS_OPS = {"port.set_mac_auth"}


def radius_settings(ctx: Context) -> dict[str, str]:
    server, secret = ctx.db.setting("radius_server_ip"), ctx.db.setting("radius_secret")
    if not server or not secret:
        raise JobError("Serveur RADIUS non configuré (relancer deploy/install.sh)")
    return {"server": str(server), "secret": str(secret)}


def endpoint_entries(ctx: Context) -> list[dict[str, Any]]:
    """Devices autorisés avec un VLAN : alimente la table MAC-based VLAN des CRS1xx."""
    rows = ctx.db.all(
        "SELECT e.mac, COALESCE(e.vlan_vid, u.default_vlan_vid) AS vlan FROM endpoints e "
        "LEFT JOIN network_users u ON u.id = e.network_user_id "
        "WHERE e.enabled = 1 AND (e.expires_at IS NULL OR e.expires_at > UTC_TIMESTAMP())"
    )
    return [{"mac": r["mac"], "vlan": int(r["vlan"])} for r in rows if r["vlan"]]


def _inject_radius(ctx: Context, ops: list[dict]) -> list[dict]:
    """Ajoute à la volée (sans le stocker dans la tâche) serveur/secret RADIUS et liste des devices."""
    if not any(op.get("op") in RADIUS_OPS for op in ops):
        return ops
    radius, entries = radius_settings(ctx), endpoint_entries(ctx)
    return [{**op, "radius": radius, "endpoints": entries} if op.get("op") in RADIUS_OPS else op for op in ops]


def snmp_settings(ctx: Context) -> dict[str, str]:
    community = ctx.db.setting("snmp_community")
    trap_host = ctx.db.setting("snmp_trap_host") or ctx.db.setting("radius_server_ip")
    if not community or not trap_host:
        raise JobError("Supervision SNMP non configurée (Paramètres → Supervision temps réel)")
    return {"community": str(community), "trap_host": str(trap_host)}


def _inject_snmp(ctx: Context, ops: list[dict]) -> list[dict]:
    if not any(op.get("op") == "snmp.configure" for op in ops):
        return ops
    snmp = snmp_settings(ctx)
    return [{**op, "snmp": snmp} if op.get("op") == "snmp.configure" else op for op in ops]


def handle_apply(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    device = _require(device)
    ops = payload.get("ops") or []
    dry_run = bool(payload.get("dry_run"))
    if not ops:
        raise JobError("Aucune opération à appliquer")
    ops = _inject_snmp(ctx, _inject_radius(ctx, ops))
    with open_plugin(ctx, device) as plugin:
        try:
            result = plugin.apply(ops, dry_run=dry_run)
        except PluginError as exc:
            raise JobError(str(exc)) from exc
        out = result.to_dict()
        out["dry_run"] = dry_run
        if result.error:
            raise JobError(result.error + (" (modifications annulées)" if result.rolled_back else ""), out)
        if not dry_run and any(op.get("op") == "snmp.configure" for op in ops):
            # le sondeur SNMP prend le relais dès la fin de la tâche (sondage immédiat demandé)
            ctx.db.run("UPDATE devices SET snmp_state='configured', snmp_error=NULL, poll_requested_at=%s "
                       "WHERE id=%s", (utcnow(), device["id"]))
        if not dry_run and result.changes:
            store_state(ctx.db, _reload(ctx, device["id"]), plugin.collect())
    return out


def handle_wifi_apply(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    db = ctx.db
    net = db.one("SELECT * FROM wifi_networks WHERE id=%s", (payload.get("network_id"),))
    if not net:
        raise JobError("Réseau wifi introuvable")
    controller = device or db.one("SELECT * FROM devices WHERE id=%s", (net["controller_device_id"],))
    if not controller:
        raise JobError("Contrôleur CAPsMAN non défini pour ce réseau")
    action = payload.get("action", "upsert")
    remote = net["remote_name"] or f"nm-{net['id']}"

    if action == "delete":
        ops = [{"op": "wifi.ssid.delete", "name": remote}]
    else:
        ops = [{
            "op": "wifi.ssid.upsert", "name": remote, "ssid": net["ssid"], "security": net["security"],
            "passphrase": crypto.decrypt(net["passphrase"]) if net["passphrase"] else None,
            "vlan": net["vlan_vid"], "hide": bool(net["hide_ssid"]), "enabled": bool(net["enabled"]),
        }]
        if net["is_temporary"] and net["ends_at"]:
            ops.append({"op": "wifi.ssid.expiry", "name": remote, "ssid": net["ssid"],
                        "at": net["ends_at"].isoformat() + "Z"})

    try:
        with open_plugin(ctx, controller) as plugin:
            result = plugin.apply(ops)
            if result.error:
                raise JobError(result.error, result.to_dict())
            store_state(db, _reload(ctx, controller["id"]), plugin.collect())
    except (JobError, PluginError) as exc:
        db.run("UPDATE wifi_networks SET state='error', last_error=%s, updated_at=%s WHERE id=%s",
               (str(exc)[:2000], utcnow(), net["id"]))
        raise

    now = utcnow()
    if action == "delete":
        if payload.get("remove") or not net["is_temporary"]:
            db.run("DELETE FROM wifi_networks WHERE id=%s", (net["id"],))
        else:
            db.run("UPDATE wifi_networks SET state='expired', last_error=NULL, updated_at=%s WHERE id=%s",
                   (now, net["id"]))
    else:
        db.run("UPDATE wifi_networks SET state='active', remote_name=%s, last_error=NULL, updated_at=%s WHERE id=%s",
               (remote, now, net["id"]))
    return result.to_dict()


def handle_adopt(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    """Adoption d'une borne : CAPsMAN activé sur le contrôleur puis borne passée en mode CAP."""
    ap = _require(device)
    controller = ctx.db.one("SELECT * FROM devices WHERE id=%s", (payload.get("controller_device_id"),))
    if not controller:
        raise JobError("Contrôleur CAPsMAN introuvable")
    results: dict[str, Any] = {}
    with open_plugin(ctx, controller) as plugin:
        res = plugin.apply([{"op": "capsman.enable"}])
        if res.error:
            raise JobError(f"Contrôleur : {res.error}", res.to_dict())
        results["controller"] = res.to_dict()

    cred_id = payload.get("credential_id") or ap.get("credential_id") or ctx.db.setting("ap_default_credential_id")
    credential = _credential(ctx, ap, cred_id) if cred_id else {"username": "admin", "secret": None,
                                                                   "port": None, "use_tls": 0, "options": None}
    try:
        with open_plugin(ctx, {**ap, "plugin": ap.get("plugin") or "mikrotik"}, credential) as plugin:
            res = plugin.apply([{"op": "cap.enable", "controller": controller["host"]}])
            if res.error:
                raise JobError(f"Borne : {res.error}", res.to_dict())
            results["ap"] = res.to_dict()
    except DeviceUnreachable as exc:
        raise JobError(f"Borne injoignable ({exc}). Vérifiez l'identifiant de la borne.") from exc
    ctx.db.run("UPDATE devices SET adoption_state='adopting', managed_by_device_id=%s, updated_at=%s WHERE id=%s",
               (controller["id"], utcnow(), ap["id"]))
    ctx.db.enqueue("collect", controller["id"])
    return results


def handle_macvlan_sync(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    """Resynchronise la table MAC → VLAN d'un CRS1xx avec les devices autorisés."""
    device = _require(device)
    with open_plugin(ctx, device) as plugin:
        result = plugin.apply([{"op": "macvlan.sync", "entries": endpoint_entries(ctx)}])
        if result.error:
            raise JobError(result.error, result.to_dict())
    return result.to_dict()


HANDLERS: dict[str, Handler] = {
    "macvlan_sync": handle_macvlan_sync,
    "test": handle_test,
    "collect": handle_collect,
    "discover": handle_discover,
    "apply": handle_apply,
    "wifi_apply": handle_wifi_apply,
    "adopt": handle_adopt,
}

DEVICE_JOBS = {"test", "collect", "discover"}


def run_job(ctx: Context, job: dict[str, Any]) -> tuple[str, dict[str, Any] | None, str | None]:
    payload = jload(job.get("payload"), {}) or {}
    device = ctx.db.one("SELECT * FROM devices WHERE id=%s", (job["device_id"],)) if job.get("device_id") else None
    handler = HANDLERS.get(job["type"])
    if handler is None:
        return "failed", None, f"Type de tâche inconnu : {job['type']}"
    try:
        return "done", handler(ctx, job, payload, device), None
    except DeviceUnreachable as exc:
        if job["type"] in DEVICE_JOBS:
            _mark_offline(ctx, device, str(exc))
        return "failed", None, str(exc)
    except JobError as exc:
        return "failed", exc.result, str(exc)
    except PluginError as exc:
        return "failed", None, str(exc)
    except Exception as exc:  # noqa: BLE001
        log.exception("Tâche %s en échec", job["id"])
        return "failed", None, f"Erreur interne : {exc}"
