"""Listes d'adresses des routeurs MikroTik (/ip firewall address-list), utilisées par les règles de NAT et de
pare-feu (ex. « ProxmoxSRV » : serveurs autorisés).

Principes :
- netManager gère une liste entière : toutes ses entrées statiques (ajout, retrait, commentaire, activation) ;
- les entrées dynamiques (ajoutées par des règles, avec délai d'expiration, ou résolues depuis un nom DNS) et les
  listes non gérées ne sont jamais modifiées ;
- les listes « nm-… » sont réservées à netManager ;
- ne plus gérer une liste ne la modifie pas sur le routeur.

Opération « address_list.sync » : {"lists": {nom: [{"address", "comment", "enabled"}]}}.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from netmanager_engine.sdk import Change, PluginError

from .firewall import ros_text
from .util import ros_bool

if TYPE_CHECKING:
    from .plugin import MikrotikPlugin

ADDR_LIST = "/ip/firewall/address-list"
NAME_RE = re.compile(r"^[\w.\-]+$")
MAX_SHOWN = 500  # entrées par liste dans la lecture (listes dynamiques volumineuses)


def norm_address(a: Any) -> str:
    """Adresse comparable : « 10.0.0.5/32 » = « 10.0.0.5 », noms DNS en minuscules."""
    s = str(a or "").strip()
    return s[:-3] if s.endswith("/32") else s.lower()


class AddressLists:
    def __init__(self, plugin: MikrotikPlugin):
        self.p = plugin
        self.ros = plugin.ros

    def state(self) -> dict[str, dict[str, Any]]:
        """{liste: {"entries": [...], "dynamic": nombre d'entrées dynamiques, "total"}}."""
        out: dict[str, dict[str, Any]] = {}
        for e in self.ros.print(ADDR_LIST):
            name = str(e.get("list") or "")
            if not name:
                continue
            lst = out.setdefault(name, {"entries": [], "dynamic": 0, "total": 0})
            lst["total"] += 1
            dynamic = ros_bool(e.get("dynamic"))
            lst["dynamic"] += int(dynamic)
            if len(lst["entries"]) < MAX_SHOWN:
                lst["entries"].append({"id": e.get(".id"), "address": str(e.get("address") or ""),
                                       "comment": e.get("comment") or "", "disabled": ros_bool(e.get("disabled")),
                                       "dynamic": dynamic, "timeout": e.get("timeout") or None})
        return out

    def op_sync(self, op: dict[str, Any]) -> list[Change]:
        lists = op.get("lists") or {}
        for name in lists:
            if not NAME_RE.match(str(name)) or str(name).startswith("nm-"):
                raise PluginError(f"Nom de liste d'adresses refusé : {name}")
        current = [e for e in self.ros.print(ADDR_LIST) if str(e.get("list")) in lists and not ros_bool(e.get("dynamic"))]
        changes: list[Change] = []
        for name, entries in sorted(lists.items()):
            have: dict[str, dict[str, Any]] = {}
            for e in (e for e in current if e.get("list") == name):
                key = norm_address(e.get("address"))
                if key in have:  # doublon sur le routeur
                    changes.append(Change(f"Liste {name} : doublon {e.get('address')} retiré", ADDR_LIST, "remove",
                                          target_id=e[".id"], before=self._before(e)))
                else:
                    have[key] = e
            want: dict[str, dict[str, Any]] = {}
            for w in entries:
                addr = str(w.get("address") or "").strip()
                if addr:
                    want.setdefault(norm_address(addr), {**w, "address": addr})
            for key, e in have.items():
                if key not in want:
                    changes.append(Change(f"Liste {name} : retrait de {e.get('address')}", ADDR_LIST, "remove",
                                          target_id=e[".id"], before=self._before(e)))
            for key, w in want.items():
                params = {"comment": ros_text(w.get("comment") or ""), "disabled": "no" if w.get("enabled", True) else "yes"}
                e = have.get(key)
                if e is None:
                    add = {"list": name, "address": w["address"], "disabled": params["disabled"]}
                    if params["comment"]:
                        add["comment"] = params["comment"]
                    changes.append(Change(f"Liste {name} : ajout de {w['address']}", ADDR_LIST, "add", add))
                    continue
                diff = {}
                if str(e.get("comment") or "") != params["comment"]:
                    diff["comment"] = params["comment"]
                if ("yes" if ros_bool(e.get("disabled")) else "no") != params["disabled"]:
                    diff["disabled"] = params["disabled"]
                if diff:
                    changes.append(Change(f"Liste {name} : modification de {e.get('address')}", ADDR_LIST, "set", diff,
                                          target_id=e[".id"], before={k: e.get(k, "") for k in diff}))
        # ajouts et modifications d'abord, retraits ensuite : une liste utilisée n'est jamais vide, même un instant
        return [c for c in changes if c.action != "remove"] + [c for c in changes if c.action == "remove"]

    @staticmethod
    def _before(e: dict[str, Any]) -> dict[str, Any]:
        return {k: e[k] for k in ("list", "address", "comment", "disabled") if k in e}
