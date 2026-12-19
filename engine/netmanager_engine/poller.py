"""Sondeur SNMP rapide : état des ports, vitesse, trafic, PoE, disponibilité et table MAC.

Tourne en continu (service netmanager-poller). Chaque équipement dont la supervision SNMP est active est
interrogé toutes les `snmp_poll_interval` secondes (10 s par défaut, 10 s à 5 min ; `devices.poll_interval` pour un
intervalle propre à l'équipement), ou immédiatement quand le récepteur de traps signale un événement
(devices.poll_requested_at). Chaque sondage enregistre un point de trafic par interface connectée
(`interface_stats`, agrégé ensuite par stats.py). La collecte complète (CLI / API) reste
périodique pour la configuration ; le sondeur a la priorité pour tout ce que SNMP sait remonter.
"""
from __future__ import annotations

import logging
import signal
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from . import crypto, linkcheck
from .config import get_settings
from .db import Database, jload, utcnow
from .sdk import ConnectionInfo
from .sdk.snmp import OID, PETH_STATUS, PysnmpSession, sub, text
from .sync import InfraMacs, clear_ports, flat_client_vlan, record_wired, root_ports

log = logging.getLogger("netmanager.poller")

MTX_POE = "1.3.6.1.4.1.14988.1.1.15.1.1"  # MIKROTIK-MIB mtxrPOETable : .1 ifIndex, .3 état, .6 puissance (dW)
# MIKROTIK-MIB, files d'attente (bande passante, décision 0013) : débit calculé entre deux sondages
MTX_QSIMPLE = "1.3.6.1.4.1.14988.1.1.2.1.1"  # mtxrQueueSimpleTable : .2 nom, .8 octets descendants, .9 octets montants
MTX_QTREE = "1.3.6.1.4.1.14988.1.1.2.2.1"  # mtxrQueueTreeTable : .2 nom, .7 octets (64 bits)
MTX_POE_STATUS = {1: "disabled", 2: "waiting-for-load", 3: "powered-on", 4: "overload"}
SNMP_PLUGINS = {"netgear", "snmp"}  # collectés en SNMP : le sondage rapide fonctionne sans configuration
NAMES_TTL = 600
MIN_INTERVAL, MAX_INTERVAL = 10, 300  # s
FDB_EVERY = 60
OFFLINE_AFTER = 3  # échecs consécutifs

_running = True


def _stop(*_args: object) -> None:
    global _running
    _running = False


LINK_UP_DELAY = 45  # s : délai avant la découverte qui suit la connexion d'un port


@dataclass
class Memory:
    """État conservé entre deux sondages d'un équipement."""
    names: dict[int, str] = field(default_factory=dict)
    names_at: float = 0.0
    bp_to_if: dict[int, int] = field(default_factory=dict)
    counters: dict[int, tuple[int, int, float]] = field(default_factory=dict)
    poe: str | None = None  # "peth" | "mikrotik" | "none" (détecté au premier sondage)
    fdb_at: float = 0.0
    fails: int = 0
    ok_once: bool = False
    discover_at: float = 0.0  # collecte + découverte prévue après la connexion d'un port (0 : aucune)
    linked_up: set[str] = field(default_factory=set)  # ports connectés depuis la dernière découverte
    queues: dict[str, tuple[int, int | None, float]] = field(default_factory=dict)  # "kind:nom" -> octets ↓, ↑, instant


class Poller:
    def __init__(self, db: Database):
        self.db = db
        self.settings = db.settings
        self.memory: dict[int, Memory] = {}
        self.inflight: set[int] = set()
        self.last_poll: dict[int, float] = {}
        self.last_poll_utc: dict[int, datetime] = {}
        self.lock = threading.Lock()
        self.local = threading.local()

    # ------------------------------------------------------------ boucle
    def thread_db(self) -> Database:
        if not hasattr(self.local, "db"):
            self.local.db = Database(self.settings)
        return self.local.db

    def targets(self) -> list[dict[str, Any]]:
        return self.db.all(
            "SELECT id, name, host, plugin, role, credential_id, snmp_state, status, poll_requested_at, isolated, poll_interval, "
            "JSON_EXTRACT(facts, '$.flat_vlan.vid') AS flat_vlan "
            "FROM devices WHERE adoption_state='managed' AND host IS NOT NULL "
            "AND (snmp_state IS NOT NULL OR plugin IN ('netgear','snmp')) "
            "AND (reachable IS NULL OR reachable=1)"
        )

    @staticmethod
    def interval(value: Any, default: int = 10) -> int:
        """Intervalle de sondage borné à 10 s – 5 min ; valeur absente ou invalide → défaut."""
        try:
            v = int(value)
        except (TypeError, ValueError):
            return default
        return min(MAX_INTERVAL, max(MIN_INTERVAL, v)) if v > 0 else default

    def due(self, dev: dict[str, Any], interval: float) -> bool:
        last = self.last_poll.get(dev["id"], 0.0)
        req, last_utc = dev.get("poll_requested_at"), self.last_poll_utc.get(dev["id"])
        # dates de la base en UTC naïf : comparées à utcnow(), jamais à time.time()
        requested = isinstance(req, datetime) and (last_utc is None or req > last_utc)
        return requested or time.time() - last >= interval

    def run(self) -> None:
        with ThreadPoolExecutor(max_workers=8, thread_name_prefix="snmp") as pool:
            next_targets, devices = 0.0, []
            while _running:
                try:
                    interval = self.interval(self.db.setting("snmp_poll_interval", 10))
                    # liste des équipements relue toutes les secondes : réagit vite aux traps
                    if time.time() >= next_targets:
                        devices = self.targets()
                        next_targets = time.time() + 1
                    for dev in devices:
                        with self.lock:
                            if dev["id"] in self.inflight or not self.due(dev, self.interval(dev.get("poll_interval"), interval)):
                                continue
                            self.inflight.add(dev["id"])
                            self.last_poll[dev["id"]] = time.time()
                            self.last_poll_utc[dev["id"]] = utcnow()
                        pool.submit(self.safe_poll, dev)
                except Exception as exc:  # noqa: BLE001
                    log.warning("Boucle du sondeur en échec : %s", exc)
                    self.db.conn = None
                time.sleep(0.5)

    def safe_poll(self, dev: dict[str, Any]) -> None:
        try:
            self.poll(dev)
        except Exception as exc:  # noqa: BLE001
            log.warning("%s : sondage SNMP en échec : %s", dev["name"], exc)
        finally:
            with self.lock:
                self.inflight.discard(dev["id"])

    # ------------------------------------------------------------ sondage
    def connection(self, db: Database, dev: dict[str, Any]) -> ConnectionInfo:
        if dev["plugin"] in SNMP_PLUGINS:  # identifiant SNMP propre à l'équipement
            cid = dev["credential_id"] or db.setting("default_credential_id")
            cred = db.one("SELECT * FROM credentials WHERE id=%s", (cid,)) if cid else None
            if cred:
                from .jobs import credential_options
                options = credential_options(cred)
                if options.get("community") or cred.get("username"):
                    # compte SSH (Netgear S350…) + communauté SNMP dédiée : seule la communauté sert ici
                    return ConnectionInfo(host=dev["host"], password=options.get("community") or "", port=161,
                                          timeout=2, options=options)
                return ConnectionInfo(host=dev["host"], username="", password=crypto.decrypt(cred.get("secret")),
                                      port=cred.get("port") or 161, timeout=2, options=options)
        return ConnectionInfo(host=dev["host"], password=str(db.setting("snmp_community") or ""), port=161, timeout=2)

    def poll(self, dev: dict[str, Any]) -> None:
        db = self.thread_db()
        mem = self.memory.setdefault(dev["id"], Memory())
        sess = PysnmpSession(self.connection(db, dev))
        try:
            sess.connect()
            data = self.read(sess, mem)
            if dev.get("plugin") == "mikrotik" and dev.get("role") == "router":
                data["queues"] = self.read_queues(sess)
        except Exception as exc:  # noqa: BLE001
            self.failed(db, dev, mem, str(exc))
            return
        finally:
            sess.close()
        self.store(db, dev, mem, data)

    def read(self, sess: PysnmpSession, mem: Memory) -> dict[str, Any]:
        now = time.time()
        sysup = sess.get([OID["sysUpTime"]]).get(OID["sysUpTime"])
        if not mem.names or now - mem.names_at > NAMES_TTL:
            names = {int(k): text(v) for k, v in sub(sess.walk(OID["ifName"]), OID["ifName"]).items() if k.isdigit()}
            if not names:
                names = {int(k): text(v) for k, v in sub(sess.walk(OID["ifDescr"]), OID["ifDescr"]).items() if k.isdigit()}
            mem.names, mem.names_at = names, now
            mem.bp_to_if = {int(k): int(v) for k, v in sub(sess.walk(OID["basePortIfIndex"]), OID["basePortIfIndex"]).items()
                            if k.isdigit() and v}

        def col(key: str) -> dict[int, Any]:
            return {int(k): v for k, v in sub(sess.walk(OID[key]), OID[key]).items() if k.isdigit()}

        data: dict[str, Any] = {
            "uptime": int(sysup / 100) if isinstance(sysup, int) else None,
            "oper": col("ifOperStatus"), "admin": col("ifAdminStatus"), "speed": col("ifHighSpeed"),
            "rx": col("ifHCInOctets"), "tx": col("ifHCOutOctets"), "t": now, "poe": {}, "fdb": None,
        }
        data["poe"] = self.read_poe(sess, mem)
        if now - mem.fdb_at >= FDB_EVERY:
            mem.fdb_at = now
            data["fdb"] = self.read_fdb(sess, mem)
        return data

    @staticmethod
    def read_queues(sess: PysnmpSession) -> dict[str, tuple[int, int | None]] | None:
        """Compteurs des files simples et de l'arbre de files : {"simple:nom" | "tree:nom": (octets ↓, octets ↑)}."""
        try:
            out: dict[str, tuple[int, int | None]] = {}
            names = sub(sess.walk(MTX_QSIMPLE + ".2"), MTX_QSIMPLE + ".2")
            if names:
                down = sub(sess.walk(MTX_QSIMPLE + ".8"), MTX_QSIMPLE + ".8")
                up = sub(sess.walk(MTX_QSIMPLE + ".9"), MTX_QSIMPLE + ".9")
                for k, n in names.items():
                    if isinstance(down.get(k), int) and isinstance(up.get(k), int):
                        out[f"simple:{text(n)}"] = (down[k], up[k])
            names = sub(sess.walk(MTX_QTREE + ".2"), MTX_QTREE + ".2")
            if names:
                octets = sub(sess.walk(MTX_QTREE + ".7"), MTX_QTREE + ".7")
                for k, n in names.items():
                    if isinstance(octets.get(k), int):
                        out[f"tree:{text(n)}"] = (octets[k], None)
            return out
        except Exception as exc:  # noqa: BLE001 - facultatif : le sondage des interfaces continue
            log.debug("files d'attente illisibles en SNMP : %s", exc)
            return None

    def store_queues(self, db: Database, dev: dict[str, Any], mem: Memory, counters: dict, t: float, now: datetime) -> None:
        """Débit des files (bit/s) entre deux sondages, gardé dans `qos_rates` (une ligne par file présente)."""
        rows: list[tuple[Any, ...]] = []
        for key, (down, up) in counters.items():
            prev = mem.queues.get(key)
            mem.queues[key] = (down, up, t)
            if not prev or t <= prev[2] or down < prev[0] or (up is not None and prev[1] is not None and up < prev[1]):
                continue  # premier relevé, ou compteur remis à zéro (file recréée, redémarrage)
            dt = t - prev[2]
            kind, name = key.split(":", 1)
            rate_up = int((up - prev[1]) * 8 / dt) if up is not None and prev[1] is not None else None
            rows.append((dev["id"], kind, name[:191], int((down - prev[0]) * 8 / dt), rate_up, now))
        for key in [k for k in mem.queues if k not in counters]:
            del mem.queues[key]
        if rows:
            db.run("INSERT INTO qos_rates (device_id, kind, name, rate_down, rate_up, updated_at) VALUES "
                   + ",".join(["(%s,%s,%s,%s,%s,%s)"] * len(rows))
                   + " ON DUPLICATE KEY UPDATE rate_down=VALUES(rate_down), rate_up=VALUES(rate_up), updated_at=VALUES(updated_at)",
                   [v for r in rows for v in r])
        # files disparues du routeur
        db.run("DELETE FROM qos_rates WHERE device_id=%s AND updated_at < %s - INTERVAL 5 MINUTE", (dev["id"], now))

    def read_poe(self, sess: PysnmpSession, mem: Memory) -> dict[int, dict[str, Any]]:
        """{ifIndex: {status, power}} via POWER-ETHERNET-MIB (standard) ou la MIB MikroTik."""
        out: dict[int, dict[str, Any]] = {}
        if mem.poe in (None, "mikrotik"):
            status = sub(sess.walk(MTX_POE + ".3"), MTX_POE + ".3")
            if status:
                mem.poe = "mikrotik"
                ifx = sub(sess.walk(MTX_POE + ".1"), MTX_POE + ".1")
                power = sub(sess.walk(MTX_POE + ".6"), MTX_POE + ".6")
                for row, st in status.items():
                    if isinstance(ifx.get(row), int):
                        p = power.get(row)
                        out[ifx[row]] = {"status": MTX_POE_STATUS.get(st), "power": round(p / 10, 1) if isinstance(p, int) else None}
                return out
        if mem.poe in (None, "peth"):
            detection = sub(sess.walk(OID["pethDetection"]), OID["pethDetection"])
            mem.poe = "peth" if detection else "none"
            for idx, st in detection.items():
                parts = idx.split(".")
                if len(parts) == 2 and parts[1].isdigit():
                    port = int(parts[1])
                    ifx = port if port in mem.names else mem.bp_to_if.get(port, port)
                    out[ifx] = {"status": PETH_STATUS.get(st), "power": None}
        return out

    def read_fdb(self, sess: PysnmpSession, mem: Memory) -> list[tuple[str, int, int | None]]:
        """[(MAC, ifIndex, VLAN)] depuis Q-BRIDGE (à défaut BRIDGE-MIB)."""
        out = []
        status = sub(sess.walk(OID["qFdbStatus"]), OID["qFdbStatus"])
        for idx, bp in sub(sess.walk(OID["qFdbPort"]), OID["qFdbPort"]).items():
            parts = idx.split(".")
            # 3 = learned ; 1 = other (ex. MAC apprise après authentification)
            if len(parts) == 7 and bp and status.get(idx, 3) in (1, 3):
                mac = ":".join(f"{int(p):02X}" for p in parts[1:])
                out.append((mac, mem.bp_to_if.get(int(bp), int(bp)), int(parts[0])))
        if not out:
            for idx, bp in sub(sess.walk(OID["dFdbPort"]), OID["dFdbPort"]).items():
                parts = idx.split(".")
                if len(parts) == 6 and bp:
                    out.append((":".join(f"{int(p):02X}" for p in parts), mem.bp_to_if.get(int(bp), int(bp)), None))
        return out

    # ------------------------------------------------------------ enregistrement
    def store(self, db: Database, dev: dict[str, Any], mem: Memory, data: dict[str, Any]) -> None:
        now = utcnow()
        rows = {r["name"]: r for r in db.all(
            "SELECT id, name, physical, oper_up, is_uplink, mac_auth, poe_supported, rx_bytes, tx_bytes, rx_bps, tx_bps "
            "FROM interfaces WHERE device_id=%s", (dev["id"],))}
        went_down: list[str] = []
        if_by_name = {name: ifx for ifx, name in mem.names.items()}
        t = data["t"]
        stats: list[tuple[int, int, int]] = []
        for name, row in rows.items():
            ifx = if_by_name.get(name)
            if ifx is None or ifx not in data["oper"]:
                continue
            up = data["oper"].get(ifx) == 1
            rx, tx = data["rx"].get(ifx), data["tx"].get(ifx)
            rx_bps, tx_bps = row["rx_bps"], row["tx_bps"]
            prev = mem.counters.get(ifx)
            if prev and isinstance(rx, int) and isinstance(tx, int) and t > prev[2]:
                dt = t - prev[2]
                rx_bps = int((rx - prev[0]) * 8 / dt) if rx >= prev[0] else rx_bps
                tx_bps = int((tx - prev[1]) * 8 / dt) if tx >= prev[1] else tx_bps
            if isinstance(rx, int) and isinstance(tx, int):
                mem.counters[ifx] = (rx, tx, t)
            if not up:
                rx_bps = tx_bps = 0 if prev else rx_bps
            if row["physical"] and row["oper_up"] is not None and bool(row["oper_up"]) != up:
                if up:
                    mem.linked_up.add(name)
                else:
                    went_down.append(name)
            sets = {"oper_up": up, "admin_up": data["admin"].get(ifx, 1) == 1,
                    "speed_mbps": (data["speed"].get(ifx) or None) if up else None,
                    "rx_bytes": rx, "tx_bytes": tx, "rx_bps": rx_bps, "tx_bps": tx_bps}
            pe = data["poe"].get(ifx)
            if pe and row["poe_supported"]:
                sets["poe_status"] = pe["status"]
                if pe["power"] is not None:
                    sets["poe_power_w"] = pe["power"]
            db.run(f"UPDATE interfaces SET {', '.join(f'{k}=%s' for k in sets)}, updated_at=%s WHERE id=%s",
                   (*sets.values(), now, row["id"]))
            # historique : un point par sondage pour toute interface connectée (ports, VLAN, tunnels, agrégats…)
            if up and prev and rx_bps is not None and tx_bps is not None:
                stats.append((row["id"], rx_bps, tx_bps))
        linkcheck.evaluate(db, dev["id"], now)
        self.link_events(db, dev, mem, went_down)
        if stats:
            db.run("INSERT INTO interface_stats (interface_id, ts, rx_bps, tx_bps) VALUES "
                   + ",".join(["(%s,%s,%s,%s)"] * len(stats)), [v for iid, rxb, txb in stats for v in (iid, now, rxb, txb)])

        if data.get("queues") is not None:
            self.store_queues(db, dev, mem, data["queues"], t, now)

        if data["fdb"]:
            if not dev.get("isolated"):  # routeur isolé : clients de son réseau local ignorés
                self.store_fdb(db, dev, mem, rows, data["fdb"], now)

        db.run("UPDATE devices SET status='online', last_seen_at=%s, uptime_seconds=COALESCE(%s, uptime_seconds), "
               "snmp_state='ok', snmp_error=NULL, snmp_polled_at=%s, "
               "last_error=IF(last_error LIKE 'SNMP%%', NULL, last_error) WHERE id=%s",
               (now, data["uptime"], now, dev["id"]))
        if dev["status"] == "offline" and not db.has_pending_job("collect", dev["id"]):
            db.enqueue("collect", dev["id"])  # de retour : collecte complète sans attendre
        mem.fails, mem.ok_once = 0, True

    def link_events(self, db: Database, dev: dict[str, Any], mem: Memory, went_down: list[str]) -> None:
        """Changement d'état des ports. Déconnecté : le port est vidé aussitôt (voisins, équipements vus,
        clients). Connecté : collecte complète avec découverte, après LINK_UP_DELAY secondes pour laisser le
        nouvel équipement s'annoncer (LLDP toutes les 30 s) ; plusieurs ports connectés à la suite → une seule."""
        if went_down:
            mem.linked_up -= set(went_down)
            clear_ports(db, dev["id"], went_down)
            log.info("%s : port(s) déconnecté(s) %s → vidé(s)", dev["name"], ", ".join(went_down))
        if mem.linked_up and not mem.discover_at:
            mem.discover_at = time.time() + LINK_UP_DELAY
            log.info("%s : port(s) connecté(s) %s → découverte dans %d s", dev["name"], ", ".join(sorted(mem.linked_up)), LINK_UP_DELAY)
        if mem.discover_at and time.time() >= mem.discover_at:
            if db.has_pending_job("collect", dev["id"]):
                mem.discover_at = time.time() + 10  # collecte déjà en cours : découverte juste après
                return
            ports = sorted(mem.linked_up)
            mem.discover_at, mem.linked_up = 0.0, set()
            if ports and not dev.get("isolated"):
                db.enqueue("collect", dev["id"], {"discover": True, "reason": "port connecté : " + ", ".join(ports)})

    def store_fdb(self, db: Database, dev: dict[str, Any], mem: Memory, rows: dict[str, dict],
                  fdb: list[tuple[str, int, int | None]], now: datetime) -> None:
        infra = InfraMacs(db)
        # ports menant à un équipement adopté (voisin, ou adresses de l'équipement apprises sur le port) :
        # ses clients seront situés par cet équipement (même règle que sync)
        managed_ports = {r["interface_name"] for r in db.all(
            "SELECT n.interface_name FROM neighbors n JOIN devices r ON r.id = n.remote_device_id "
            "WHERE n.device_id=%s AND r.adoption_state='managed' AND NOT r.isolated", (dev["id"],))}
        # adopté vu seulement par ses MAC derrière un voisin non adopté (switch non géré…) : clients gardés « derrière »
        unmanaged_ports = {r["interface_name"] for r in db.all(
            "SELECT n.interface_name FROM neighbors n LEFT JOIN devices r ON r.id = n.remote_device_id "
            "WHERE n.device_id=%s AND (r.id IS NULL OR r.adoption_state <> 'managed' OR r.isolated)", (dev["id"],))}
        pairs = [(mac, mem.names.get(ifx, "")) for mac, ifx, _ in fdb]
        managed_ports |= infra.managed_ports(pairs, dev["id"]) - unmanaged_ports
        to_root = root_ports(db, infra, dev["id"], pairs)
        for mac, ifx, vlan in fdb:
            name = mem.names.get(ifx)
            row = rows.get(name or "")
            if not row or not row["physical"] or infra.owner(mac):
                continue
            # port en authentification MAC : chaque MAC est un device authentifié, sauf si le port mène à un
            # équipement adopté (vrai port montant, même règle que sync)
            via_uplink = bool(row["is_uplink"]) and (not row["mac_auth"] or name in managed_ports)
            if via_uplink and name in managed_ports:
                continue
            # switch sans VLAN : VLAN du port amont (relevé à la collecte)
            vlan = flat_client_vlan({"vid": dev["flat_vlan"]} if dev.get("flat_vlan") else None, vlan)
            record_wired(db, mac, now, dev["id"], name, vlan, via_uplink, name in to_root)

    def failed(self, db: Database, dev: dict[str, Any], mem: Memory, error: str) -> None:
        mem.fails += 1
        mem.names_at = 0  # noms relus au prochain succès (redémarrage, ifIndex renumérotés…)
        now = utcnow()
        db.run("UPDATE devices SET snmp_state='error', snmp_error=%s, snmp_polled_at=%s WHERE id=%s",
               (error[:500], now, dev["id"]))
        if mem.ok_once and mem.fails == OFFLINE_AFTER:
            # répondait en SNMP puis plus rien depuis ~3 sondages : équipement hors ligne
            db.run("UPDATE devices SET status='offline', last_error=%s WHERE id=%s",
                   (f"SNMP : aucune réponse ({error[:200]})", dev["id"]))
            log.info("%s : hors ligne (SNMP)", dev["name"])


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    log.info("Sondeur SNMP démarré")
    Poller(Database(get_settings())).run()


if __name__ == "__main__":
    main()
