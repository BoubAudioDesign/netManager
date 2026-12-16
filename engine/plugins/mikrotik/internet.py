"""Liaisons Internet d'un MikroTik (RouterOS) : liste d'interfaces WAN et détection automatique.

Une liaison Internet est une interface membre de la liste WAN du routeur (celle qu'utilisent le masquage NAT
« out-interface-list=WAN » et les règles d'usine « drop all from WAN not DSTNATed », « drop all not coming from LAN ») :
- **manuelle** : membre statique, ajouté par l'administrateur ;
- **automatique** : membre dynamique, ajouté par la détection Internet de RouterOS (`/interface detect-internet`,
  RouterOS 6.44 et plus), qui classe chaque interface examinée en `lan`, `wan` ou `internet`.

Lecture : image gardée dans les faits de l'équipement (`facts.internet`, page Routeur et face avant des ports).
Écriture : le routeur reste maître (comme les adresses et les routes, décision 0012), opérations ponctuelles :
- `internet.detect.set` {enabled, detect_list, force} : commutateur de la détection (`detect-interface-list`) ;
- `internet.link.set` {interface, enabled, force} : membre statique de la liste WAN ajouté ou retiré.

Garde-fous (confirmation renforcée, `force`) :
- détection sur toutes les interfaces : une interface interne classée `wan` entre dans la liste WAN et ses clients
  perdent l'accès à Internet (cas rencontré le 15/12/2026 après une mise à jour de RouterOS) ;
- interface interne (serveur DHCP) ou interface d'accès de netManager ajoutée à la liste WAN ;
- retrait de l'interface de la route par défaut (le masquage NAT ne s'appliquerait plus).
"""
from __future__ import annotations

import ipaddress
from typing import TYPE_CHECKING, Any

from netmanager_engine.sdk import Change, GuardrailError, PluginError

from .util import natural_key, ros_bool, safe

if TYPE_CHECKING:
    from .plugin import MikrotikPlugin

DETECT = "/interface/detect-internet"
DETECT_STATE = "/interface/detect-internet/state"
IF_LIST = "/interface/list"
IF_MEMBER = "/interface/list/member"
DEFAULT_LIST = "WAN"
# listes « tout » : la détection y examine aussi les interfaces internes (VLAN, ponts, tunnels)
BROAD_LISTS = ("all", "dynamic", "static")
DETECT_KEYS = ("detect-interface-list", "wan-interface-list", "internet-interface-list", "lan-interface-list")


def _text(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def _list(value: Any) -> str | None:
    """Nom de liste utile : « none » (ou vide) = aucune."""
    text = _text(value)
    return None if not text or text == "none" else text


class Internet:
    def __init__(self, plugin: MikrotikPlugin):
        self.p = plugin
        self.ros = plugin.ros

    def detect(self) -> dict[str, Any] | None:
        """Réglage de la détection ; None si RouterOS ne la propose pas (antérieur à 6.44)."""
        rows = safe(lambda: self.ros.print(DETECT), None)
        if not rows:
            return None
        r = rows[0]
        return {"enabled": _list(r.get("detect-interface-list")) is not None,
                "detect_list": _text(r.get("detect-interface-list")) or "none",
                "wan_list": _text(r.get("wan-interface-list")) or "none",
                "internet_list": _text(r.get("internet-interface-list")) or "none",
                "lan_list": _text(r.get("lan-interface-list")) or "none"}

    def link_lists(self, detect: dict[str, Any] | None) -> list[str]:
        """Listes qui portent les liaisons Internet : celles de la détection, sinon « WAN »."""
        lists = [x for x in ((detect or {}).get("wan_list"), (detect or {}).get("internet_list")) if _list(x)]
        return list(dict.fromkeys(lists)) or [DEFAULT_LIST]

    def state(self) -> dict[str, Any]:
        detect = self.detect()
        lists = self.link_lists(detect)
        links: dict[str, dict[str, Any]] = {}
        for m in self.ros.print(IF_MEMBER):
            iface, lst = _text(m.get("interface")), _text(m.get("list"))
            if not iface or lst not in lists or ros_bool(m.get("disabled")):
                continue
            link = links.setdefault(iface, {"interface": iface, "manual": False, "auto": False, "lists": []})
            link["auto" if ros_bool(m.get("dynamic")) else "manual"] = True
            if lst not in link["lists"]:
                link["lists"].append(lst)
        states: dict[str, dict[str, Any]] = {}
        if detect is not None:
            for s in safe(lambda: self.ros.print(DETECT_STATE), []):
                if _text(s.get("name")):
                    states[str(s["name"])] = {"state": _text(s.get("state")), "since": _text(s.get("state-change-time")),
                                              "rtt": _text(s.get("cloud-rtt"))}
        items = []
        for link in sorted(links.values(), key=lambda x: natural_key(x["interface"])):
            st = states.get(link["interface"], {})
            items.append({**link, "mode": "manual" if link["manual"] else "auto", "state": st.get("state"), "rtt": st.get("rtt")})
        return {
            "supported": detect is not None, "detect": detect, "list": lists[0], "links": items, "states": states,
            "interface_lists": [n for n in (_text(r.get("name")) for r in safe(lambda: self.ros.print(IF_LIST), [])) if n],
        }


class InternetWriter:
    def __init__(self, plugin: MikrotikPlugin):
        self.p = plugin
        self.ros = plugin.ros
        self.reader = Internet(plugin)

    def _lists(self) -> set[str]:
        return {str(r.get("name")) for r in self.ros.print(IF_LIST) if r.get("name")}

    # ------------------------------------------------------------ détection automatique
    def op_detect_set(self, op: dict[str, Any]) -> list[Change]:
        rows = safe(lambda: self.ros.print(DETECT), None)
        if not rows:
            raise PluginError("Détection Internet non disponible sur ce routeur (RouterOS 6.44 ou plus requis)")
        cur = {k: _text(rows[0].get(k)) or "none" for k in DETECT_KEYS}
        lists = self._lists()
        changes: list[Change] = []
        want: dict[str, str] = {}
        if op.get("enabled"):
            detect_list = _text(op.get("detect_list")) or "all"
            if detect_list == "none" or detect_list not in lists | set(BROAD_LISTS):
                raise PluginError(f"Liste d'interfaces inconnue sur le routeur : {detect_list}")
            want["detect-interface-list"] = detect_list
            # interfaces classées wan / internet : ajoutées à la liste WAN (créée si besoin)
            for key in ("wan-interface-list", "internet-interface-list"):
                if not _list(cur[key]):
                    want[key] = DEFAULT_LIST
            if DEFAULT_LIST in want.values() and DEFAULT_LIST not in lists:
                changes.append(Change(f"Liste d'interfaces {DEFAULT_LIST} : création", IF_LIST, "add",
                                      {"name": DEFAULT_LIST, "comment": "Liaisons Internet"}))
            if detect_list in BROAD_LISTS and cur["detect-interface-list"] != detect_list and not op.get("force"):
                raise GuardrailError(
                    "La détection examinera toutes les interfaces : une interface interne (VLAN, pont, tunnel) classée "
                    "« wan » sera ajoutée à la liste WAN, et la règle « drop all from WAN not DSTNATed » coupera alors "
                    "l'accès à Internet de ses clients. Préférer une liste limitée aux interfaces externes. "
                    "Confirmation renforcée requise")
        else:
            want["detect-interface-list"] = "none"
        diff = {k: v for k, v in want.items() if cur.get(k) != v}
        if not diff:
            return changes
        title = (f"Détection Internet : activée (interfaces examinées : {want['detect-interface-list']})"
                 if op.get("enabled") else "Détection Internet : désactivée (les interfaces ajoutées automatiquement sortent de la liste WAN)")
        changes.append(Change(title, DETECT, "set", diff, before={k: cur[k] for k in diff}))
        return changes

    # ------------------------------------------------------------ liaison manuelle
    def op_link_set(self, op: dict[str, Any]) -> list[Change]:
        iface = _text(op.get("interface"))
        names = {str(r.get("name")) for r in self.ros.print("/interface") if r.get("name")}
        if not iface or iface not in names:
            raise PluginError(f"Interface inconnue sur le routeur : {iface or '(vide)'}")
        detect = self.reader.detect()
        lst = self.reader.link_lists(detect)[0]
        members = [m for m in self.ros.print(IF_MEMBER) if m.get("list") == lst and m.get("interface") == iface]
        static = [m for m in members if not ros_bool(m.get("dynamic")) and not ros_bool(m.get("disabled"))]
        if op.get("enabled"):
            if static:
                return []
            self._guard_add(iface, op)
            # membre statique désactivé : réactivé plutôt que doublé
            off = next((m for m in members if not ros_bool(m.get("dynamic")) and ros_bool(m.get("disabled"))), None)
            if off is not None:
                return [Change(f"Liaison Internet {iface} : réactivée (manuelle, liste {lst})", IF_MEMBER, "set",
                               {"disabled": "no"}, target_id=off[".id"], before={"disabled": "yes"})]
            changes: list[Change] = []
            if lst not in self._lists():
                changes.append(Change(f"Liste d'interfaces {lst} : création", IF_LIST, "add",
                                      {"name": lst, "comment": "Liaisons Internet"}))
            changes.append(Change(f"Liaison Internet {iface} : ajoutée (manuelle, liste {lst})", IF_MEMBER, "add",
                                  {"list": lst, "interface": iface, "comment": "Liaison Internet (netManager)"}))
            return changes
        if not static:
            if members:
                raise PluginError(f"{iface} a été ajoutée par la détection automatique : désactiver la détection ou "
                                  "limiter les interfaces qu'elle examine")
            return []
        if iface == self.p.wan_interface() and not op.get("force"):
            raise GuardrailError(f"La route par défaut sort par {iface} : hors de la liste {lst}, le masquage NAT et "
                                 "les règles de la liste ne s'y appliquent plus, l'accès à Internet peut être coupé. "
                                 "Confirmation renforcée requise")
        return [Change(f"Liaison Internet {iface} : retirée (liste {lst})", IF_MEMBER, "remove", target_id=m[".id"],
                       before={k: m[k] for k in ("list", "interface", "comment", "disabled") if m.get(k) not in (None, "")})
                for m in static]

    def _guard_add(self, iface: str, op: dict[str, Any]) -> None:
        if op.get("force"):
            return
        servers = [s.get("name") for s in safe(lambda: self.ros.print("/ip/dhcp-server"), [])
                   if s.get("interface") == iface and not ros_bool(s.get("disabled"))]
        if servers:
            raise GuardrailError(f"{iface} porte un réseau interne (serveur DHCP {', '.join(map(str, servers))}) : dans la "
                                 "liste WAN, les nouvelles connexions de ses clients sont bloquées par les règles d'usine. "
                                 "Confirmation renforcée requise")
        mgmt = _host(getattr(self.p.conn, "host", None))
        for a in safe(lambda: self.ros.print("/ip/address"), []):
            try:
                ip = ipaddress.ip_interface(str(a.get("address"))).ip
            except ValueError:
                continue
            if mgmt and ip == mgmt and iface in (a.get("interface"), a.get("actual-interface")):
                raise GuardrailError(f"netManager joint le routeur par {iface} : la règle « drop all not coming from LAN » "
                                     "peut alors en couper l'accès. Confirmation renforcée requise")


def _host(text: Any) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(str(text).strip())
    except ValueError:
        return None
