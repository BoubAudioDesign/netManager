"""NAT des routeurs MikroTik (RouterOS) : redirections de port (dst-nat, redirect) et NAT source
(masquerade, src-nat), sur le modèle du pare-feu simplifié (voir firewall.py).

Principes de sûreté :
- netManager ne touche qu'à SES règles, repérées par un commentaire « nm#n<id> … » ; les règles dynamiques
  (hotspot), par défaut (« defconf: »), du hotspot et créées à la main ne sont jamais modifiées ;
- une règle manuelle peut être « reprise » : la règle en place est modifiée (commentaire nm#n<id>, paramètres
  de netManager) au lieu d'en créer une seconde ;
- dans chaque chaîne (dstnat, srcnat), le bloc netManager est placé en fin de chaîne : les règles existantes gardent
  leur priorité ; reprendre toutes les règles manuelles d'une chaîne (dans l'ordre du routeur) conserve l'ordre actuel ;
- une redirection sans interface d'entrée ni adresse de destination est refusée : elle détournerait aussi le
  trafic interne (dont l'accès de netManager à l'API du routeur).

Opération « nat.sync » / « nat.order » : {"rules": [...]}.
Règle : {"id", "action": dst-nat|redirect|masquerade|src-nat, "enabled", "in_interface", "in_interface_list",
         "out_interface", "out_interface_list", "src_address", "src_address_list", "dst_address",
         "protocol": any|tcp|udp|tcp-udp, "dst_port", "to_addresses", "to_ports", "comment", "adopt": ".id" | None}.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from netmanager_engine.sdk import Change, PluginError

from .firewall import ros_text
from .util import ros_bool

if TYPE_CHECKING:
    from .plugin import MikrotikPlugin

NAT = "/ip/firewall/nat"
IF_LIST = "/interface/list"
KEY_RE = re.compile(r"^nm#(n\d+)(?:/(tcp|udp))?(?:\s|$)")
CHAINS = ("dstnat", "srcnat")
ACTIONS = {"dst-nat": "dstnat", "redirect": "dstnat", "masquerade": "srcnat", "src-nat": "srcnat"}
# paramètres RouterOS gérés par netManager (comparés pour détecter une modification)
RULE_KEYS = ("chain", "action", "in-interface", "in-interface-list", "out-interface", "out-interface-list",
             "src-address", "src-address-list", "dst-address", "protocol", "dst-port", "to-addresses", "to-ports",
             "comment", "disabled")
# paramètres sans effet sur le trafic, ignorés pour décider si une règle manuelle peut être reprise
NEUTRAL_KEYS = {".id", ".nextid", "dynamic", "invalid", "bytes", "packets", "log-prefix", "disabled", "comment"}
# champs de la base ↔ paramètres RouterOS
FIELDS = {"in_interface": "in-interface", "in_interface_list": "in-interface-list", "out_interface": "out-interface",
          "out_interface_list": "out-interface-list", "src_address": "src-address",
          "src_address_list": "src-address-list", "dst_address": "dst-address", "dst_port": "dst-port",
          "to_addresses": "to-addresses", "to_ports": "to-ports"}


def rule_key(comment: Any) -> str | None:
    m = KEY_RE.match(str(comment or ""))
    return (m.group(1) + (f"/{m.group(2)}" if m.group(2) else "")) if m else None


def origin(r: dict[str, Any]) -> str:
    comment = str(r.get("comment") or "")
    if rule_key(comment):
        return "netmanager"
    chain = str(r.get("chain", ""))
    if r.get("hotspot") or chain.startswith("hs-") or chain in ("hotspot", "pre-hotspot") \
            or "hotspot" in comment.lower() or "hotspot" in str(r.get("jump-target", "")):
        return "hotspot"
    if ros_bool(r.get("dynamic")):
        return "dynamic"
    if comment.startswith("defconf"):
        return "defconf"
    return "manual"


def summary(r: dict[str, Any]) -> str:
    """Résumé lisible d'une règle de NAT."""
    parts = []
    for key, label in (("in-interface", "entrée"), ("in-interface-list", "entrée (liste)"), ("out-interface", "sortie"),
                       ("out-interface-list", "sortie (liste)"), ("src-address", "de"), ("src-address-list", "de (liste)"),
                       ("dst-address", "vers"), ("protocol", "proto"), ("dst-port", "port"), ("hotspot", "hotspot"),
                       ("jump-target", "→"), ("to-addresses", "→ adresse"), ("to-ports", "→ port")):
        if r.get(key) not in (None, ""):
            parts.append(f"{label} {r[key]}")
    return " · ".join(parts) or "tout le trafic"


def adoptable(r: dict[str, Any]) -> str | None:
    """None si la règle manuelle peut être reprise par netManager, sinon la raison."""
    if origin(r) not in ("manual", "defconf"):
        return "règle dynamique ou du hotspot"
    if r.get("chain") not in CHAINS or r.get("action") not in ACTIONS or ACTIONS[r["action"]] != r.get("chain"):
        return f"action « {r.get('action')} » non prise en charge dans la chaîne {r.get('chain')}"
    if ros_bool(r.get("log")):
        return "journalisation activée"
    extra = sorted(k for k, v in r.items() if k not in NEUTRAL_KEYS and k not in RULE_KEYS and k != "log"
                   and v not in (None, ""))
    if extra:
        return "paramètre non géré : " + ", ".join(extra)
    if r.get("protocol") not in (None, "", "tcp", "udp"):
        return f"protocole « {r.get('protocol')} » non pris en charge"
    return None


def import_rule(r: dict[str, Any]) -> dict[str, Any]:
    """Règle RouterOS → champs de la base (reprise d'une règle manuelle)."""
    out: dict[str, Any] = {"action": r.get("action"), "enabled": not ros_bool(r.get("disabled")),
                           "protocol": r.get("protocol") or "any", "comment": str(r.get("comment") or "")[:120]}
    for field, key in FIELDS.items():
        v = r.get(key)
        out[field] = str(v) if v not in (None, "") else None
    return out


class Nat:
    def __init__(self, plugin: MikrotikPlugin):
        self.p = plugin
        self.ros = plugin.ros

    # ------------------------------------------------------------ lecture
    def rules(self) -> list[dict[str, Any]]:
        return self.ros.print(NAT)

    def state(self) -> list[dict[str, Any]]:
        out = []
        for pos, r in enumerate(self.rules()):
            reason = adoptable(r)
            out.append({
                "position": pos, "id": r.get(".id"), "chain": r.get("chain"), "action": r.get("action"),
                "comment": r.get("comment") or "", "disabled": ros_bool(r.get("disabled")),
                "dynamic": ros_bool(r.get("dynamic")), "origin": origin(r), "key": rule_key(r.get("comment")),
                "summary": summary(r), "adoptable": reason is None, "reason": reason,
                "rule": import_rule(r) if reason is None else None,
            })
        return out

    # ------------------------------------------------------------ règles voulues
    def desired(self, op: dict[str, Any]) -> dict[str, list[tuple[str, dict[str, Any], str | None]]]:
        """{chaîne: [(clé, paramètres RouterOS, .id d'une règle manuelle à reprendre)]} dans l'ordre voulu."""
        out: dict[str, list[tuple[str, dict[str, Any], str | None]]] = {c: [] for c in CHAINS}
        for rule in op.get("rules", []):
            rid, action = rule["id"], rule.get("action")
            if action not in ACTIONS:
                raise PluginError(f"NAT #{rid} : action non prise en charge ({action})")
            chain = ACTIONS[action]
            base: dict[str, Any] = {"chain": chain, "action": action, "disabled": "no" if rule.get("enabled", True) else "yes"}
            for field, key in FIELDS.items():
                v = str(rule.get(field) or "").replace(" ", "") if field in ("dst_port", "to_ports") else str(rule.get(field) or "").strip()
                if v:
                    base[key] = v
            self._check(rid, base)
            proto = rule.get("protocol") or "any"
            protocols = ["tcp", "udp"] if proto == "tcp-udp" else [] if proto == "any" else [proto]
            if (base.get("dst-port") or base.get("to-ports")) and not protocols:
                raise PluginError(f"NAT #{rid} : un port demande le protocole TCP et/ou UDP")
            if not protocols:
                base.pop("dst-port", None)
            text = f" {ros_text(rule['comment'])}" if rule.get("comment") else ""
            adopt = rule.get("adopt") or None
            if not protocols:
                out[chain].append((f"n{rid}", {**base, "comment": f"nm#n{rid}{text}"}, adopt))
            for i, pr in enumerate(protocols):
                key = f"n{rid}/{pr}" if len(protocols) > 1 else f"n{rid}"
                out[chain].append((key, {**base, "protocol": pr, "comment": f"nm#{key}{text}"}, adopt if i == 0 else None))
        return out

    @staticmethod
    def _check(rid: Any, p: dict[str, Any]) -> None:
        action = p["action"]
        if action in ("dst-nat", "redirect") and not (p.get("in-interface") or p.get("in-interface-list") or p.get("dst-address")):
            raise PluginError(f"NAT #{rid} : une redirection demande une interface d'entrée ou une adresse de destination "
                              "(sinon tout le trafic interne serait détourné)")
        if action in ("dst-nat", "src-nat") and not p.get("to-addresses"):
            raise PluginError(f"NAT #{rid} : adresse de traduction manquante")
        if action == "redirect" and not p.get("to-ports"):
            raise PluginError(f"NAT #{rid} : port du routeur manquant")
        if action == "masquerade" and not (p.get("out-interface") or p.get("out-interface-list")):
            raise PluginError(f"NAT #{rid} : un masquerade demande une interface de sortie")
        if action == "src-nat" and not (p.get("out-interface") or p.get("out-interface-list")
                                        or p.get("src-address") or p.get("src-address-list")):
            raise PluginError(f"NAT #{rid} : un NAT source demande une adresse source ou une interface de sortie")

    # ------------------------------------------------------------ planification
    @staticmethod
    def _norm(v: Any) -> str:
        s = "" if v is None else str(v)
        return {"true": "yes", "false": "no"}.get(s.lower(), s)

    def op_sync(self, op: dict[str, Any]) -> list[Change]:
        current = self.rules()
        by_id = {r.get(".id"): r for r in current}
        managed = {rule_key(r.get("comment")): r for r in current if rule_key(r.get("comment"))}
        wanted = self.desired(op)
        wanted_keys = {k for rows in wanted.values() for k, _p, _a in rows}
        changes = []
        for key, r in managed.items():
            if key not in wanted_keys:
                changes.append(Change(f"NAT : suppression de la règle {r.get('comment')}", NAT, "remove",
                                      target_id=r[".id"], before=dict(r)))
        adopted = {a for rows in wanted.values() for k, _p, a in rows
                   if a and k not in managed and a in by_id and not rule_key(by_id[a].get("comment"))}
        for chain, rows in wanted.items():
            for idx, (key, params, adopt) in enumerate(rows):
                existing = managed.get(key)
                if existing is None and adopt in adopted:
                    existing = by_id[adopt]
                    if existing.get("chain") != chain:
                        raise PluginError(f"NAT {key} : la règle reprise est dans la chaîne {existing.get('chain')}")
                    title = f"NAT : reprise de la règle « {existing.get('comment') or summary(existing)} » → {params['comment']}"
                    # le bloc netManager est en fin de chaîne : des règles manuelles restantes passeront avant elle
                    pos = current.index(existing)
                    after = [r for r in current[pos + 1:] if r.get("chain") == chain and not ros_bool(r.get("dynamic"))
                             and not rule_key(r.get("comment")) and r.get(".id") not in adopted]
                    if after:
                        title += f" (placée après {len(after)} règle(s) manuelle(s) : les reprendre aussi pour garder l'ordre)"
                elif existing is None:
                    # avant la prochaine règle netManager déjà en place, sinon en fin de chaîne
                    nxt = next((managed[k][".id"] for k, _p, _a in rows[idx + 1:] if k in managed), None)
                    changes.append(Change(f"NAT : ajout {params['comment']} ({summary(params)})", NAT, "add",
                                          {**params, **({"place-before": nxt} if nxt else {})}))
                    continue
                else:
                    title = f"NAT : modification {params['comment']}"
                if existing.get("chain") != chain:
                    raise PluginError(f"NAT {key} : changement de type (redirection ↔ NAT source), supprimer puis recréer la règle")
                # « disabled » absent = règle active
                diff = {k: params.get(k, "") for k in RULE_KEYS
                        if self._norm(existing.get(k, "no" if k == "disabled" else None)) != self._norm(params.get(k))}
                diff.pop("chain", None)
                if diff:
                    before = {k: (existing.get(k) if k in existing else "") for k in diff}
                    changes.append(Change(title, NAT, "set", diff, target_id=existing[".id"], before=before))
        return changes

    def op_order(self, op: dict[str, Any]) -> list[Change]:
        """Remet le bloc netManager dans l'ordre voulu, en fin de chaîne (après les règles existantes)."""
        current = self.rules()
        changes = []
        for chain, rows in self.desired(op).items():
            in_chain = [r for r in current if r.get("chain") == chain]
            ids = {rule_key(r.get("comment")): r[".id"] for r in in_chain if rule_key(r.get("comment"))}
            wanted = [k for k, _p, _a in rows if k in ids]
            if not wanted or [rule_key(r.get("comment")) for r in in_chain[-len(wanted):]] == wanted:
                continue
            for key in wanted:  # chaque règle déplacée en fin de chaîne : le bloc se reconstitue dans l'ordre
                changes.append(Change(f"NAT : ordre de la règle nm#{key}", NAT, "call", {"numbers": ids[key]}, command="move"))
        return changes

    def interface_lists(self) -> list[str]:
        try:
            # sans les listes intégrées (all, none, dynamic, static) ni celles des zones netManager (nm-z…)
            return sorted(str(r.get("name")) for r in self.ros.print(IF_LIST) if r.get("name")
                          and not ros_bool(r.get("builtin")) and str(r.get("name")) not in ("all", "none", "dynamic", "static")
                          and not str(r.get("name")).startswith("nm-"))
        except Exception:  # noqa: BLE001
            return []
