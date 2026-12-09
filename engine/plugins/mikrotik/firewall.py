"""Pare-feu simplifié des routeurs MikroTik (RouterOS) : filtrage / autorisation par interface (VLAN ou port).

Principes de sûreté :
- netManager ne touche qu'à SES règles, repérées par un commentaire « nm#<id> … » ; les règles dynamiques
  (hotspot, compteurs fasttrack), par défaut (« defconf: ») et celles créées à la main ne sont jamais modifiées ;
- ses règles forment un bloc placé, dans chaque chaîne, juste après les règles d'état (fasttrack, « accept
  established,related », « drop invalid ») : seules les nouvelles connexions sont filtrées, le fasttrack est
  préservé, et le bloc passe avant les « drop all » par défaut ;
- groupes d'adresses → listes d'adresses « nm-g<id> » ; groupes de ports → développés dans la règle ;
- dès qu'une règle bloque du trafic vers le routeur (chaîne input), une règle protégée garde l'accès de
  netManager à l'API (anti-verrouillage).

Opération « firewall.sync » : {"rules": [...], "groups": {id: [adresses]}, "manager": "ip netManager"}.
Règle : {"id", "chain": forward|input, "action": accept|drop|reject, "enabled", "in_interface", "out_interface",
         "src": {"type": any|address|group, "value"}, "dst": {...}, "protocol": any|tcp|udp|tcp-udp|icmp,
         "ports": "80,443,8000-8100" | None, "comment"}.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from netmanager_engine.sdk import Change, PluginError

from .util import ros_bool

if TYPE_CHECKING:
    from .plugin import MikrotikPlugin

FILTER = "/ip/firewall/filter"
ADDR_LIST = "/ip/firewall/address-list"
IF_LIST = "/interface/list"
IF_MEMBER = "/interface/list/member"
# nm#<règle>, nm#<règle>s<service> (politique de zones « limitée »), nm#mgmt ; suffixe /tcp|/udp si dédoublée
KEY_RE = re.compile(r"^nm#(\d+(?:s\d+)?|mgmt)(?:/(tcp|udp))?(?:\s|$)")
MANAGED_CHAINS = ("forward", "input")
API_PORTS = "8728,8729"
# paramètres d'une règle gérés par netManager (comparés pour détecter une modification)
RULE_KEYS = ("chain", "action", "in-interface", "out-interface", "in-interface-list", "out-interface-list",
             "src-address", "src-address-list",
             "dst-address", "dst-address-list", "protocol", "dst-port", "reject-with", "comment", "disabled")


def ros_text(value: Any) -> str:
    """Texte envoyable au routeur (connexion API en Latin-1) : € → EUR, œ → oe, guillemets typographiques →
    simples, autres caractères hors Latin-1 remplacés par « ? »."""
    s = str(value or "")
    for a, b in (("€", "EUR"), ("œ", "oe"), ("Œ", "OE"), ("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("–", "-"), ("—", "-"), ("…", "..."), ("→", "->")):
        s = s.replace(a, b)
    return s.encode("latin-1", "replace").decode("latin-1")


def zone_list(zid: Any) -> str:
    """Zone netManager → liste d'interfaces RouterOS."""
    return f"nm-z{zid}"


def group_list(gid: Any) -> str:
    return f"nm-g{gid}"


def rule_key(comment: Any) -> str | None:
    m = KEY_RE.match(str(comment or ""))
    return (m.group(1) + (f"/{m.group(2)}" if m.group(2) else "")) if m else None


def is_state_rule(r: dict[str, Any]) -> bool:
    """Règles d'état (defconf) : le bloc netManager se place juste après."""
    action, state = r.get("action"), str(r.get("connection-state") or "")
    return (action == "fasttrack-connection" or (action == "accept" and "established" in state)
            or (action == "drop" and state == "invalid") or bool(r.get("ipsec-policy")))


def origin(r: dict[str, Any]) -> str:
    comment = str(r.get("comment") or "")
    if rule_key(comment):
        return "netmanager"
    if ros_bool(r.get("dynamic")) or r.get("hotspot") or str(r.get("chain", "")).startswith("hs-") \
            or "hotspot" in comment.lower():
        return "hotspot" if (r.get("hotspot") or "hs-" in str(r.get("chain", "")) + str(r.get("jump-target", ""))
                             or "hotspot" in comment.lower()) else "dynamic"
    if comment.startswith("defconf"):
        return "defconf"
    return "manual"


def summary(r: dict[str, Any]) -> str:
    """Résumé lisible d'une règle RouterOS."""
    parts = []
    for key, label in (("in-interface", "entrée"), ("out-interface", "sortie"), ("in-interface-list", "entrée (liste)"),
                       ("out-interface-list", "sortie (liste)"), ("src-address", "de"), ("src-address-list", "de (liste)"),
                       ("dst-address", "vers"), ("dst-address-list", "vers (liste)"), ("protocol", "proto"),
                       ("dst-port", "port"), ("connection-state", "état"), ("hotspot", "hotspot"), ("jump-target", "→")):
        if r.get(key):
            parts.append(f"{label} {r[key]}")
    return " · ".join(parts) or "tout le trafic"


class Firewall:
    def __init__(self, plugin: MikrotikPlugin):
        self.p = plugin
        self.ros = plugin.ros

    # ------------------------------------------------------------ lecture
    def rules(self) -> list[dict[str, Any]]:
        return self.ros.print(FILTER)

    def state(self) -> dict[str, Any]:
        out = []
        for pos, r in enumerate(self.rules()):
            out.append({
                "position": pos, "id": r.get(".id"), "chain": r.get("chain"), "action": r.get("action"),
                "comment": r.get("comment") or "", "disabled": ros_bool(r.get("disabled")),
                "dynamic": ros_bool(r.get("dynamic")), "origin": origin(r), "key": rule_key(r.get("comment")),
                "summary": summary(r),
            })
        lists = sorted({str(e.get("list")) for e in self.ros.print(ADDR_LIST) if e.get("list")})
        hotspots = [{"name": h.get("name"), "interface": h.get("interface")} for h in self._safe("/ip/hotspot")]
        return {"rules": out, "address_lists": lists, "hotspots": hotspots}

    def _safe(self, path: str) -> list[dict[str, Any]]:
        try:
            return self.ros.print(path)
        except Exception:  # noqa: BLE001 - paquet hotspot absent…
            return []

    # ------------------------------------------------------------ règles voulues
    def desired(self, op: dict[str, Any]) -> dict[str, list[tuple[str, dict[str, Any]]]]:
        """{chaîne: [(clé, paramètres RouterOS)]} dans l'ordre voulu."""
        out: dict[str, list[tuple[str, dict[str, Any]]]] = {c: [] for c in MANAGED_CHAINS}
        for rule in op.get("rules", []):
            chain = rule.get("chain", "forward")
            if chain not in MANAGED_CHAINS:
                raise PluginError(f"Chaîne non prise en charge : {chain}")
            base: dict[str, Any] = {"chain": chain, "action": rule["action"],
                                    "disabled": "no" if rule.get("enabled", True) else "yes"}
            if rule["action"] == "reject":
                base["reject-with"] = "icmp-network-unreachable"
            if rule.get("in_interface"):
                base["in-interface"] = rule["in_interface"]
            if rule.get("out_interface"):
                base["out-interface"] = rule["out_interface"]
            # zones (façon UniFi) : listes d'interfaces ; zone « Routeur » = chaîne input, sans liste de sortie
            if rule.get("src_zone"):
                base["in-interface-list"] = zone_list(rule["src_zone"])
            if rule.get("dst_zone"):
                base["out-interface-list"] = zone_list(rule["dst_zone"])
            for side, prefix in (("src", "src"), ("dst", "dst")):
                ref = rule.get(side) or {}
                if ref.get("type") == "address" and ref.get("value"):
                    base[f"{prefix}-address"] = str(ref["value"]).strip()
                elif ref.get("type") == "group" and ref.get("value"):
                    base[f"{prefix}-address-list"] = group_list(ref["value"])
            proto, ports = rule.get("protocol") or "any", (rule.get("ports") or "").replace(" ", "")
            protocols = ["tcp", "udp"] if proto == "tcp-udp" else [] if proto == "any" else [proto]
            if ports and not protocols:
                raise PluginError(f"Règle #{rule['id']} : un port demande le protocole TCP et/ou UDP")
            text = f" {ros_text(rule['comment'])}" if rule.get("comment") else ""
            if not protocols:
                out[chain].append((str(rule["id"]), {**base, "comment": f"nm#{rule['id']}{text}"}))
            for pr in protocols:
                key = f"{rule['id']}/{pr}" if len(protocols) > 1 else str(rule["id"])
                params = {**base, "protocol": pr, "comment": f"nm#{key}{text}"}
                if ports and pr in ("tcp", "udp"):
                    params["dst-port"] = ports
                out[chain].append((key, params))
        # anti-verrouillage : une règle de blocage vers le routeur → accès de netManager à l'API garanti
        manager = op.get("manager")
        if manager and any(p["action"] in ("drop", "reject") and p.get("disabled") == "no" for _k, p in out["input"]):
            out["input"].insert(0, ("mgmt", {"chain": "input", "action": "accept", "src-address": manager,
                                             "protocol": "tcp", "dst-port": API_PORTS, "disabled": "no",
                                             "comment": "nm#mgmt accès d'administration netManager (protégé)"}))
        return out

    # ------------------------------------------------------------ planification
    def anchor(self, rules: list[dict[str, Any]], chain: str) -> str | None:
        """Règle avant laquelle placer le bloc netManager (None : en fin de chaîne)."""
        static = [r for r in rules if r.get("chain") == chain and not ros_bool(r.get("dynamic"))
                  and not rule_key(r.get("comment"))]
        last_state = max((i for i, r in enumerate(static) if is_state_rule(r)), default=None)
        if last_state is None:
            return static[0][".id"] if static else None
        return static[last_state + 1][".id"] if last_state + 1 < len(static) else None

    def op_sync(self, op: dict[str, Any]) -> list[Change]:
        zone_adds, zone_removes = self._sync_zones(op)
        changes = zone_adds + self._sync_lists(op)
        current = self.rules()
        managed = {rule_key(r.get("comment")): r for r in current if rule_key(r.get("comment"))}
        wanted = self.desired(op)
        wanted_keys = {k for rows in wanted.values() for k, _p in rows}
        for key, r in managed.items():
            if key not in wanted_keys:
                changes.append(Change(f"Suppression de la règle netManager {r.get('comment')}", FILTER, "remove",
                                      target_id=r[".id"], before=dict(r)))
        for chain, rows in wanted.items():
            anchor = self.anchor(current, chain)
            for idx, (key, params) in enumerate(rows):
                existing = managed.get(key)
                if existing is None:
                    # avant la prochaine règle netManager déjà en place de ce bloc, sinon avant l'ancre
                    nxt = next((managed[k][".id"] for k, _p in rows[idx + 1:] if k in managed), None)
                    place = nxt or anchor
                    changes.append(Change(f"Ajout : {params['comment']}", FILTER, "add",
                                          {**params, **({"place-before": place} if place else {})}))
                    continue
                if existing.get("chain") != chain:
                    raise PluginError(f"Règle {key} : changement de chaîne, supprimer puis recréer la règle")
                diff = {k: params.get(k, "") for k in RULE_KEYS if self._norm(existing.get(k)) != self._norm(params.get(k))}
                diff.pop("chain", None)
                if diff:
                    before = {k: (existing.get(k) if k in existing else "") for k in diff}
                    changes.append(Change(f"Modification : {params['comment']}", FILTER, "set", diff,
                                          target_id=existing[".id"], before=before))
        return changes + zone_removes

    @staticmethod
    def _norm(v: Any) -> str:
        s = "" if v is None else str(v)
        return {"true": "yes", "false": "no"}.get(s.lower(), s)

    def _sync_zones(self, op: dict[str, Any]) -> tuple[list[Change], list[Change]]:
        """Zones → listes d'interfaces « nm-z<id> » (créées avant les règles, retirées après)."""
        zones = {str(k): v for k, v in (op.get("zones") or {}).items()}
        adds, removes = [], []
        lists = {str(r.get("name")): r for r in self.p.ros.print(IF_LIST) if str(r.get("name", "")).startswith("nm-z")}
        members = [m for m in self.p.ros.print(IF_MEMBER) if str(m.get("list", "")).startswith("nm-z")]
        for zid, z in sorted(zones.items()):
            name = zone_list(zid)
            if name not in lists:
                adds.append(Change(f"Zone « {ros_text(z.get('name'))} » : liste d'interfaces {name}", IF_LIST, "add",
                                   {"name": name, "comment": ros_text(f"netManager - zone {z.get('name', '')}")}))
        have = {(m["list"], str(m.get("interface"))): m for m in members}
        want = {(zone_list(zid), str(i)) for zid, z in zones.items() for i in z.get("interfaces", [])}
        for lst, iface in sorted(want - set(have)):
            adds.append(Change(f"Zone {lst} : ajout de {iface}", IF_MEMBER, "add",
                               {"list": lst, "interface": iface, "comment": "netManager"}))
        for (lst, iface), m in have.items():
            if (lst, iface) not in want:
                removes.append(Change(f"Zone {lst} : retrait de {iface}", IF_MEMBER, "remove", target_id=m[".id"],
                                      before={"list": lst, "interface": iface, "comment": "netManager"}))
        for name, row in lists.items():
            if name not in {zone_list(z) for z in zones}:
                removes.append(Change(f"Suppression de la liste d'interfaces {name}", IF_LIST, "remove",
                                      target_id=row[".id"], before={"name": name, "comment": row.get("comment", "")}))
        return adds, removes

    def _sync_lists(self, op: dict[str, Any]) -> list[Change]:
        changes = []
        groups = {str(k): [str(a).strip() for a in v if str(a).strip()] for k, v in (op.get("groups") or {}).items()}
        entries = [e for e in self.ros.print(ADDR_LIST) if str(e.get("list", "")).startswith("nm-g")]
        have: dict[tuple[str, str], dict[str, Any]] = {(e["list"], str(e.get("address"))): e for e in entries}
        want = {(group_list(g), a) for g, addrs in groups.items() for a in addrs}
        for (lst, addr) in sorted(want - set(have)):
            changes.append(Change(f"Groupe {lst} : ajout de {addr}", ADDR_LIST, "add",
                                  {"list": lst, "address": addr, "comment": "netManager"}))
        for (lst, addr), e in have.items():
            if (lst, addr) not in want:
                changes.append(Change(f"Groupe {lst} : retrait de {addr}", ADDR_LIST, "remove",
                                      target_id=e[".id"], before={"list": lst, "address": addr, "comment": "netManager"}))
        return changes

    def op_order(self, op: dict[str, Any]) -> list[Change]:
        """Remet le bloc netManager dans l'ordre voulu, juste avant l'ancre de chaque chaîne."""
        current = self.rules()
        changes = []
        for chain, rows in self.desired(op).items():
            in_chain = [r for r in current if r.get("chain") == chain]
            order = [rule_key(r.get("comment")) for r in in_chain if rule_key(r.get("comment"))]
            wanted = [k for k, _p in rows if k in order]
            anchor = self.anchor(current, chain)
            positions = {r.get(".id"): i for i, r in enumerate(in_chain)}
            ids = {rule_key(r.get("comment")): r[".id"] for r in in_chain if rule_key(r.get("comment"))}
            # bloc contigu, dans l'ordre, et placé juste avant l'ancre ?
            block_ok = order == wanted
            if block_ok and anchor and wanted:
                last = positions[ids[wanted[-1]]]
                block_ok = positions.get(anchor, -1) == last + 1 and \
                    all(positions[ids[b]] == positions[ids[a]] + 1 for a, b in zip(wanted, wanted[1:]))
            if block_ok:
                continue
            for key in wanted:  # chaque règle déplacée avant l'ancre : le bloc se reconstitue dans l'ordre
                params = {"numbers": ids[key]}
                if anchor:
                    params["destination"] = anchor
                changes.append(Change(f"Ordre : règle nm#{key}", FILTER, "call", params, command="move"))
        return changes
