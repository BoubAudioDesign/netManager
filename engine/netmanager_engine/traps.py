"""Récepteur de traps SNMP (UDP 162) : déclenche un sondage immédiat de l'équipement émetteur.

linkUp / linkDown, démarrage à froid / à chaud… : le sondeur (poller.py) relit l'équipement dans la seconde
qui suit (devices.poll_requested_at). Seule la communauté de netManager est acceptée.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import signal
import time
from typing import Any

from .config import get_settings
from .db import Database, jload, utcnow

log = logging.getLogger("netmanager.traps")

TRAP_NAMES = {
    "1.3.6.1.6.3.1.1.5.1": "coldStart", "1.3.6.1.6.3.1.1.5.2": "warmStart",
    "1.3.6.1.6.3.1.1.5.3": "linkDown", "1.3.6.1.6.3.1.1.5.4": "linkUp",
}
SNMP_TRAP_OID = "1.3.6.1.6.3.1.1.4.1.0"


class TrapReceiver:
    def __init__(self, db: Database, community: str):
        self.db = db
        self.community = community
        self.ip_map: dict[str, int] = {}
        self.ip_map_at = 0.0
        self.last_addr: tuple[str, int] | None = None

    def device_for(self, ip: str) -> int | None:
        """Équipement émetteur : adresse de gestion, sinon l'une de ses adresses IP connues."""
        if time.time() - self.ip_map_at > 60:
            m: dict[str, int] = {}
            for d in self.db.all("SELECT id, host, facts FROM devices WHERE adoption_state='managed'"):
                for a in (jload(d["facts"], {}) or {}).get("addresses", []) or []:
                    try:
                        m.setdefault(str(ipaddress.ip_interface(a).ip), d["id"])
                    except ValueError:
                        pass
                if d["host"]:
                    m[d["host"]] = d["id"]
            self.ip_map, self.ip_map_at = m, time.time()
        return self.ip_map.get(ip)

    def on_trap(self, var_binds: list[tuple[Any, Any]]) -> None:
        ip = self.last_addr[0] if self.last_addr else "?"
        binds = {str(n): v for n, v in var_binds}
        trap = str(binds.get(SNMP_TRAP_OID, ""))
        did = self.device_for(ip)
        if did is None:
            log.info("Trap %s de %s ignoré (équipement inconnu)", TRAP_NAMES.get(trap, trap), ip)
            return
        self.db.run("UPDATE devices SET poll_requested_at=%s WHERE id=%s", (utcnow(), did))
        log.info("Trap %s de %s → sondage immédiat (équipement #%s)", TRAP_NAMES.get(trap, trap), ip, did)

    def run(self, port: int = 162) -> None:
        from pysnmp.carrier.asyncio.dgram import udp
        from pysnmp.entity import config, engine
        from pysnmp.entity.rfc3413 import ntfrcv

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        snmp = engine.SnmpEngine()
        config.add_transport(snmp, udp.DOMAIN_NAME, udp.UdpTransport().open_server_mode(("0.0.0.0", port)))
        config.add_v1_system(snmp, "netmanager", self.community)  # v1 et v2c

        def observe(_engine: Any, _point: str, variables: dict, _ctx: Any) -> None:
            self.last_addr = variables.get("transportAddress")

        def received(_engine: Any, _ref: Any, _ctx_id: Any, _ctx_name: Any, var_binds: Any, _cb: Any) -> None:
            try:
                self.on_trap(list(var_binds))
            except Exception as exc:  # noqa: BLE001
                log.warning("Traitement du trap en échec : %s", exc)
                self.db.conn = None

        snmp.observer.register_observer(observe, "rfc3412.receiveMessage:request")
        ntfrcv.NotificationReceiver(snmp, received)
        snmp.transport_dispatcher.job_started(1)

        def watch_settings() -> None:
            # communauté modifiée dans les Paramètres : redémarrage (systemd relance le service)
            try:
                if str(self.db.setting("snmp_community") or "") != self.community:
                    log.info("Communauté SNMP modifiée : redémarrage du récepteur")
                    loop.stop()
                    return
            except Exception:  # noqa: BLE001
                self.db.conn = None
            loop.call_later(30, watch_settings)

        loop.call_later(30, watch_settings)
        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                loop.add_signal_handler(sig, loop.stop)
            except NotImplementedError:  # Windows (tests)
                pass
        log.info("Récepteur de traps à l'écoute sur UDP %s", port)
        loop.run_forever()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    db = Database(get_settings())
    while True:
        community = str(db.setting("snmp_community") or "")
        if community:
            break
        log.info("Communauté SNMP non définie (Paramètres) : nouvel essai dans 30 s")
        time.sleep(30)
    TrapReceiver(db, community).run(int(os.environ.get("NM_TRAP_PORT", "162")))


if __name__ == "__main__":
    main()
