"""CAPsMAN « legacy » (/caps-man) : bornes, clients, SSID et SSID temporaires.

Le plug-in pilote le contrôleur (RB4011), jamais les bornes directement — sauf pour
l'adoption, où la borne est passée en mode CAP (op ``cap.enable``).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from netmanager_engine.sdk import Change, PluginError, WifiAp, WifiClient, WifiSsid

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


def parse_gmt_offset(value: Any) -> int:
    if isinstance(value, int):
        return value
    m = re.match(r"\s*([+-])?(\d{1,2}):(\d{2})", str(value or ""))
    if not m:
        return 0
    seconds = int(m.group(2)) * 3600 + int(m.group(3)) * 60
    return -seconds if m.group(1) == "-" else seconds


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

    def op_ssid_delete(self, op: dict[str, Any]) -> list[Change]:
        name = op["name"]
        tag = expiry_tag(name)
        changes = self._provisioning(name, add=False)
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
        """Filet de sécurité : tâche planifiée sur le routeur qui bloque le SSID à l'échéance,
        même si netManager est arrêté."""
        name, ssid = op["name"], op["ssid"]
        tag = expiry_tag(name)
        at = datetime.fromisoformat(str(op["at"]).replace("Z", "+00:00"))
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        clock = (safe(lambda: self.ros.print("/system/clock"), [{}]) or [{}])[0]
        local = at.astimezone(timezone.utc).replace(tzinfo=None) + timedelta(seconds=parse_gmt_offset(clock.get("gmt-offset")))
        major, minor = self.p.version_tuple()
        start_date = local.strftime("%Y-%m-%d") if (major, minor) >= (7, 10) else local.strftime("%b/%d/%Y").lower()

        rx = ros_quote("^" + re.escape(ssid) + "$")
        add = f'/caps-man access-list add ssid-regexp="{rx}" action=reject comment="{tag}"'
        script = (f':if ([:len [/caps-man access-list find]] > 0) do={{{add} place-before=0}} else={{{add}}}; '
                  f'/system scheduler remove [find name="{tag}"]')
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
