"""Couche 3 des VLAN sur un routeur MikroTik : interface VLAN, adresse passerelle, pool d'adresses, serveur DHCP et
réseau DHCP (passerelle, DNS, domaine, NTP). Le routeur est maître : netManager lit cet état et ne modifie que ce
qui diffère de la configuration demandée, sans jamais supprimer (un serveur DHCP non voulu est désactivé)."""
from __future__ import annotations

import ipaddress
import re
from typing import TYPE_CHECKING, Any

from netmanager_engine.sdk import Change, PluginError

from .util import ros_bool, safe, to_int

if TYPE_CHECKING:
    from .plugin import MikrotikPlugin

VI = "/interface/vlan"
IA = "/ip/address"
POOL = "/ip/pool"
DS = "/ip/dhcp-server"
DN = "/ip/dhcp-server/network"


def slug(name: str) -> str:
    """« VLAN Domotique » → « Domotique » (nom d'interface RouterOS lisible, sans espaces)."""
    base = re.sub(r"^vlan\s*\d*\s*[-_:]?\s*", "", name or "", flags=re.IGNORECASE).strip() or (name or "").strip()
    return re.sub(r"[^\w+.-]+", "-", base, flags=re.UNICODE).strip("-")[:24]


def interface_name(vid: int, name: str) -> str:
    """Convention du routeur : « vlan<vid>-<Nom> » (ex. vlan3-Audio, vlan100-Management)."""
    s = slug(name)
    return f"vlan{vid}-{s}" if s else f"vlan{vid}"


def split_csv(value: Any) -> list[str]:
    return [v.strip() for v in str(value or "").replace(";", ",").split(",") if v.strip()]


def parse_ranges(text: str, net: ipaddress.IPv4Network) -> list[tuple[ipaddress.IPv4Address, ipaddress.IPv4Address]]:
    out = []
    for part in split_csv(text):
        a, _, b = part.partition("-")
        try:
            start = ipaddress.ip_address(a.strip())
            end = ipaddress.ip_address(b.strip()) if b else start
        except ValueError as e:
            raise PluginError(f"Plage DHCP invalide : {part}") from e
        if start not in net or end not in net or end < start:
            raise PluginError(f"Plage DHCP {part} hors du réseau {net}")
        out.append((start, end))
    return out


class VlanL3:
    def __init__(self, plugin: MikrotikPlugin):
        self.ros = plugin.ros

    # ------------------------------------------------------------------ lecture
    def state(self) -> list[dict[str, Any]]:
        """Interfaces VLAN du routeur avec adresse, pool et serveur DHCP associés."""
        vlans = [r for r in safe(lambda: self.ros.print(VI), []) if not ros_bool(r.get("dynamic"))]
        if not vlans:
            return []
        addrs = [a for a in safe(lambda: self.ros.print(IA), []) if not ros_bool(a.get("dynamic"))]
        pools = {p.get("name"): p for p in safe(lambda: self.ros.print(POOL), [])}
        servers = safe(lambda: self.ros.print(DS), [])
        networks = safe(lambda: self.ros.print(DN), [])
        out = []
        for v in vlans:
            iface, vid = v.get("name"), to_int(v.get("vlan-id"))
            if not iface or not vid:
                continue
            addr = next((a for a in addrs if a.get("interface") == iface), None)
            entry: dict[str, Any] = {"vid": vid, "interface": iface, "bridge": v.get("interface"),
                                     "comment": v.get("comment"), "disabled": ros_bool(v.get("disabled")),
                                     "address": addr.get("address") if addr else None, "dhcp": None}
            srv = next((s for s in servers if s.get("interface") == iface), None)
            if srv:
                net = None
                if addr:
                    try:
                        net = str(ipaddress.ip_interface(addr["address"]).network)
                    except ValueError:
                        net = None
                nrow = next((n for n in networks if n.get("address") == net), None) if net else None
                pool = pools.get(srv.get("address-pool"))
                entry["dhcp"] = {
                    "server": srv.get("name"), "enabled": not ros_bool(srv.get("disabled")),
                    "lease_time": srv.get("lease-time"), "pool": srv.get("address-pool"),
                    "ranges": pool.get("ranges") if pool else None,
                    "gateway": nrow.get("gateway") if nrow else None,
                    "dns": nrow.get("dns-server") if nrow else None,
                    "domain": nrow.get("domain") if nrow else None,
                    "ntp": nrow.get("ntp-server") if nrow else None,
                }
            out.append(entry)
        return out

    # ------------------------------------------------------------------ écriture
    def op_l3(self, op: dict[str, Any]) -> list[Change]:
        """op : vid, name, bridge, address (« 192.168.8.1/24 »), dhcp {enabled, ranges, dns, domain, lease_time, ntp}."""
        vid, name = int(op["vid"]), str(op.get("name") or f"VLAN {op['vid']}")
        bridge = op.get("bridge")
        if not bridge:
            raise PluginError("Bridge du routeur inconnu")
        changes: list[Change] = []

        # 1. interface VLAN (existante : réutilisée telle quelle, seul le commentaire suit le nom du VLAN)
        vrows = [r for r in self.ros.print(VI) if not ros_bool(r.get("dynamic"))]
        same = [r for r in vrows if to_int(r.get("vlan-id")) == vid]
        # interface existante : sur le bridge visé, sinon la seule interface de ce VLAN (quel que soit son parent)
        vrow = next((r for r in same if r.get("interface") == bridge), None) or (same[0] if len(same) == 1 else None)
        if vrow:
            iface = vrow["name"]
            if (vrow.get("comment") or "") != name:
                changes.append(Change(f"Interface {iface} : commentaire « {name} »", VI, "set", {"comment": name},
                                      target_id=vrow.get(".id"), before={"comment": vrow.get("comment") or ""}))
            if ros_bool(vrow.get("disabled")):
                changes.append(Change(f"Interface {iface} : activée", VI, "set", {"disabled": "no"},
                                      target_id=vrow.get(".id"), before={"disabled": "yes"}))
        else:
            iface = interface_name(vid, name)
            if any(r.get("name") == iface for r in vrows):
                iface = f"{iface}-{bridge}"[:40]
            changes.append(Change(f"Création de l'interface {iface} (VLAN {vid} sur {bridge})", VI, "add",
                                  {"name": iface, "vlan-id": vid, "interface": bridge, "comment": name}))

        address = (op.get("address") or "").strip()
        if not address:
            return changes
        try:
            ipif = ipaddress.ip_interface(address)
        except ValueError as e:
            raise PluginError(f"Adresse passerelle invalide : {address}") from e
        if ipif.version != 4 or ipif.network.prefixlen > 30 or ipif.ip in (ipif.network.network_address, ipif.network.broadcast_address):
            raise PluginError(f"Adresse passerelle invalide : {address} (IPv4, /30 au plus, adresse d'hôte)")
        net = ipif.network

        # 2. adresse passerelle (refus si le réseau est déjà utilisé sur une autre interface)
        addrs = [a for a in self.ros.print(IA) if not ros_bool(a.get("dynamic"))]
        for a in addrs:
            try:
                other = ipaddress.ip_interface(a.get("address", "")).network
            except ValueError:
                continue
            if a.get("interface") != iface and other.overlaps(net):
                raise PluginError(f"Le réseau {net} chevauche {a.get('address')} déjà configuré sur {a.get('interface')}")
        mine = next((a for a in addrs if a.get("interface") == iface), None)
        if mine is None:
            changes.append(Change(f"Adresse {address} sur {iface}", IA, "add",
                                  {"address": address, "interface": iface, "comment": name}))
        elif mine.get("address") != address:
            changes.append(Change(f"Adresse de {iface} : {mine.get('address')} → {address}", IA, "set",
                                  {"address": address}, target_id=mine.get(".id"), before={"address": mine.get("address")}))

        # 3. DHCP
        dhcp = op.get("dhcp") or {}
        servers = self.ros.print(DS)
        srv = next((s for s in servers if s.get("interface") == iface), None)
        if not dhcp.get("enabled"):
            if srv and not ros_bool(srv.get("disabled")):
                changes.append(Change(f"Serveur DHCP {srv.get('name')} désactivé", DS, "set", {"disabled": "yes"},
                                      target_id=srv.get(".id"), before={"disabled": "no"}))
            return changes

        ranges = (dhcp.get("ranges") or "").replace(" ", "")
        if not ranges:
            raise PluginError("Plage d'adresses DHCP à renseigner")
        parsed = parse_ranges(ranges, net)
        if any(s <= ipif.ip <= e for s, e in parsed):
            raise PluginError(f"La passerelle {ipif.ip} est incluse dans la plage DHCP")
        dns = ",".join(split_csv(dhcp.get("dns")))
        for d in split_csv(dns):
            try:
                ipaddress.ip_address(d)
            except ValueError as e:
                raise PluginError(f"Serveur DNS invalide : {d}") from e
        ntp = ",".join(split_csv(dhcp.get("ntp")))
        lease = (dhcp.get("lease_time") or "1d").strip()
        if not re.fullmatch(r"(\d+[wdhms])+|\d{1,2}:\d{2}:\d{2}", lease):
            raise PluginError(f"Durée de bail invalide : {lease} (ex. 1d, 12h, 30m)")

        # pool : celui du serveur existant, sinon nm-vlan<vid>
        pools = {p.get("name"): p for p in self.ros.print(POOL)}
        pool_name = (srv.get("address-pool") if srv and srv.get("address-pool") in pools else None) or f"nm-vlan{vid}"
        pool = pools.get(pool_name)
        if pool is None:
            changes.append(Change(f"Pool {pool_name} : {ranges}", POOL, "add",
                                  {"name": pool_name, "ranges": ranges, "comment": name}))
        elif (pool.get("ranges") or "").replace(" ", "") != ranges:
            changes.append(Change(f"Pool {pool_name} : {pool.get('ranges')} → {ranges}", POOL, "set", {"ranges": ranges},
                                  target_id=pool.get(".id"), before={"ranges": pool.get("ranges")}))

        if srv is None:
            sname = f"dhcp-vlan{vid}"
            changes.append(Change(f"Serveur DHCP {sname} sur {iface}", DS, "add",
                                  {"name": sname, "interface": iface, "address-pool": pool_name, "lease-time": lease,
                                   "disabled": "no"}))
        else:
            want = {"address-pool": pool_name, "lease-time": lease, "disabled": "no"}
            cur = {"address-pool": srv.get("address-pool"), "lease-time": srv.get("lease-time"),
                   "disabled": "yes" if ros_bool(srv.get("disabled")) else "no"}
            diff = {k: v for k, v in want.items() if str(cur.get(k) or "") != v and not (k == "lease-time" and _same_lease(cur.get(k), v))}
            if diff:
                changes.append(Change(f"Serveur DHCP {srv.get('name')} : " + ", ".join(f"{k}={v}" for k, v in diff.items()),
                                      DS, "set", diff, target_id=srv.get(".id"), before={k: cur.get(k) or "" for k in diff}))

        nets = self.ros.print(DN)
        nrow = next((n for n in nets if n.get("address") == str(net)), None)
        want = {"gateway": str(ipif.ip), "dns-server": dns, "domain": (dhcp.get("domain") or "").strip(), "ntp-server": ntp}
        if nrow is None:
            changes.append(Change(f"Réseau DHCP {net} : passerelle {ipif.ip}" + (f", DNS {dns}" if dns else ""), DN, "add",
                                  {"address": str(net), **{k: v for k, v in want.items() if v}, "comment": name}))
        else:
            diff = {k: v for k, v in want.items() if (nrow.get(k) or "") != v}
            if diff:
                changes.append(Change(f"Réseau DHCP {net} : " + ", ".join(f"{k}={v or '—'}" for k, v in diff.items()), DN, "set",
                                      diff, target_id=nrow.get(".id"), before={k: nrow.get(k) or "" for k in diff}))
        return changes


def _same_lease(a: Any, b: str) -> bool:
    """« 1d » et « 1d00:00:00 » / « 24:00:00 » désignent la même durée."""
    def secs(v: Any) -> int | None:
        text = str(v or "").strip()
        if not text:
            return None
        total = 0
        m = re.fullmatch(r"((?:\d+[wdhms])*)(\d{1,2}:\d{2}:\d{2})?", text)
        if not m:
            return None
        for n, u in re.findall(r"(\d+)([wdhms])", m.group(1) or ""):
            total += int(n) * {"w": 604800, "d": 86400, "h": 3600, "m": 60, "s": 1}[u]
        if m.group(2):
            h, mi, s = map(int, m.group(2).split(":"))
            total += h * 3600 + mi * 60 + s
        return total
    return secs(a) is not None and secs(a) == secs(b)
