"""Pilote « bridge VLAN filtering » (RouterOS 6.41+ et 7 : RB4011, CRS3xx, cAP...)."""
from __future__ import annotations

from typing import Any

from netmanager_engine.sdk import Change, MacEntry, PluginError, Vlan

from ..util import format_vids, join_list, parse_vids, ros_bool, safe, split_list, to_int
from .base import BaseDriver, PortView

BP = "/interface/bridge/port"
BV = "/interface/bridge/vlan"
BR = "/interface/bridge"
DOT1X = "/interface/dot1x/server"
RADIUS = "/radius"
ACCESS_FRAMES = "admit-only-untagged-and-priority-tagged"
PORT_DEFAULTS = {"pvid": 1, "frame-types": "admit-all"}


class BridgeVlanTable:
    """Modèle en mémoire de /interface/bridge/vlan, raisonné VLAN par VLAN.

    Les modifications se font par VID ; :meth:`diff` regénère les commandes minimales,
    en scindant au besoin les entrées multi-VLAN (``vlan-ids=10,20,30``).
    """

    def __init__(self, rows: list[dict[str, Any]]):
        self.entries: list[dict[str, Any]] = []
        self.vids: dict[int, dict[str, Any]] = {}
        for r in rows:
            if ros_bool(r.get("dynamic")):
                continue
            vids = parse_vids(r.get("vlan-ids"))
            entry = {
                "id": r.get(".id"),
                "comment": r.get("comment"),
                "bridge": r.get("bridge"),
                "vids": vids,
                "tagged": set(split_list(r.get("tagged"))),
                "untagged": set(split_list(r.get("untagged"))),
            }
            self.entries.append(entry)
            for v in vids:
                self.vids[v] = {
                    "bridge": entry["bridge"],
                    "tagged": set(entry["tagged"]),
                    "untagged": set(entry["untagged"]),
                    "comment": r.get("comment") if len(vids) == 1 else None,
                }

    def ensure(self, vid: int, bridge: str | None, comment: str | None = None) -> dict[str, Any]:
        if vid not in self.vids:
            self.vids[vid] = {"bridge": bridge, "tagged": set(), "untagged": set(), "comment": comment}
        return self.vids[vid]

    def set_tagged(self, vid: int, iface: str, member: bool, bridge: str | None = None) -> None:
        st = self.ensure(vid, bridge)
        (st["tagged"].add if member else st["tagged"].discard)(iface)

    def tagged_ports(self) -> set[str]:
        out: set[str] = set()
        for st in self.vids.values():
            out |= st["tagged"]
        return out

    def diff(self) -> list[Change]:
        changes: list[Change] = []
        covered: set[int] = set()
        for e in self.entries:
            covered.update(e["vids"])
            groups: dict[tuple[frozenset, frozenset], list[int]] = {}
            for v in e["vids"]:
                st = self.vids[v]
                groups.setdefault((frozenset(st["tagged"]), frozenset(st["untagged"])), []).append(v)
            orig = (frozenset(e["tagged"]), frozenset(e["untagged"]))
            items = sorted(groups.items(), key=lambda kv: kv[0] != orig)
            if not items:
                continue
            (tagged, untagged), vids = items[0]
            params: dict[str, Any] = {}
            if sorted(vids) != e["vids"]:
                params["vlan-ids"] = format_vids(vids)
            if set(tagged) != e["tagged"]:
                params["tagged"] = join_list(tagged)
            if set(untagged) != e["untagged"]:
                params["untagged"] = join_list(untagged)
            if params:
                full_before = {
                    "vlan-ids": format_vids(e["vids"]),
                    "tagged": join_list(e["tagged"]),
                    "untagged": join_list(e["untagged"]),
                }
                changes.append(
                    Change(
                        f"VLAN {format_vids(vids)} : membres taggés [{join_list(tagged) or '—'}]",
                        BV, "set", params, target_id=e["id"],
                        before={k: full_before[k] for k in params},
                    )
                )
            for (tagged, untagged), vids in items[1:]:
                changes.append(self._add_change(e["bridge"], vids, tagged, untagged, None))
        for v in sorted(set(self.vids) - covered):
            st = self.vids[v]
            changes.append(self._add_change(st["bridge"], [v], st["tagged"], st["untagged"], st.get("comment")))
        return changes

    @staticmethod
    def _add_change(bridge: str | None, vids: list[int], tagged: Any, untagged: Any, comment: str | None) -> Change:
        if not bridge:
            raise PluginError("Aucun bridge disponible pour créer le VLAN")
        params: dict[str, Any] = {"bridge": bridge, "vlan-ids": format_vids(vids)}
        if tagged:
            params["tagged"] = join_list(tagged)
        if untagged:
            params["untagged"] = join_list(untagged)
        if comment:
            params["comment"] = comment
        return Change(f"Création VLAN {format_vids(vids)} sur {bridge}", BV, "add", params)


class BridgeDriver(BaseDriver):
    name = "bridge"

    # ------------------------------------------------------------ lecture
    def _bridges(self) -> list[dict[str, Any]]:
        return safe(lambda: self.ros.print(BR), [])

    def bridges_info(self) -> list[dict[str, Any]]:
        """Bridges de l'équipement (choix du bridge d'un VLAN quand il y en a plusieurs) ; le bridge par défaut en premier."""
        bridges = self._bridges()
        if not bridges:
            return []
        count: dict[str, int] = {}
        for r in safe(lambda: self.ros.print(BP), []):
            count[str(r.get("bridge"))] = count.get(str(r.get("bridge")), 0) + 1
        info = [{"name": b.get("name"), "vlan_filtering": ros_bool(b.get("vlan-filtering")), "ports": count.get(str(b.get("name")), 0)}
                for b in bridges if b.get("name")]
        main = self._main_bridge(bridges, count)
        return sorted(info, key=lambda b: b["name"] != main)

    def _main_bridge(self, bridges: list[dict[str, Any]] | None = None, count: dict[str, int] | None = None) -> str:
        """Bridge par défaut : parmi les bridges filtrant les VLAN (sinon tous), celui qui porte le plus de ports
        (un routeur peut avoir un petit bridge dédié, ex. audio, avant le bridge principal dans la liste)."""
        bridges = self._bridges() if bridges is None else bridges
        if not bridges:
            raise PluginError("Aucun bridge sur l'équipement")
        if count is None:
            count = {}
            for r in safe(lambda: self.ros.print(BP), []):
                count[str(r.get("bridge"))] = count.get(str(r.get("bridge")), 0) + 1
        pool = [b for b in bridges if ros_bool(b.get("vlan-filtering"))] or bridges
        return max(pool, key=lambda b: count.get(str(b.get("name")), 0))["name"]

    def bridge_for(self, ports: list[str] | None, bridge: str | None = None) -> str:
        """Bridge choisi (`bridge`, vérifié), sinon celui qui porte les ports donnés (un routeur peut avoir plusieurs
        bridges), sinon le bridge par défaut."""
        if bridge:
            if bridge not in {b.get("name") for b in self._bridges()}:
                raise PluginError(f"Bridge {bridge} absent de l'équipement")
            if ports:
                owner = {str(r.get("interface")): r.get("bridge") for r in safe(lambda: self.ros.print(BP), [])}
                other = [p for p in ports if owner.get(p) and owner[p] != bridge]
                if other:
                    raise PluginError(f"Ports hors du bridge {bridge} : {', '.join(other)}")
            return bridge
        if ports:
            owner = {str(r.get("interface")): r.get("bridge") for r in safe(lambda: self.ros.print(BP), [])}
            found = {owner[p] for p in ports if owner.get(p)}
            if len(found) > 1:
                raise PluginError(f"Ports répartis sur plusieurs bridges ({', '.join(sorted(found))}) : propagation à faire bridge par bridge")
            if found:
                return found.pop()
        return self._main_bridge()

    def port_vlans(self) -> dict[str, PortView]:
        ports = safe(lambda: self.ros.print(BP), [])
        if not ports:
            return {}
        tagged_by_port: dict[str, set[int]] = {}
        for r in safe(lambda: self.ros.print(BV), []):
            for vid in parse_vids(r.get("vlan-ids")):
                for t in split_list(r.get("tagged")):
                    tagged_by_port.setdefault(t, set()).add(vid)
        view: dict[str, PortView] = {}
        for p in ports:
            name = p.get("interface")
            if not name:
                continue
            tagged = sorted(tagged_by_port.get(name, set()))
            view[name] = ("trunk" if tagged else "access", to_int(p.get("pvid")) or 1, tagged)
        return view

    def vlans(self) -> list[Vlan]:
        """Un VLAN peut figurer dans plusieurs entrées du bridge : entrée statique (commentaire = nom donné par
        l'administrateur) et entrées dynamiques (« added by wifi », « added by pvid »…). Ports fusionnés ; nom
        pris sur l'entrée statique commentée, sinon sur l'interface VLAN du routeur, jamais sur une entrée dynamique."""
        out: dict[int, Vlan] = {}
        for r in safe(lambda: self.ros.print(BV), []):
            dynamic = ros_bool(r.get("dynamic")) or str(r.get("comment") or "").lower().startswith("added by")
            comment = None if dynamic else (str(r.get("comment") or "").strip() or None)
            for vid in parse_vids(r.get("vlan-ids")):
                v = out.setdefault(vid, Vlan(vid=vid))
                if comment and not v.name:
                    v.name = comment
                for attr, keys in (("tagged", ("current-tagged", "tagged")), ("untagged", ("current-untagged", "untagged"))):
                    ports = split_list(r.get(keys[0]) or r.get(keys[1]))
                    getattr(v, attr).extend(p for p in ports if p not in getattr(v, attr))
        for r in safe(lambda: self.ros.print("/interface/vlan"), []):
            vid = to_int(r.get("vlan-id"))
            if not vid:
                continue
            v = out.setdefault(vid, Vlan(vid=vid))
            if not v.name:
                v.name = str(r.get("comment") or "").strip() or r.get("name")
        return [out[k] for k in sorted(out)]

    def macs(self) -> list[MacEntry]:
        out = []
        for r in safe(lambda: self.ros.print("/interface/bridge/host"), []):
            if ros_bool(r.get("local")):
                continue
            mac = str(r.get("mac-address") or "").upper()
            iface = r.get("on-interface") or r.get("interface")
            if mac and iface:
                out.append(MacEntry(mac=mac, interface=iface, vlan=to_int(r.get("vid"))))
        return out

    def mac_auth_ports(self) -> set[str]:
        return {r.get("interface") for r in safe(lambda: self.ros.print(DOT1X), [])
                if "mac-auth" in split_list(r.get("auth-types")) and not ros_bool(r.get("disabled"))}

    # ------------------------------------------------------------ écriture
    def _radius_changes(self, server: str, secret: str) -> list[Change]:
        """Client RADIUS du routeur pour le service dot1x (créé ou mis à jour)."""
        row = next((r for r in self.ros.print(RADIUS) if str(r.get("address")) == server), None)
        if row is None:
            return [Change(f"Serveur RADIUS {server} (service dot1x)", RADIUS, "add",
                           {"address": server, "secret": secret, "service": "dot1x", "comment": "netManager"})]
        params: dict[str, Any] = {}
        services = split_list(row.get("service"))
        if "dot1x" not in services:
            params["service"] = ",".join(services + ["dot1x"])
        if row.get("secret") is not None and str(row.get("secret")) != secret:
            params["secret"] = secret
        if not params:
            return []
        return [Change(f"Serveur RADIUS {server} : mise à jour", RADIUS, "set", params, target_id=row[".id"],
                       before={k: row.get(k, "") for k in params})]

    def op_set_mac_auth(self, op: dict[str, Any]) -> list[Change]:
        """Authentification MAC par le serveur dot1x de RouterOS 7 (VLAN dynamique via RADIUS)."""
        from netmanager_engine.sdk.cli import radius_params

        iface, enabled = op["interface"], bool(op["enabled"])
        if self.p.version_tuple()[0] < 7:
            raise PluginError("Authentification MAC : RouterOS 7 requis (serveur dot1x)")
        self._port_row(iface)
        row = next((r for r in safe(lambda: self.ros.print(DOT1X), []) if r.get("interface") == iface), None)
        if not enabled:
            if row is None:
                return []
            return [Change(f"{iface} : authentification MAC désactivée", DOT1X, "remove", {},
                           target_id=row[".id"], before=dict(row))]
        self.guard(iface, op.get("force"))
        server, secret = radius_params(op)
        changes = self._radius_changes(server, secret)
        params = {"auth-types": "mac-auth", "mac-auth-mode": "mac-as-username-and-password"}
        if row is None:
            changes.append(Change(f"{iface} : authentification MAC (RADIUS {server})", DOT1X, "add",
                                  {"interface": iface, **params, "comment": "netManager"}))
        else:
            diff = {k: v for k, v in params.items() if str(row.get(k, "")) != v}
            if ros_bool(row.get("disabled")):
                diff["disabled"] = False
            if diff:
                changes.append(Change(f"{iface} : authentification MAC (RADIUS {server})", DOT1X, "set", diff,
                                      target_id=row[".id"], before={k: row.get(k, "") for k in diff}))
        return changes

    def _port_row(self, iface: str) -> dict[str, Any]:
        for p in self.ros.print(BP):
            if p.get("interface") == iface and not ros_bool(p.get("dynamic")):
                return p
        raise PluginError(f"{iface} n'est pas membre d'un bridge")

    def _table(self) -> BridgeVlanTable:
        return BridgeVlanTable(self.ros.print(BV))

    def _port_change(self, port: dict[str, Any], params: dict[str, Any], label: str) -> list[Change]:
        diff = {k: v for k, v in params.items() if str(port.get(k, PORT_DEFAULTS.get(k))) != str(v)}
        if not diff:
            return []
        return [
            Change(label, BP, "set", diff, target_id=port[".id"],
                   before={k: port.get(k, PORT_DEFAULTS.get(k)) for k in diff})
        ]

    def op_set_access(self, op: dict[str, Any]) -> list[Change]:
        iface, vid = op["interface"], int(op["vlan"])
        self.guard(iface, op.get("force"))
        port = self._port_row(iface)
        changes = self._port_change(
            port, {"pvid": vid, "frame-types": ACCESS_FRAMES}, f"{iface} : port d'accès VLAN {vid}"
        )
        table = self._table()
        for v in list(table.vids):
            table.set_tagged(v, iface, False)
            if v != vid:
                table.vids[v]["untagged"].discard(iface)
        return changes + table.diff()

    def op_set_trunk(self, op: dict[str, Any]) -> list[Change]:
        iface = op["interface"]
        vids = {int(v) for v in op.get("vlans", [])}
        native = to_int(op.get("native"))
        self.guard(iface, op.get("force"))
        port = self._port_row(iface)
        bridge = port.get("bridge")
        params: dict[str, Any] = (
            {"pvid": native, "frame-types": "admit-all"} if native else {"frame-types": "admit-only-vlan-tagged"}
        )
        changes = self._port_change(port, params, f"{iface} : trunk VLAN {format_vids(vids) or '—'}")
        table = self._table()
        for v in list(table.vids):
            if v not in vids:
                table.set_tagged(v, iface, False)
        for v in vids:
            table.set_tagged(v, iface, True, bridge)
            table.vids[v]["untagged"].discard(iface)
        return changes + table.diff()

    def op_vlan_propagate(self, op: dict[str, Any]) -> list[Change]:
        """Déclare les VLAN et les ajoute en taggé : sur les ports donnés (`ports`, propagation sélective le long
        de la topologie) ou, à défaut, sur tous les ports trunk existants. `rename` : aligne le nom (commentaire)
        d'un VLAN déjà déclaré. `include_cpu` : le bridge lui-même (interface VLAN routée sur l'équipement)."""
        bridge = self.bridge_for(op.get("ports"), op.get("bridge"))
        bridges = {b.get("name") for b in self._bridges()}
        table = self._table()
        if op.get("ports") is not None:
            members = {str(r.get("interface")) for r in safe(lambda: self.ros.print(BP), [])}
            unknown = [p for p in op["ports"] if p not in members]
            if unknown:
                raise PluginError(f"Ports absents du bridge {bridge} : {', '.join(unknown)}")
            trunks = set(op["ports"])
            if op.get("include_cpu"):
                trunks.add(bridge)
        else:
            trunks = table.tagged_ports()
            if not op.get("include_cpu"):
                trunks -= bridges
            elif bridge not in trunks:
                trunks.add(bridge)
        renames: list[Change] = []
        for item in op.get("vlans", []):
            vid = int(item["vid"] if isinstance(item, dict) else item)
            name = item.get("name") if isinstance(item, dict) else None
            existed = vid in table.vids
            table.ensure(vid, bridge, name)
            for t in trunks:
                if t not in table.vids[vid]["untagged"]:
                    table.set_tagged(vid, t, True, bridge)
            if existed and name and op.get("rename"):
                e = next((e for e in table.entries if e["vids"] == [vid]), None)
                if e and (e.get("comment") or "") != name:
                    renames.append(Change(f"VLAN {vid} : nom « {name} »", BV, "set", {"comment": name},
                                          target_id=e["id"], before={"comment": e.get("comment") or ""}))
        return table.diff() + renames
