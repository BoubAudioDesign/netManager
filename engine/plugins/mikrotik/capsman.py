"""CAPsMAN « legacy » (/caps-man) : bornes, clients, SSID et SSID temporaires.

Le plug-in pilote le contrôleur (RB4011), jamais les bornes directement — sauf pour
l'adoption, où la borne est passée en mode CAP (op ``cap.enable``).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from netmanager_engine.sdk import Change, PluginError, WifiAccessRule, WifiAp, WifiClient, WifiSsid

from .util import join_list, ros_bool, ros_quote, safe, split_list, to_int

if TYPE_CHECKING:
    from .plugin import MikrotikPlugin

MGR = "/caps-man/manager"
CFG = "/caps-man/configuration"
PROV = "/caps-man/provisioning"
RC = "/caps-man/remote-cap"
RAD = "/caps-man/radio"
CIF = "/caps-man/interface"
REG = "/caps-man/registration-table"
ACL = "/caps-man/access-list"
SCHED = "/system/scheduler"
CAP = "/interface/wireless/cap"
PROVISION_TASK = "nm-provision"

MAC_RE = re.compile(r"([0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5})")
IP_RE = re.compile(r"(\d{1,3}(?:\.\d{1,3}){3})")


def expiry_tag(name: str) -> str:
    return f"nm-expire-{name}"


def expiry_script(name: str, ssid: str) -> str:
    """Script RouterOS (CAPsMAN legacy, v6 et v7) exécuté à l'échéance par /system scheduler."""
    tag, n = expiry_tag(name), ros_quote(name)
    rx = ros_quote("^" + re.escape(ssid) + "$")
    add = f'/caps-man access-list add ssid-regexp="{rx}" action=reject comment="{tag}"'
    return " ".join([
        f'/system scheduler remove [find name="{tag}"];',
        f':local n "{n}"; :local nid [/caps-man configuration find name=$n];',
        # 1. blocage immédiat des connexions au SSID
        f':do {{:if ([:len [/caps-man access-list find]] > 0) do={{{add} place-before=0}} else={{{add}}}}} on-error={{}};',
        # 2. retrait du SSID des configurations esclaves de chaque règle de provisioning
        ':foreach r in=[/caps-man provisioning find] do={',
        ':local keep ""; :local hit false;',
        ':foreach c in=[/caps-man provisioning get $r slave-configurations] do={',
        ':if ($c = $n || $c = $nid) do={:set hit true} else={:if ([:len $keep] > 0) do={:set keep ($keep . ",")}; :set keep ($keep . $c)}};',
        ':if ($hit) do={/caps-man provisioning set $r slave-configurations=$keep}};',
        # 3. re-provisioning (les interfaces virtuelles du SSID disparaissent), puis suppression de la configuration
        ':do {/caps-man interface remove [find configuration=$n master-interface!=none dynamic=no]} on-error={};',
        ':do {/caps-man remote-cap provision [find]} on-error={};',
        ':delay 15s;',
        ':do {/caps-man configuration remove [find name=$n]} on-error={}',
    ])


def parse_gmt_offset(value: Any) -> int:
    if isinstance(value, int):
        return value
    m = re.match(r"\s*([+-])?(\d{1,2}):(\d{2})", str(value or ""))
    if not m:
        return 0
    seconds = int(m.group(2)) * 3600 + int(m.group(3)) * 60
    return -seconds if m.group(1) == "-" else seconds


REGEX_SPECIAL = set(".^$*+?()[]{}|\\")
# critères d'une règle de liste d'accès autres que MAC / SSID, avec leurs valeurs par défaut (sans effet)
ACL_DEFAULTS = {
    "interface": {"", "any", "all"},
    "signal-range": {"", "-120..120"},
    "mac-address-mask": {"", "FF:FF:FF:FF:FF:FF"},
    "time": {"", "0s-1d,sun,mon,tue,wed,thu,fri,sat"},
}
NO_MAC = {"", "00:00:00:00:00:00"}


def acl_ssid(regexp: Any) -> str | None:
    """SSID visé par une expression « ssid-regexp » : vide → None (tous les SSID) ; « MJC_TV », « ^MJC_TV$ »
    ou « ^MJC\\_TV$ » → « MJC_TV ». Une vraie expression (joker, alternative…) est rendue telle quelle."""
    rx = str(regexp or "")
    if not rx:
        return None
    core = rx[1:] if rx.startswith("^") else rx
    core = core[:-1] if core.endswith("$") and not core.endswith("\\$") else core
    out, i = "", 0
    while i < len(core):
        ch = core[i]
        if ch == "\\" and i + 1 < len(core):
            out += core[i + 1]
            i += 2
            continue
        if ch in REGEX_SPECIAL:
            return rx
        out += ch
        i += 1
    return out


def acl_regexp(ssid: str) -> str:
    return "^" + "".join("\\" + c if c in REGEX_SPECIAL else c for c in ssid) + "$"


def acl_conditions(row: dict[str, Any]) -> dict[str, Any]:
    return {k: row[k] for k, defaults in ACL_DEFAULTS.items()
            if k in row and str(row[k]).upper() not in {d.upper() for d in defaults}}


def acl_mac(row: dict[str, Any]) -> str | None:
    mac = str(row.get("mac-address") or "").upper()
    return None if mac in NO_MAC else mac


def _txt(value: Any) -> str | None:
    """L'API RouterOS renvoie les valeurs purement numériques comme des entiers (mot de passe « 12345678 »)."""
    return None if value is None or value == "" else str(value)


def _same(current: Any, wanted: Any) -> bool:
    if isinstance(wanted, bool):
        return ros_bool(current) == wanted
    return str(current if current is not None else "") == str(wanted)


class Capsman:
    def __init__(self, plugin: "MikrotikPlugin"):
        self.p = plugin
        self.ros = plugin.ros

    def enabled(self) -> bool:
        rows = safe(lambda: self.ros.print(MGR), [])
        return bool(rows) and ros_bool(rows[0].get("enabled"))

    # ------------------------------------------------------------ lecture
    def collect(self) -> tuple[list[WifiAp], list[WifiClient], list[WifiSsid]]:
        rcs = safe(lambda: self.ros.print(RC), [])
        radios = safe(lambda: self.ros.print(RAD), [])
        cifs = safe(lambda: self.ros.print(CIF), [])
        regs = safe(lambda: self.ros.print(REG), [])
        cfgs = safe(lambda: self.ros.print(CFG), [])
        datapaths = {r.get("name"): r for r in safe(lambda: self.ros.print("/caps-man/datapath"), [])}
        securities = {r.get("name"): r for r in safe(lambda: self.ros.print("/caps-man/security"), [])}

        def radio_identity(r: dict[str, Any]) -> str | None:
            return r.get("remote-cap-identity") or r.get("remote-cap-name")

        owner_of_radio = {r.get("interface"): radio_identity(r) for r in radios}
        master_of = {c.get("name"): c.get("master-interface") for c in cifs}

        def owner(iface: str | None) -> str | None:
            master = master_of.get(iface)
            base = iface if not master or master == "none" else master
            return owner_of_radio.get(base)

        aps = []
        for rc in rcs:
            ident = rc.get("identity") or rc.get("name") or ""
            address = str(rc.get("address") or "")
            ip = IP_RE.search(address)
            mac = MAC_RE.search(str(rc.get("base-mac") or address))
            aps.append(WifiAp(
                identity=ident,
                address=ip.group(1) if ip else None,
                mac=mac.group(1).upper() if mac else None,
                board=rc.get("board"),
                serial=rc.get("serial"),
                version=rc.get("version"),
                state=str(rc.get("state") or ""),
                radios=[r.get("interface") for r in radios if radio_identity(r) == ident],
            ))

        clients = [
            WifiClient(
                mac=str(r.get("mac-address") or "").upper(),
                ap_identity=owner(r.get("interface")),
                interface=r.get("interface"),
                ssid=r.get("ssid"),
                signal=to_int(r.get("rx-signal")),
                tx_rate=r.get("tx-rate"),
                rx_rate=r.get("rx-rate"),
                uptime=str(r.get("uptime") or "") or None,
            )
            for r in regs if r.get("mac-address")
        ]

        ssids = []
        for c in cfgs:
            if not c.get("ssid"):
                continue
            vlan = to_int(c.get("datapath.vlan-id")) or to_int(datapaths.get(c.get("datapath"), {}).get("vlan-id"))
            passphrase = c.get("security.passphrase") or securities.get(c.get("security"), {}).get("passphrase")
            ssids.append(WifiSsid(
                name=_txt(c.get("name")), ssid=_txt(c.get("ssid")), vlan=vlan,
                security="wpa2-psk" if passphrase else "open",
                passphrase=_txt(passphrase), hidden=ros_bool(c.get("hide-ssid")),
            ))
        return aps, clients, ssids

    # ------------------------------------------------------------ écriture
    def _provisioning(self, name: str, add: bool) -> list[Change]:
        rows = self.ros.print(PROV)
        if add and not rows:
            raise PluginError("Aucune règle de provisioning CAPsMAN : créez d'abord la configuration principale")
        changes = []
        for r in rows:
            slaves = split_list(r.get("slave-configurations"))
            if add and name not in slaves and str(r.get("action", "create")).startswith("create"):
                new = slaves + [name]
            elif not add and name in slaves:
                new = [s for s in slaves if s != name]
            else:
                continue
            changes.append(Change(
                f"Provisioning {r.get('radio-mac') or r.get('.id')} : configurations esclaves [{', '.join(new) or '—'}]",
                PROV, "set", {"slave-configurations": ",".join(new)},
                target_id=r[".id"], before={"slave-configurations": ",".join(slaves)},
            ))
        return changes

    def _reprovision(self) -> list[Change]:
        """Re-provisioning en tâche de fond sur le routeur : la commande synchrone
        (/caps-man remote-cap provision) attend chaque borne et dépasse le délai de l'API dès
        qu'il y en a plusieurs. Une tâche planifiée à usage unique s'exécute dans la seconde,
        se supprime puis lance le provisioning."""
        if not self.ros.print(RC):
            return []
        changes = [Change("Nettoyage d'un re-provisioning précédent", SCHED, "remove", {}, target_id=r[".id"])
                   for r in safe(lambda: self.ros.print(SCHED), []) if r.get("name") == PROVISION_TASK]
        changes.append(Change(
            "Re-provisioning des bornes en arrière-plan (courte coupure des clients wifi)", SCHED, "add",
            {"name": PROVISION_TASK, "interval": "1s", "comment": "netManager",
             "on-event": f'/system scheduler remove [find name="{PROVISION_TASK}"]; '
                         f'/caps-man remote-cap provision [find]'},
        ))
        return changes

    def op_ssid_upsert(self, op: dict[str, Any]) -> list[Change]:
        name = op["name"]
        params: dict[str, Any] = {
            "ssid": op["ssid"],
            "mode": "ap",
            "hide-ssid": bool(op.get("hide", False)),
            "datapath.local-forwarding": True,
        }
        if op.get("vlan"):
            params["datapath.vlan-mode"] = "use-tag"
            params["datapath.vlan-id"] = int(op["vlan"])
        if op.get("security", "wpa2-psk") != "open":
            if not op.get("passphrase") or len(op["passphrase"]) < 8:
                raise PluginError("Clé WPA2 : 8 caractères minimum")
            params["security.authentication-types"] = "wpa2-psk"
            params["security.encryption"] = "aes-ccm"
            params["security.passphrase"] = op["passphrase"]

        changes: list[Change] = []
        existing = next((c for c in self.ros.print(CFG) if c.get("name") == name), None)
        if existing:
            diff = {k: v for k, v in params.items() if not _same(existing.get(k), v)}
            if diff:
                changes.append(Change(f"Mise à jour du SSID « {op['ssid']} »", CFG, "set", diff,
                                      target_id=existing[".id"],
                                      before={k: existing.get(k, "") for k in diff}))
        else:
            changes.append(Change(f"Création du SSID « {op['ssid']} »"
                                  + (f" (VLAN {op['vlan']})" if op.get("vlan") else ""),
                                  CFG, "add", {"name": name, "comment": "netManager", **params}))

        prov = self._provisioning(name, add=bool(op.get("enabled", True)))
        changes += prov
        if prov:
            changes += self._reprovision()
        return changes

    def _references(self, name: str) -> None:
        """Références qu'on ne retire pas d'office : configuration principale d'une règle de provisioning ou
        interface CAPsMAN statique (créées hors netManager). Sans ce contrôle, la suppression échouerait sur le
        routeur (« configuration in use ») après avoir déjà retiré le SSID des règles."""
        masters = [r.get("radio-mac") or r.get(".id") for r in safe(lambda: self.ros.print(PROV), [])
                   if r.get("master-configuration") == name]
        if masters:
            raise PluginError(f"La configuration « {name} » est la configuration principale du provisioning "
                              f"({', '.join(map(str, masters))}) : la remplacer sur le routeur avant de la supprimer")
        masters_if = [r.get("name") for r in safe(lambda: self.ros.print(CIF), [])
                      if r.get("configuration") == name and str(r.get("master-interface") or "none") == "none"]
        if masters_if:
            raise PluginError(f"Interface(s) radio principale(s) utilisant « {name} » : {', '.join(map(str, masters_if))}"
                              " : changer leur configuration sur le routeur avant de supprimer le SSID")

    def _virtual_interfaces(self, name: str) -> list[Change]:
        """Interfaces virtuelles statiques du SSID (provisioning « create-enabled ») : le re-provisioning ne les
        retire pas toujours ; les dynamiques disparaissent seules."""
        return [Change(f"Suppression de l'interface virtuelle {r.get('name')}", CIF, "remove", {},
                       target_id=r[".id"], before={k: v for k, v in r.items() if not k.startswith(".")})
                for r in safe(lambda: self.ros.print(CIF), [])
                if r.get("configuration") == name and str(r.get("master-interface") or "none") != "none"
                and not ros_bool(r.get("dynamic"))]

    def op_ssid_delete(self, op: dict[str, Any]) -> list[Change]:
        """Destruction complète du SSID : règles de provisioning, re-provisioning des bornes (les clients sont
        déconnectés), configuration, blocage et tâche d'expiration posés par netManager."""
        name = op["name"]
        tag = expiry_tag(name)
        if next((c for c in self.ros.print(CFG) if c.get("name") == name), None):
            self._references(name)
        changes = self._provisioning(name, add=False)
        changes += self._virtual_interfaces(name)
        if changes:
            changes += self._reprovision()
            changes.append(Change("Attente de la suppression des interfaces virtuelles", "", "wait", {"seconds": 10}))
        cfg = next((c for c in self.ros.print(CFG) if c.get("name") == name), None)
        if cfg:
            changes.append(Change(f"Suppression de la configuration {name}", CFG, "remove", {},
                                  target_id=cfg[".id"], before=dict(cfg)))
        for r in safe(lambda: self.ros.print(ACL), []):
            if r.get("comment") == tag:
                changes.append(Change("Suppression du blocage d'expiration", ACL, "remove", {},
                                      target_id=r[".id"], before=dict(r)))
        for r in safe(lambda: self.ros.print(SCHED), []):
            if r.get("name") == tag:
                changes.append(Change("Suppression de la tâche d'expiration", SCHED, "remove", {},
                                      target_id=r[".id"], before=dict(r)))
        return changes

    def op_ssid_expiry(self, op: dict[str, Any]) -> list[Change]:
        """Filet de sécurité : tâche planifiée sur le routeur qui détruit le SSID à l'échéance, même si
        netManager est arrêté : blocage immédiat (liste d'accès), retrait des règles de provisioning,
        re-provisioning des bornes (clients déconnectés, SSID plus diffusé), puis suppression de la
        configuration. Au retour de netManager, sa propre suppression retire le blocage."""
        name, ssid = op["name"], op["ssid"]
        tag = expiry_tag(name)
        at = datetime.fromisoformat(str(op["at"]).replace("Z", "+00:00"))
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        clock = (safe(lambda: self.ros.print("/system/clock"), [{}]) or [{}])[0]
        local = at.astimezone(timezone.utc).replace(tzinfo=None) + timedelta(seconds=parse_gmt_offset(clock.get("gmt-offset")))
        major, minor = self.p.version_tuple()
        start_date = local.strftime("%Y-%m-%d") if (major, minor) >= (7, 10) else local.strftime("%b/%d/%Y").lower()

        script = expiry_script(name, ssid)
        params = {"start-date": start_date, "start-time": local.strftime("%H:%M:%S"),
                  "interval": "0s", "on-event": script}
        existing = next((r for r in safe(lambda: self.ros.print(SCHED), []) if r.get("name") == tag), None)
        label = f"Expiration de « {ssid} » programmée sur le routeur le {start_date} à {params['start-time']}"
        if existing:
            diff = {k: v for k, v in params.items() if not _same(existing.get(k), v)}
            if not diff:
                return []
            return [Change(label, SCHED, "set", diff, target_id=existing[".id"],
                           before={k: existing.get(k, "") for k in diff})]
        return [Change(label, SCHED, "add", {"name": tag, "comment": "netManager", **params})]

    # ------------------------------------------------------------ liste d'accès (listes blanches / noires)
    def acl(self) -> list[WifiAccessRule]:
        return [WifiAccessRule(
            remote_id=str(r.get(".id")), position=i, action=str(r.get("action") or "accept"), mac=acl_mac(r),
            ssid=acl_ssid(r.get("ssid-regexp")), ssid_regexp=_txt(r.get("ssid-regexp")), comment=_txt(r.get("comment")),
            disabled=ros_bool(r.get("disabled")), conditions=acl_conditions(r),
        ) for i, r in enumerate(safe(lambda: self.ros.print(ACL), []))]

    def op_acl_set(self, op: dict[str, Any]) -> list[Change]:
        """Liste d'un SSID (ou de tous les SSID : ssid absent) amenée à l'état voulu.

        default « reject » : liste blanche — les MAC listées sont autorisées, une règle générale rejette les autres
        (placée en fin de liste). default « accept » : liste noire ou simple liste — seules les MAC listées en
        « reject » sont refusées. Les règles portant d'autres critères (interface, horaire, signal) et le blocage
        d'expiration d'un SSID temporaire ne sont jamais modifiés. Nouvelles règles MAC : en tête de liste (ou juste
        avant la règle générale de la liste blanche), car la première règle qui s'applique l'emporte."""
        ssid = op.get("ssid") or None
        whitelist = ssid is not None and op.get("default") == "reject"
        label = f"Liste d'accès « {ssid} »" if ssid else "Liste d'accès (tous les SSID)"
        wanted: dict[str, dict[str, Any]] = {}
        for e in op.get("entries") or []:
            mac = str(e.get("mac") or "").strip().upper().replace("-", ":")
            if not MAC_RE.fullmatch(mac):
                raise PluginError(f"Adresse MAC invalide : {e.get('mac')}")
            wanted[mac] = {"action": e.get("action") or ("accept" if whitelist else "reject"),
                           "comment": str(e.get("comment") or "").strip(), "disabled": not e.get("enabled", True)}

        rows = self.ros.print(ACL)
        index = {r.get(".id"): i for i, r in enumerate(rows)}
        scope = [r for r in rows if acl_ssid(r.get("ssid-regexp")) == ssid and not acl_conditions(r)
                 and not str(r.get("comment") or "").startswith("nm-expire-")]
        rx = next((r.get("ssid-regexp") for r in scope if r.get("ssid-regexp")), None) or (acl_regexp(ssid) if ssid else None)
        catch_alls = [r for r in scope if ssid and acl_mac(r) is None and r.get("action") == "reject"]
        removes: list[Change] = []
        updates: list[Change] = []
        removed: set[str] = set()

        def drop(r: dict[str, Any], why: str) -> None:
            removed.add(r[".id"])
            removes.append(Change(f"{label} : {why}", ACL, "remove", {}, target_id=r[".id"],
                                  before={k: v for k, v in r.items() if not k.startswith(".")}))

        catch = catch_alls[0] if whitelist and catch_alls else None
        for r in catch_alls:
            if r is not catch:
                drop(r, "retrait du rejet des appareils non listés")

        kept: dict[str, dict[str, Any]] = {}
        for r in scope:
            mac = acl_mac(r)
            if not mac:
                continue
            if mac not in wanted or mac in kept:
                drop(r, f"retrait de {mac}")
                continue
            kept[mac] = r
            w = wanted[mac]
            cur = {"action": r.get("action"), "comment": str(r.get("comment") or ""), "disabled": ros_bool(r.get("disabled"))}
            diff = {k: v for k, v in w.items() if cur[k] != v}
            if diff:
                what = {"accept": "autorisé", "reject": "refusé"}.get(w["action"], w["action"])
                updates.append(Change(f"{label} : {mac} {what}" + (" (désactivé)" if w["disabled"] else ""), ACL, "set",
                                      diff, target_id=r[".id"], before={k: cur[k] for k in diff}))
            if catch and w["action"] == "accept" and index[r[".id"]] > index[catch[".id"]]:
                # autorisation placée après le rejet général : sans effet tant qu'elle n'est pas remontée
                updates.append(Change(f"{label} : {mac} remonté avant le rejet des appareils non listés", ACL, "call",
                                      {"numbers": r[".id"], "destination": catch[".id"]}, command="move"))

        anchor = catch[".id"] if catch else next((r[".id"] for r in rows if r[".id"] not in removed), None)
        adds: list[Change] = []
        for mac, w in wanted.items():
            if mac in kept:
                continue
            params: dict[str, Any] = {"mac-address": mac, "action": w["action"]}
            if rx:
                params["ssid-regexp"] = rx
            if w["comment"]:
                params["comment"] = w["comment"]
            if w["disabled"]:
                params["disabled"] = True
            if anchor:
                params["place-before"] = anchor
            what = {"accept": "autoriser", "reject": "refuser"}.get(w["action"], w["action"])
            adds.append(Change(f"{label} : {what} {mac}" + (f" ({w['comment']})" if w["comment"] else ""), ACL, "add", params))
        if whitelist and not catch:
            adds.append(Change(f"{label} : rejet des appareils non listés (liste blanche)", ACL, "add",
                               {"ssid-regexp": rx, "action": "reject", "comment": f"netManager : liste blanche {ssid}"}))
        return removes + updates + adds

    def op_manager_enable(self, op: dict[str, Any]) -> list[Change]:
        rows = self.ros.print(MGR)
        if rows and ros_bool(rows[0].get("enabled")):
            return []
        return [Change("Activation du gestionnaire CAPsMAN", MGR, "set", {"enabled": True}, before={"enabled": False})]

    def op_cap_enable(self, op: dict[str, Any]) -> list[Change]:
        """Exécuté sur la borne : la passe en mode CAP vers le contrôleur."""
        wlans = [r.get("name") for r in self.ros.print("/interface/wireless") if r.get("name")]
        if not wlans:
            raise PluginError("Aucune interface wireless sur cet équipement")
        bridges = safe(lambda: self.ros.print("/interface/bridge"), [])
        current = (safe(lambda: self.ros.print(CAP), [{}]) or [{}])[0]
        params: dict[str, Any] = {"enabled": True, "interfaces": join_list(wlans),
                                  "caps-man-addresses": op["controller"]}
        if bridges:
            params["discovery-interfaces"] = bridges[0]["name"]
            params["bridge"] = bridges[0]["name"]
        diff = {k: v for k, v in params.items() if not _same(current.get(k), v)}
        if not diff:
            return []
        return [Change(f"Passage en mode CAP vers {op['controller']}", CAP, "set", diff,
                       before={k: current.get(k, "") for k in diff})]
