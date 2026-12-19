"""Bande passante d'un MikroTik (RouterOS) : limites et priorités par files simples (décision 0013).

Lecture (`facts.qos`, à chaque collecte) : files simples et arbre de files du routeur (débits en cours compris),
règles fasttrack, et objets de netManager : files `nm-qos-<id>` (une par politique), file parente `nm-qos`
(capacité Internet) et file `nm-qos-reste` (trafic sans politique).

Écriture : le routeur reste maître (comme les adresses et les routes, décision 0012). Une politique de netManager
(client, groupe, VLAN ou interface) devient une file simple :
- `qos.policy.set` {id, label, targets, max_down, max_up, priority, enabled, wan, manager, force} ;
- `qos.policy.remove` {id} ;
- `qos.capacity.set` {down, up, wan, lan} : capacité Internet ; 0/0 la retire.

Débits en bit/s, 0 = sans limite. `max-limit` RouterOS : « montant/descendant » vu de la cible. La file ne vise
que le trafic Internet (`dst` = interface de la route par défaut) : un transfert entre VLAN n'est pas bridé.

Fasttrack : une connexion accélérée ne passe par aucune file. Les cibles sont donc marquées (marque de connexion
`nm-qos`, posée seulement sur une connexion sans marque : les marques existantes sont gardées), et la règle
fasttrack n'accélère plus que les connexions sans marque (`connection-mark=no-mark`).

Priorité (haute, normale, basse) : n'a d'effet que sous une file parente plafonnée à la capacité réelle de la
liaison Internet, en concurrence avec le reste du trafic. Avec une capacité définie, toutes les connexions
Internet sont donc marquées et le trafic sans politique passe par `nm-qos-reste` (priorité normale).
"""
from __future__ import annotations

import ipaddress
import re
from typing import TYPE_CHECKING, Any

from netmanager_engine.sdk import Change, GuardrailError, PluginError

from .util import ros_bool, safe

if TYPE_CHECKING:
    from .plugin import MikrotikPlugin

QUEUE = "/queue/simple"
TREE = "/queue/tree"
MANGLE = "/ip/firewall/mangle"
FILTER = "/ip/firewall/filter"
ADDR = "/ip/firewall/address-list"
ADDRESSES = "/ip/address"
IF_LIST = "/interface/list"
IF_MEMBER = "/interface/list/member"

LIST = "nm-qos"  # liste d'adresses et liste d'interfaces des cibles
MARK = "nm-qos"  # marque de connexion : hors fasttrack
PARENT = "nm-qos"  # file parente : capacité Internet
REST = "nm-qos-reste"  # trafic sans politique, sous la parente
POLICY_RE = re.compile(r"^nm-qos-(\d+)$")
PRIORITY = {"high": 1, "normal": 4, "low": 8}
PRIORITY_LABEL = {"high": "haute", "normal": "normale", "low": "basse"}
MIN_MANAGER_BPS = 1_000_000  # en deçà, le serveur netManager ne joindrait plus le routeur correctement
# règles de marquage des cibles (commentaire → condition)
MARK_RULES = {
    "nm#qos-mark src": {"src-address-list": LIST},
    "nm#qos-mark dst": {"dst-address-list": LIST},
    "nm#qos-mark in": {"in-interface-list": LIST},
    "nm#qos-mark out": {"out-interface-list": LIST},
}
WAN_RULES = {"nm#qos-wan out": "out-interface", "nm#qos-wan in": "in-interface"}
QUEUE_KEYS = ("name", "target", "dst", "parent", "max-limit", "priority", "comment", "disabled")
UNITS = {"": 1, "k": 1_000, "m": 1_000_000, "g": 1_000_000_000}


def _text(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def _num(value: Any) -> int:
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*([kmg]?)", str(value or "0").lower())
    return int(float(m.group(1)) * UNITS[m.group(2)]) if m else 0


def rate_pair(value: Any) -> tuple[int, int]:
    """« 1000000/600000000 » (montant/descendant, bit/s) → (montant, descendant)."""
    parts = str(value or "0/0").split("/")
    up = _num(parts[0])
    return up, (_num(parts[1]) if len(parts) > 1 else up)


def _priority(value: Any) -> int:
    try:
        return int(str(value or "8").split("/")[0])
    except ValueError:
        return 8


def targets_of(value: Any) -> list[str]:
    """Cibles d'une file : « 192.168.1.5/32,10.10.0.0/24 » → ["10.10.0.0/24", "192.168.1.5"] (/32 omis), triées."""
    out = []
    for t in str(value or "").split(","):
        t = t.strip()
        if t:
            out.append(t[:-3] if t.endswith("/32") else t)
    return sorted(set(out))


def _net(t: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network | None:
    try:
        return ipaddress.ip_network(t, strict=False)
    except ValueError:
        return None


def _within(targets: list[str], nets: list[str]) -> bool:
    parents = [n for n in (_net(x) for x in nets) if n]
    for t in targets:
        n = _net(t)
        if n is None or not any(n.version == p.version and n.subnet_of(p) for p in parents):
            return False
    return True


def _rate(bps: int) -> str:
    if not bps:
        return "sans limite"
    return f"{bps / 1_000_000:g} Mbit/s" if bps >= 1_000_000 else f"{bps / 1000:g} kbit/s"


def _parent_of(row: dict[str, Any]) -> str | None:
    p = _text(row.get("parent"))
    return None if p in (None, "none") else p


class Qos:
    """Lecture : image des files du routeur (`facts.qos`)."""

    def __init__(self, plugin: MikrotikPlugin):
        self.p = plugin
        self.ros = plugin.ros

    def state(self) -> dict[str, Any] | None:
        rows = safe(lambda: self.ros.print(QUEUE), None)
        if rows is None:  # paquet absent ou lecture refusée : pas de section
            return None
        rows = self._with_rates(QUEUE, rows)
        simple = [self._simple(r) for r in rows]
        tree = [{
            "name": r.get("name"), "parent": _parent_of(r), "packet_mark": _text(r.get("packet-mark")),
            "max_limit": _num(r.get("max-limit")), "limit_at": _num(r.get("limit-at")),
            "priority": _priority(r.get("priority")), "rate": _num(r.get("rate")),
            "disabled": ros_bool(r.get("disabled")), "invalid": ros_bool(r.get("invalid")), "comment": _text(r.get("comment")),
        } for r in self._with_rates(TREE, safe(lambda: self.ros.print(TREE), []))]
        fast = [r for r in safe(lambda: self.ros.print(FILTER), [])
                if r.get("action") == "fasttrack-connection" and not ros_bool(r.get("disabled"))]
        policies = {m.group(1): q for q in simple if (m := POLICY_RE.match(q["name"] or ""))}
        return {
            "simple": simple, "tree": tree, "policies": policies,
            "parent": next((q for q in simple if q["name"] == PARENT), None),
            "fasttrack": {"rules": len(fast), "excludes_marked": all(_text(r.get("connection-mark")) for r in fast)},
        }

    def _with_rates(self, path: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Débit en cours : le simple `print` ne le donne pas, seul `print stats` le renvoie (lecture à part, facultative)."""
        stats = {r.get(".id"): r for r in safe(lambda: self.ros.call(path, "print", stats=True), []) if r.get(".id")}
        return [{**r, "rate": stats.get(r.get(".id"), {}).get("rate", r.get("rate"))} for r in rows]

    @staticmethod
    def _simple(r: dict[str, Any]) -> dict[str, Any]:
        up, down = rate_pair(r.get("max-limit"))
        rup, rdown = rate_pair(r.get("rate"))
        return {
            "name": r.get("name"), "targets": targets_of(r.get("target")), "dst": _text(r.get("dst")),
            "parent": _parent_of(r), "max_up": up, "max_down": down, "priority": _priority(r.get("priority")),
            "rate_up": rup, "rate_down": rdown, "disabled": ros_bool(r.get("disabled")),
            "dynamic": ros_bool(r.get("dynamic")), "comment": _text(r.get("comment")),
        }


class QosWriter:
    """Écriture : politiques de netManager rendues en files simples (opérations `qos.*`)."""

    def __init__(self, plugin: MikrotikPlugin):
        self.p = plugin
        self.ros = plugin.ros

    # ------------------------------------------------------------ aides
    def _queues(self) -> list[dict[str, Any]]:
        return self.ros.print(QUEUE)

    @staticmethod
    def _find(rows: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
        return next((r for r in rows if r.get("name") == name), None)

    @staticmethod
    def _raw(row: dict[str, Any], key: str) -> str:
        if key == "disabled":
            return "yes" if ros_bool(row.get("disabled")) else "no"
        if key == "parent":
            return _parent_of(row) or "none"
        return str(row.get(key) or "")

    def _wan(self, op: dict[str, Any]) -> str | None:
        return _text(op.get("wan")) or self.p.wan_interface()

    def _lan(self, op: dict[str, Any], wan: str | None) -> list[str]:
        """Réseaux locaux : adresses du routeur hors liaisons Internet (liste WAN et interface de la route par défaut)."""
        if op.get("lan"):
            return sorted({str(x) for x in op["lan"]})
        wan_ifaces = {str(r.get("interface")) for r in safe(lambda: self.ros.print(IF_MEMBER), [])
                      if r.get("list") == "WAN" and not ros_bool(r.get("disabled"))}
        if wan:
            wan_ifaces.add(wan)
        nets = set()
        for a in safe(lambda: self.ros.print(ADDRESSES), []):
            if ros_bool(a.get("disabled")) or str(a.get("interface")) in wan_ifaces:
                continue
            try:
                nets.add(str(ipaddress.ip_interface(str(a.get("address"))).network))
            except ValueError:
                continue
        return sorted(nets)

    def _fasttrack(self) -> list[Change]:
        """Fasttrack limité aux connexions sans marque : sinon les connexions des cibles ne passent par aucune file."""
        return [Change("Fasttrack : connexions marquées (files de bande passante) exclues de l'accélération", FILTER, "set",
                       {"connection-mark": "no-mark"}, target_id=r[".id"], before={"connection-mark": ""})
                for r in self.ros.print(FILTER)
                if r.get("action") == "fasttrack-connection" and not ros_bool(r.get("disabled"))
                and not _text(r.get("connection-mark"))]

    def _marks(self) -> list[Change]:
        """Liste d'interfaces `nm-qos` et règles de marquage des cibles (connexions encore sans marque)."""
        out = []
        if not any(r.get("name") == LIST for r in safe(lambda: self.ros.print(IF_LIST), [])):
            out.append(Change(f"Liste d'interfaces {LIST} (cibles de type interface)", IF_LIST, "add",
                              {"name": LIST, "comment": "netManager : bande passante"}))
        have = {str(r.get("comment") or "") for r in self.ros.print(MANGLE)}
        for tag, cond in MARK_RULES.items():
            if tag not in have:
                out.append(Change(f"Marquage des connexions des cibles ({tag.split()[-1]}), hors fasttrack", MANGLE, "add",
                                  {"chain": "forward", "action": "mark-connection", "connection-mark": "no-mark", **cond,
                                   "new-connection-mark": MARK, "passthrough": "yes", "comment": tag}))
        return out

    def _members(self, tag: str, targets: list[str]) -> list[Change]:
        """Entrées de la politique dans la liste d'adresses et la liste d'interfaces `nm-qos` (commentaire `tag`)."""
        out: list[Change] = []
        addrs = [t for t in targets if _net(t)]
        ifaces = [t for t in targets if not _net(t)]
        for path, key, wanted in ((ADDR, "address", addrs), (IF_MEMBER, "interface", ifaces)):
            have = {}
            for r in safe(lambda p=path: self.ros.print(p), []):
                if r.get("list") == LIST and str(r.get("comment") or "") == tag:
                    value = targets_of(r.get(key))[0] if key == "address" and r.get(key) else str(r.get(key) or "")
                    have[value] = r
            for value in wanted:
                if value not in have:
                    out.append(Change(f"{value} ajouté à la liste {LIST}", path, "add", {"list": LIST, key: value, "comment": tag}))
            for value, r in have.items():
                if value not in wanted:
                    out.append(Change(f"{value} retiré de la liste {LIST}", path, "remove", target_id=r[".id"],
                                      before={"list": LIST, key: r.get(key), "comment": tag}))
        return out

    def _unmark(self) -> list[Change]:
        """Plus aucune file netManager : règles de marquage et liste d'interfaces retirées (le fasttrack reste limité)."""
        out = []
        for r in self.ros.print(MANGLE):
            if str(r.get("comment") or "") in MARK_RULES:
                out.append(Change(f"Règle de marquage {r.get('comment')} retirée", MANGLE, "remove", target_id=r[".id"],
                                  before={k: v for k, v in r.items() if k not in (".id", "bytes", "packets", "dynamic", "invalid")}))
        for r in safe(lambda: self.ros.print(IF_LIST), []):
            if r.get("name") == LIST:
                out.append(Change(f"Liste d'interfaces {LIST} retirée", IF_LIST, "remove", target_id=r[".id"],
                                  before={"name": LIST, "comment": r.get("comment") or ""}))
        return out

    def _queue_change(self, rows: list[dict[str, Any]], params: dict[str, str], desc: str,
                      place_before: str | None = None) -> list[Change]:
        """File ajoutée ou alignée (seules les propriétés différentes sont envoyées)."""
        cur = self._find(rows, params["name"])
        if cur is None:
            add = {k: v for k, v in params.items() if not (k == "parent" and v == "none") and not (k == "dst" and not v)}
            if place_before:
                add["place-before"] = place_before
            return [Change(desc, QUEUE, "add", add)]
        diff: dict[str, str] = {}
        if targets_of(cur.get("target")) != targets_of(params["target"]):
            diff["target"] = params["target"]
        if "max-limit" in params and rate_pair(cur.get("max-limit")) != rate_pair(params["max-limit"]):
            diff["max-limit"] = params["max-limit"]
        if "priority" in params and _priority(cur.get("priority")) != _priority(params["priority"]):
            diff["priority"] = params["priority"]
        for key in ("comment", "dst"):
            if key in params and (_text(cur.get(key)) or "") != (params[key] or ""):
                diff[key] = params[key] or ""
        if "parent" in params and (_parent_of(cur) or "none") != params["parent"]:
            diff["parent"] = params["parent"]
        if "disabled" in params and self._raw(cur, "disabled") != params["disabled"]:
            diff["disabled"] = params["disabled"]
        if not diff:
            return []
        return [Change(desc, QUEUE, "set", diff, target_id=cur[".id"], before={k: self._raw(cur, k) for k in diff})]

    # ------------------------------------------------------------ politiques
    def op_policy_set(self, op: dict[str, Any]) -> list[Change]:
        pid = op.get("id")
        name = f"nm-qos-{pid}" if pid else "nm-qos-nouveau"
        tag = f"nm#qos{pid or '-nouveau'}"
        label = str(op.get("label") or "").strip()
        targets = sorted({x for t in op.get("targets") or [] for x in targets_of(t)})
        if not targets:
            raise PluginError("Cible sans adresse IP ni interface connue : rien à limiter (client sans adresse ?)")
        addrs = [t for t in targets if _net(t)]
        if addrs and len(addrs) != len(targets):
            raise PluginError("Une politique vise des adresses ou une interface, pas les deux")
        ifaces = {str(r.get("name")) for r in self.ros.print("/interface")}
        for t in targets:
            if not _net(t) and t not in ifaces:
                raise PluginError(f"Interface introuvable sur le routeur : {t}")
        force = bool(op.get("force"))
        wan = self._wan(op)
        if wan and wan in targets and not force:
            raise GuardrailError(f"{wan} est la liaison Internet : une file sur cette interface bride tout le trafic "
                                 "du routeur. Confirmer pour continuer.")
        down, up = max(0, int(op.get("max_down") or 0)), max(0, int(op.get("max_up") or 0))
        prio_key = op.get("priority") if op.get("priority") in PRIORITY else "normal"
        manager = _net(str(op.get("manager") or "")) if op.get("manager") else None
        if (manager and not force and any(0 < x < MIN_MANAGER_BPS for x in (down, up))
                and any(manager.subnet_of(n) for n in (_net(t) for t in addrs) if n and n.version == manager.version)):
            raise GuardrailError("La cible contient le serveur netManager : sous 1 Mbit/s, il ne gérerait plus le routeur "
                                 "correctement. Confirmer pour continuer.")
        rows = self._queues()
        parent, rest = self._find(rows, PARENT), self._find(rows, REST)
        under = bool(parent) and bool(addrs) and _within(addrs, targets_of(parent.get("target")))
        if prio_key != "normal" and not under:
            raise PluginError("La priorité n'agit que sous la capacité Internet (onglet Bande passante du routeur) et "
                              "pour une cible du réseau local (adresses, pas une interface) : définir la capacité d'abord")
        params = {
            "name": name, "target": ",".join(targets), "dst": wan or "", "parent": PARENT if under else "none",
            "max-limit": f"{up}/{down}", "priority": f"{PRIORITY[prio_key]}/{PRIORITY[prio_key]}",
            "comment": f"{tag} {label}".strip(), "disabled": "no" if op.get("enabled", True) else "yes",
        }
        desc = (f"File {name}{' (' + label + ')' if label else ''} : ↓ {_rate(down)}, ↑ {_rate(up)}, "
                f"priorité {PRIORITY_LABEL[prio_key]}{'' if op.get('enabled', True) else ', désactivée'}")
        changes = self._fasttrack() + self._marks() + self._members(tag, targets)
        changes += self._queue_change(rows, params, desc, rest[".id"] if (rest and under) else None)
        return changes

    def op_policy_remove(self, op: dict[str, Any]) -> list[Change]:
        pid = op.get("id")
        if not pid:
            raise PluginError("Politique sans identifiant")
        name, tag = f"nm-qos-{pid}", f"nm#qos{pid}"
        rows = self._queues()
        changes: list[Change] = []
        cur = self._find(rows, name)
        if cur:
            before = {k: self._raw(cur, k) for k in QUEUE_KEYS if cur.get(k) not in (None, "")}
            if before.get("parent") == "none":
                before.pop("parent")
            changes.append(Change(f"File {name} supprimée", QUEUE, "remove", target_id=cur[".id"], before=before))
        changes += self._members(tag, [])
        others = [r for r in rows if POLICY_RE.match(str(r.get("name") or "")) and r.get("name") != name]
        if not others and not self._find(rows, PARENT):
            changes += self._unmark()
        return changes

    # ------------------------------------------------------------ capacité Internet
    def op_capacity_set(self, op: dict[str, Any]) -> list[Change]:
        down, up = max(0, int(op.get("down") or 0)), max(0, int(op.get("up") or 0))
        rows = self._queues()
        parent, rest = self._find(rows, PARENT), self._find(rows, REST)
        policies = [r for r in rows if POLICY_RE.match(str(r.get("name") or ""))]
        mangle = self.ros.print(MANGLE)
        changes: list[Change] = []
        if not down and not up:
            # retrait : politiques détachées (une priorité redevient sans effet), reste et parente supprimés
            for r in policies:
                if _parent_of(r) == PARENT:
                    changes.append(Change(f"File {r.get('name')} détachée de la capacité Internet", QUEUE, "set",
                                          {"parent": "none", "priority": "4/4"}, target_id=r[".id"],
                                          before={"parent": PARENT, "priority": str(r.get("priority") or "8/8")}))
            for row in (rest, parent):
                if row:
                    changes.append(Change(f"File {row.get('name')} supprimée", QUEUE, "remove", target_id=row[".id"],
                                          before={k: self._raw(row, k) for k in QUEUE_KEYS if row.get(k) not in (None, "")}))
            for r in mangle:
                if str(r.get("comment") or "") in WAN_RULES:
                    changes.append(Change(f"Marquage du trafic Internet retiré ({r.get('comment')})", MANGLE, "remove",
                                          target_id=r[".id"], before={k: v for k, v in r.items()
                                                                      if k not in (".id", "bytes", "packets", "dynamic", "invalid")}))
            return changes
        wan = self._wan(op)
        if not wan:
            raise PluginError("Liaison Internet introuvable (pas de route par défaut active) : capacité non applicable")
        lan = self._lan(op, wan)
        if not lan:
            raise PluginError("Aucun réseau local sur le routeur : capacité non applicable")
        changes += self._fasttrack() + self._marks()
        changes += self._queue_change(rows, {
            "name": PARENT, "target": ",".join(lan), "dst": wan, "max-limit": f"{up}/{down}",
            "comment": "nm#qos-parent capacité Internet",
        }, f"File parente {PARENT} : capacité Internet ↓ {_rate(down)}, ↑ {_rate(up)} via {wan}")
        # trafic Internet sans politique marqué aussi : il passe par nm-qos-reste et la priorité a de quoi départager
        have = {str(r.get("comment") or ""): r for r in mangle}
        for tag, key in WAN_RULES.items():
            r = have.get(tag)
            if r is None:
                changes.append(Change(f"Marquage du trafic Internet ({key} {wan}), hors fasttrack", MANGLE, "add",
                                      {"chain": "forward", "action": "mark-connection", "connection-mark": "no-mark", key: wan,
                                       "new-connection-mark": MARK, "passthrough": "yes", "comment": tag}))
            elif r.get(key) != wan:
                changes.append(Change(f"Marquage du trafic Internet : {key} {wan}", MANGLE, "set", {key: wan},
                                      target_id=r[".id"], before={key: r.get(key) or ""}))
        for r in policies:
            t = targets_of(r.get("target"))
            if _parent_of(r) != PARENT and t and _within(t, lan):
                changes.append(Change(f"File {r.get('name')} placée sous la capacité Internet", QUEUE, "set",
                                      {"parent": PARENT, "dst": wan}, target_id=r[".id"],
                                      before={"parent": "none", "dst": str(r.get("dst") or "")}))
        # reste en dernier : les files sont lues dans l'ordre, la première qui correspond l'emporte
        changes += self._queue_change(rows, {
            "name": REST, "target": ",".join(lan), "dst": wan, "parent": PARENT, "max-limit": "0/0", "priority": "4/4",
            "comment": "nm#qos-reste trafic sans politique",
        }, f"File {REST} : trafic sans politique, priorité normale")
        return changes
