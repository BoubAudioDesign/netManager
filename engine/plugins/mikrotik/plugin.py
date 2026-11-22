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

from .capsman import Capsman
from .client import LibrouterosClient, RosClient
from .drivers import BaseDriver, BridgeDriver, Crs1xxDriver
from .util import guess_role, is_crs1xx, parse_uptime, ros_bool, safe, split_list, to_int

READONLY_KEYS = {".id", ".nextid", "dynamic", "invalid", "running", "current-tagged", "current-untagged",
                 "next-run", "run-count", "owner", "default"}


class MikrotikPlugin(DevicePlugin):
    name = "mikrotik"
    capabilities = frozenset({
        Capability.DISCOVERY, Capability.PORTS, Capability.VLANS, Capability.TRUNK,
        Capability.POE, Capability.MAC_VLAN, Capability.WIFI,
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
    def facts(self) -> DeviceFacts:
        if self._facts is not None:
            return self._facts
        res = (self.ros.print("/system/resource") or [{}])[0]
        identity = (safe(lambda: self.ros.print("/system/identity"), [{}]) or [{}])[0].get("name", "")
        rb = (safe(lambda: self.ros.print("/system/routerboard"), [{}]) or [{}])[0]
        version = str(res.get("version", ""))
        board = str(res.get("board-name") or rb.get("model") or "")
        driver = self.options.get("driver") or ("crs1xx" if is_crs1xx(board) else "bridge")
        self._facts = DeviceFacts(
            identity=identity,
            vendor="MikroTik",
            model=board,
            serial=rb.get("serial-number") or None,
            os_version=version,
            os_major=to_int(version.split(".")[0]) if version else None,
            uptime_seconds=parse_uptime(res.get("uptime")),
            cpu_load=to_int(res.get("cpu-load")),
            role=guess_role(board),
            driver=driver,
            extra={
                "architecture": res.get("architecture-name"),
                "firmware": rb.get("current-firmware"),
                "total_memory": to_int(res.get("total-memory")),
                "free_memory": to_int(res.get("free-memory")),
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
        return [ArpEntry(ip=r["address"], mac=str(r["mac-address"]).upper(), interface=r.get("interface"))
                for r in safe(lambda: self.ros.print("/ip/arp"), [])
                if r.get("address") and r.get("mac-address")]

    def leases(self) -> list[DhcpLease]:
        out = []
        for r in safe(lambda: self.ros.print("/ip/dhcp-server/lease"), []):
            ip = r.get("active-address") or r.get("address")
            mac = r.get("active-mac-address") or r.get("mac-address")
            if ip and mac:
                out.append(DhcpLease(ip=ip, mac=str(mac).upper(), hostname=r.get("host-name") or None,
                                     status=r.get("status")))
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
        capsman = Capsman(self)
        if capsman.enabled():
            state.capsman = True
            state.wifi_aps, state.wifi_clients, state.wifi_ssids = capsman.collect()
        return state

    # ---------------------------------------------------------------- écriture
    def _handlers(self) -> dict[str, Callable[[dict[str, Any]], list[Change]]]:
        d = self.driver()
        c = Capsman(self)
        return {
            "port.set_admin": d.op_set_admin,
            "port.set_access": d.op_set_access,
            "port.set_trunk": d.op_set_trunk,
            "poe.set": d.op_poe_set,
            "poe.cycle": d.op_poe_cycle,
            "vlan.propagate": d.op_vlan_propagate,
            "vlan.ensure": d.op_vlan_propagate,
            "macvlan.set": d.op_macvlan_set,
            "macvlan.remove": d.op_macvlan_remove,
            "wifi.ssid.upsert": c.op_ssid_upsert,
            "wifi.ssid.delete": c.op_ssid_delete,
            "wifi.ssid.expiry": c.op_ssid_expiry,
            "capsman.enable": c.op_manager_enable,
            "cap.enable": c.op_cap_enable,
        }

    def plan_op(self, op: dict[str, Any]) -> list[Change]:
        handler = self._handlers().get(op.get("op", ""))
        if handler is None:
            raise UnsupportedOperation(f"Opération non supportée par MikroTik : {op.get('op')}")
        return handler(op)

    def execute(self, change: Change) -> None:
        if change.action == "add":
            change.result_id = self.ros.add(change.path, **change.params)
        elif change.action == "set":
            self.ros.set(change.path, change.target_id, **change.params)
        elif change.action == "remove":
            self.ros.remove(change.path, change.target_id or "")
        elif change.action == "call":
            self.ros.call(change.path, change.command or "", **change.params)
        elif change.action == "wait":
            time.sleep(float(change.params.get("seconds", 1)))
        else:
            raise ValueError(f"Action inconnue : {change.action}")

    def revert(self, change: Change) -> None:
        if change.action == "add" and change.result_id:
            self.ros.remove(change.path, change.result_id)
        elif change.action == "set" and change.before:
            self.ros.set(change.path, change.target_id, **change.before)
        elif change.action == "remove" and change.before:
            self.ros.add(change.path, **{k: v for k, v in change.before.items() if k not in READONLY_KEYS})
