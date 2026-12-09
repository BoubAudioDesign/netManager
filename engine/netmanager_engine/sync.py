"""Enregistrement en base de l'état collecté (inventaire, ports, voisins, clients, wifi)."""
from __future__ import annotations

import ipaddress
import logging
import re
from datetime import datetime, timedelta
from typing import Any

from . import crypto
from .db import Database, jdump, jload, utcnow
from .sdk import DeviceState, Neighbor
from .sdk.cli import infra_vendor

log = logging.getLogger(__name__)

INFRA_ROLES = {"router", "switch"}
AP_PREFIXES = ("cap", "wap", "rbcap", "rbwap", "audience")


NETGEAR_RE = re.compile(r"\b(gs|gc|ms|xs)\d{3}[a-z]*\b|\bs3[35]0\b|\bs3300\b|\bm4[23]00\b|prosafe")



def _vlan_placeholder(name: str, vid: int) -> bool:
    """Nom provisoire : vide, « VLAN 8 » / « VLAN 0008 » (nom par défaut des switches), « Défaut », « added by … »."""
    n = (name or "").strip()
    return (not n or n == "Défaut" or n.lower().startswith("added by")
            or re.fullmatch(rf"vlan\s*0*{vid}", n, re.IGNORECASE) is not None)

def guess_plugin(platform: str | None, board: str | None, identity: str | None = None,
                 mac: str | None = None, port: str | None = None) -> str | None:
    text = " ".join(filter(None, [platform, board, identity])).lower()
    if "mikrotik" in text or (board or "").lower().startswith(("crs", "rb", "cap", "wap", "hap", "ccr", "css")):
        return "mikrotik"
    if "netgear" in text or NETGEAR_RE.search(text):
        return "netgear"
    if "procurve" in text or "2510" in text:
        return "procurve"
    if any(k in text for k in ("comware", "h3c", "5130", "3com", "hpe")):
        return "comware"
    vendor = infra_vendor(mac)
    if vendor in ("netgear", "mikrotik"):
        return vendor  # voisin muet (LLDP minimal) : constructeur d'après l'adresse MAC
    if not (platform or board) and re.fullmatch(r"g\d+", port or ""):
        return "netgear"  # ports « g1 », « g2 »… des Netgear S350
    return None


def guess_role(platform: str | None, board: str | None, mac: str | None = None) -> str | None:
    b = (board or "").lower().replace(" ", "")
    text = f"{platform or ''} {board or ''}".lower()
    if b.startswith(AP_PREFIXES):
        return "ap"
    if b.startswith(("crs", "css")) or NETGEAR_RE.search(text) \
            or any(k in text for k in ("procurve", "comware", "switch", "3com", "h3c", "netgear")):
        return "switch"
    if "mikrotik" in text or b:
        return "router"
    if not text.strip() and infra_vendor(mac) in ("netgear", "hp"):
        return "switch"  # voisin muet dont l'adresse MAC désigne un constructeur de switches
    return None


def find_device(db: Database, *, mac: str | None = None, host: str | None = None,
                identity: str | None = None, serial: str | None = None,
                exclude: int | None = None) -> dict[str, Any] | None:
    """Équipement connu correspondant, critères évalués du plus sûr au moins sûr : n° de série, adresse MAC,
    adresse d'un port, adresse IP, puis nom — dans netManager ou annoncé par l'équipement lui-même (renommé dans
    netManager seulement) — à condition qu'il ne désigne qu'un équipement (noms d'usine partagés)."""
    not_self = " AND id <> %s" if exclude else ""
    extra = [exclude] if exclude else []

    def first(where: str, *args: Any) -> dict[str, Any] | None:
        return db.one(f"SELECT * FROM devices WHERE {where}{not_self} ORDER BY id LIMIT 1", [*args, *extra])

    if serial and (d := first("serial = %s", serial)):
        return d
    if mac:
        mac = mac.upper()
        if d := first("mac = %s", mac):
            return d
        if d := first("id IN (SELECT device_id FROM interfaces WHERE mac = %s)", mac):
            return d
    if host and (d := first("host = %s", host)):
        return d
    # autre adresse IP d'un équipement connu (une par VLAN / interface), relevée à sa collecte — seulement pour
    # un voisin sans adresse MAC : une MAC inconnue désigne un autre équipement (ex. MikroTik d'usine en
    # 192.168.88.1, adresse que porte aussi le routeur principal)
    if host and not mac and (d := first("JSON_SEARCH(facts, 'one', %s, NULL, '$.addresses') IS NOT NULL", f"{host}/%")):
        return d
    # (pas de rapprochement par adresse MAC voisine ici : des bornes d'une même série ont des adresses proches)
    if identity:
        rows = db.all(f"SELECT * FROM devices WHERE (name = %s OR JSON_UNQUOTE(JSON_EXTRACT(facts, '$.identity')) = %s)"
                      f"{not_self} ORDER BY id LIMIT 2", [identity, identity, *extra])
        if len(rows) == 1:
            return rows[0]
    return None


def _is_local_cap(address: str | None) -> bool:
    try:
        ip = ipaddress.ip_address((address or "").split("%")[0].split("/")[0])
    except ValueError:
        return False
    return ip.is_loopback or ip.is_link_local or ip.is_unspecified


def _same_lan(a: str | None, b: str | None) -> bool:
    """Même /24 (IPv4) : approximation du réseau du serveur, sans connaître son masque."""
    try:
        return bool(a and b) and ipaddress.ip_network(f"{a}/24", strict=False) == ipaddress.ip_network(f"{b}/24", strict=False)
    except ValueError:
        return False


def _maybe_fix_host(db: Database, remote: dict[str, Any], address: str | None, summary: dict[str, Any]) -> None:
    """Corrige l'adresse de gestion d'un équipement connu quand un voisin le voit ailleurs.

    Un routeur a une adresse par VLAN ; celle retenue à la découverte peut ne pas être joignable depuis
    netManager. On adopte l'adresse annoncée si l'actuelle ne répond pas, ou si la nouvelle est sur le réseau
    du serveur et pas l'ancienne. Un équipement joignable ne change pas d'adresse (pas d'oscillation).
    Un équipement déjà collecté avec succès garde son adresse d'administration : elle a fait ses preuves.
    """
    host = remote.get("host")
    if not address or address == host or remote.get("last_sync_at"):
        return
    try:
        if ipaddress.ip_address(address).is_link_local:
            return
    except ValueError:
        return
    server = db.setting("snmp_trap_host") or db.setting("radius_server_ip")
    unreachable = remote.get("status") != "online" or not host
    better_lan = _same_lan(address, server) and not _same_lan(host, server)
    if not (unreachable or better_lan):
        return
    if db.one("SELECT id FROM devices WHERE host=%s AND id<>%s", (address, remote["id"])):
        return  # adresse déjà attribuée à un autre équipement
    db.run("UPDATE devices SET host=%s, updated_at=%s WHERE id=%s", (address, utcnow(), remote["id"]))
    remote["host"] = address
    summary.setdefault("host_changes", []).append({"device_id": remote["id"], "from": host, "to": address})
    log.info("Adresse de « %s » corrigée : %s → %s", remote.get("name"), host, address)
    if remote.get("adoption_state") == "managed" and not db.has_pending_job("collect", remote["id"]):
        db.enqueue("collect", remote["id"])


def _create_discovered(db: Database, n: Neighbor, now: datetime) -> int | None:
    plugin = guess_plugin(n.platform, n.board, n.identity, n.mac, n.remote_interface)
    role = guess_role(n.platform, n.board, n.mac)
    if not plugin and role not in ("router", "switch", "ap"):
        return None  # poste client LLDP, téléphone... : pas un équipement d'infrastructure
    return db.run(
        "INSERT INTO devices (name, host, mac, plugin, role, vendor, model, os_version, status, adoption_state, "
        "last_seen_at, created_at, updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'online','pending',%s,%s,%s)",
        (n.identity or n.address or n.mac, n.address, n.mac, plugin, role or "other",
         "MikroTik" if plugin == "mikrotik" else None, n.board, n.version, now, now, now),
    )


ADOPTION_RANK = {"managed": 0, "adopting": 1, "pending": 2, "ignored": 3}


def merge_duplicates(db: Database) -> list[dict[str, Any]]:
    """Filet de sécurité : un même équipement enregistré deux fois (même adresse MAC, ou adresse de l'un
    parmi les adresses IP de l'autre). On garde la fiche gérée (à défaut la plus ancienne), avec son adresse
    d'administration ; la fiche en trop est supprimée si elle n'est pas gérée. Deux fiches gérées ne sont
    jamais fusionnées automatiquement (signalé dans le journal)."""
    devices = db.all("SELECT id, name, host, mac, adoption_state, last_sync_at, facts, role FROM devices")
    by_id = {d["id"]: d for d in devices}
    groups: list[set[int]] = []

    def link(a: int, b: int) -> None:
        ga = next((g for g in groups if a in g), None)
        gb = next((g for g in groups if b in g), None)
        if ga is None and gb is None:
            groups.append({a, b})
        elif ga is None:
            gb.add(a)
        elif gb is None:
            ga.add(b)
        elif ga is not gb:
            ga |= gb
            groups.remove(gb)

    by_mac: dict[str, int] = {}
    for d in devices:
        if d["mac"]:
            if d["mac"].upper() in by_mac:
                link(by_mac[d["mac"].upper()], d["id"])
            else:
                by_mac[d["mac"].upper()] = d["id"]
    ip_owner: dict[str, int] = {}
    for d in devices:
        for a in (jload(d["facts"], {}) or {}).get("addresses", []) or []:
            ip = str(a).split("/")[0]
            ip_owner.setdefault(ip, d["id"])
    port_macs: dict[int, set[str]] = {}
    for r in db.all("SELECT device_id, mac FROM interfaces WHERE mac IS NOT NULL"):
        port_macs.setdefault(r["device_id"], set()).add(r["mac"].upper())
    for d in devices:
        o = ip_owner.get(d["host"]) if d["host"] else None
        if o is None or o == d["id"]:
            continue
        # même adresse IP : même équipement seulement si l'adresse MAC ne le contredit pas
        if not d["mac"] or d["mac"].upper() in port_macs.get(o, set()):
            link(o, d["id"])

    merged = []
    for g in groups:
        ordered = sorted(g, key=lambda i: (ADOPTION_RANK.get(by_id[i]["adoption_state"], 9),
                                          by_id[i]["last_sync_at"] is None, i))
        keep = by_id[ordered[0]]
        for i in ordered[1:]:
            dup = by_id[i]
            if dup["adoption_state"] == "managed":
                log.warning("Doublon probable non fusionné (deux fiches gérées) : « %s » #%s et « %s » #%s",
                            keep["name"], keep["id"], dup["name"], dup["id"])
                continue
            db.run("UPDATE neighbors SET remote_device_id=%s WHERE remote_device_id=%s", (keep["id"], i))
            db.run("UPDATE devices SET managed_by_device_id=%s WHERE managed_by_device_id=%s", (keep["id"], i))
            db.run("DELETE FROM devices WHERE id=%s", (i,))
            log.info("Doublon supprimé : « %s » (%s) = « %s » (%s)", dup["name"], dup["host"], keep["name"], keep["host"])
            merged.append({"kept": keep["id"], "removed": i, "name": dup["name"], "host": dup["host"]})
    return merged


def cleanup_infra_clients(db: Database) -> int:
    """Retire de la liste des clients les adresses MAC appartenant à des équipements connus."""
    infra = InfraMacs(db)
    ids = [r["id"] for r in db.all("SELECT id, mac FROM clients") if infra.owner(r["mac"])]
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        db.run(f"DELETE FROM clients WHERE id IN ({','.join(['%s'] * len(chunk))})", chunk)
    return len(ids)


def store_state(db: Database, device: dict[str, Any], state: DeviceState, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    summary: dict[str, Any] = {"created_devices": [], "interfaces": 0, "clients": 0, "aps": 0}
    did = device["id"]
    facts = state.facts

    # --- 1. équipement ---------------------------------------------------
    old_facts = jload(device.get("facts"), {}) or {}
    new_facts = {**old_facts, **facts.extra,
                 "identity": facts.identity, "os_major": facts.os_major, "driver": facts.driver,
                 "wan_interface": state.wan_interface, "capsman": state.capsman,
                 "addresses": [a.address + (f" ({a.interface})" if a.interface else "") for a in state.addresses]}
    name = device["name"]
    if (not name or name == device.get("host")) and facts.identity:
        name = facts.identity
    role = device.get("role")
    if not role or role == "other":
        role = facts.role or "other"
    db.run(
        "UPDATE devices SET name=%s, role=%s, vendor=%s, model=%s, serial=COALESCE(%s, serial), os_version=%s, "
        "uptime_seconds=%s, cpu_load=%s, mac=COALESCE(%s, mac), facts=%s, status='online', last_error=NULL, "
        "last_seen_at=%s, last_sync_at=%s, updated_at=%s WHERE id=%s",
        (name, role, facts.vendor or None, facts.model or None, facts.serial, facts.os_version or None,
         facts.uptime_seconds, facts.cpu_load, facts.mac, jdump(new_facts), now, now, now, did),
    )

    # --- 2. voisins (et découverte) ----------------------------------------
    db.run("DELETE FROM neighbors WHERE device_id=%s", (did,))
    infra_ifaces: set[str] = set()
    managed_ports: set[str] = set()  # ports dont le voisin est un équipement adopté (il verra ses clients lui-même)
    for n in state.neighbors:
        remote = find_device(db, mac=n.mac, host=n.address, identity=n.identity, exclude=did)
        remote_id = remote["id"] if remote else None
        if remote and remote.get("adoption_state") == "managed":
            managed_ports.add(n.interface)
        if remote is None:
            remote_id = _create_discovered(db, n, now)
            if remote_id:
                summary["created_devices"].append(remote_id)
        else:
            _maybe_fix_host(db, remote, n.address, summary)
            if remote.get("adoption_state") == "pending":
                # plug-in / rôle complétés si la découverte initiale n'avait pas su les deviner
                db.run("UPDATE devices SET last_seen_at=%s, status='online', plugin=COALESCE(plugin, %s), "
                       "role=IF(role IS NULL OR role='other', COALESCE(%s, role), role), "
                       "name=IF(name=host AND %s IS NOT NULL, %s, name) WHERE id=%s",
                       (now, guess_plugin(n.platform, n.board, n.identity, n.mac, n.remote_interface),
                        guess_role(n.platform, n.board, n.mac), n.identity, n.identity, remote_id))
        remote_role = (remote or {}).get("role") or guess_role(n.platform, n.board, n.mac)
        if remote_role in INFRA_ROLES:
            infra_ifaces.add(n.interface)
        db.run(
            "INSERT INTO neighbors (device_id, interface_name, remote_identity, remote_address, remote_mac, "
            "remote_platform, remote_board, remote_version, remote_interface, remote_device_id, created_at, updated_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (did, n.interface, n.identity, n.address, n.mac, n.platform, n.board, n.version,
             n.remote_interface, remote_id, now, now),
        )

    # --- 3. interfaces + statistiques --------------------------------------
    # Sondage SNMP actif : compteurs et débits restent ceux du sondeur (sources de compteurs différentes)
    polled = device.get("snmp_polled_at")
    snmp_live = device.get("snmp_state") == "ok" and isinstance(polled, datetime) and (now - polled).total_seconds() < 120
    old = {r["name"]: r for r in db.all(
        "SELECT id, name, rx_bytes, tx_bytes, rx_bps, tx_bps, updated_at FROM interfaces WHERE device_id=%s", (did,))}
    neighbor_name = {n.interface: (n.identity or n.address) for n in state.neighbors}
    uplinks: set[str] = set()
    stats: list[tuple[str, int, int]] = []
    for itf in state.interfaces:
        rx_bps = tx_bps = None
        o = old.get(itf.name)
        if snmp_live and o:
            itf.rx_bytes, itf.tx_bytes = o["rx_bytes"], o["tx_bytes"]
            rx_bps, tx_bps = o["rx_bps"], o["tx_bps"]
            o = None  # ni recalcul, ni point de statistique (le sondeur s'en charge)
        upd = o.get("updated_at") if o else None
        elapsed = (now - upd).total_seconds() if isinstance(upd, datetime) else None
        if o and elapsed and elapsed > 0:
            if itf.rx_bytes is not None and o["rx_bytes"] is not None and itf.rx_bytes >= o["rx_bytes"]:
                rx_bps = int((itf.rx_bytes - o["rx_bytes"]) * 8 / elapsed)
            if itf.tx_bytes is not None and o["tx_bytes"] is not None and itf.tx_bytes >= o["tx_bytes"]:
                tx_bps = int((itf.tx_bytes - o["tx_bytes"]) * 8 / elapsed)
        is_uplink = itf.is_uplink or itf.name in infra_ifaces
        if is_uplink:
            uplinks.add(itf.name)
        if o and rx_bps is not None and tx_bps is not None and (itf.physical or itf.name == state.wan_interface):
            stats.append((itf.name, rx_bps, tx_bps))
        db.run(
            "INSERT INTO interfaces (device_id, name, type, mac, position, physical, admin_up, oper_up, speed_mbps, mtu, "
            "comment, mode, pvid, tagged_vlans, is_uplink, mac_auth, mac_auth_multi_vlan, active_vlans, poe_supported, poe_mode, poe_status, poe_power_w, "
            "poe_priority, poe_max_w, rx_bytes, tx_bytes, rx_bps, tx_bps, neighbor_name, created_at, updated_at) VALUES "
            "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON DUPLICATE KEY UPDATE type=VALUES(type), mac=VALUES(mac), position=VALUES(position), "
            "physical=VALUES(physical), admin_up=VALUES(admin_up), oper_up=VALUES(oper_up), "
            "speed_mbps=VALUES(speed_mbps), mtu=VALUES(mtu), comment=VALUES(comment), mode=VALUES(mode), "
            "pvid=VALUES(pvid), tagged_vlans=VALUES(tagged_vlans), is_uplink=VALUES(is_uplink), mac_auth=VALUES(mac_auth), mac_auth_multi_vlan=VALUES(mac_auth_multi_vlan), "
            "active_vlans=VALUES(active_vlans), "
            "poe_supported=VALUES(poe_supported), poe_mode=VALUES(poe_mode), poe_status=VALUES(poe_status), "
            "poe_power_w=VALUES(poe_power_w), poe_priority=VALUES(poe_priority), poe_max_w=VALUES(poe_max_w), "
            "rx_bytes=VALUES(rx_bytes), tx_bytes=VALUES(tx_bytes), "
            "rx_bps=VALUES(rx_bps), tx_bps=VALUES(tx_bps), neighbor_name=VALUES(neighbor_name), "
            "updated_at=VALUES(updated_at)",
            (did, itf.name, itf.type, itf.mac, itf.position, itf.physical, itf.admin_up, itf.oper_up,
             itf.speed_mbps, itf.mtu, itf.comment, itf.mode, itf.pvid, jdump(itf.tagged_vlans), is_uplink,
             itf.mac_auth, itf.mac_auth_multi_vlan, None if itf.active_vlans is None else jdump(itf.active_vlans),
             itf.poe_supported, itf.poe_mode, itf.poe_status, itf.poe_power_w,
             itf.poe_priority, itf.poe_max_w, itf.rx_bytes, itf.tx_bytes,
             rx_bps, tx_bps, neighbor_name.get(itf.name), now, now),
        )
    summary["interfaces"] = len(state.interfaces)
    names = [i.name for i in state.interfaces]
    if names:
        db.run(f"DELETE FROM interfaces WHERE device_id=%s AND name NOT IN ({','.join(['%s'] * len(names))})",
               [did, *names])
    if stats:
        ids = {r["name"]: r["id"] for r in db.all("SELECT id, name FROM interfaces WHERE device_id=%s", (did,))}
        for iname, rx, tx in stats:
            if iname in ids:
                db.run("INSERT INTO interface_stats (interface_id, ts, rx_bps, tx_bps) VALUES (%s,%s,%s,%s)",
                       (ids[iname], now, rx, tx))

    # --- 4. VLAN découverts --------------------------------------------------
    # nom pris sur l'équipement ; un nom déjà enregistré n'est remplacé que s'il était provisoire (« VLAN 8 »,
    # « Défaut ») ou repris par erreur d'une entrée dynamique (« added by wifi ») — un nom saisi dans netManager reste
    known = {r["vid"]: r["name"] for r in db.all("SELECT vid, name FROM vlans")}
    for v in state.vlans:
        name = (v.name or "").strip()
        if name.lower().startswith("added by"):
            name = ""
        if v.vid not in known:
            db.run("INSERT IGNORE INTO vlans (vid, name, propagate, created_at, updated_at) VALUES (%s,%s,1,%s,%s)",
                   (v.vid, name or ("Défaut" if v.vid == 1 else f"VLAN {v.vid}"), now, now))
            known[v.vid] = name
            continue
        old = str(known[v.vid] or "")
        if name and _vlan_placeholder(old, v.vid) and not _vlan_placeholder(name, v.vid) and name != old:
            db.run("UPDATE vlans SET name=%s, updated_at=%s WHERE vid=%s", (name, now, v.vid))
            known[v.vid] = name
        elif old.lower().startswith("added by"):
            # aucun vrai nom nulle part : libellé neutre plutôt que le commentaire automatique de RouterOS
            neutral = "Défaut" if v.vid == 1 else f"VLAN {v.vid}"
            db.run("UPDATE vlans SET name=%s, updated_at=%s WHERE vid=%s", (neutral, now, v.vid))
            known[v.vid] = neutral

    # --- 4 bis. couche 3 des VLAN (routeur maître) : image lue sur le routeur ---------
    # un VLAN est rattaché au routeur qui le route : le routeur principal (is_seed) l'emporte, sinon le premier vu
    if role == "router" and "l3" in facts.extra:
        seen_l3 = set()
        for e in facts.extra.get("l3") or []:
            vid = int(e.get("vid") or 0)
            if not vid:
                continue
            seen_l3.add(vid)
            db.run("INSERT IGNORE INTO vlans (vid, name, propagate, created_at, updated_at) VALUES (%s,%s,1,%s,%s)",
                   (vid, e.get("comment") or f"VLAN {vid}", now, now))
            db.run("UPDATE vlans SET l3=%s, l3_device_id=%s, updated_at=%s WHERE vid=%s AND "
                   "(l3_device_id IS NULL OR l3_device_id=%s OR %s=1)",
                   (jdump(e), did, now, vid, did, 1 if device.get("is_seed") else 0))
        sql = "UPDATE vlans SET l3=NULL, l3_device_id=NULL WHERE l3_device_id=%s"
        if seen_l3:
            sql += f" AND vid NOT IN ({','.join(['%s'] * len(seen_l3))})"
        db.run(sql, [did, *sorted(seen_l3)])

    # --- 5. wifi (contrôleur CAPsMAN) ---------------------------------------
    ap_ids: dict[str, int] = {}
    if state.capsman:
        seen_ap_ids = []
        for ap in state.wifi_aps:
            if _is_local_cap(ap.address) or (ap.identity and ap.identity == facts.identity):
                # radio intégrée du contrôleur (CAP local, adresse 127.0.0.1) : pas une borne distincte,
                # ses clients wifi sont rattachés au contrôleur lui-même
                ap_ids[ap.identity] = did
                continue
            dev = find_device(db, serial=ap.serial, mac=ap.mac, identity=ap.identity, exclude=did)
            status = "online" if "run" in (ap.state or "").lower() else "offline"
            if dev:
                db.run(
                    "UPDATE devices SET role='ap', managed_by_device_id=%s, "
                    "adoption_state=IF(adoption_state='ignored','ignored','managed'), status=%s, "
                    # borne collectée directement : modèle / version de sa propre collecte, pas du contrôleur
                    "model=IF(last_sync_at IS NULL, COALESCE(%s, model), model), serial=COALESCE(%s, serial), "
                    "os_version=IF(last_sync_at IS NULL, COALESCE(%s, os_version), os_version), "
                    "host=COALESCE(%s, host), mac=COALESCE(mac, %s), plugin=COALESCE(plugin,'mikrotik'), "
                    "last_seen_at=%s, updated_at=%s WHERE id=%s",
                    (did, status, ap.board, ap.serial, ap.version, ap.address, ap.mac, now, now, dev["id"]),
                )
                ap_id = dev["id"]
            else:
                ap_id = db.run(
                    "INSERT INTO devices (name, host, mac, plugin, role, vendor, model, serial, os_version, status, "
                    "adoption_state, managed_by_device_id, last_seen_at, created_at, updated_at) VALUES "
                    "(%s,%s,%s,'mikrotik','ap','MikroTik',%s,%s,%s,%s,'managed',%s,%s,%s,%s)",
                    (ap.identity, ap.address, ap.mac, ap.board, ap.serial, ap.version, status, did, now, now, now),
                )
                summary["created_devices"].append(ap_id)
            ap_ids[ap.identity] = ap_id
            seen_ap_ids.append(ap_id)
        summary["aps"] = len(seen_ap_ids)
        # ménage : « bornes » créées à tort pour la radio locale du contrôleur (versions précédentes)
        db.run("DELETE FROM devices WHERE managed_by_device_id=%s AND role='ap' AND "
               "(host LIKE '127.%%' OR host='::1' OR host LIKE 'fe80:%%')", (did,))
        sql = "UPDATE devices SET status='offline' WHERE managed_by_device_id=%s"
        args: list[Any] = [did]
        if seen_ap_ids:
            sql += f" AND id NOT IN ({','.join(['%s'] * len(seen_ap_ids))})"
            args += seen_ap_ids
        db.run(sql, args)

        for s in state.wifi_ssids:
            if not db.one("SELECT id FROM wifi_networks WHERE controller_device_id=%s AND remote_name=%s", (did, s.name)):
                secret = None
                if s.passphrase:
                    try:
                        secret = crypto.encrypt(str(s.passphrase))
                    except RuntimeError:
                        secret = None
                db.run(
                    "INSERT INTO wifi_networks (name, ssid, security, passphrase, vlan_vid, controller_device_id, enabled, "
                    "hide_ssid, is_temporary, state, remote_name, created_at, updated_at) VALUES "
                    "(%s,%s,%s,%s,%s,%s,1,%s,0,'active',%s,%s,%s)",
                    (s.name, s.ssid, s.security, secret, s.vlan, did, s.hidden, s.name, now, now),
                )

    # --- 6. clients ------------------------------------------------------------
    ssid_vlan = {s.ssid: s.vlan for s in state.wifi_ssids}
    for c in state.wifi_clients:
        _upsert_client(db, c.mac, now, connection="wifi", device_id=ap_ids.get(c.ap_identity or ""),
                       interface_name=c.interface, ssid=c.ssid, vlan=ssid_vlan.get(c.ssid), signal=c.signal,
                       tx_rate=c.tx_rate, rx_rate=c.rx_rate, uptime=c.uptime)
        summary["clients"] += 1
    if state.capsman:
        # contrôleur CAPsMAN : la table d'enregistrement fait foi, un client absent n'est plus connecté
        aps = sorted({did, *ap_ids.values()} - {None})
        seen = [c.mac for c in state.wifi_clients]
        sql = (f"UPDATE clients SET online=0 WHERE connection='wifi' AND online=1 "
               f"AND device_id IN ({','.join(['%s'] * len(aps))})")
        if seen:
            sql += f" AND mac NOT IN ({','.join(['%s'] * len(seen))})"
        db.run(sql, [*aps, *seen])

    infra = InfraMacs(db)
    # ports menant à un équipement adopté : voisin LLDP / MNDP, ou adresses MAC de cet équipement apprises sur le port
    managed_ports |= infra.managed_ports([(m.mac, m.interface) for m in state.macs], did)
    # équipements adoptés vus par port dans la table MAC : liaison déduite quand le LLDP manque d'un côté
    mac_devices: dict[str, set[int]] = {}
    for m in state.macs:
        if (o := infra.owner(m.mac)) and o["id"] != did and o["adoption_state"] == "managed":
            mac_devices.setdefault(m.interface, set()).add(o["id"])
    if state.macs:
        db.run("UPDATE interfaces SET mac_devices=NULL WHERE device_id=%s AND mac_devices IS NOT NULL", (did,))
        for port, ids in mac_devices.items():
            db.run("UPDATE interfaces SET mac_devices=%s WHERE device_id=%s AND name=%s", (jdump(sorted(ids)), did, port))
    physical = {i.name for i in state.interfaces if i.physical}
    # port en authentification MAC : chaque MAC y est un device authentifié, même si le port est vu
    # comme montant (téléphone IP annoncé en LLDP, petit switch…)
    mac_auth_ports = {i.name for i in state.interfaces if i.mac_auth}
    for m in state.macs:
        if m.interface not in physical or infra.owner(m.mac):
            continue
        # port montant : on ne retient la MAC que s'il mène à un équipement non adopté / inconnu (limite de ce que
        # netManager voit) ; vers un équipement adopté, c'est lui qui situera le client sur son port d'accès
        via_uplink = m.interface in uplinks and m.interface not in mac_auth_ports
        if via_uplink and m.interface in managed_ports:
            continue
        if record_wired(db, m.mac, now, did, m.interface, m.vlan, via_uplink):
            summary["clients"] += 1

    # adresses IP / noms : ARP et baux DHCP. Seule une entrée ARP active prouve la présence du client ;
    # un bail DHCP reste valide des heures après son départ et ne le remet jamais « en ligne »
    hostnames = {lease.mac: lease.hostname for lease in state.leases if lease.hostname}
    ips = {lease.mac: lease.ip for lease in state.leases if (lease.status or "bound") == "bound"}
    ips.update({a.mac: a.ip for a in state.arp})
    active = {a.mac for a in state.arp if a.active}
    for mac, ip in ips.items():
        if infra.owner(mac):
            continue
        if mac in active:
            db.run(
                "INSERT INTO clients (mac, ip, hostname, connection, online, first_seen_at, last_seen_at) "
                "VALUES (%s,%s,%s,'unknown',1,%s,%s) ON DUPLICATE KEY UPDATE ip=VALUES(ip), "
                "hostname=COALESCE(VALUES(hostname), hostname), online=1, last_seen_at=VALUES(last_seen_at)",
                (mac, ip, hostnames.get(mac), now, now),
            )
        else:
            db.run(
                "INSERT INTO clients (mac, ip, hostname, connection, online, first_seen_at, last_seen_at) "
                "VALUES (%s,%s,%s,'unknown',0,%s,%s) ON DUPLICATE KEY UPDATE ip=VALUES(ip), "
                "hostname=COALESCE(VALUES(hostname), hostname)",
                (mac, ip, hostnames.get(mac), now, now),
            )

    return summary


class InfraMacs:
    """Adresses MAC des équipements connus : adresse de base, adresses des ports et adresses voisines de la base
    (un switch utilise une plage d'adresses consécutives : base + n). Sert à ne pas compter les équipements
    comme des clients et à repérer les ports qui mènent à un équipement adopté."""

    SPAN = 256

    def __init__(self, db: Database):
        self.exact: dict[str, dict[str, Any]] = {}
        self.bases: list[tuple[int, dict[str, Any]]] = []
        devices = {d["id"]: d for d in db.all("SELECT id, mac, adoption_state FROM devices")}
        for d in devices.values():
            if d["mac"]:
                self.exact[d["mac"].upper()] = d
                self.bases.append((int(d["mac"].replace(":", ""), 16), d))
        for r in db.all("SELECT device_id, mac FROM interfaces WHERE mac IS NOT NULL"):
            if r["device_id"] in devices:
                self.exact.setdefault(r["mac"].upper(), devices[r["device_id"]])

    def owner(self, mac: str | None) -> dict[str, Any] | None:
        if not mac:
            return None
        mac = mac.upper()
        if mac in self.exact:
            return self.exact[mac]
        try:
            value = int(mac.replace(":", ""), 16)
        except ValueError:
            return None
        # même constructeur (OUI) et adresse proche de l'adresse de base
        return next((d for base, d in self.bases
                     if abs(value - base) < self.SPAN and (value >> 24) == (base >> 24)), None)

    def managed_ports(self, entries: list[tuple[str, str]], self_id: int) -> set[str]:
        """Ports (parmi [(mac, port)]) où sont apprises des adresses d'un autre équipement adopté."""
        return {port for mac, port in entries
                if (o := self.owner(mac)) and o["id"] != self_id and o["adoption_state"] == "managed"}


def record_wired(db: Database, mac: str, now: datetime, device_id: int, port: str, vlan: int | None,
                 via_uplink: bool = False) -> bool:
    """Client filaire vu dans la table MAC d'un switch. Un emplacement précis (port d'accès) l'emporte sur un
    emplacement approximatif (derrière un port montant), et le wifi récent l'emporte sur les deux."""
    existing = db.one("SELECT connection, via_uplink, last_seen_at FROM clients WHERE mac=%s", (mac,))
    fresh = bool(existing and existing["last_seen_at"] and (now - existing["last_seen_at"]).total_seconds() < 900)
    if fresh and existing["connection"] == "wifi":
        return False
    if via_uplink and fresh and existing["connection"] == "wired" and not existing["via_uplink"]:
        return False
    _upsert_client(db, mac, now, connection="wired", device_id=device_id, interface_name=port, vlan=vlan,
                   ssid=None, signal=None, tx_rate=None, rx_rate=None, uptime=None, via_uplink=via_uplink)
    return True


def _upsert_client(db: Database, mac: str, now: datetime, **f: Any) -> None:
    db.run(
        "INSERT INTO clients (mac, connection, device_id, interface_name, vlan, ssid, `signal`, tx_rate, rx_rate, uptime, "
        "via_uplink, online, first_seen_at, last_seen_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1,%s,%s) "
        "ON DUPLICATE KEY UPDATE connection=VALUES(connection), device_id=VALUES(device_id), via_uplink=VALUES(via_uplink), "
        "interface_name=VALUES(interface_name), vlan=COALESCE(VALUES(vlan), vlan), ssid=VALUES(ssid), "
        "`signal`=VALUES(`signal`), tx_rate=VALUES(tx_rate), rx_rate=VALUES(rx_rate), uptime=VALUES(uptime), "
        "online=1, last_seen_at=VALUES(last_seen_at)",
        (mac, f["connection"], f["device_id"], f["interface_name"], f["vlan"], f["ssid"], f["signal"],
         f["tx_rate"], f["rx_rate"], f["uptime"], bool(f.get("via_uplink")), now, now),
    )
