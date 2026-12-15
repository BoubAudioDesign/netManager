"""Adresses IP et routes d'un MikroTik (RouterOS 6 / 7).

Lecture : image gardée dans les faits de l'équipement (`facts.ip`, page Routeur).
Écriture : le routeur reste maître (comme la couche 3 des VLAN) ; netManager n'en garde pas d'état voulu et applique
des modifications ponctuelles, prévisualisées :
- `ip.address.set` {id, match, address, interface, comment, enabled, force} : ajout (sans id) ou modification ;
- `ip.address.remove` {id, match, force} ;
- `route.set` {id, match, dst, gateway, distance, table, comment, enabled, force, manager} : route statique ;
- `route.remove` {id, match, force, manager} ;
- `dhcp.lease.set` {id, match, mac, address, server, comment, enabled} : bail statique ajouté, modifié, ou bail
  dynamique réservé (`make-static`, puis adresse et commentaire) ;
- `dhcp.lease.remove` {id, match} : bail statique seulement (`match` = adresse MAC).
`id` est l'identifiant RouterOS lu à la collecte et `match` l'adresse (ou la destination) lue alors : si l'élément a
changé depuis, il est retrouvé par `match`, sinon l'opération est refusée (relire le routeur).

Garde-fous (confirmation renforcée, `force`) : adresse par laquelle netManager joint le routeur, route par défaut,
route qui détournerait l'accès au serveur netManager (`manager`). Adresses et routes dynamiques jamais modifiées.
"""
from __future__ import annotations

import ipaddress
import re
from typing import TYPE_CHECKING, Any

from netmanager_engine.sdk import Change, GuardrailError, PluginError

from .util import natural_key, ros_bool, safe, to_int

if TYPE_CHECKING:
    from .plugin import MikrotikPlugin

IA = "/ip/address"
ROUTE = "/ip/route"
DHCP_CLIENT = "/ip/dhcp-client"
DHCP_SERVER = "/ip/dhcp-server"
LEASE = "/ip/dhcp-server/lease"
MAX_LEASES = 2000
MAC_RE = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")

MAX_ROUTES = 1000  # au-delà (table BGP complète…), la liste est tronquée et le total indiqué

# origine d'une route d'après ses drapeaux (RouterOS 6 et 7 les donnent comme booléens dans l'API)
ROUTE_SOURCES = ("connect", "dhcp", "vpn", "bgp", "ospf", "rip", "modem", "copy")

# propriétés modifiables, gardées pour annuler une suppression (le reste est en lecture seule)
ADDRESS_KEYS = ("address", "interface", "comment", "disabled")
LEASE_KEYS = ("address", "mac-address", "client-id", "server", "comment", "disabled", "lease-time", "address-lists",
              "block-access", "rate-limit", "use-src-mac", "allow-dual-stack-queue", "insert-queue-before")
ROUTE_KEYS = ("dst-address", "gateway", "distance", "routing-table", "routing-mark", "pref-src", "scope",
              "target-scope", "check-gateway", "comment", "disabled", "blackhole", "type", "vrf-interface")
NAME_RE = re.compile(r"^[\w.@+\-]{1,64}$")


def _text(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def route_source(row: dict[str, Any]) -> str:
    """connect, dhcp, vpn, bgp, ospf, rip, modem, copy, static ou dynamic."""
    for flag in ROUTE_SOURCES:
        if ros_bool(row.get(flag)):
            return "connected" if flag == "connect" else flag
    if ros_bool(row.get("static")) or not ros_bool(row.get("dynamic")):
        return "static"
    return "dynamic"


def route_interface(row: dict[str, Any]) -> str | None:
    """Interface de sortie : « 10.0.0.1%ether1 » (immediate-gw ROS 7), « … reachable via ether1 » (ROS 6), ou la
    passerelle elle-même quand c'est un nom d'interface (route connectée)."""
    imm = _text(row.get("immediate-gw"))
    if imm and "%" in imm:
        return imm.split("%", 1)[1]
    status = _text(row.get("gateway-status")) or ""
    if " via " in status:
        return status.rsplit(" via ", 1)[1].split()[0]
    if imm and not imm[0].isdigit():
        return imm
    gw = _text(row.get("gateway"))
    if gw and "%" in gw:
        return gw.split("%", 1)[1]
    return gw if gw and not gw[0].isdigit() else None


class Routing:
    def __init__(self, plugin: MikrotikPlugin):
        self.ros = plugin.ros

    def addresses(self) -> list[dict[str, Any]]:
        """Toutes les adresses IPv4 du routeur, statiques et dynamiques (client DHCP, PPP…)."""
        dhcp_ifaces = {r.get("interface") for r in safe(lambda: self.ros.print(DHCP_CLIENT), [])}
        out = []
        for r in self.ros.print(IA):
            if not r.get("address"):
                continue
            dynamic = ros_bool(r.get("dynamic"))
            iface = _text(r.get("actual-interface")) or _text(r.get("interface"))
            out.append({
                "id": r.get(".id"), "address": r["address"], "network": _text(r.get("network")),
                "interface": _text(r.get("interface")), "actual_interface": iface,
                "comment": _text(r.get("comment")), "disabled": ros_bool(r.get("disabled")),
                "invalid": ros_bool(r.get("invalid")), "dynamic": dynamic,
                "source": ("dhcp" if iface in dhcp_ifaces or r.get("interface") in dhcp_ifaces else "dynamic")
                if dynamic else "static",
            })
        out.sort(key=lambda a: (natural_key(a["interface"] or ""), a["address"]))
        return out

    def routes(self) -> dict[str, Any]:
        """Routes IPv4 de toutes les tables : {items, total, truncated}."""
        rows = self.ros.print(ROUTE)
        items = []
        for r in rows[:MAX_ROUTES]:
            dst = _text(r.get("dst-address"))
            if not dst:
                continue
            items.append({
                "id": r.get(".id"), "dst": dst, "gateway": _text(r.get("gateway")),
                "interface": route_interface(r), "distance": to_int(r.get("distance")),
                "table": _text(r.get("routing-table")) or _text(r.get("routing-mark")) or "main",
                "pref_src": _text(r.get("pref-src")), "comment": _text(r.get("comment")),
                "scope": to_int(r.get("scope")), "target_scope": to_int(r.get("target-scope")),
                "active": ros_bool(r.get("active")), "disabled": ros_bool(r.get("disabled")),
                "blackhole": ros_bool(r.get("blackhole")) or (_text(r.get("type")) in ("blackhole", "unreachable", "prohibit")),
                "dynamic": ros_bool(r.get("dynamic")), "source": route_source(r),
            })
        return {"items": items, "total": len(rows), "truncated": len(rows) > MAX_ROUTES}

    def dhcp_servers(self) -> list[dict[str, Any]]:
        """Serveurs DHCP avec le réseau de leur interface (adresse statique du routeur sur cette interface)."""
        nets: dict[str, list[str]] = {}
        for a in safe(lambda: self.ros.print(IA), []):
            if a.get("address") and not ros_bool(a.get("disabled")):
                try:
                    nets.setdefault(str(a.get("interface")), []).append(str(ipaddress.ip_interface(a["address"])))
                except ValueError:
                    continue
        return [{"name": s.get("name"), "interface": s.get("interface"), "pool": _text(s.get("address-pool")),
                 "disabled": ros_bool(s.get("disabled")), "addresses": nets.get(str(s.get("interface")), [])}
                for s in self.ros.print(DHCP_SERVER) if s.get("name")]

    def leases(self) -> dict[str, Any]:
        """Baux DHCP (statiques et dynamiques) : {items, total, truncated}."""
        rows = self.ros.print(LEASE)
        items = []
        for r in rows[:MAX_LEASES]:
            mac = _text(r.get("mac-address") or r.get("active-mac-address"))
            items.append({
                "id": r.get(".id"), "address": _text(r.get("address")), "active_address": _text(r.get("active-address")),
                "mac": mac.upper() if mac else None, "server": _text(r.get("server")),
                "host": _text(r.get("host-name")), "comment": _text(r.get("comment")),
                "dynamic": ros_bool(r.get("dynamic")), "disabled": ros_bool(r.get("disabled")),
                "blocked": ros_bool(r.get("block-access")), "status": _text(r.get("status")),
                "last_seen": _text(r.get("last-seen")), "expires_after": _text(r.get("expires-after")),
            })
        return {"items": items, "total": len(rows), "truncated": len(rows) > MAX_LEASES}

    def state(self) -> dict[str, Any]:
        out: dict[str, Any] = {"addresses": self.addresses(), "routes": self.routes()}
        servers = safe(self.dhcp_servers, None)
        if servers is not None:  # paquet dhcp absent : pas de section DHCP
            out["dhcp_servers"] = servers
            out["leases"] = safe(self.leases, {"items": [], "total": 0, "truncated": False})
        return out


# ---------------------------------------------------------------------------- écriture
def _norm(v: Any) -> str:
    s = "" if v is None else str(v)
    return {"true": "yes", "false": "no"}.get(s.lower(), s)


def _writable(row: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: row[k] for k in keys if row.get(k) not in (None, "")}


def _comment(value: Any) -> str:
    text = str(value or "").strip()
    if len(text) > 120 or any(c in text for c in "\r\n"):
        raise PluginError("Commentaire trop long ou sur plusieurs lignes (120 caractères au plus)")
    return text


def _host(text: Any) -> ipaddress.IPv4Address | None:
    try:
        return ipaddress.ip_address(str(text).strip())
    except ValueError:
        return None


class RoutingWriter:
    def __init__(self, plugin: MikrotikPlugin):
        self.p = plugin
        self.ros = plugin.ros

    # ------------------------------------------------------------ commun
    def _find(self, rows: list[dict[str, Any]], op: dict[str, Any], key: str, what: str) -> dict[str, Any]:
        """Élément visé : par son identifiant s'il désigne toujours la même adresse / destination, sinon par celle-ci."""
        match = str(op.get("match") or "").strip()
        row = next((r for r in rows if r.get(".id") == op.get("id")), None)
        if row and (not match or row.get(key) == match):
            return row
        same = [r for r in rows if match and r.get(key) == match and not ros_bool(r.get("dynamic"))]
        if len(same) == 1:
            return same[0]
        raise PluginError(f"{what} {match or op.get('id')} introuvable ou ambiguë sur le routeur : relire le routeur")

    def _interfaces(self) -> set[str]:
        return {str(r.get("name")) for r in self.ros.print("/interface") if r.get("name")}

    def _mgmt(self) -> ipaddress.IPv4Address | None:
        return _host(getattr(self.p.conn, "host", None))

    # ------------------------------------------------------------ adresses
    def op_address_set(self, op: dict[str, Any]) -> list[Change]:
        rows = self.ros.print(IA)
        existing = self._find(rows, op, "address", "Adresse") if op.get("id") or op.get("match") else None
        try:
            itf = ipaddress.ip_interface(str(op.get("address") or "").strip())
        except ValueError:
            raise PluginError(f"Adresse invalide : {op.get('address')} (ex. 192.168.10.1/24)") from None
        if itf.version != 4:
            raise PluginError("Seules les adresses IPv4 sont prises en charge")
        net = itf.network
        if net.prefixlen < 31 and itf.ip in (net.network_address, net.broadcast_address):
            raise PluginError(f"{itf} est l'adresse du réseau ou de diffusion : choisir une adresse d'hôte")
        iface = str(op.get("interface") or "").strip()
        if iface not in self._interfaces():
            raise PluginError(f"Interface inconnue sur le routeur : {iface or '(vide)'}")
        for r in rows:
            if r is existing or not r.get("address"):
                continue
            try:
                other = ipaddress.ip_interface(r["address"])
            except ValueError:
                continue
            if other.ip == itf.ip:
                raise PluginError(f"L'adresse {itf.ip} existe déjà sur {r.get('interface')}")
            if other.network.overlaps(net) and r.get("interface") != iface and not ros_bool(r.get("disabled")):
                raise PluginError(f"Le réseau {net} chevauche {other.network} ({r.get('interface')})")
        want = {"address": str(itf), "interface": iface, "comment": _comment(op.get("comment")),
                "disabled": "no" if op.get("enabled", True) else "yes"}
        if existing is None:
            return [Change(f"Adresse {itf} sur {iface} : ajout", IA, "add",
                           {k: v for k, v in want.items() if v != "" or k != "comment"})]
        if ros_bool(existing.get("dynamic")):
            raise PluginError(f"L'adresse {existing.get('address')} est dynamique (client DHCP, PPP…) : non modifiable")
        diff = {k: v for k, v in want.items() if _norm(existing.get(k, "no" if k == "disabled" else "")) != _norm(v)}
        if not diff:
            return []
        if set(diff) - {"comment"}:
            self._guard_mgmt(existing, op, "modifier")
        before = {k: existing.get(k, "no" if k == "disabled" else "") for k in diff}
        return [Change(f"Adresse {existing.get('address')} ({existing.get('interface')}) : modification", IA, "set", diff,
                       target_id=existing[".id"], before=before)]

    def op_address_remove(self, op: dict[str, Any]) -> list[Change]:
        existing = self._find(self.ros.print(IA), op, "address", "Adresse")
        if ros_bool(existing.get("dynamic")):
            raise PluginError(f"L'adresse {existing.get('address')} est dynamique (client DHCP, PPP…) : non modifiable")
        self._guard_mgmt(existing, op, "supprimer")
        return [Change(f"Adresse {existing.get('address')} ({existing.get('interface')}) : suppression", IA, "remove",
                       target_id=existing[".id"], before=_writable(existing, ADDRESS_KEYS))]

    def _guard_mgmt(self, row: dict[str, Any], op: dict[str, Any], verb: str) -> None:
        mgmt = self._mgmt()
        if not op.get("force") and mgmt and _host(str(row.get("address", "")).split("/")[0]) == mgmt:
            raise GuardrailError(f"{row.get('address')} est l'adresse par laquelle netManager joint le routeur : "
                                 f"la {verb} peut couper l'accès au routeur. Confirmation renforcée requise")

    # ------------------------------------------------------------ routes
    def _table_key(self) -> str:
        return "routing-table" if self.p.version_tuple()[0] >= 7 else "routing-mark"

    def op_route_set(self, op: dict[str, Any]) -> list[Change]:
        rows = self.ros.print(ROUTE)
        existing = self._find(rows, op, "dst-address", "Route") if op.get("id") or op.get("match") else None
        if existing is not None and route_source(existing) != "static":
            raise PluginError(f"La route {existing.get('dst-address')} n'est pas statique ({route_source(existing)}) : non modifiable")
        try:
            net = ipaddress.ip_network(str(op.get("dst") or "").strip(), strict=False)
        except ValueError:
            raise PluginError(f"Destination invalide : {op.get('dst')} (ex. 10.20.0.0/16)") from None
        if net.version != 4:
            raise PluginError("Seules les routes IPv4 sont prises en charge")
        gateway = str(op.get("gateway") or "").strip()
        gw_ip, _sep, gw_if = gateway.partition("%")
        if not gateway:
            raise PluginError("Passerelle manquante (adresse IP ou interface)")
        if _host(gw_ip) is None and (gw_if or gateway not in self._interfaces()):
            raise PluginError(f"Passerelle invalide : {gateway} (adresse IP ou nom d'interface du routeur)")
        if gw_if and gw_if not in self._interfaces():
            raise PluginError(f"Interface inconnue sur le routeur : {gw_if}")
        distance = to_int(op.get("distance")) or 1
        if not 1 <= distance <= 255:
            raise PluginError("Distance entre 1 et 255")
        table = str(op.get("table") or "main").strip() or "main"
        if not NAME_RE.match(table):
            raise PluginError(f"Nom de table invalide : {table}")
        tkey = self._table_key()
        want: dict[str, Any] = {"dst-address": str(net), "gateway": gateway, "distance": str(distance),
                                "comment": _comment(op.get("comment")), "disabled": "no" if op.get("enabled", True) else "yes"}
        if tkey == "routing-table":
            want[tkey] = table
        else:  # RouterOS 6 : table principale = pas de routing-mark
            want[tkey] = "" if table == "main" else table
        for r in rows:
            if r is existing or route_source(r) != "static":
                continue
            if r.get("dst-address") == want["dst-address"] and r.get("gateway") == gateway \
                    and (r.get(tkey) or ("main" if tkey == "routing-table" else "")) == want[tkey]:
                raise PluginError(f"La route {net} via {gateway} existe déjà")
        self._guard_route(net, want["disabled"] == "no", op, existing)
        title = f"Route {net} via {gateway}" + (f" (distance {distance})" if distance != 1 else "")
        if existing is None:
            return [Change(f"{title} : ajout", ROUTE, "add", {k: v for k, v in want.items() if v != ""})]
        defaults = {"disabled": "no", "routing-table": "main", "distance": "1"}
        diff = {k: v for k, v in want.items() if _norm(existing.get(k, defaults.get(k, ""))) != _norm(v)}
        if not diff:
            return []
        before = {k: existing.get(k, defaults.get(k, "")) for k in diff}
        return [Change(f"Route {existing.get('dst-address')} via {existing.get('gateway')} : modification", ROUTE, "set",
                       diff, target_id=existing[".id"], before=before)]

    def op_route_remove(self, op: dict[str, Any]) -> list[Change]:
        existing = self._find(self.ros.print(ROUTE), op, "dst-address", "Route")
        if route_source(existing) != "static":
            raise PluginError(f"La route {existing.get('dst-address')} n'est pas statique : non modifiable")
        try:
            net = ipaddress.ip_network(str(existing.get("dst-address")), strict=False)
        except ValueError:
            net = None
        if net is not None and net.prefixlen == 0 and not op.get("force"):
            raise GuardrailError("Supprimer une route par défaut peut couper l'accès à Internet : confirmation renforcée requise")
        return [Change(f"Route {existing.get('dst-address')} via {existing.get('gateway')} : suppression", ROUTE, "remove",
                       target_id=existing[".id"], before=_writable(existing, ROUTE_KEYS))]

    def _guard_route(self, net: ipaddress.IPv4Network, enabled: bool, op: dict[str, Any], existing: dict[str, Any] | None) -> None:
        if op.get("force"):
            return
        old_default = existing is not None and str(existing.get("dst-address")) == "0.0.0.0/0"
        if net.prefixlen == 0 or old_default:
            raise GuardrailError("Route par défaut (accès à Internet) : confirmation renforcée requise")
        manager = _host(op.get("manager"))
        if enabled and manager and manager in net:
            raise GuardrailError(f"La route {net} couvre le serveur netManager ({manager}) : elle peut couper l'accès "
                                 "de netManager aux équipements. Confirmation renforcée requise")

    # ------------------------------------------------------------ baux DHCP
    def _servers(self) -> dict[str, list[ipaddress.IPv4Interface]]:
        """Serveur DHCP → adresses du routeur sur son interface."""
        out: dict[str, list[ipaddress.IPv4Interface]] = {}
        for s in Routing(self.p).dhcp_servers():
            out[str(s["name"])] = [ipaddress.ip_interface(a) for a in s["addresses"]]
        return out

    def op_lease_set(self, op: dict[str, Any]) -> list[Change]:
        rows = self.ros.print(LEASE)
        existing = self._find_lease(rows, op) if op.get("id") or op.get("match") else None
        mac = str(op.get("mac") or "").strip().upper().replace("-", ":")
        if not MAC_RE.match(mac):
            raise PluginError(f"Adresse MAC invalide : {op.get('mac')} (ex. AA:BB:CC:DD:EE:01)")
        ip = _host(op.get("address"))
        if ip is None or ip.version != 4:
            raise PluginError(f"Adresse IP invalide : {op.get('address')}")
        servers = self._servers()
        server = str(op.get("server") or "").strip()
        if not server:  # serveur déduit de l'adresse : celui dont le réseau la contient
            found = [n for n, nets in servers.items() if any(ip in i.network for i in nets)]
            if len(found) != 1:
                raise PluginError(f"Serveur DHCP à préciser : {ip} " + ("n'est dans le réseau d'aucun serveur" if not found
                                                                         else f"correspond à {', '.join(found)}"))
            server = found[0]
        if server not in servers:
            raise PluginError(f"Serveur DHCP inconnu sur le routeur : {server}")
        nets = servers[server]
        if nets and not any(ip in i.network for i in nets):
            raise PluginError(f"{ip} n'est pas dans le réseau du serveur {server} ({', '.join(str(i.network) for i in nets)})")
        for i in nets:
            if ip == i.ip:
                raise PluginError(f"{ip} est l'adresse du routeur sur ce réseau")
            if i.network.prefixlen < 31 and ip in (i.network.network_address, i.network.broadcast_address):
                raise PluginError(f"{ip} est l'adresse du réseau ou de diffusion")
        for r in rows:
            if r is existing or r.get("server") not in (server, "all"):
                continue
            other_mac = str(r.get("mac-address") or r.get("active-mac-address") or "").upper()
            if not ros_bool(r.get("dynamic")) and other_mac == mac:
                raise PluginError(f"{mac} a déjà un bail statique sur {server} ({r.get('address')}) : le modifier")
            taken = r.get("address") == str(ip) or r.get("active-address") == str(ip)
            if taken and other_mac != mac and (not ros_bool(r.get("dynamic")) or r.get("status") == "bound"):
                raise PluginError(f"{ip} est déjà attribuée à {other_mac or 'un autre appareil'} sur {server}")
        if existing is None:  # bail dynamique de cet appareil sur ce serveur : réservé plutôt que doublé
            existing = next((r for r in rows if ros_bool(r.get("dynamic")) and r.get("server") == server
                             and str(r.get("mac-address") or r.get("active-mac-address") or "").upper() == mac), None)
        want = {"address": str(ip), "mac-address": mac, "server": server, "comment": _comment(op.get("comment")),
                "disabled": "no" if op.get("enabled", True) else "yes"}
        if existing is None:
            return [Change(f"Bail statique {ip} pour {mac} ({server}) : ajout", LEASE, "add",
                           {k: v for k, v in want.items() if v != "" or k != "comment"})]
        changes: list[Change] = []
        if ros_bool(existing.get("dynamic")):
            # réservation d'un bail dynamique : RouterOS le rend statique en gardant client-id et identifiant
            changes.append(Change(f"Bail de {mac} ({existing.get('address')}) : réservé (statique)", LEASE, "call",
                                  {"numbers": existing[".id"]}, command="make-static"))
            cur = {"address": existing.get("address"), "mac-address": str(existing.get("mac-address") or "").upper(),
                   "server": existing.get("server"), "comment": existing.get("comment") or "", "disabled": "no"}
        else:
            cur = {k: (str(existing.get(k) or "").upper() if k == "mac-address" else existing.get(k, "no" if k == "disabled" else ""))
                   for k in want}
        diff = {k: v for k, v in want.items() if _norm(cur.get(k)) != _norm(v)}
        if diff:
            changes.append(Change(f"Bail statique de {mac} : {', '.join(diff)} modifié(s)", LEASE, "set", diff,
                                  target_id=existing[".id"], before={k: cur.get(k) or "" for k in diff}))
        return changes

    def op_lease_remove(self, op: dict[str, Any]) -> list[Change]:
        existing = self._find_lease(self.ros.print(LEASE), op)
        if ros_bool(existing.get("dynamic")):
            raise PluginError("Bail dynamique : rien à supprimer (il expire de lui-même)")
        return [Change(f"Bail statique {existing.get('address')} de {str(existing.get('mac-address') or '').upper()} : suppression",
                       LEASE, "remove", target_id=existing[".id"], before=_writable(existing, LEASE_KEYS))]

    def _find_lease(self, rows: list[dict[str, Any]], op: dict[str, Any]) -> dict[str, Any]:
        """Bail visé : par son identifiant s'il a toujours la même MAC (`match`), sinon par la MAC (et le serveur)."""
        match = str(op.get("match") or "").strip().upper()
        mac_of = lambda r: str(r.get("mac-address") or r.get("active-mac-address") or "").upper()  # noqa: E731
        row = next((r for r in rows if r.get(".id") == op.get("id")), None)
        if row and (not match or mac_of(row) == match):
            return row
        same = [r for r in rows if match and mac_of(r) == match and (not op.get("server") or r.get("server") == op.get("server"))]
        if len(same) == 1:
            return same[0]
        raise PluginError(f"Bail {match or op.get('id')} introuvable ou ambigu sur le routeur : relire le routeur")
