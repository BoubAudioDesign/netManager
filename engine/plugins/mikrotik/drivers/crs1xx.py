"""Pilote « puce switch » des CRS1xx / CRS2xx (ex. CRS118-8P-4S-IN sous RouterOS 6).

Sur ces modèles, les VLAN ne passent pas par le bridge VLAN filtering mais par :
  - /interface ethernet switch vlan                     (appartenance)
  - /interface ethernet switch egress-vlan-tag          (sorties taggées)
  - /interface ethernet switch ingress-vlan-translation (VLAN d'accès des trames non taggées)
  - /interface ethernet switch mac-based-vlan           (VLAN selon l'adresse MAC)
"""
from __future__ import annotations

from typing import Any

from netmanager_engine.sdk import Change, MacEntry, Vlan

from ..util import format_vids, join_list, ros_bool, safe, split_list, to_int
from .base import BaseDriver, PortView
from .bridge import BridgeDriver

SV = "/interface/ethernet/switch/vlan"
EG = "/interface/ethernet/switch/egress-vlan-tag"
IT = "/interface/ethernet/switch/ingress-vlan-translation"
SP = "/interface/ethernet/switch/port"
MBV = "/interface/ethernet/switch/mac-based-vlan"
FDB = "/interface/ethernet/switch/unicast-fdb"
CPU_PORT = "switch1-cpu"


class VidTable:
    """Table switch à une ligne par VLAN (vlan-id + liste de ports)."""

    def __init__(self, rows: list[dict[str, Any]], path: str, field: str):
        self.path, self.field = path, field
        self.rows: dict[int, dict[str, Any]] = {}
        self.members: dict[int, set[str]] = {}
        for r in rows:
            vid = to_int(r.get("vlan-id"))
            if vid is None:
                continue
            self.rows[vid] = r
            self.members[vid] = set(split_list(r.get(field)))

    def set(self, vid: int, port: str, member: bool) -> None:
        s = self.members.setdefault(vid, set())
        (s.add if member else s.discard)(port)

    def ports(self) -> set[str]:
        out: set[str] = set()
        for m in self.members.values():
            out |= m
        return out

    def diff(self, label: str) -> list[Change]:
        changes = []
        for vid in sorted(self.members):
            members = self.members[vid]
            row = self.rows.get(vid)
            if row is None:
                if members:
                    changes.append(Change(f"{label} VLAN {vid} : création [{join_list(members)}]",
                                          self.path, "add", {"vlan-id": vid, self.field: join_list(members)}))
            elif set(split_list(row.get(self.field))) != members:
                changes.append(Change(f"{label} VLAN {vid} : [{join_list(members) or '—'}]",
                                      self.path, "set", {self.field: join_list(members)},
                                      target_id=row[".id"], before={self.field: join_list(split_list(row.get(self.field)))}))
        return changes


class Crs1xxDriver(BaseDriver):
    name = "crs1xx"

    def _rows(self, path: str) -> list[dict[str, Any]]:
        return safe(lambda: self.ros.print(path), [])

    # ------------------------------------------------------------ lecture
    def port_vlans(self) -> dict[str, PortView]:
        tagged: dict[str, set[int]] = {}
        for r in self._rows(EG):
            vid = to_int(r.get("vlan-id"))
            for p in split_list(r.get("tagged-ports")):
                if vid is not None:
                    tagged.setdefault(p, set()).add(vid)
        access: dict[str, int] = {}
        for r in self._rows(IT):
            if to_int(r.get("customer-vid")) == 0:
                for p in split_list(r.get("ports")):
                    nv = to_int(r.get("new-customer-vid"))
                    if nv:
                        access[p] = nv
        view: dict[str, PortView] = {}
        for r in self._rows(SP):
            name = r.get("name")
            if not name or name.startswith("switch"):
                continue
            t = sorted(tagged.get(name, set()))
            pvid = access.get(name) or to_int(r.get("default-vlan-id")) or 1
            view[name] = ("trunk" if t else "access", pvid, t)
        return view

    def vlans(self) -> list[Vlan]:
        eg = {to_int(r.get("vlan-id")): set(split_list(r.get("tagged-ports"))) for r in self._rows(EG)}
        out = []
        for r in self._rows(SV):
            vid = to_int(r.get("vlan-id"))
            if vid is None:
                continue
            ports = set(split_list(r.get("ports")))
            t = eg.get(vid, set())
            out.append(Vlan(vid=vid, name=r.get("comment") or None,
                            tagged=sorted(t & ports), untagged=sorted(ports - t)))
        return sorted(out, key=lambda v: v.vid)

    def macs(self) -> list[MacEntry]:
        out = []
        for r in self._rows(FDB):
            mac = str(r.get("mac-address") or "").upper()
            port = r.get("port")
            if mac and port and not str(port).startswith("switch"):
                out.append(MacEntry(mac=mac, interface=port, vlan=to_int(r.get("vlan-id"))))
        return out or BridgeDriver(self.p).macs()

    # ------------------------------------------------------------ écriture
    def _ingress_changes(self, iface: str, vid: int | None) -> list[Change]:
        rows = self.ros.print(IT)
        changes: list[Change] = []
        ok = False
        for r in rows:
            if to_int(r.get("customer-vid")) != 0:
                continue
            ports = split_list(r.get("ports"))
            if iface not in ports:
                continue
            if vid is not None and to_int(r.get("new-customer-vid")) == vid:
                ok = True
                continue
            remaining = [p for p in ports if p != iface]
            if remaining:
                changes.append(Change(f"{iface} retiré de la traduction → VLAN {r.get('new-customer-vid')}",
                                      IT, "set", {"ports": join_list(remaining)},
                                      target_id=r[".id"], before={"ports": join_list(ports)}))
            else:
                changes.append(Change(f"Suppression traduction {iface} → VLAN {r.get('new-customer-vid')}",
                                      IT, "remove", {}, target_id=r[".id"], before=dict(r)))
        if vid is not None and not ok:
            target = next((r for r in rows if to_int(r.get("customer-vid")) == 0
                           and to_int(r.get("new-customer-vid")) == vid
                           and iface not in split_list(r.get("ports"))), None)
            if target:
                ports = split_list(target.get("ports"))
                changes.append(Change(f"{iface} : trames non taggées → VLAN {vid}", IT, "set",
                                      {"ports": join_list(ports + [iface])},
                                      target_id=target[".id"], before={"ports": join_list(ports)}))
            else:
                changes.append(Change(f"{iface} : trames non taggées → VLAN {vid}", IT, "add",
                                      {"ports": iface, "customer-vid": 0, "new-customer-vid": vid}))
        return changes

    def _port_header(self, iface: str, header: str) -> list[Change]:
        row = next((r for r in self.ros.print(SP) if r.get("name") == iface), None)
        if row is None or row.get("vlan-header") == header:
            return []
        return [Change(f"{iface} : vlan-header={header}", SP, "set", {"vlan-header": header},
                       target_id=row[".id"], before={"vlan-header": row.get("vlan-header") or "leave-as-is"})]

    def op_set_access(self, op: dict[str, Any]) -> list[Change]:
        iface, vid = op["interface"], int(op["vlan"])
        self.guard(iface, op.get("force"))
        eg = VidTable(self.ros.print(EG), EG, "tagged-ports")
        sv = VidTable(self.ros.print(SV), SV, "ports")
        for v in list(eg.members):
            eg.set(v, iface, False)
        for v in list(sv.members):
            sv.set(v, iface, v == vid)
        sv.set(vid, iface, True)
        return (eg.diff("Sortie taggée") + sv.diff("Membres") + self._ingress_changes(iface, vid)
                + self._port_header(iface, "always-strip"))

    def op_set_trunk(self, op: dict[str, Any]) -> list[Change]:
        iface = op["interface"]
        vids = {int(v) for v in op.get("vlans", [])}
        native = to_int(op.get("native"))
        self.guard(iface, op.get("force"))
        eg = VidTable(self.ros.print(EG), EG, "tagged-ports")
        sv = VidTable(self.ros.print(SV), SV, "ports")
        members = vids | ({native} if native else set())
        for v in set(eg.members) | vids:
            eg.set(v, iface, v in vids)
        for v in set(sv.members) | members:
            sv.set(v, iface, v in members)
        return (eg.diff("Sortie taggée") + sv.diff("Membres") + self._ingress_changes(iface, native)
                + self._port_header(iface, "leave-as-is"))

    def op_vlan_propagate(self, op: dict[str, Any]) -> list[Change]:
        eg = VidTable(self.ros.print(EG), EG, "tagged-ports")
        sv = VidTable(self.ros.print(SV), SV, "ports")
        trunks = set(op["ports"]) if op.get("ports") is not None else eg.ports() - {CPU_PORT}
        if op.get("include_cpu"):
            trunks.add(CPU_PORT)
        for item in op.get("vlans", []):
            vid = int(item["vid"] if isinstance(item, dict) else item)
            sv.members.setdefault(vid, set())
            for t in trunks:
                eg.set(vid, t, True)
                sv.set(vid, t, True)
        return eg.diff("Sortie taggée") + sv.diff("Membres")

    def op_macvlan_set(self, op: dict[str, Any]) -> list[Change]:
        mac = str(op["mac"]).upper()
        vid = int(op["vlan"])
        changes: list[Change] = []
        row = next((r for r in self.ros.print(MBV)
                    if str(r.get("src-mac-address", "")).upper() == mac), None)
        if row is None:
            changes.append(Change(f"VLAN par MAC : {mac} → VLAN {vid}", MBV, "add",
                                  {"src-mac-address": mac, "new-customer-vid": vid}))
        elif to_int(row.get("new-customer-vid")) != vid:
            changes.append(Change(f"VLAN par MAC : {mac} → VLAN {vid}", MBV, "set",
                                  {"new-customer-vid": vid}, target_id=row[".id"],
                                  before={"new-customer-vid": row.get("new-customer-vid")}))
        view = self.port_vlans()
        ports = op.get("interfaces") or [n for n, (mode, _p, _t) in view.items() if mode == "access"]
        for r in self.ros.print(SP):
            if r.get("name") in ports and not ros_bool(r.get("allow-fdb-based-vlan-translate")):
                changes.append(Change(f"{r['name']} : traduction VLAN par MAC autorisée", SP, "set",
                                      {"allow-fdb-based-vlan-translate": True}, target_id=r[".id"],
                                      before={"allow-fdb-based-vlan-translate": False}))
        return changes

    def mac_auth_ports(self) -> set[str]:
        return {r.get("name") for r in self._rows(SP) if ros_bool(r.get("allow-fdb-based-vlan-translate"))}

    def op_set_mac_auth(self, op: dict[str, Any]) -> list[Change]:
        """Pas de client RADIUS sur les ports en RouterOS 6 : émulation par la table MAC-based VLAN
        (les devices autorisés sont placés dans leur VLAN, les autres restent dans le VLAN du port)."""
        iface, enabled = op["interface"], bool(op["enabled"])
        row = next((r for r in self.ros.print(SP) if r.get("name") == iface), None)
        if row is None:
            raise PluginError(f"Port introuvable : {iface}")
        changes: list[Change] = []
        if enabled:
            self.guard(iface, op.get("force"))
            changes += self.op_macvlan_sync({"entries": op.get("endpoints", [])})
        if ros_bool(row.get("allow-fdb-based-vlan-translate")) != enabled:
            changes.append(Change(f"{iface} : VLAN par adresse MAC {'activé' if enabled else 'désactivé'}", SP, "set",
                                  {"allow-fdb-based-vlan-translate": enabled}, target_id=row[".id"],
                                  before={"allow-fdb-based-vlan-translate": not enabled}))
        return changes

    def op_macvlan_sync(self, op: dict[str, Any]) -> list[Change]:
        """Aligne la table MAC-based VLAN sur les devices autorisés (entrées « netManager » uniquement)."""
        wanted = {str(e["mac"]).upper(): int(e["vlan"]) for e in op.get("entries", []) if e.get("vlan")}
        rows = self.ros.print(MBV)
        changes: list[Change] = []
        seen: set[str] = set()
        for r in rows:
            mac = str(r.get("src-mac-address", "")).upper()
            ours = r.get("comment") == "netManager"
            if mac in wanted:
                seen.add(mac)
                if to_int(r.get("new-customer-vid")) != wanted[mac]:
                    changes.append(Change(f"VLAN par MAC : {mac} → VLAN {wanted[mac]}", MBV, "set",
                                          {"new-customer-vid": wanted[mac]}, target_id=r[".id"],
                                          before={"new-customer-vid": r.get("new-customer-vid")}))
            elif ours:
                changes.append(Change(f"VLAN par MAC : suppression {mac}", MBV, "remove", {},
                                      target_id=r[".id"], before=dict(r)))
        for mac, vid in sorted(wanted.items()):
            if mac not in seen:
                changes.append(Change(f"VLAN par MAC : {mac} → VLAN {vid}", MBV, "add",
                                      {"src-mac-address": mac, "new-customer-vid": vid, "comment": "netManager"}))
        return changes

    def op_macvlan_remove(self, op: dict[str, Any]) -> list[Change]:
        mac = str(op["mac"]).upper()
        return [Change(f"VLAN par MAC : suppression {mac}", MBV, "remove", {}, target_id=r[".id"], before=dict(r))
                for r in self.ros.print(MBV) if str(r.get("src-mac-address", "")).upper() == mac]


__all__ = ["Crs1xxDriver", "VidTable", "format_vids"]
