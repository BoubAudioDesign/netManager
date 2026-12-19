"""Enregistrement en base de l'état collecté (inventaire, ports, voisins, clients, wifi)."""
from __future__ import annotations

import ipaddress
import logging
import re
from datetime import datetime, timedelta
from typing import Any

from . import crypto, linkcheck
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


def store_wifi_acl(db: Database, did: int, rules: list, now: datetime) -> None:
    """Image de la liste d'accès wifi du contrôleur (listes blanches / noires), remplacée à chaque collecte."""
    db.run("DELETE FROM wifi_access_rules WHERE controller_device_id=%s", (did,))
    for r in rules:
        db.run("INSERT INTO wifi_access_rules (controller_device_id, remote_id, position, action, mac, ssid, ssid_regexp, "
               "comment, disabled, conditions, synced_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
               (did, r.remote_id, r.position, r.action, r.mac, r.ssid, r.ssid_regexp, r.comment, 1 if r.disabled else 0,
                jdump(r.conditions) if r.conditions else None, now))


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


INFRA_VENDOR_NAMES = {"netgear": "Netgear", "mikrotik": "MikroTik", "hp": "HP"}


def infra_client_candidate(client: dict[str, Any]) -> dict[str, Any] | None:
    """Client dont l'adresse MAC désigne un constructeur d'équipements réseau (Netgear, MikroTik, HP / H3C) :
    fiche d'équipement à proposer (plug-in deviné pour Netgear / MikroTik ; HP : ProCurve ou Comware, choisi
    à l'adoption). Cas d'un switch sans LLDP, ou branché derrière un switch non adopté."""
    vendor = infra_vendor(client.get("mac"))
    if not vendor or not client.get("ip"):
        return None
    return {
        "name": client.get("alias") or client.get("hostname") or client["ip"],
        "host": client["ip"], "mac": client["mac"].upper(),
        "plugin": vendor if vendor in ("netgear", "mikrotik") else None,
        "role": "switch" if vendor in ("netgear", "hp") else "other",  # MikroTik : précisé à la collecte
        "vendor": INFRA_VENDOR_NAMES[vendor],
    }


def discover_infra_clients(db: Database, now: datetime | None = None) -> list[int]:
    """Découverte par l'adresse MAC des clients vus récemment (7 jours) : chaque équipement réseau probable
    devient une fiche « En attente d'adoption » et quitte la liste des clients. Un équipement ignoré n'est pas
    reproposé (sa fiche reste, à l'état « ignoré »)."""
    now = now or utcnow()
    infra = InfraMacs(db)
    created = []
    for c in db.all("SELECT id, mac, ip, hostname, alias FROM clients WHERE ip IS NOT NULL AND last_seen_at >= %s",
                    (now - timedelta(days=7),)):
        cand = infra_client_candidate(c)
        if cand is None or infra.owner(cand["mac"]) or find_device(db, mac=cand["mac"], host=cand["host"]):
            continue
        did = db.run(
            "INSERT INTO devices (name, host, mac, plugin, role, vendor, status, adoption_state, last_seen_at, "
            "created_at, updated_at) VALUES (%s,%s,%s,%s,%s,%s,'online','pending',%s,%s,%s)",
            (cand["name"], cand["host"], cand["mac"], cand["plugin"], cand["role"], cand["vendor"], now, now, now))
        db.run("DELETE FROM clients WHERE id=%s", (c["id"],))
        log.info("Équipement réseau probable (adresse MAC %s) : « %s » (%s) proposé à l'adoption",
                 cand["vendor"], cand["name"], cand["host"])
        created.append(did)
    return created


def cleanup_infra_clients(db: Database) -> int:
    """Retire de la liste des clients les adresses MAC appartenant à des équipements connus."""
    infra = InfraMacs(db)
    ids = [r["id"] for r in db.all("SELECT id, mac FROM clients") if infra.owner(r["mac"])]
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        db.run(f"DELETE FROM clients WHERE id IN ({','.join(['%s'] * len(chunk))})", chunk)
    return len(ids)


def clear_ports(db: Database, device_id: int, ports: list[str]) -> None:
    """Port passé déconnecté : il n'y a plus rien derrière. Ses voisins LLDP / MNDP (liens de la carte), les
    équipements vus par sa table MAC et ses clients filaires sont retirés sans attendre la prochaine collecte.
    Le statut de port montant est gardé (protection) : la collecte suivante le recalcule."""
    if not ports:
        return
    marks = ",".join(["%s"] * len(ports))
    for port in ports:
        # MikroTik : « bridge-MAIN/ether6-WIFI » pour le port « ether6-WIFI »
        db.run("DELETE FROM neighbors WHERE device_id=%s AND (interface_name=%s OR interface_name LIKE %s)",
               (device_id, port, f"%/{port}"))
    db.run(f"UPDATE interfaces SET mac_devices=NULL WHERE device_id=%s AND name IN ({marks})", (device_id, *ports))
    db.run(f"UPDATE clients SET online=0 WHERE device_id=%s AND connection='wired' AND online=1 "
           f"AND interface_name IN ({marks})", (device_id, *ports))


def current_neighbors(state: DeviceState) -> list[Neighbor]:
    """Voisins réellement présents. Certains équipements (Comware) gardent l'entrée LLDP d'un appareil
    débranché sur un port resté éteint : un appareil déplacé apparaît alors sur son ancienne prise et sur
    la nouvelle. On écarte les voisins d'un port déconnecté et, pour un appareil annoncé sur plusieurs
    ports, ceux des ports où la table MAC ne le voit pas (elle expire d'elle-même en quelques minutes)."""
    down = {i.name for i in state.interfaces if not i.oper_up}
    kept = [n for n in state.neighbors if n.interface not in down]
    mac_ports: dict[str, set[str]] = {}
    for m in state.macs:
        mac_ports.setdefault(m.mac.upper(), set()).add(m.interface)
    by_mac: dict[str, list[Neighbor]] = {}
    for n in kept:
        if n.mac:
            by_mac.setdefault(n.mac.upper(), []).append(n)
    drop: set[int] = set()
    for mac, ns in by_mac.items():
        seen = mac_ports.get(mac, set())
        if len({n.interface for n in ns}) > 1 and any(n.interface in seen for n in ns):
            drop |= {id(n) for n in ns if n.interface not in seen}
    stale = len(state.neighbors) - len(kept) + len(drop)
    if stale:
        log.info("%d voisin(s) périmé(s) ignoré(s) (port déconnecté ou appareil déplacé)", stale)
    return [n for n in kept if id(n) not in drop]


def vlan_subnets(db: Database) -> dict[int, Any]:
    """Sous-réseau de chaque VLAN routé (adresse de l'interface L3 relevée sur le routeur). Le VLAN 1 (par défaut,
    non taggé) est exclu : d'un site à l'autre, il ne correspond pas au même réseau (ex. ADMIN de GW-BAD-1)."""
    out = {}
    for r in db.all("SELECT vid, l3 FROM vlans WHERE l3 IS NOT NULL AND vid <> 1"):
        addr = (jload(r.get("l3"), {}) or {}).get("address")
        try:
            out[int(r["vid"])] = ipaddress.ip_network(addr, strict=False)
        except (TypeError, ValueError):
            continue
    return out


def _in_net(ip: str | None, net: Any) -> bool:
    try:
        return net is not None and ipaddress.ip_address(ip) in net
    except (TypeError, ValueError):
        return False


def store_addresses(db: Database, state: DeviceState, infra: "InfraMacs", now: datetime) -> dict[str, str]:
    """Adresses IP / noms : ARP et baux DHCP. Seule une entrée ARP active prouve la présence du client ; un bail
    DHCP reste valide des heures après son départ et ne le remet jamais « en ligne ».
    Plusieurs adresses pour une même MAC (appareil changé de VLAN, entrée ARP périmée de l'ancien) : ARP actif, puis
    bail actif, puis ARP périmé ; à rang égal, l'adresse du sous-réseau du VLAN où le client est vu. Une adresse non
    prouvée (bail, ARP périmé) hors du sous-réseau de ce VLAN n'est pas retenue : c'est une ancienne adresse.
    Renvoie l'adresse retenue pour chaque MAC (absente quand l'adresse connue est gardée)."""
    hostnames = {lease.mac: lease.hostname for lease in state.leases if lease.hostname}
    cands: dict[str, list[tuple[int, str]]] = {}
    chosen: dict[str, str] = {}
    for lease in state.leases:
        if (lease.status or "bound") == "bound":
            cands.setdefault(lease.mac, []).append((2, lease.ip))
    for a in state.arp:
        cands.setdefault(a.mac, []).append((3 if a.active else 1, a.ip))
    if not cands:
        return chosen
    subnets = vlan_subnets(db)
    vlans = {r["mac"]: r["vlan"] for r in db.all("SELECT mac, vlan FROM clients WHERE vlan IS NOT NULL")}
    for mac, found in cands.items():
        if infra.owner(mac):
            continue
        net = subnets.get(vlans.get(mac))
        rank, ip = max(found, key=lambda c: (c[0], _in_net(c[1], net)))
        if rank == 3:
            chosen[mac] = ip
            db.run(
                "INSERT INTO clients (mac, ip, hostname, connection, online, first_seen_at, last_seen_at) "
                "VALUES (%s,%s,%s,'unknown',1,%s,%s) ON DUPLICATE KEY UPDATE ip=VALUES(ip), "
                "hostname=COALESCE(VALUES(hostname), hostname), online=1, last_seen_at=VALUES(last_seen_at)",
                (mac, ip, hostnames.get(mac), now, now),
            )
            continue
        # bail ou entrée ARP périmée (failed / stale) : l'adresse est connue mais l'appareil n'a pas été vu ;
        # « vu le » reste vide (sinon la découverte le croirait présent et reproposerait un équipement retiré)
        keep = net is not None and not _in_net(ip, net)  # ancienne adresse d'un autre VLAN : ignorée
        update_ip = "ip=ip" if keep else ("ip=VALUES(ip)" if rank == 2 else "ip=COALESCE(ip, VALUES(ip))")
        if not keep:
            chosen[mac] = ip
        db.run(
            "INSERT INTO clients (mac, ip, hostname, connection, online, first_seen_at, last_seen_at) "
            f"VALUES (%s,%s,%s,'unknown',0,%s,NULL) ON DUPLICATE KEY UPDATE {update_ip}, "
            "hostname=COALESCE(VALUES(hostname), hostname)",
            (mac, ip, hostnames.get(mac), now),
        )
    return chosen


def lease_for(leases: list, ip: str | None):
    """Bail affiché sur la fiche d'un client qui en a plusieurs (appareil changé de VLAN : l'ancien bail reste
    « bound » jusqu'à son échéance) : celui de l'adresse retenue, sinon un bail actif, sinon le premier."""
    return (next((lease for lease in leases if ip and lease.ip == ip), None)
            or next((lease for lease in leases if (lease.status or "bound") == "bound"), None)
            or leases[0])


PORT_SHORT_RE = re.compile(r"^(?:g|gi|ge|port\s*)?(\d+)$", re.IGNORECASE)


def resolve_port(names: list[str], label: str | None) -> str | None:
    """Nom de port annoncé en LLDP sous une forme courte (« g7 », « 47 », « 48 Interface ») → nom de l'interface de
    l'équipement (« GigabitEthernet7 », « GigabitEthernet1/0/47 »). Sans correspondance sûre (unique) : None."""
    if not label:
        return None
    text = re.sub(r"\s+interface$", "", label.strip(), flags=re.IGNORECASE)
    exact = [n for n in names if n.lower() == text.lower()]
    if exact:
        return exact[0]
    m = PORT_SHORT_RE.match(text)
    if m:
        hits = [n for n in names if re.search(rf"(^|\D){m.group(1)}$", n)]
        return hits[0] if len(hits) == 1 else None
    return None


def wan_neighbors(state: DeviceState) -> list[Neighbor]:
    """Routeur isolé : seuls ses voisins côté WAN (sa liaison vers le reste du réseau) sont gardés ; ceux de son réseau
    local, derrière le NAT, ne sont ni enregistrés ni découverts."""
    wan = state.wan_interface
    if not wan:
        return []
    return [n for n in state.neighbors if n.interface == wan or n.interface.endswith("/" + wan)]


def vlan_unaware(state: DeviceState) -> bool:
    """Switch sans port trunk (aucun VLAN taggé sur ses ports) : il ne peut transporter qu'un seul VLAN vers l'amont,
    celui du port amont (ses trames ne sont pas taggées). Les VLAN déclarés sur le switch et le PVID de ses ports d'accès
    ne comptent pas (ex. BAD-8-01 : VLAN 2 et 4089 déclarés, sans port membre)."""
    ports = [i for i in state.interfaces if i.physical]
    return bool(ports) and not any(i.mode == "trunk" or i.tagged_vlans for i in ports)


def upstream_vlan(db: Database, device_id: int) -> dict[str, Any] | None:
    """VLAN natif du port amont d'un équipement : port d'un autre équipement adopté qui le voit (voisin LLDP ou adresses
    MAC), le plus proche (le moins d'autres équipements derrière lui), hors ports tournés vers le routeur principal."""
    seed = seed_id(db)
    best = None
    for r in db.all(
            "SELECT i.device_id, d.name AS device, i.name, i.pvid, i.tagged_vlans, i.mac_devices FROM interfaces i "
            "JOIN devices d ON d.id = i.device_id WHERE i.device_id <> %s AND i.physical=1 AND i.pvid IS NOT NULL "
            "AND d.adoption_state='managed' AND NOT d.isolated AND (JSON_CONTAINS(i.mac_devices, %s) OR i.name IN "
            "(SELECT n.interface_name FROM neighbors n WHERE n.device_id = i.device_id AND n.remote_device_id = %s))",
            (device_id, str(device_id), device_id)):
        seen = set(jload(r.get("mac_devices"), []) or [])
        if seed is not None and seed in seen and r["device_id"] != seed:
            continue  # port tourné vers le routeur : l'équipement est vu par diffusion, pas derrière ce port
        if best is None or len(seen) < best[0]:
            best = (len(seen), r)
    if best is None:
        return None
    r = best[1]
    tagged = sorted(int(v) for v in (jload(r.get("tagged_vlans"), []) or []) if int(v) != int(r["pvid"]))
    return {"vid": int(r["pvid"]), "device_id": r["device_id"], "via": f"{r['device']} {r['name']}", "tagged": tagged}


def flat_client_vlan(flat: dict[str, Any] | None, vlan: int | None) -> int | None:
    """VLAN d'un client vu par un switch sans trunk : une trame non taggée (VLAN 1 ou inconnu) appartient au VLAN natif
    du port amont ; une trame taggée qui traverse le switch (bornes wifi multi-SSID) garde son VLAN."""
    return int(flat["vid"]) if flat and (vlan is None or vlan == 1) else vlan


def is_managed(device: dict[str, Any] | None) -> bool:
    """Adopté et non isolé : un routeur isolé ne situe pas les clients de son réseau local (derrière son NAT)."""
    return bool(device) and device.get("adoption_state") == "managed" and not device.get("isolated")


# opérations limitées à un port : leur effet est connu (et relu par la vérification des plug-ins CLI), la base est
# mise à jour sans relecture complète de l'équipement ; config.save ne change rien à l'état
PORT_OPS = frozenset({"port.set_access", "port.set_trunk", "port.set_admin", "port.set_mac_auth", "poe.set",
                      "port.set_description"})
NO_STATE_OPS = frozenset({"config.save"})


def store_port_ops(db: Database, device: dict[str, Any], ops: list[dict[str, Any]], now: datetime | None = None) -> bool:
    """Reporte dans `interfaces` l'effet d'opérations de port appliquées. Faux (rien n'est écrit) si une opération
    demande une relecture complète : opération hors port, ou nom d'un port renommable (MikroTik : l'interface
    change de nom, suivi par follow_renames à la collecte)."""
    if not ops or any(op.get("op") not in PORT_OPS | NO_STATE_OPS for op in ops):
        return False
    did = device["id"]
    facts = jload(device.get("facts"), {}) or {}
    # liste des VLAN d'un trunk telle que la collecte l'enregistre : PVID compris (Comware « permit », Netgear
    # natif taggé), sinon VLAN taggés sans le natif
    keeps_native = bool(facts.get("trunk_permit_list") or facts.get("trunk_tagged_pvid"))
    updates: list[tuple[str, dict[str, Any]]] = []
    for op in ops:
        kind, iface = op.get("op"), op.get("interface")
        if kind in NO_STATE_OPS:
            continue
        if kind == "port.set_description":
            row = db.one("SELECT default_name FROM interfaces WHERE device_id=%s AND name=%s", (did, iface))
            if row is None or row.get("default_name"):
                return False
            updates.append((iface, {"comment": str(op.get("description") or "").strip() or None}))
        elif kind == "port.set_access":
            updates.append((iface, {"mode": "access", "pvid": int(op.get("vlan") or 1), "tagged_vlans": jdump([])}))
        elif kind == "port.set_trunk":
            native = op.get("native")
            vlans = sorted({int(v) for v in op.get("vlans") or []})
            if not keeps_native:
                vlans = [v for v in vlans if v != native]
            updates.append((iface, {"mode": "trunk", "pvid": native, "tagged_vlans": jdump(vlans)}))
        elif kind == "port.set_admin":
            enabled = bool(op.get("enabled"))
            if enabled and device.get("snmp_state") != "ok":
                return False  # sans sondage SNMP, l'état « connecté » du port rallumé ne serait connu qu'à la collecte
            updates.append((iface, {"admin_up": enabled, **({} if enabled else {"oper_up": False})}))
        elif kind == "port.set_mac_auth":
            enabled = bool(op.get("enabled"))
            updates.append((iface, {"mac_auth": enabled, "mac_auth_multi_vlan": enabled and bool(op.get("multi_vlan"))}))
        elif kind == "poe.set":
            fields = {k: op[src] for k, src in (("poe_mode", "mode"), ("poe_priority", "priority"), ("poe_max_w", "max_power_w"))
                      if op.get(src) is not None}
            if fields:
                updates.append((iface, fields))
    now = now or utcnow()
    for iface, fields in updates:
        cols = ", ".join(f"{k}=%s" for k in fields)
        db.run(f"UPDATE interfaces SET {cols}, updated_at=%s WHERE device_id=%s AND name=%s",
               (*fields.values(), now, did, iface))
    # état de fonctionnement (port actif, vitesse, MAC apprises) relu par le sondeur SNMP dans la foulée
    db.run("UPDATE devices SET poll_requested_at=%s WHERE id=%s", (now, did))
    return True


def follow_renames(db: Database, did: int, state: DeviceState) -> list[tuple[str, str]]:
    """Port renommé sur l'équipement (même nom d'usine, autre nom : par netManager ou à la main) : le nouveau nom
    est reporté partout où netManager le garde, au lieu de créer un nouveau port et de perdre l'historique."""
    current = {i.default_name: i.name for i in state.interfaces if i.default_name}
    if not current:
        return []
    done = []
    for r in db.all("SELECT name, default_name FROM interfaces WHERE device_id=%s AND default_name IS NOT NULL", (did,)):
        new = current.get(r["default_name"])
        if new and new != r["name"]:
            rename_interface(db, did, r["name"], new)
            done.append((r["name"], new))
    return done


def rename_interface(db: Database, did: int, old: str, new: str) -> None:
    db.run("DELETE FROM interfaces WHERE device_id=%s AND name=%s", (did, new))  # ligne créée entre-temps sous le nouveau nom
    db.run("UPDATE interfaces SET name=%s WHERE device_id=%s AND name=%s", (new, did, old))
    db.run("UPDATE neighbors SET interface_name=%s WHERE device_id=%s AND interface_name=%s", (new, did, old))
    db.run("UPDATE neighbors SET remote_interface=%s WHERE remote_device_id=%s AND remote_interface=%s", (new, did, old))
    db.run("UPDATE clients SET interface_name=%s WHERE device_id=%s AND interface_name=%s", (new, did, old))
    db.run("UPDATE firewall_rules SET in_interface=%s WHERE device_id=%s AND in_interface=%s", (new, did, old))
    db.run("UPDATE firewall_rules SET out_interface=%s WHERE device_id=%s AND out_interface=%s", (new, did, old))
    db.run("UPDATE nat_rules SET in_interface=%s WHERE device_id=%s AND in_interface=%s", (new, did, old))
    db.run("UPDATE nat_rules SET out_interface=%s WHERE device_id=%s AND out_interface=%s", (new, did, old))
    for z in db.all("SELECT id, interfaces FROM firewall_zones WHERE device_id=%s", (did,)):
        names = jload(z["interfaces"], []) or []
        if old in names:
            db.run("UPDATE firewall_zones SET interfaces=%s WHERE id=%s",
                   (jdump([new if n == old else n for n in names]), z["id"]))
    log.info("device %s : interface %s renommée %s", did, old, new)


def store_state(db: Database, device: dict[str, Any], state: DeviceState, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    summary: dict[str, Any] = {"created_devices": [], "interfaces": 0, "clients": 0, "aps": 0}
    did = device["id"]
    facts = state.facts
    state.neighbors = current_neighbors(state)
    # routeur isolé (NAT, réseau distinct) : l'équipement lui-même est suivi, mais rien de ce qui est derrière lui
    # (voisins côté LAN, VLAN, couche 3, wifi, clients) n'est mêlé au reste du réseau
    isolated = bool(device.get("isolated"))
    if isolated:
        state.neighbors = wan_neighbors(state)

    summary["renamed"] = follow_renames(db, did, state)

    # --- 1. équipement ---------------------------------------------------
    old_facts = jload(device.get("facts"), {}) or {}
    # switch sans VLAN : ses clients sont rattachés au VLAN natif du port amont (et non au VLAN 1)
    flat = upstream_vlan(db, did) if (device.get("role") or facts.role) == "switch" and vlan_unaware(state) else None
    new_facts = {**old_facts, **facts.extra, "flat_vlan": flat,
                 "identity": facts.identity, "os_major": facts.os_major, "driver": facts.driver,
                 "wan_interface": state.wan_interface, "capsman": state.capsman,
                 "addresses": [a.address + (f" ({a.interface})" if a.interface else "") for a in state.addresses]}
    pending = new_facts.get("firmware_pending")
    if isinstance(pending, dict) and pending.get("release") and re.search(
            rf"(?<![\w.]){re.escape(str(pending['release']))}(?![\w.])", facts.os_version or "", re.I):
        new_facts["firmware_pending"] = None  # nouvelle version en service : plus de redémarrage requis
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
    unmanaged_ports: set[str] = set()  # ports dont un voisin n'est pas adopté (switch non géré… : ne voit rien lui-même)
    local_ports = [i.name for i in state.interfaces if i.physical]
    for n in state.neighbors:
        remote = find_device(db, mac=n.mac, host=n.address, identity=n.identity, exclude=did)
        remote_id = remote["id"] if remote else None
        # noms de ports tels que l'équipement les nomme : port local (« g7 » → « GigabitEthernet7 ») et port distant
        # d'un équipement connu (« 48 Interface » → « GigabitEthernet1/0/48 »)
        if "/" not in (n.interface or ""):
            n.interface = resolve_port(local_ports, n.interface) or n.interface
        if remote and n.remote_interface:
            remote_ports = [r["name"] for r in db.all(
                "SELECT name FROM interfaces WHERE device_id=%s AND physical=1", (remote["id"],))]
            n.remote_interface = resolve_port(remote_ports, n.remote_interface) or n.remote_interface
        if is_managed(remote):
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
        if not is_managed(remote):
            # voisin non adopté (ou routeur isolé), même d'un type inconnu (switch non géré qui annonce seulement son nom, ex. PS308G) :
            # des clients peuvent y être branchés, l'équipement adopté vu plus loin par ses MAC ne les situera pas
            unmanaged_ports.add(n.interface)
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
    # voisin connu : nom de l'équipement dans netManager, et non celui qu'il annonce (LLDP / CDP)
    # (un port peut voir plusieurs voisins, ex. MNDP : on garde le voisin retenu, seul son nom change)
    known_names = {(r["interface_name"], r["remote_mac"], r["remote_identity"], r["remote_address"]): r["name"] for r in db.all(
        "SELECT n.interface_name, n.remote_mac, n.remote_identity, n.remote_address, d.name "
        "FROM neighbors n JOIN devices d ON d.id = n.remote_device_id WHERE n.device_id=%s", (did,))}
    neighbor_name = {n.interface: (known_names.get((n.interface, n.mac, n.identity, n.address)) or n.identity or n.address)
                     for n in state.neighbors}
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
        if o and rx_bps is not None and tx_bps is not None and (itf.oper_up or itf.name == state.wan_interface):
            stats.append((itf.name, rx_bps, tx_bps))
        db.run(
            "INSERT INTO interfaces (device_id, name, default_name, type, mac, position, physical, admin_up, oper_up, speed_mbps, mtu, "
            "comment, mode, pvid, tagged_vlans, is_uplink, mac_auth, mac_auth_multi_vlan, active_vlans, poe_supported, poe_mode, poe_status, poe_power_w, "
            "poe_priority, poe_max_w, rx_bytes, tx_bytes, rx_bps, tx_bps, neighbor_name, created_at, updated_at) VALUES "
            "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON DUPLICATE KEY UPDATE default_name=VALUES(default_name), type=VALUES(type), mac=VALUES(mac), position=VALUES(position), "
            "physical=VALUES(physical), admin_up=VALUES(admin_up), oper_up=VALUES(oper_up), "
            "speed_mbps=VALUES(speed_mbps), mtu=VALUES(mtu), comment=VALUES(comment), mode=VALUES(mode), "
            "pvid=VALUES(pvid), tagged_vlans=VALUES(tagged_vlans), is_uplink=VALUES(is_uplink), mac_auth=VALUES(mac_auth), mac_auth_multi_vlan=VALUES(mac_auth_multi_vlan), "
            "active_vlans=VALUES(active_vlans), "
            "poe_supported=VALUES(poe_supported), poe_mode=VALUES(poe_mode), poe_status=VALUES(poe_status), "
            "poe_power_w=VALUES(poe_power_w), poe_priority=VALUES(poe_priority), poe_max_w=VALUES(poe_max_w), "
            "rx_bytes=VALUES(rx_bytes), tx_bytes=VALUES(tx_bytes), "
            "rx_bps=VALUES(rx_bps), tx_bps=VALUES(tx_bps), neighbor_name=VALUES(neighbor_name), "
            "updated_at=VALUES(updated_at)",
            (did, itf.name, itf.default_name, itf.type, itf.mac, itf.position, itf.physical, itf.admin_up, itf.oper_up,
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
    summary["link_issues"] = linkcheck.evaluate(db, did, now)
    if stats:
        ids = {r["name"]: r["id"] for r in db.all("SELECT id, name FROM interfaces WHERE device_id=%s", (did,))}
        for iname, rx, tx in stats:
            if iname in ids:
                db.run("INSERT INTO interface_stats (interface_id, ts, rx_bps, tx_bps) VALUES (%s,%s,%s,%s)",
                       (ids[iname], now, rx, tx))

    if isolated:
        db.run("UPDATE vlans SET l3=NULL, l3_device_id=NULL WHERE l3_device_id=%s", (did,))
        db.run("DELETE FROM clients WHERE device_id=%s", (did,))
        db.run("UPDATE interfaces SET mac_devices=NULL WHERE device_id=%s AND mac_devices IS NOT NULL", (did,))
        return summary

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
        store_wifi_acl(db, did, state.wifi_acl, now)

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
    # ports menant à un équipement adopté : voisin LLDP / MNDP, ou adresses MAC de cet équipement apprises sur le port.
    # Adopté vu seulement par ses MAC derrière un voisin non adopté (switch non géré entre les deux) : les clients
    # peuvent être sur ce voisin, que l'équipement adopté ne situera jamais → on les garde « derrière » ce port
    managed_ports |= infra.managed_ports([(m.mac, m.interface) for m in state.macs], did) - unmanaged_ports
    # équipements (adoptés ou en attente) vus par port dans la table MAC : port d'une liaison quand le LLDP manque
    # d'un côté, rattachement sur la carte d'un équipement sans LLDP
    mac_devices: dict[str, set[int]] = {}
    for m in state.macs:
        if (o := infra.owner(m.mac)) and o["id"] != did and o["adoption_state"] != "ignored":
            mac_devices.setdefault(m.interface, set()).add(o["id"])
    if state.macs:
        db.run("UPDATE interfaces SET mac_devices=NULL WHERE device_id=%s AND mac_devices IS NOT NULL", (did,))
        for port, ids in mac_devices.items():
            db.run("UPDATE interfaces SET mac_devices=%s WHERE device_id=%s AND name=%s", (jdump(sorted(ids)), did, port))
    physical = {i.name for i in state.interfaces if i.physical}
    down_ports = sorted(i.name for i in state.interfaces if i.physical and not i.oper_up)
    if down_ports:
        db.run(f"UPDATE clients SET online=0 WHERE device_id=%s AND connection='wired' AND online=1 "
               f"AND interface_name IN ({','.join(['%s'] * len(down_ports))})", (did, *down_ports))
    # port en authentification MAC : chaque MAC y est un device authentifié, même si le port est vu
    # comme montant (téléphone IP annoncé en LLDP, petit switch…)
    mac_auth_ports = {i.name for i in state.interfaces if i.mac_auth}
    to_root = root_ports(db, infra, did, [(m.mac, m.interface) for m in state.macs])
    for m in state.macs:
        if m.interface not in physical or infra.owner(m.mac):
            continue
        # port montant : on ne retient la MAC que s'il mène à un équipement non adopté / inconnu (limite de ce que
        # netManager voit) ; vers un équipement adopté, c'est lui qui situera le client sur son port d'accès
        # … sauf s'il mène à un équipement adopté : c'est alors un vrai port montant (SW-WiFi, CRS1xx en RouterOS 7 :
        # VLAN par adresse MAC actif sur tous les ports, port montant compris)
        via_uplink = m.interface in uplinks and (m.interface not in mac_auth_ports or m.interface in managed_ports)
        if via_uplink and m.interface in managed_ports:
            continue
        vlan = flat_client_vlan(flat, m.vlan)
        if record_wired(db, m.mac, now, did, m.interface, vlan, via_uplink, m.interface in to_root):
            summary["clients"] += 1

    chosen = store_addresses(db, state, infra, now)

    # informations du bail DHCP (classe annoncée par le client, bail statique…) : fiche détail du client ;
    # plusieurs baux pour une MAC : celui de l'adresse retenue (avant : le dernier listé par le routeur)
    by_mac: dict[str, list] = {}
    for lease in state.leases:
        by_mac.setdefault(lease.mac, []).append(lease)
    for mac, leases in by_mac.items():
        lease = lease_for(leases, chosen.get(mac))
        info = {k: v for k, v in {
            "ip": lease.ip, "status": lease.status, "class_id": lease.class_id, "client_id": lease.client_id,
            "server": lease.server, "static": None if lease.dynamic is None else not lease.dynamic,
            "expires_after": lease.expires_after, "last_seen": lease.last_seen, "router": device["name"],
        }.items() if v is not None}
        db.run("UPDATE clients SET dhcp=%s WHERE mac=%s", (jdump(info), lease.mac))

    return summary


class InfraMacs:
    """Adresses MAC des équipements connus : adresse de base, adresses des ports et adresses voisines de la base
    (un switch utilise une plage d'adresses consécutives : base + n). Sert à ne pas compter les équipements
    comme des clients et à repérer les ports qui mènent à un équipement adopté."""

    SPAN = 256

    def __init__(self, db: Database):
        self.exact: dict[str, dict[str, Any]] = {}
        self.bases: list[tuple[int, dict[str, Any]]] = []
        devices = {d["id"]: d for d in db.all("SELECT id, mac, adoption_state, isolated FROM devices")}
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
        """Ports (parmi [(mac, port)]) où sont apprises des adresses d'un autre équipement adopté (non isolé)."""
        return {port for mac, port in entries
                if (o := self.owner(mac)) and o["id"] != self_id and is_managed(o)}


def seed_id(db: Database) -> int | None:
    row = db.one("SELECT id FROM devices WHERE is_seed=1 ORDER BY id LIMIT 1")
    return row["id"] if row else None


def root_ports(db: Database, infra: "InfraMacs", device_id: int, pairs: list[tuple[str, str]]) -> set[str]:
    """Ports d'un équipement tournés vers le routeur principal : son adresse MAC y est apprise, ou il y est voisin.
    Un tel port voit, par diffusion, des clients situés n'importe où ailleurs dans le VLAN."""
    seed = seed_id(db)
    if seed is None or seed == device_id:
        return set()
    ports = {port for mac, port in pairs if (o := infra.owner(mac)) and o["id"] == seed}
    ports |= {r["interface_name"] for r in db.all(
        "SELECT interface_name FROM neighbors WHERE device_id=%s AND remote_device_id=%s", (device_id, seed))}
    return ports


def _toward_root(db: Database, device_id: int | None, port: str | None) -> bool:
    """Emplacement enregistré sur un port tourné vers le routeur principal (voir `root_ports`)."""
    seed = seed_id(db)
    if seed is None or device_id is None or device_id == seed:
        return False
    row = db.one("SELECT mac_devices FROM interfaces WHERE device_id=%s AND name=%s", (device_id, port))
    if row and seed in (jload(row.get("mac_devices"), []) or []):
        return True
    return bool(db.one("SELECT 1 AS x FROM neighbors WHERE device_id=%s AND interface_name=%s AND remote_device_id=%s "
                       "LIMIT 1", (device_id, port, seed)))


def record_wired(db: Database, mac: str, now: datetime, device_id: int, port: str, vlan: int | None,
                 via_uplink: bool = False, toward_root: bool = False) -> bool:
    """Client filaire vu dans la table MAC d'un switch. Un emplacement précis (port d'accès) l'emporte sur un
    emplacement approximatif (derrière un port montant), et le wifi récent l'emporte sur les deux. Entre deux
    emplacements approximatifs, le port descendant (vers les équipements en aval) l'emporte sur le port tourné vers
    le routeur principal (`toward_root`), qui voit aussi par diffusion des clients situés ailleurs."""
    existing = db.one("SELECT connection, device_id, interface_name, via_uplink, last_seen_at FROM clients WHERE mac=%s",
                      (mac,))
    fresh = bool(existing and existing["last_seen_at"] and (now - existing["last_seen_at"]).total_seconds() < 900)
    if fresh and existing["connection"] == "wifi":
        return False
    # le même switch qui revoit la MAC (sur ce port ou un autre) corrige toujours son propre emplacement : sinon un
    # port d'abord pris pour un port d'accès, puis reconnu montant, garderait ses clients (l'ARP les tient « frais »)
    same_switch = bool(existing) and existing.get("device_id") == device_id
    if via_uplink and fresh and not same_switch and existing["connection"] == "wired" and not existing["via_uplink"]:
        return False
    if (via_uplink and toward_root and fresh and not same_switch and existing["connection"] == "wired"
            and not _toward_root(db, existing.get("device_id"), existing.get("interface_name"))):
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
