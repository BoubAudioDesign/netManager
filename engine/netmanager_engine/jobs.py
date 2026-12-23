"""Traitement des tâches (table net_jobs) créées par l'interface web ou le planificateur."""
from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Any, Callable

from . import bugreport, crypto
from .db import Database, jdump, jload, utcnow
from .plugins import Registry
import hashlib
import time

from .sdk import ConnectionInfo, DevicePlugin, DeviceUnreachable, GuardrailError, PluginError, UnsupportedOperation, progress
from .sync import discover_infra_clients, merge_duplicates, store_port_ops, store_state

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


def credential_options(cred: dict[str, Any]) -> dict[str, Any]:
    """Options de l'identifiant ; la communauté SNMP (chiffrée en base) est déchiffrée sous options["community"]."""
    options = dict(jload(cred.get("options"), {}) or {})
    if options.get("snmp_community"):
        options["community"] = crypto.decrypt(options.pop("snmp_community"))
    return options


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
        options=credential_options(cred),
    )
    options = {"driver": device["driver"]} if device.get("driver") else {}
    if ctx.db.setting("skip_config_save", False):
        # Paramètres → Général : pas d'enregistrement de la configuration de démarrage après une modification
        # (save / write memory) ; l'opérateur enregistre depuis la fiche (« Enregistrer la config »)
        options["save"] = False
    progress.step(f"Connexion à {device.get('name') or device['host']} ({device['host']}, plug-in {name})")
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
        progress.step("Lecture des informations de l'équipement")
        return {"facts": asdict(plugin.facts())}


def handle_collect(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    device = _require(device)
    with open_plugin(ctx, device) as plugin:
        progress.step("Lecture de l'état de l'équipement")
        state = plugin.collect()
    progress.info(f"{len(state.interfaces)} interface(s), {len(state.vlans)} VLAN, {len(state.macs)} entrée(s) MAC, "
                  f"{len(state.neighbors)} voisin(s)" + (f", {len(state.wifi_clients)} client(s) wifi" if state.wifi_clients else ""))
    progress.step("Enregistrement dans netManager")
    summary = store_state(ctx.db, device, state)
    if payload.get("discover"):
        # demandée par le sondeur après la connexion d'un port : nouvel équipement sans LLDP (switch muet…)
        progress.step("Recherche d'équipements réseau parmi les clients (adresse MAC)")
        summary["created_devices"] = summary.get("created_devices", []) + discover_infra_clients(ctx.db)
    return summary


def handle_discover(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    device = device or ctx.db.one("SELECT * FROM devices WHERE is_seed=1 ORDER BY id LIMIT 1")
    if device is None:
        raise JobError("Aucun routeur principal défini (Paramètres → Découverte)")
    summary = handle_collect(ctx, job, payload, device)
    progress.step("Recherche d'équipements réseau parmi les clients (adresse MAC)")
    summary["created_devices"] = summary.get("created_devices", []) + discover_infra_clients(ctx.db)
    created = summary["created_devices"]
    progress.info(f"{len(created)} nouvel(s) équipement(s) découvert(s)")
    # les voisins (LLDP / MNDP / CDP) de chaque switch / routeur adopté révèlent les équipements situés
    # derrière eux : on relance leur collecte pour que la découverte couvre tout le réseau
    others = ctx.db.all(
        "SELECT id FROM devices WHERE adoption_state='managed' AND plugin IS NOT NULL AND host IS NOT NULL "
        "AND role IN ('router','switch') AND id<>%s", (device["id"],))
    progress.step(f"Collecte demandée sur {len(others)} autre(s) switch(es) / routeur(s)")
    for d in others:
        if not ctx.db.has_pending_job("collect", d["id"]):
            ctx.db.enqueue("collect", d["id"])
    progress.step("Fusion des doublons")
    summary["merged_duplicates"] = merge_duplicates(ctx.db)
    summary["message"] = (f"{len(created)} nouvel(s) équipement(s) découvert(s) depuis le routeur principal ; "
                          f"collecte en cours sur {len(others)} autre(s) switch(es) / routeur(s)")
    return summary


RADIUS_OPS = {"port.set_mac_auth", "mac_auth.ensure"}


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


def _inject_manager(ctx: Context, ops: list[dict]) -> list[dict]:
    """Adresse du serveur netManager pour les routes (garde-fou : une route ne doit pas en détourner l'accès) et les
    files de bande passante (garde-fou : le serveur ne doit pas être bridé au point de ne plus gérer le routeur)."""
    kinds = ("route.set", "route.remove", "qos.policy.set")
    if not any(op.get("op") in kinds for op in ops):
        return ops
    manager = ctx.db.setting("snmp_trap_host") or ctx.db.setting("radius_server_ip")
    return [{**op, "manager": manager} if op.get("op") in kinds else op for op in ops]


# opérations du routeur (page Routeur) : export complet de la configuration avant toute écriture
BACKUP_OPS = ("qos.", "internet.", "ip.address.", "route.", "dhcp.lease.")


def backup_before(ctx: Context, job: dict, device: dict, plugin: DevicePlugin) -> int:
    """Sauvegarde préalable (export complet conservé dans netManager) ; sans sauvegarde, rien n'est modifié."""
    progress.step("Sauvegarde de la configuration avant modification")
    try:
        saved = store_export(ctx, device, plugin.export_config(), job.get("user_id"))
    except Exception as exc:  # noqa: BLE001 - toute erreur d'export bloque l'écriture
        raise JobError(f"Sauvegarde préalable impossible ({exc}) : aucune modification faite") from exc
    return int(saved["export_id"])


def handle_apply(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    device = _require(device)
    ops = payload.get("ops") or []
    dry_run = bool(payload.get("dry_run"))
    if not ops:
        raise JobError("Aucune opération à appliquer")
    ops = _inject_manager(ctx, _inject_snmp(ctx, _inject_radius(ctx, ops)))
    # nom de port en dernier : sur MikroTik il renomme l'interface, les autres opérations visent encore l'ancien nom
    ops = sorted(ops, key=lambda o: o.get("op") == "port.set_description")
    with open_plugin(ctx, device) as plugin:
        backup_id = None
        if not dry_run and any(str(op.get("op", "")).startswith(BACKUP_OPS) for op in ops):
            backup_id = backup_before(ctx, job, device, plugin)
        try:
            result = plugin.apply(ops, dry_run=dry_run)
        except PluginError as exc:
            # garde-fou du plug-in (port montant vu par l'équipement, pas encore par netManager) : signalé à
            # l'interface, qui propose la case de confirmation renforcée
            raise JobError(str(exc), {"guardrail": True} if isinstance(exc, GuardrailError) else None) from exc
        out = result.to_dict()
        out["dry_run"] = dry_run
        if backup_id:
            out["backup_id"] = backup_id
        if result.error:
            raise JobError(result.error + (" (modifications annulées)" if result.rolled_back else ""), out)
        if not dry_run and any(op.get("op") == "snmp.configure" for op in ops):
            # le sondeur SNMP prend le relais dès la fin de la tâche (sondage immédiat demandé)
            ctx.db.run("UPDATE devices SET snmp_state='configured', snmp_error=NULL, poll_requested_at=%s "
                       "WHERE id=%s", (utcnow(), device["id"]))
        if not dry_run and result.changes:
            mark_config_saved(ctx, device, plugin, ops)
            if store_port_ops(ctx.db, _reload(ctx, device["id"]), ops):
                # modification de port : état du port déjà relu par la vérification, base mise à jour directement ;
                # voisins, clients et compteurs suivent par le sondage SNMP et la collecte périodique
                progress.info("Base mise à jour (relecture complète inutile pour une modification de port)")
            else:
                # synchronisation en fin de tâche : les pages ouvertes reflètent aussitôt l'état réel de l'équipement
                progress.step("Synchronisation : relecture de l'état de l'équipement")
                t = time.monotonic()
                store_state(ctx.db, _reload(ctx, device["id"]), plugin.collect())
                out.setdefault("timings", {})["synchronisation"] = round(time.monotonic() - t, 1)
    return out


def mark_config_saved(ctx: Context, device: dict, plugin: DevicePlugin, ops: list[dict]) -> None:
    """Configuration de démarrage à jour ou non (`facts.config_unsaved`) : modification appliquée sans
    enregistrement (réglage « ne pas enregistrer ») → non enregistrée ; enregistrement explicite → à jour."""
    if any(op.get("op") == "config.save" for op in ops):
        unsaved = False
    elif plugin.options.get("save", True) is False and (jload(device.get("facts"), {}) or {}).get("config_save"):
        unsaved = True
    else:
        return
    try:
        # MariaDB : pas de CAST(... AS JSON) ; JSON_EXTRACT(valeur, '$') insère un vrai booléen
        ctx.db.run("UPDATE devices SET facts=JSON_SET(COALESCE(facts, JSON_OBJECT()), '$.config_unsaved', JSON_EXTRACT(%s, '$')) "
                   "WHERE id=%s", (jdump(unsaved), device["id"]))
    except Exception:  # noqa: BLE001 - indicateur seulement : ne fait pas échouer une modification déjà appliquée
        log.exception("device %s : indicateur config_unsaved non mis à jour", device["id"])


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
            progress.step("Synchronisation du contrôleur")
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
    progress.step(f"Contrôleur {controller.get('name')} : activation de CAPsMAN")
    with open_plugin(ctx, controller) as plugin:
        res = plugin.apply([{"op": "capsman.enable"}])
        if res.error:
            raise JobError(f"Contrôleur : {res.error}", res.to_dict())
        results["controller"] = res.to_dict()

    cred_id = payload.get("credential_id") or ap.get("credential_id") or ctx.db.setting("ap_default_credential_id")
    credential = _credential(ctx, ap, cred_id) if cred_id else {"username": "admin", "secret": None,
                                                                   "port": None, "use_tls": 0, "options": None}
    try:
        progress.step(f"Borne {ap.get('name')} : passage en mode CAP")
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
    entries = endpoint_entries(ctx)
    progress.step(f"Table MAC → VLAN : {len(entries)} device(s) autorisé(s)")
    with open_plugin(ctx, device) as plugin:
        result = plugin.apply([{"op": "macvlan.sync", "entries": entries}])
        if result.error:
            raise JobError(result.error, result.to_dict())
    return result.to_dict()


def handle_port_bounce(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    """Redémarre un port (désactivation, pause, réactivation) : le device se reconnecte et se ré-authentifie,
    par exemple pour rejoindre le VLAN qui vient de lui être attribué. L'état intermédiaire n'est jamais
    enregistré sur l'équipement : en cas de problème, un redémarrage du switch rétablit le port."""
    device = _require(device)
    iface, seconds = payload["interface"], max(2, min(int(payload.get("seconds", 5)), 30))
    with open_plugin(ctx, device) as plugin:
        plugin.options["save"] = False
        progress.step(f"Désactivation du port {iface}")
        down = plugin.apply([{"op": "port.set_admin", "interface": iface, "enabled": False, "force": True}])
        if down.error:
            raise JobError(f"Désactivation du port impossible : {down.error}", down.to_dict())
        if not down.changes:
            raise JobError(f"Le port {iface} est déjà désactivé : rien à redémarrer")
        progress.step(f"Pause de {seconds} s")
        time.sleep(seconds)
        progress.step(f"Réactivation du port {iface}")
        up = plugin.apply([{"op": "port.set_admin", "interface": iface, "enabled": True, "force": True}])
        if up.error:  # nouvel essai : un port laissé coupé priverait le device de réseau
            progress.warn(f"Réactivation en échec ({up.error}) : nouvel essai")
            time.sleep(2)
            up = plugin.apply([{"op": "port.set_admin", "interface": iface, "enabled": True, "force": True}])
            if up.error:
                raise JobError(f"Port {iface} désactivé mais réactivation en échec : {up.error} — à réactiver "
                               "(fiche du port ou redémarrage du switch, l'état coupé n'ayant pas été enregistré)")
    ctx.db.run("UPDATE devices SET poll_requested_at=%s WHERE id=%s", (utcnow(), device["id"]))  # état à jour
    return {"message": f"Port {iface} redémarré ({seconds} s)", "interface": iface}


# --------------------------------------------------------------------- pare-feu
def firewall_ops(ctx: Context, device: dict) -> list[dict]:
    """Règles netManager de l'équipement (base) → opérations génériques firewall.sync / firewall.order."""
    db = ctx.db
    # règles spécifiques dans l'ordre choisi, puis politiques par défaut des paires de zones (comme UniFi)
    rules = db.all("SELECT * FROM firewall_rules WHERE device_id=%s ORDER BY is_zone_default, position, id", (device["id"],))
    zones_db = {z["id"]: z for z in db.all("SELECT * FROM firewall_zones WHERE device_id=%s", (device["id"],))}
    zones = {str(z["id"]): {"name": z["name"], "interfaces": jload(z["interfaces"], []) or []}
             for z in zones_db.values() if z["kind"] != "gateway"}
    port_groups = {r["id"]: r for r in db.all("SELECT * FROM firewall_port_groups")}
    out = []
    for r in rules:
        if r.get("is_zone_default") and r["action"] == "limited":
            out.extend(_limited_policy(r, zones_db, port_groups))
            continue
        protocol, ports = r["protocol"] or "any", None
        if r["port_type"] == "ports":
            ports = r["port_value"]
        elif r["port_type"] == "group":
            pg = port_groups.get(int(r["port_value"])) if str(r["port_value"] or "").isdigit() else None
            if not pg:
                raise JobError(f"Règle #{r['id']} : groupe de ports introuvable")
            ports, protocol = pg["ports"], pg["protocol"] or protocol
        src_zone, dst_zone, chain = r.get("src_zone_id"), r.get("dst_zone_id"), r["chain"]
        if dst_zone and zones_db.get(dst_zone, {}).get("kind") == "gateway":
            chain, dst_zone = "input", None  # zone « Routeur » : trafic à destination du routeur
        out.append({
            "id": r["id"], "chain": chain, "action": r["action"], "enabled": bool(r["enabled"]),
            "src_zone": src_zone, "dst_zone": dst_zone,
            "in_interface": r["in_interface"], "out_interface": r["out_interface"],
            "src": {"type": r["src_type"], "value": r["src_value"]}, "dst": {"type": r["dst_type"], "value": r["dst_value"]},
            "protocol": protocol, "ports": ports, "comment": r["comment"],
        })
    manager = db.setting("snmp_trap_host") or db.setting("radius_server_ip")
    op = {"rules": out, "zones": zones, "manager": manager}
    nat = {"rules": nat_rules_op(ctx, device)}
    lists = {r["name"]: jload(r["entries"], []) or []
             for r in db.all("SELECT name, entries FROM address_lists WHERE device_id=%s", (device["id"],))}
    # listes d'adresses (utilisées par les règles), puis synchronisations (aperçu = ops[:SYNC_OPS]), puis remises en ordre
    return [{"op": "address_list.sync", "lists": lists}, {"op": "firewall.sync", **op}, {"op": "nat.sync", **nat},
            {"op": "firewall.order", **op}, {"op": "nat.order", **nat}]


SYNC_OPS = 3  # opérations de firewall_ops prévisualisées d'abord (les suivantes ne font que réordonner)


NAT_FIELDS = ("action", "in_interface", "in_interface_list", "out_interface", "out_interface_list", "src_address",
              "src_address_list", "dst_address", "protocol", "dst_port", "to_addresses", "to_ports", "comment")


def nat_rules_op(ctx: Context, device: dict) -> list[dict]:
    """Règles de NAT netManager de l'équipement, dans l'ordre choisi."""
    rows = ctx.db.all("SELECT * FROM nat_rules WHERE device_id=%s ORDER BY position, id", (device["id"],))
    return [{"id": r["id"], "enabled": bool(r["enabled"]), "adopt": r.get("adopted_from"),
             **{k: r.get(k) for k in NAT_FIELDS}} for r in rows]


def _limited_policy(r: dict, zones_db: dict, port_groups: dict) -> list[dict]:
    """Politique « limitée » d'une paire de zones : une autorisation par service choisi, puis blocage du reste."""
    src_zone, dst_zone, chain = r.get("src_zone_id"), r.get("dst_zone_id"), r["chain"]
    if dst_zone and zones_db.get(dst_zone, {}).get("kind") == "gateway":
        chain, dst_zone = "input", None
    base = {"chain": chain, "enabled": bool(r["enabled"]), "src_zone": src_zone, "dst_zone": dst_zone,
            "in_interface": None, "out_interface": None,
            "src": {"type": "any", "value": None}, "dst": {"type": "any", "value": None}}
    pair = f"{zones_db.get(r.get('src_zone_id'), {}).get('name', '?')} -> {zones_db.get(r.get('dst_zone_id'), {}).get('name', '?')}"
    out = []
    for sid in jload(r.get("services"), []) or []:
        pg = port_groups.get(int(sid)) if str(sid).isdigit() else None
        if not pg:
            raise JobError(f"Politique {pair} : service #{sid} introuvable")
        proto = pg["protocol"] or "tcp"
        out.append({**base, "id": f"{r['id']}s{pg['id']}", "action": "accept", "protocol": proto,
                    "ports": None if proto == "icmp" else pg["ports"], "comment": f"Zones {pair} : {pg['name']}"})
    out.append({**base, "id": r["id"], "action": "drop", "protocol": "any", "ports": None,
                "comment": f"Zones {pair} : reste bloque"})
    return out


def _store_firewall_state(ctx: Context, device: dict, state: dict) -> None:
    ctx.db.run("INSERT INTO firewall_snapshots (device_id, data, read_at) VALUES (%s,%s,%s) "
               "ON DUPLICATE KEY UPDATE data=VALUES(data), read_at=VALUES(read_at)",
               (device["id"], jdump(state), utcnow()))


def handle_firewall_read(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    device = _require(device)
    with open_plugin(ctx, device) as plugin:
        progress.step("Lecture des règles du pare-feu")
        try:
            state = plugin.firewall_state()
        except UnsupportedOperation as exc:
            raise JobError(str(exc)) from exc
    _store_firewall_state(ctx, device, state)
    return {"rules": len(state.get("rules", [])), "message": f"{len(state.get('rules', []))} règle(s) lue(s)"}


def handle_firewall_apply(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    """Prévisualise ou applique les règles netManager. Avant toute modification : sauvegarde des règles en place
    (export « /ip firewall » conservé dans les exports de configuration, type « firewall »)."""
    device = _require(device)
    dry_run = bool(payload.get("dry_run", True))
    ops = firewall_ops(ctx, device)
    with open_plugin(ctx, device) as plugin:
        if dry_run:
            result = plugin.apply(ops[:SYNC_OPS], dry_run=True)
            if not result.changes:
                # rien à ajouter / modifier / supprimer : l'ordre des blocs peut encore différer (réorganisation seule)
                result = plugin.apply(ops[SYNC_OPS:], dry_run=True)
            out = result.to_dict()
            out["dry_run"] = True
            if not result.changes:
                # routeur déjà conforme (ex. groupe de ports équivalent aux ports saisis) : plus rien à appliquer
                ctx.db.run("UPDATE devices SET firewall_synced_at=%s WHERE id=%s", (utcnow(), device["id"]))
                out["in_sync"] = True
            return out
        # 1. sauvegarde
        progress.step("Sauvegarde des règles en place")
        try:
            exp = plugin.export_config(section="/ip/firewall")
        except TypeError:
            exp = plugin.export_config()
        content = exp["content"]
        backup_id = ctx.db.run(
            "INSERT INTO config_exports (device_id, kind, format, extension, content, size, sha256, user_id, created_at, checked_at) "
            "VALUES (%s,'firewall',%s,%s,%s,%s,%s,%s,%s,%s)",
            (device["id"], exp.get("format", "text"), exp.get("extension", "rsc"), content, len(content.encode()),
             hashlib.sha256(content.encode()).hexdigest(), job.get("user_id"), utcnow(), utcnow()))
        # 2. application (annulation automatique en cas d'erreur), puis remise en ordre du bloc
        result = plugin.apply(ops)
        out = result.to_dict()
        out["dry_run"] = False
        out["backup_id"] = backup_id
        if result.error:
            raise JobError(result.error + (" (modifications annulées)" if result.rolled_back else ""), out)
        progress.step("Relecture des règles du pare-feu")
        state = plugin.firewall_state()
    _store_firewall_state(ctx, device, state)
    ctx.db.run("UPDATE devices SET firewall_synced_at=%s WHERE id=%s", (utcnow(), device["id"]))
    # règles reprises : désormais repérées par leur commentaire nm#n<id>
    ctx.db.run("UPDATE nat_rules SET adopted_from=NULL WHERE device_id=%s AND adopted_from IS NOT NULL", (device["id"],))
    out["message"] = f"Pare-feu appliqué ({len(result.changes)} modification(s)) — sauvegarde préalable n°{backup_id}"
    return out


EXPORTS_KEPT = 30  # exports conservés par équipement


def handle_export(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    """Exporte la configuration de l'équipement et la conserve dans netManager (historique daté)."""
    device = _require(device)
    with open_plugin(ctx, device) as plugin:
        progress.step("Export de la configuration")
        try:
            exp = plugin.export_config()
        except UnsupportedOperation as exc:
            raise JobError(str(exc)) from exc
    progress.step("Comparaison avec le dernier export")
    return store_export(ctx, device, exp, job.get("user_id"))


def store_export(ctx: Context, device: dict, exp: dict, user_id: int | None) -> dict:
    """Conserve un export de configuration (sauf s'il est identique au dernier) ; EXPORTS_KEPT par équipement."""
    content = exp["content"]
    digest = hashlib.sha256(content.encode()).hexdigest()
    size = len(content.encode())
    last = ctx.db.one("SELECT id, sha256 FROM config_exports WHERE device_id=%s AND kind='full' ORDER BY id DESC LIMIT 1",
                      (device["id"],))
    if last and last["sha256"] == digest:
        # configuration identique au dernier export : pas de nouvelle copie
        ctx.db.run("UPDATE config_exports SET checked_at=%s WHERE id=%s", (utcnow(), last["id"]))
        return {"export_id": last["id"], "unchanged": True, "size": size, "message": "Configuration inchangée depuis le dernier export"}
    now = utcnow()
    eid = ctx.db.run(
        "INSERT INTO config_exports (device_id, format, extension, content, size, sha256, user_id, created_at, checked_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (device["id"], exp.get("format", "text"), exp.get("extension", "cfg"), content, size, digest,
         user_id, now, now))
    old = ctx.db.all("SELECT id FROM config_exports WHERE device_id=%s AND kind='full' ORDER BY id DESC LIMIT 1000 OFFSET %s",
                     (device["id"], EXPORTS_KEPT))
    for row in old:
        ctx.db.run("DELETE FROM config_exports WHERE id=%s", (row["id"],))
    return {"export_id": eid, "unchanged": False, "size": size, "lines": content.count(chr(10)),
            "message": f"Configuration exportée ({size // 1024 or 1} Ko)"}


def handle_client_scan(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    """Analyse d'un device client (lecture seule) ; résultat conservé sur la fiche du client."""
    from .clientscan import scan
    client = ctx.db.one("SELECT id, ip, mac, dhcp FROM clients WHERE id=%s", (payload.get("client_id"),))
    if not client:
        raise JobError("Client introuvable")
    if not client["ip"]:
        raise JobError("Adresse IP du client inconnue : analyse impossible")
    progress.step(f"Analyse de {client['ip']} : ping, ports, services, noms annoncés, nmap (jusqu'à quelques minutes)")
    result = scan(client["ip"], payload.get("vendor"), jload(client.get("dhcp"), None))
    progress.step("Enregistrement du résultat")
    ctx.db.run("UPDATE clients SET scan=%s, scanned_at=%s WHERE id=%s", (jdump(result), utcnow(), client["id"]))
    n = len(result["ports"])
    msg = (f"Analyse terminée : {n} port(s) ouvert(s), système probable {result['os']['name']}"
           if result["reachable"] else "Client injoignable (éteint, isolé ou filtré par un pare-feu)")
    return {"message": msg, "reachable": result["reachable"], "ports": n, "os": result["os"]["name"]}


HANDLERS: dict[str, Handler] = {
    "client_scan": handle_client_scan,
    "export": handle_export,
    "port_bounce": handle_port_bounce,
    "firewall_read": handle_firewall_read,
    "firewall_apply": handle_firewall_apply,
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
    if handler is None and job["type"].startswith("firmware_"):
        from . import firmware  # module séparé (importe jobs) : chargé à la première mise à jour
        handler = {"firmware_upgrade": firmware.handle_firmware_upgrade,
                   "firmware_reboot": firmware.handle_firmware_reboot,
                   "firmware_check": firmware.handle_firmware_check}.get(job["type"])
    if handler is None:
        return "failed", None, f"Type de tâche inconnu : {job['type']}"
    status, result, error = _run_handler(ctx, job, handler, payload, device)
    if status == "done":
        message = (result or {}).get("message") if isinstance(result, dict) else None
        progress.step("Terminé" + (f" : {message}" if message else ""))
    else:
        progress.error(error or "Échec")
    return status, result, error


def _run_handler(ctx: Context, job: dict, handler: Handler, payload: dict,
                 device: dict | None) -> tuple[str, dict[str, Any] | None, str | None]:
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
        bugreport.report(exc, job["type"])
        return "failed", None, f"Erreur interne : {exc}"
