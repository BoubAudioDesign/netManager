"""Plug-in MikroTik : point d'entrée déclaré dans manifest.yaml."""
from __future__ import annotations

import re
import time
from typing import Any, Callable

from netmanager_engine.sdk import (
    ArpEntry,
    Capability,
    Change,
    ConnectionInfo,
    DeviceFacts,
    DevicePlugin,
    DeviceState,
    DhcpLease,
    IpAddress,
    Neighbor,
    UnsupportedOperation,
)

from .address_lists import AddressLists
from .capsman import Capsman
from .firewall import Firewall
from .l3 import VlanL3
from .nat import Nat
from .internet import Internet, InternetWriter
from .qos import Qos, QosWriter
from .routing import Routing, RoutingWriter
from .client import LibrouterosClient, RosClient
from .drivers import BaseDriver, BridgeDriver, Crs1xxDriver
from .upgrade import RouterOsFirmware, arch_of, extra_packages
from .util import guess_role, is_crs1xx, parse_uptime, ros_bool, safe, split_list, to_int

# pare-feu / NAT : une propriété vidée (adresse, port, interface…) s'efface par `unset` ; le commentaire accepte le vide
UNSET_PATHS = ("/ip/firewall/", "/ip/route", "/queue/simple")
KEEP_EMPTY = {"comment", "log-prefix"}
READONLY_KEYS = {".id", ".nextid", "dynamic", "invalid", "running", "current-tagged", "current-untagged",
                 "next-run", "run-count", "owner", "default"}


def arp_active(row: dict[str, Any]) -> bool:
    """Entrée ARP prouvant la présence du client : RouterOS 7 « status » (reachable / delay / probe) ;
    RouterOS 6 (sans status) : entrée dynamique complète et valide."""
    status = str(row.get("status") or "").lower()
    if status:
        return status in ("reachable", "delay", "probe")
    return (ros_bool(row.get("complete", True)) and not ros_bool(row.get("invalid", False))
            and ros_bool(row.get("dynamic", True)))


def nat_rules(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Règles de NAT source actives (masquerade / src-nat) : le routeur cache un réseau local derrière son adresse."""
    return [{"action": r.get("action"), "out_interface": r.get("out-interface") or r.get("out-interface-list"),
             "src_address": r.get("src-address")}
            for r in rows if r.get("chain") == "srcnat" and r.get("action") in ("masquerade", "src-nat")
            and not ros_bool(r.get("disabled", False))]


def _log_id(row: dict[str, Any]) -> int:
    """Identifiant d'une entrée de /log (« *1A2B », croissant jusqu'au redémarrage)."""
    try:
        return int(str(row.get(".id", "")).lstrip("*"), 16)
    except ValueError:
        return -1


def _log_level(topics: str) -> str:
    t = set(topics.split(","))
    if t & {"critical", "error"}:
        return "error"
    if "warning" in t:
        return "warn"
    if "debug" in t:
        return "debug"
    return "info"


def parse_log(rows: list[dict[str, Any]], cursor: str | None, limit: int) -> dict[str, Any]:
    """Entrées de /log postérieures au curseur (identifiant de la dernière entrée déjà lue)."""
    rows = sorted((r for r in rows if _log_id(r) >= 0), key=_log_id)
    last = _log_id(rows[-1]) if rows else None
    after = int(cursor) if cursor and str(cursor).lstrip("-").isdigit() else None
    if after is not None and last is not None and after > last:
        after = None  # identifiants repartis de zéro (redémarrage) : on recommence par les dernières entrées
    new = [r for r in rows if after is None or _log_id(r) > after]
    new = new[-limit:]
    entries = [{
        "id": str(_log_id(r)),
        "time": str(r.get("time", "")),
        "topics": str(r.get("topics", "")),
        "level": _log_level(str(r.get("topics", ""))),
        "message": str(r.get("message", "")),
    } for r in new]
    return {"entries": entries, "cursor": str(last) if last is not None else cursor}


class MikrotikPlugin(RouterOsFirmware, DevicePlugin):
    name = "mikrotik"
    capabilities = frozenset({
        Capability.DISCOVERY, Capability.PORTS, Capability.VLANS, Capability.TRUNK,
        Capability.POE, Capability.MAC_VLAN, Capability.WIFI, Capability.LOG,
    })

    def __init__(self, conn: ConnectionInfo, options: dict[str, Any] | None = None,
                 client: RosClient | None = None):
        super().__init__(conn, options)
        self.ros: RosClient = client or LibrouterosClient(conn)
        self._facts: DeviceFacts | None = None
        self._neighbors: list[Neighbor] | None = None
        self._driver: BaseDriver | None = None

    # ---------------------------------------------------------------- cycle
    def connect(self) -> None:
        self.ros.connect()

    def close(self) -> None:
        self.ros.close()

    # ---------------------------------------------------------------- lecture
    def read_log(self, cursor: str | None = None, limit: int = 200) -> dict[str, Any]:
        """Journal en mémoire du routeur (/log) ; lu en entier puis filtré (1000 lignes par défaut sur RouterOS)."""
        return parse_log(self.ros.print("/log"), cursor, limit)

    def facts(self) -> DeviceFacts:
        if self._facts is not None:
            return self._facts
        res = (self.ros.print("/system/resource") or [{}])[0]
        identity = (safe(lambda: self.ros.print("/system/identity"), [{}]) or [{}])[0].get("name", "")
        rb = (safe(lambda: self.ros.print("/system/routerboard"), [{}]) or [{}])[0]
        version = str(res.get("version", ""))
        board = str(res.get("board-name") or rb.get("model") or "")
        driver = self.options.get("driver") or ("crs1xx" if is_crs1xx(board) else "bridge")
        major = to_int(version.split(".")[0]) if version else None
        packages = safe(lambda: self.ros.print("/system/package"), [])
        self._facts = DeviceFacts(
            identity=identity,
            vendor="MikroTik",
            # référence produit (RBcAPGi-5acD2nD, RB4011iGS+5HacQ2HnD) comme le contrôleur CAPsMAN ;
            # le nom de carte (« cAP ac ») sert à reconnaître le type d'équipement
            model=str(rb.get("model") or board),
            serial=rb.get("serial-number") or None,
            os_version=version,
            os_major=to_int(version.split(".")[0]) if version else None,
            uptime_seconds=parse_uptime(res.get("uptime")),
            cpu_load=to_int(res.get("cpu-load")),
            role=guess_role(board),
            driver=driver,
            extra={
                "architecture": res.get("architecture-name"),
                "board_name": board or None,
                "firmware": rb.get("current-firmware"),
                "routerboot_upgrade": rb.get("upgrade-firmware"),
                # mise à jour de RouterOS : architecture des paquets .npk et paquets à mettre à jour avec routeros
                "npk_arch": arch_of(res.get("architecture-name")),
                "ros_packages": extra_packages(packages, major or 0),
                "firmware_upgrade": (major or 0) >= 6,
                "total_memory": to_int(res.get("total-memory")),
                "free_memory": to_int(res.get("free-memory")),
                # dot1x mac-auth (RouterOS 7) ou table MAC-based VLAN (CRS1xx)
                "mac_auth_supported": driver == "crs1xx" or (major or 0) >= 7,
                "firewall": guess_role(board) == "router",  # pare-feu simplifié (routeurs)
                "snmp_configurable": True,
            },
        )
        return self._facts

    def version_tuple(self) -> tuple[int, int]:
        m = re.match(r"(\d+)\.(\d+)", self.facts().os_version or "")
        return (int(m.group(1)), int(m.group(2))) if m else (0, 0)

    def driver(self) -> BaseDriver:
        if self._driver is None:
            self._driver = Crs1xxDriver(self) if self.facts().driver == "crs1xx" else BridgeDriver(self)
        return self._driver

    def neighbors(self) -> list[Neighbor]:
        if self._neighbors is None:
            out = []
            for r in safe(lambda: self.ros.print("/ip/neighbor"), []):
                ifaces = split_list(r.get("interface"))
                out.append(Neighbor(
                    interface=ifaces[0] if ifaces else "",
                    identity=r.get("identity") or None,
                    address=r.get("address") or r.get("address4") or None,
                    mac=str(r.get("mac-address") or "").upper() or None,
                    platform=r.get("platform") or None,
                    board=r.get("board") or None,
                    version=r.get("version") or None,
                    remote_interface=r.get("interface-name") or None,
                ))
            self._neighbors = out
        return self._neighbors

    def arp(self) -> list[ArpEntry]:
        return [ArpEntry(ip=r["address"], mac=str(r["mac-address"]).upper(), interface=r.get("interface"),
                         active=arp_active(r))
                for r in safe(lambda: self.ros.print("/ip/arp"), [])
                if r.get("address") and r.get("mac-address")]

    def leases(self) -> list[DhcpLease]:
        out = []
        for r in safe(lambda: self.ros.print("/ip/dhcp-server/lease"), []):
            ip = r.get("active-address") or r.get("address")
            mac = r.get("active-mac-address") or r.get("mac-address")
            if ip and mac:
                out.append(DhcpLease(ip=ip, mac=str(mac).upper(), hostname=r.get("host-name") or None,
                                     status=r.get("status"),
                                     class_id=(r.get("class-id") or "").strip("\x00 ") or None,
                                     client_id=r.get("active-client-id") or r.get("client-id") or None,
                                     server=r.get("active-server") or r.get("server") or None,
                                     dynamic=str(r.get("dynamic")).lower() == "true" if r.get("dynamic") is not None else None,
                                     expires_after=r.get("expires-after") or None, last_seen=r.get("last-seen") or None))
        return out

    def addresses(self) -> list[IpAddress]:
        return [IpAddress(address=r["address"], network=r.get("network"), interface=r.get("interface"))
                for r in safe(lambda: self.ros.print("/ip/address"), []) if r.get("address")]

    def wan_interface(self) -> str | None:
        names = {r.get("name") for r in safe(lambda: self.ros.print("/interface"), [])}
        for r in safe(lambda: self.ros.print("/ip/route"), []):
            if r.get("dst-address") != "0.0.0.0/0" or not ros_bool(r.get("active")):
                continue
            for field in ("immediate-gw", "gateway-status", "gateway"):
                text = str(r.get(field) or "")
                m = re.search(r"%([\w.\-]+)", text) or re.search(r"via\s+([\w.\-]+)", text)
                if m:
                    return m.group(1)
                if text in names:
                    return text
        return None

    def collect(self) -> DeviceState:
        facts = self.facts()
        neighbors = self.neighbors()
        drv = self.driver()
        interfaces = drv.interfaces(neighbors)
        physical = sorted((i for i in interfaces if i.physical and i.mac), key=lambda i: i.position)
        facts.mac = physical[0].mac.upper() if physical and physical[0].mac else None
        state = DeviceState(
            facts=facts,
            interfaces=interfaces,
            vlans=drv.vlans(),
            macs=drv.macs(),
            neighbors=neighbors,
            arp=self.arp(),
            leases=self.leases(),
            addresses=self.addresses(),
            wan_interface=self.wan_interface(),
        )
        # couche 3 des VLAN (interfaces VLAN, adresses, DHCP) : le routeur est maître, netManager en garde une image
        # NAT source (masquerade / src-nat) : routeur à isoler du reste du réseau (proposé dans l'interface)
        # bridges (choix du bridge d'un nouveau VLAN quand le routeur en a plusieurs ; le bridge par défaut en premier)
        bridges = safe(getattr(drv, "bridges_info", lambda: []), [])
        if bridges:
            state.facts.extra["bridges"] = bridges
        state.facts.extra["nat"] = nat_rules(safe(lambda: self.ros.print("/ip/firewall/nat"), []))
        l3 = safe(lambda: VlanL3(self).state(), [])
        if l3:
            state.facts.extra["l3"] = l3
        # adresses IP et routes (page Routeur) : image en lecture ; lecture échouée → l'image précédente est gardée
        ip = safe(lambda: Routing(self).state(), None)
        if ip is not None:
            state.facts.extra["ip"] = ip
        # liaisons Internet (liste WAN, détection automatique) : page Routeur et face avant des ports
        internet = safe(lambda: Internet(self).state(), None)
        if internet is not None:
            state.facts.extra["internet"] = internet
        # bande passante : files simples et arbre de files (politiques de netManager comprises)
        qos = safe(lambda: Qos(self).state(), None)
        if qos is not None:
            state.facts.extra["qos"] = qos
        capsman = Capsman(self)
        if capsman.enabled():
            state.capsman = True
            state.wifi_aps, state.wifi_clients, state.wifi_ssids = capsman.collect()
            state.wifi_acl = capsman.acl()
        return state

    # ---------------------------------------------------------------- écriture
    def _handlers(self) -> dict[str, Callable[[dict[str, Any]], list[Change]]]:
        d = self.driver()
        c = Capsman(self)
        return {
            "port.set_admin": d.op_set_admin,
            "port.set_description": d.op_set_description,
            "port.set_access": d.op_set_access,
            "port.set_trunk": d.op_set_trunk,
            "poe.set": d.op_poe_set,
            "poe.cycle": d.op_poe_cycle,
            "vlan.propagate": d.op_vlan_propagate,
            "vlan.ensure": d.op_vlan_propagate,
            "macvlan.set": d.op_macvlan_set,
            "macvlan.remove": d.op_macvlan_remove,
            "macvlan.sync": d.op_macvlan_sync,
            "port.set_mac_auth": d.op_set_mac_auth,
            "wifi.ssid.upsert": c.op_ssid_upsert,
            "wifi.ssid.delete": c.op_ssid_delete,
            "wifi.ssid.expiry": c.op_ssid_expiry,
            "wifi.acl.set": c.op_acl_set,
            "capsman.enable": c.op_manager_enable,
            "cap.enable": c.op_cap_enable,
            "snmp.configure": self.op_snmp_configure,
            "vlan.l3": lambda op: VlanL3(self).op_l3({**op, "bridge": self._l3_bridge(d, op.get("ports"), op.get("bridge"))}),
            "firewall.sync": lambda op: Firewall(self).op_sync(op),
            "firewall.order": lambda op: Firewall(self).op_order(op),
            "address_list.sync": lambda op: AddressLists(self).op_sync(op),
            "nat.sync": lambda op: Nat(self).op_sync(op),
            "nat.order": lambda op: Nat(self).op_order(op),
            "ip.address.set": lambda op: RoutingWriter(self).op_address_set(op),
            "ip.address.remove": lambda op: RoutingWriter(self).op_address_remove(op),
            "route.set": lambda op: RoutingWriter(self).op_route_set(op),
            "route.remove": lambda op: RoutingWriter(self).op_route_remove(op),
            "dhcp.lease.set": lambda op: RoutingWriter(self).op_lease_set(op),
            "dhcp.lease.remove": lambda op: RoutingWriter(self).op_lease_remove(op),
            "internet.detect.set": lambda op: InternetWriter(self).op_detect_set(op),
            "internet.link.set": lambda op: InternetWriter(self).op_link_set(op),
            "qos.policy.set": lambda op: QosWriter(self).op_policy_set(op),
            "qos.policy.remove": lambda op: QosWriter(self).op_policy_remove(op),
            "qos.capacity.set": lambda op: QosWriter(self).op_capacity_set(op),
        }

    @staticmethod
    def _l3_bridge(d: BaseDriver, ports: list[str] | None, bridge: str | None = None) -> str | None:
        pick = getattr(d, "bridge_for", None)
        return pick(ports, bridge) if pick else bridge

    def firewall_state(self) -> dict[str, Any]:
        state = Firewall(self).state()
        nat = Nat(self)
        state["nat"] = safe(nat.state, [])
        state["interface_lists"] = nat.interface_lists()
        state["address_list_entries"] = safe(AddressLists(self).state, {})
        return state

    EXPORT_FILE = "nm-export"

    def export_config(self, section: str | None = None) -> dict[str, Any]:
        """`/export` (mots de passe masqués, comportement par défaut de RouterOS 7) ; section : ex. « /ip firewall ».


        L'API ne renvoie pas le texte de `/export` : on l'exporte en arrière-plan (`/execute`, l'export peut
        dépasser le délai de l'API sur un CRS lent) dans un fichier temporaire, lu par morceaux puis supprimé.
        """
        from netmanager_engine.sdk import PluginError
        files = lambda: [r for r in self.ros.print("/file") if str(r.get("name", "")).startswith(self.EXPORT_FILE)]  # noqa: E731
        for old in files():  # reste d'un export interrompu
            self.ros.remove("/file", old[".id"])
        self.ros.call("/", "execute", script=f"{section or ''}/export file={self.EXPORT_FILE}")
        last, stable, entry = -1, 0, None
        for _ in range(90):  # ≤ 90 s : export terminé quand la taille ne bouge plus
            time.sleep(1)
            found = files()
            if not found:
                continue
            entry = found[0]
            size = to_int(entry.get("size")) or 0
            stable = stable + 1 if size == last and size > 0 else 0
            last = size
            if stable >= 2:
                break
        if entry is None or last <= 0:
            raise PluginError("L'export RouterOS n'a pas produit de fichier")
        try:
            data, offset = b"", 0
            try:
                while offset < last:
                    chunk = self.ros.call("/file", "read", file=entry["name"], offset=str(offset), **{"chunk-size": "32768"})
                    part = str((chunk[0] if chunk else {}).get("data") or "").encode()
                    if not part:
                        break
                    data += part
                    offset += len(part)
            except Exception:  # noqa: BLE001 - commande /file/read absente
                data = b""
            content = data.decode(errors="replace")
            if not content:  # RouterOS sans /file/read : propriété « contents » (fichiers ≤ 4 Ko)
                content = str(entry.get("contents") or "")
            if len(content.encode()) < last:
                raise PluginError("Lecture du fichier d'export incomplète (RouterOS trop ancien pour /file/read ?)")
        finally:
            for f in files():
                self.ros.remove("/file", f[".id"])
        return {"format": "text", "extension": "rsc", "content": content}

    def op_snmp_configure(self, op: dict[str, Any]) -> list[Change]:
        """Supervision temps réel : communauté en lecture seule réservée à netManager, traps « interfaces »."""
        from netmanager_engine.sdk.cli import snmp_params
        community, trap_host = snmp_params(op)
        changes: list[Change] = []
        if not any(r.get("name") == community for r in self.ros.print("/snmp/community")):
            changes.append(Change(
                "SNMP : communauté en lecture seule (accès limité à netManager)", "/snmp/community", "add",
                {"name": community, "addresses": f"{trap_host}/32", "read-access": "yes", "write-access": "no",
                 "mask": [community]}))
        cur = (self.ros.print("/snmp") or [{}])[0]
        wanted = {"enabled": "yes", "trap-target": trap_host, "trap-community": community,
                  "trap-version": "2", "trap-generators": "interfaces"}
        norm = lambda v: {"true": "yes", "false": "no"}.get(str(v).lower(), str(v))  # noqa: E731
        diff = {k: v for k, v in wanted.items() if norm(cur.get(k, "")) != v}
        if diff:
            before = {k: norm(cur[k]) for k in diff if k in cur}
            changes.append(Change(f"SNMP : agent activé, traps vers {trap_host}", "/snmp", "set",
                                  {**diff, "mask": [community]}, before=before))
        return changes

    def plan_op(self, op: dict[str, Any]) -> list[Change]:
        handler = self._handlers().get(op.get("op", ""))
        if handler is None:
            raise UnsupportedOperation(f"Opération non supportée par MikroTik : {op.get('op')}")
        return handler(op)

    def execute(self, change: Change) -> None:
        params = {k: v for k, v in change.params.items() if k != "mask"}  # « mask » : affichage uniquement
        if change.action == "add":
            change.result_id = self.ros.add(change.path, **params)
        elif change.action == "set":
            self._set(change.path, change.target_id, params)
        elif change.action == "remove":
            self.ros.remove(change.path, change.target_id or "")
        elif change.action == "call":
            self.ros.call(change.path, change.command or "", **change.params)
        elif change.action == "wait":
            time.sleep(float(change.params.get("seconds", 1)))
        else:
            raise ValueError(f"Action inconnue : {change.action}")

    def _set(self, path: str, item_id: str | None, params: dict[str, Any]) -> None:
        """`set` RouterOS ; une valeur vide efface la propriété (`unset`) : RouterOS refuse par exemple
        `dst-address=""` (« value of range expects range of ip addresses »). Limité au pare-feu : ailleurs, une valeur
        vide est acceptée (ex. `slave-configurations` du provisioning CAPsMAN)."""
        cleared = ([k for k, v in params.items() if v == "" and k not in KEEP_EMPTY]
                   if item_id and path.startswith(UNSET_PATHS) else [])
        rest = {k: v for k, v in params.items() if k not in cleared}
        if rest or not cleared:
            self.ros.set(path, item_id, **rest)
        for key in cleared:
            self.ros.call(path, "unset", numbers=item_id, **{"value-name": key})

    def revert(self, change: Change) -> None:
        if change.action == "add" and change.result_id:
            try:
                self.ros.remove(change.path, change.result_id)
            except Exception:  # noqa: BLE001 - ex. tâche planifiée déjà auto-supprimée
                if change.path != "/system/scheduler":
                    raise
        elif change.action == "set" and change.before:
            self._set(change.path, change.target_id, dict(change.before))
        elif change.action == "remove" and change.before:
            self.ros.add(change.path, **{k: v for k, v in change.before.items() if k not in READONLY_KEYS})
