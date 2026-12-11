"""Fonctions communes à tous les pilotes switching MikroTik."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from netmanager_engine.sdk import Change, GuardrailError, Interface, MacEntry, Neighbor, PluginError, Vlan

from ..util import (
    iface_type,
    looks_infra,
    natural_key,
    parse_power,
    parse_rate,
    ros_bool,
    safe,
    to_int,
)

if TYPE_CHECKING:
    from ..plugin import MikrotikPlugin

ETH = "/interface/ethernet"
POE = "/interface/ethernet/poe"
LOGICAL_TYPES = {"bridge", "vlan", "bond", "bonding", "wlan", "cap", "wifi", "pppoe-out", "wg", "l2tp-out", "veth"}
POE_MODES = ("auto-on", "forced-on", "off")

NAME_BAD = re.compile(r"[^A-Za-z0-9._+-]+")


def port_name(default: str, label: str) -> str:
    """Nom d'interface pour un nom de port choisi : « ether8 » + « SW MAIN » → « ether8-SW-MAIN »."""
    label = NAME_BAD.sub("-", label.strip()).strip("-")
    if not default:
        return label
    if not label or label == default:
        return default
    return label if label.startswith(f"{default}-") else f"{default}-{label}"


# Vue VLAN d'un port : (mode, pvid, vlans taggés)
PortView = tuple[str, "int | None", list[int]]


class BaseDriver:
    name = "base"

    def __init__(self, plugin: "MikrotikPlugin"):
        self.p = plugin
        self.ros = plugin.ros

    # ------------------------------------------------------------ lecture
    def port_vlans(self) -> dict[str, PortView]:
        return {}

    def vlans(self) -> list[Vlan]:
        return []

    def macs(self) -> list[MacEntry]:
        return []

    def mac_auth_ports(self) -> set[str]:
        return set()

    def uplink_ports(self, view: dict[str, PortView], neighbors: list[Neighbor]) -> set[str]:
        trunks = {name for name, (mode, _pvid, _tagged) in view.items() if mode == "trunk"}
        infra = {n.interface for n in neighbors if looks_infra(n.board, n.platform)}
        return trunks | infra

    def interfaces(self, neighbors: list[Neighbor]) -> list[Interface]:
        rows = self.ros.print("/interface")
        eth_rows = safe(lambda: self.ros.print(ETH), [])
        eth_names = {r.get("name") for r in eth_rows}
        defaults = {r.get("name"): r.get("default-name") for r in eth_rows if r.get("default-name")}
        order = {n: i for i, n in enumerate(sorted(eth_names, key=natural_key))}

        running = [r["name"] for r in rows if r.get("name") in eth_names and ros_bool(r.get("running"))]
        monitor: dict[str, dict[str, Any]] = {}
        if running:
            for m in safe(lambda: self.ros.call(ETH, "monitor", numbers=",".join(running), once=True), []):
                monitor[m.get("name")] = m

        poe = {r.get("name"): r for r in safe(lambda: self.ros.print(POE), [])}
        poe_mon: dict[str, dict[str, Any]] = {}
        if poe:
            for m in safe(lambda: self.ros.call(POE, "monitor", numbers=",".join(poe), once=True), []):
                poe_mon[m.get("name")] = m

        view = self.port_vlans()
        uplinks = self.uplink_ports(view, neighbors)
        mac_auth = self.mac_auth_ports()

        out: list[Interface] = []
        for r in rows:
            name = r.get("name")
            if not name or ros_bool(r.get("dynamic")):
                continue
            physical = name in eth_names
            rtype = r.get("type", "")
            if not physical and rtype not in LOGICAL_TYPES:
                continue
            up = ros_bool(r.get("running"))
            mode, pvid, tagged = view.get(name, ("routed" if physical else "none", None, []))
            prow = poe.get(name)
            pmon = poe_mon.get(name, {})
            out.append(
                Interface(
                    name=name,
                    type=iface_type(name, rtype),
                    mac=(r.get("mac-address") or None),
                    position=order.get(name, 1000 + len(out)),
                    physical=physical,
                    admin_up=not ros_bool(r.get("disabled")),
                    oper_up=up,
                    speed_mbps=parse_rate(monitor.get(name, {}).get("rate")) if up else None,
                    mtu=to_int(r.get("actual-mtu") or r.get("mtu")),
                    comment=r.get("comment") or None,
                    default_name=defaults.get(name),
                    mode=mode,
                    pvid=pvid,
                    tagged_vlans=list(tagged),
                    is_uplink=name in uplinks,
                    mac_auth=name in mac_auth,
                    poe_supported=prow is not None,
                    poe_mode=prow.get("poe-out") if prow else None,
                    poe_status=pmon.get("poe-out-status"),
                    poe_power_w=parse_power(pmon.get("poe-out-power")),
                    rx_bytes=to_int(r.get("rx-byte")),
                    tx_bytes=to_int(r.get("tx-byte")),
                )
            )
        return out

    # ------------------------------------------------------- garde-fous
    def guard(self, iface: str, force: bool | None) -> None:
        if force:
            return
        if iface in self.uplink_ports(self.port_vlans(), self.p.neighbors()):
            raise GuardrailError(
                f"{iface} est un port montant / trunk : confirmation renforcée requise"
            )

    # ------------------------------------------------- opérations communes
    def op_set_admin(self, op: dict[str, Any]) -> list[Change]:
        iface = op["interface"]
        enabled = bool(op["enabled"])
        if not enabled:
            self.guard(iface, op.get("force"))
        row = next((r for r in self.ros.print(ETH) if r.get("name") == iface), None)
        if row is None:
            raise PluginError(f"Port physique introuvable : {iface}")
        disabled = ros_bool(row.get("disabled"))
        if disabled != enabled:
            return []
        return [
            Change(
                f"{'Activation' if enabled else 'Désactivation'} du port {iface}",
                ETH, "set", {"disabled": not enabled},
                target_id=row[".id"], before={"disabled": disabled},
            )
        ]

    def op_set_description(self, op: dict[str, Any]) -> list[Change]:
        """Nom du port : porté par le nom de l'interface (pas par le commentaire).

        Port Ethernet : « <nom d'usine>-<nom> » (ex. ether8-SW-MAIN), comme les ports nommés à la main ;
        vide : retour au nom d'usine. Un nom déjà préfixé par le nom d'usine est gardé tel quel.
        RouterOS reporte lui-même le nouveau nom dans sa configuration (bridge, VLAN, pare-feu…)."""
        iface, label = op["interface"], str(op.get("description") or "").strip()
        eth = next((r for r in self.ros.print(ETH) if r.get("name") == iface), None)
        path, row = ETH, eth
        if row is None:
            path, row = "/interface", next((r for r in self.ros.print("/interface") if r.get("name") == iface), None)
        if row is None:
            raise PluginError(f"Interface introuvable : {iface}")
        default = (eth or {}).get("default-name") or ""
        want = port_name(default, label)
        if not want:
            raise PluginError(f"{iface} : nom vide (interface sans nom d'usine)")
        if want == iface:
            return []
        if any(r.get("name") == want for r in self.ros.print("/interface")):
            raise PluginError(f"Nom déjà utilisé par une autre interface : {want}")
        return [Change(f"Port {default or iface} : renommé « {want} »", path, "set", {"name": want},
                       target_id=row[".id"], before={"name": iface})]

    def op_poe_set(self, op: dict[str, Any]) -> list[Change]:
        iface, mode = op["interface"], op.get("mode")
        if not mode:
            return []  # priorité / puissance max : non gérées sur MikroTik
        if mode not in POE_MODES:
            raise PluginError(f"Mode PoE invalide : {mode}")
        row = next((r for r in self.ros.print(POE) if r.get("name") == iface), None)
        if row is None:
            raise PluginError(f"PoE non disponible sur {iface}")
        if row.get("poe-out") == mode:
            return []
        return [
            Change(
                f"PoE {iface} : {row.get('poe-out')} → {mode}",
                POE, "set", {"poe-out": mode},
                target_id=row[".id"], before={"poe-out": row.get("poe-out") or "auto-on"},
            )
        ]

    def op_poe_cycle(self, op: dict[str, Any]) -> list[Change]:
        iface = op["interface"]
        duration = int(op.get("duration", 5))
        return [
            Change(
                f"Redémarrage de l'appareil alimenté sur {iface} (coupure PoE {duration} s)",
                POE, "call", {"numbers": iface, "duration": f"{duration}s"}, command="power-cycle",
            )
        ]

    def op_set_access(self, op: dict[str, Any]) -> list[Change]:
        raise PluginError(f"Pilote {self.name} : VLAN non géré")

    def op_set_trunk(self, op: dict[str, Any]) -> list[Change]:
        raise PluginError(f"Pilote {self.name} : VLAN non géré")

    def op_vlan_propagate(self, op: dict[str, Any]) -> list[Change]:
        raise PluginError(f"Pilote {self.name} : VLAN non géré")

    def op_macvlan_set(self, op: dict[str, Any]) -> list[Change]:
        raise PluginError(f"Pilote {self.name} : VLAN par MAC non géré nativement (utiliser RADIUS)")

    def op_macvlan_remove(self, op: dict[str, Any]) -> list[Change]:
        return self.op_macvlan_set(op)

    def op_macvlan_sync(self, op: dict[str, Any]) -> list[Change]:
        return []  # sans objet hors CRS1xx (le RADIUS attribue le VLAN)

    def op_set_mac_auth(self, op: dict[str, Any]) -> list[Change]:
        raise PluginError(f"Pilote {self.name} : authentification MAC non disponible")
