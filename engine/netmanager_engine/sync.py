"""Enregistrement en base de l'état collecté (inventaire, ports, voisins, clients, wifi)."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from . import crypto
from .db import Database, jdump, jload, utcnow
from .sdk import DeviceState, Neighbor

INFRA_ROLES = {"router", "switch"}
AP_PREFIXES = ("cap", "wap", "rbcap", "rbwap", "audience")


def guess_plugin(platform: str | None, board: str | None, identity: str | None = None) -> str | None:
    text = " ".join(filter(None, [platform, board, identity])).lower()
    if "mikrotik" in text or (board or "").lower().startswith(("crs", "rb", "cap", "wap", "hap", "ccr", "css")):
        return "mikrotik"
    if "procurve" in text or "2510" in text:
        return "procurve"
    if any(k in text for k in ("comware", "h3c", "5130", "3com", "hpe")):
        return "comware"
    return None


def guess_role(platform: str | None, board: str | None) -> str | None:
    b = (board or "").lower().replace(" ", "")
    text = f"{platform or ''} {board or ''}".lower()
    if b.startswith(AP_PREFIXES):
        return "ap"
    if b.startswith(("crs", "css")) or any(k in text for k in ("procurve", "comware", "switch", "3com", "h3c")):
        return "switch"
    if "mikrotik" in text or b:
        return "router"
    return None


def find_device(db: Database, *, mac: str | None = None, host: str | None = None,
                identity: str | None = None, serial: str | None = None,
                exclude: int | None = None) -> dict[str, Any] | None:
    clauses, args = [], []
    if serial:
        clauses.append("serial = %s")
        args.append(serial)
    if mac:
        clauses.append("mac = %s")
        args.append(mac)
        clauses.append("id IN (SELECT device_id FROM interfaces WHERE mac = %s)")
        args.append(mac)
    if host:
        clauses.append("host = %s")
        args.append(host)
    if identity:
        clauses.append("name = %s")
        args.append(identity)
    if not clauses:
        return None
    sql = f"SELECT * FROM devices WHERE ({' OR '.join(clauses)})"
    if exclude:
        sql += " AND id <> %s"
        args.append(exclude)
    return db.one(sql + " ORDER BY id LIMIT 1", args)


def _create_discovered(db: Database, n: Neighbor, now: datetime) -> int | None:
    plugin = guess_plugin(n.platform, n.board, n.identity)
    role = guess_role(n.platform, n.board)
    if not plugin and role not in ("router", "switch", "ap"):
        return None  # poste client LLDP, téléphone... : pas un équipement d'infrastructure
    return db.run(
        "INSERT INTO devices (name, host, mac, plugin, role, vendor, model, os_version, status, adoption_state, "
        "last_seen_at, created_at, updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'online','pending',%s,%s,%s)",
        (n.identity or n.address or n.mac, n.address, n.mac, plugin, role or "other",
         "MikroTik" if plugin == "mikrotik" else None, n.board, n.version, now, now, now),
    )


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
    for n in state.neighbors:
        remote = find_device(db, mac=n.mac, host=n.address, identity=n.identity, exclude=did)
        remote_id = remote["id"] if remote else None
        if remote is None:
            remote_id = _create_discovered(db, n, now)
            if remote_id:
                summary["created_devices"].append(remote_id)
        elif remote.get("adoption_state") == "pending":
            db.run("UPDATE devices SET last_seen_at=%s, status='online' WHERE id=%s", (now, remote_id))
        remote_role = (remote or {}).get("role") or guess_role(n.platform, n.board)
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
    prev_sync = device.get("last_sync_at")
    elapsed = (now - prev_sync).total_seconds() if isinstance(prev_sync, datetime) else None
    old = {r["name"]: r for r in db.all("SELECT id, name, rx_bytes, tx_bytes FROM interfaces WHERE device_id=%s", (did,))}
    neighbor_name = {n.interface: (n.identity or n.address) for n in state.neighbors}
    uplinks: set[str] = set()
    stats: list[tuple[str, int, int]] = []
    for itf in state.interfaces:
        rx_bps = tx_bps = None
        o = old.get(itf.name)
        if o and elapsed and elapsed > 0:
            if itf.rx_bytes is not None and o["rx_bytes"] is not None and itf.rx_bytes >= o["rx_bytes"]:
                rx_bps = int((itf.rx_bytes - o["rx_bytes"]) * 8 / elapsed)
            if itf.tx_bytes is not None and o["tx_bytes"] is not None and itf.tx_bytes >= o["tx_bytes"]:
                tx_bps = int((itf.tx_bytes - o["tx_bytes"]) * 8 / elapsed)
        is_uplink = itf.is_uplink or itf.name in infra_ifaces
        if is_uplink:
            uplinks.add(itf.name)
        if rx_bps is not None and tx_bps is not None and (itf.physical or itf.name == state.wan_interface):
            stats.append((itf.name, rx_bps, tx_bps))
        db.run(
            "INSERT INTO interfaces (device_id, name, type, mac, position, physical, admin_up, oper_up, speed_mbps, mtu, "
            "comment, mode, pvid, tagged_vlans, is_uplink, poe_supported, poe_mode, poe_status, poe_power_w, rx_bytes, "
            "tx_bytes, rx_bps, tx_bps, neighbor_name, created_at, updated_at) VALUES "
            "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON DUPLICATE KEY UPDATE type=VALUES(type), mac=VALUES(mac), position=VALUES(position), "
            "physical=VALUES(physical), admin_up=VALUES(admin_up), oper_up=VALUES(oper_up), "
            "speed_mbps=VALUES(speed_mbps), mtu=VALUES(mtu), comment=VALUES(comment), mode=VALUES(mode), "
            "pvid=VALUES(pvid), tagged_vlans=VALUES(tagged_vlans), is_uplink=VALUES(is_uplink), "
            "poe_supported=VALUES(poe_supported), poe_mode=VALUES(poe_mode), poe_status=VALUES(poe_status), "
            "poe_power_w=VALUES(poe_power_w), rx_bytes=VALUES(rx_bytes), tx_bytes=VALUES(tx_bytes), "
            "rx_bps=VALUES(rx_bps), tx_bps=VALUES(tx_bps), neighbor_name=VALUES(neighbor_name), "
            "updated_at=VALUES(updated_at)",
            (did, itf.name, itf.type, itf.mac, itf.position, itf.physical, itf.admin_up, itf.oper_up,
             itf.speed_mbps, itf.mtu, itf.comment, itf.mode, itf.pvid, jdump(itf.tagged_vlans), is_uplink,
             itf.poe_supported, itf.poe_mode, itf.poe_status, itf.poe_power_w, itf.rx_bytes, itf.tx_bytes,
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
    for v in state.vlans:
        db.run("INSERT IGNORE INTO vlans (vid, name, propagate, created_at, updated_at) VALUES (%s,%s,1,%s,%s)",
               (v.vid, v.name or ("Défaut" if v.vid == 1 else f"VLAN {v.vid}"), now, now))

    # --- 5. wifi (contrôleur CAPsMAN) ---------------------------------------
    ap_ids: dict[str, int] = {}
    if state.capsman:
        seen_ap_ids = []
        for ap in state.wifi_aps:
            dev = find_device(db, serial=ap.serial, mac=ap.mac, identity=ap.identity, exclude=did)
            status = "online" if "run" in (ap.state or "").lower() else "offline"
            if dev:
                db.run(
                    "UPDATE devices SET role='ap', managed_by_device_id=%s, "
                    "adoption_state=IF(adoption_state='ignored','ignored','managed'), status=%s, "
                    "model=COALESCE(%s, model), serial=COALESCE(%s, serial), os_version=COALESCE(%s, os_version), "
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
                        secret = crypto.encrypt(s.passphrase)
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

    infra_macs = {r["mac"] for r in db.all("SELECT mac FROM devices WHERE mac IS NOT NULL")}
    physical = {i.name for i in state.interfaces if i.physical}
    recent = now - timedelta(minutes=15)
    for m in state.macs:
        if m.interface in uplinks or m.interface not in physical or m.mac in infra_macs:
            continue
        existing = db.one("SELECT connection, last_seen_at FROM clients WHERE mac=%s", (m.mac,))
        if existing and existing["connection"] == "wifi" and existing["last_seen_at"] and existing["last_seen_at"] > recent:
            continue
        _upsert_client(db, m.mac, now, connection="wired", device_id=did, interface_name=m.interface, vlan=m.vlan,
                       ssid=None, signal=None, tx_rate=None, rx_rate=None, uptime=None)
        summary["clients"] += 1

    hostnames = {lease.mac: lease.hostname for lease in state.leases if lease.hostname}
    ips = {a.mac: a.ip for a in state.arp}
    ips.update({lease.mac: lease.ip for lease in state.leases if (lease.status or "bound") == "bound"})
    for mac, ip in ips.items():
        if mac in infra_macs:
            continue
        db.run(
            "INSERT INTO clients (mac, ip, hostname, connection, online, first_seen_at, last_seen_at) "
            "VALUES (%s,%s,%s,'unknown',1,%s,%s) ON DUPLICATE KEY UPDATE ip=VALUES(ip), "
            "hostname=COALESCE(VALUES(hostname), hostname)",
            (mac, ip, hostnames.get(mac), now, now),
        )

    return summary


def _upsert_client(db: Database, mac: str, now: datetime, **f: Any) -> None:
    db.run(
        "INSERT INTO clients (mac, connection, device_id, interface_name, vlan, ssid, `signal`, tx_rate, rx_rate, uptime, "
        "online, first_seen_at, last_seen_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1,%s,%s) "
        "ON DUPLICATE KEY UPDATE connection=VALUES(connection), device_id=VALUES(device_id), "
        "interface_name=VALUES(interface_name), vlan=COALESCE(VALUES(vlan), vlan), ssid=VALUES(ssid), "
        "`signal`=VALUES(`signal`), tx_rate=VALUES(tx_rate), rx_rate=VALUES(rx_rate), uptime=VALUES(uptime), "
        "online=1, last_seen_at=VALUES(last_seen_at)",
        (mac, f["connection"], f["device_id"], f["interface_name"], f["vlan"], f["ssid"], f["signal"],
         f["tx_rate"], f["rx_rate"], f["uptime"], now, now),
    )
