"""Plug-in Comware : HP 5130 (Comware 7) et, au mieux, 3Com 4500 (Comware 3)."""
from __future__ import annotations

import re
from typing import Any, Callable

from netmanager_engine.sdk import (
    Capability,
    Change,
    DeviceFacts,
    DeviceState,
    GuardrailError,
    Interface,
    MacEntry,
    Neighbor,
    PluginError,
    Vlan,
)
from netmanager_engine.sdk.cli import (
    CliPlugin,
    cli_change,
    mikrotik_board,
    neighbor_identity,
    norm_mac,
    parse_kv,
    parse_uptime_words,
    radius_params,
    snmp_params,
)

from .parsers import (
    POE_GLOBAL_FLAGS,
    ComwareConfig,
    IfaceCfg,
    format_vid_lists,
    full_name,
    iface_kind,
    is_physical,
    parse_brief,
    parse_current_config,
    parse_interface_counters,
    parse_lldp_verbose,
    parse_mac_auth_connections,
    parse_mac_table,
    parse_poe,
    parse_version,
    family_of_model,
    parse_boot_loader,
    parse_dir,
    release_of,
)

YES_NO = r"\[Y/N\]\s*:?\s*$"

POE_MODES = ("auto-on", "forced-on", "off")
PRIO_LABELS = {"low": "basse", "high": "haute", "critical": "critique"}
MAC_AUTH_SCHEME = "netmanager"

# Options PoE globales exposées à l'interface (formulaire généré à partir de cette description)
POE_GLOBAL_OPTIONS = [
    {"key": "utilization_threshold", "type": "int", "min": 1, "max": 99, "default": 80,
     "label": "Seuil d'alerte de consommation (%)",
     "hint": "Alerte lorsque la puissance consommée dépasse ce pourcentage du budget PoE"},
    {"key": "priority_policy", "type": "bool", "default": False,
     "label": "Gestion de la puissance par priorité",
     "hint": "Budget dépassé : les ports de priorité basse sont coupés en premier, les ports critiques en dernier"},
    {"key": "legacy", "type": "bool", "default": False,
     "label": "Détection des appareils non standard",
     "hint": "Alimente aussi les appareils antérieurs à la norme 802.3af (pré-standard)"},
    {"key": "fast_on", "type": "bool", "default": False,
     "label": "Alimentation rapide au démarrage",
     "hint": "Les appareils restent alimentés pendant le redémarrage du switch"},
    {"key": "high_inrush", "type": "bool", "default": False,
     "label": "Autoriser les courants d'appel élevés",
     "hint": "Pour les appareils qui consomment un pic de courant à la mise sous tension"},
    {"key": "reset", "type": "bool", "default": False,
     "label": "Réinitialiser le PoE au redémarrage du switch"},
]


FW_ERROR_RE = re.compile(r"^\s*(?:Error:.*|%\s*(?!Total\b)\w.*|.*\b(?:failed|failure|timed out|timeout|not supported|"
                         r"insufficient|no enough|not enough|cannot|can't|invalid|doesn't exist|does not exist|not exist)\b.*)$", re.I | re.M)


def _fw_error(output: str | None) -> str | None:
    """Première ligne d'erreur d'une commande de firmware (téléchargement, installation, suppression). Les
    questions de confirmation (« The file cannot be restored. Delete …? [Y/N] ») ne sont pas des erreurs."""
    text = "\n".join(ln for ln in (output or "").splitlines() if "[Y/N]" not in ln.upper())
    m = FW_ERROR_RE.search(text)
    return m.group(0).strip()[:300] if m else None


def _block(iface: str, cmds: list[str]) -> list[str]:
    return [f"interface {iface}", *cmds, "quit"]


def _permit(vids: set[int], undo: bool = False) -> list[str]:
    prefix = "undo port trunk permit vlan" if undo else "port trunk permit vlan"
    return [f"{prefix} {chunk}" for chunk in format_vid_lists(vids)] if vids else []


class ComwarePlugin(CliPlugin):
    SAVE_COMMAND = "save force"
    EXPORT_COMMAND = "display current-configuration"
    name = "comware"
    device_type = "hp_comware"
    capabilities = frozenset({Capability.DISCOVERY, Capability.PORTS, Capability.VLANS,
                              Capability.TRUNK, Capability.POE})

    # ------------------------------------------------------------ lecture
    def config(self) -> ComwareConfig:
        return parse_current_config(self.run("display current-configuration"))

    def brief(self) -> dict:
        return parse_brief(self.try_run("display interface brief") or self.try_run("display brief interface"))

    def facts(self) -> DeviceFacts:
        ver = parse_version(self.run("display version"))
        manu = parse_kv(self.try_run("display device manuinfo"))
        return DeviceFacts(
            identity=self.config().sysname or "",
            vendor=ver.get("vendor", "HPE"),
            model=ver.get("model", ""),
            serial=manu.get("DEVICE_SERIAL_NUMBER") or None,
            os_version=ver.get("version", ""),
            os_major=ver.get("major"),
            uptime_seconds=parse_uptime_words(ver.get("uptime", "")),
            mac=norm_mac(manu.get("MAC_ADDRESS")),
            role="switch",
            driver=f"comware{ver.get('major') or ''}",
            extra={"mac_auth_supported": (ver.get("major") or 0) >= 7,
                   "mac_auth_multi_vlan_supported": (ver.get("major") or 0) >= 7, "poe": self.poe_info(),
                   "mac_auth_issue": self.mac_auth_issue(self.config()),
                   "snmp_configurable": True, "config_save": True,
                   # mise à jour du firmware depuis netManager (image .ipe par TFTP), Comware 7 seulement
                   "firmware_upgrade": (ver.get("major") or 0) >= 7,
                   # VLAN d'un trunk = liste « port trunk permit vlan », PVID compris s'il y est autorisé
                   "trunk_permit_list": True},
        )

    # ------------------------------------------------------------ firmware (moteur : netmanager_engine.firmware)
    firmware_extension = ".ipe"

    def firmware_status(self) -> dict[str, Any]:
        """Version en service, famille d'images attendue, images de démarrage et contenu de la flash (relus)."""
        ver = parse_version(self.cli.send_command("display version"))
        flash = parse_dir(self.cli.send_command("dir"))
        return {
            "version": ver.get("version"), "release": release_of(ver.get("version")),
            "family": family_of_model(ver.get("model")), "model": ver.get("model"),
            "boot": parse_boot_loader(self.cli.send_command("display boot-loader")),
            "files": flash["files"], "free": flash["free"], "total": flash["total"],
        }

    def firmware_save(self) -> None:
        """`save force` : configuration courante enregistrée comme configuration de démarrage."""
        out = self.cli.save()
        if error := _fw_error(out):
            raise PluginError(f"Enregistrement refusé : {error}")

    def _interact(self, command: str, answers: list[tuple[str, str]], **kw: Any) -> str:
        """Commande interactive passée en vue utilisateur (<SW>) : après `save force`, netmiko laisse la session
        en vue système ([SW]), où `boot-loader`, `tftp`, `delete` et `reboot` n'existent pas (constaté sur SW-MAIN-5)."""
        handle = getattr(self.cli, "handle", None)
        if handle is not None and handle.check_config_mode():
            handle.exit_config_mode()  # « return »
        return self.cli.interact(command, answers, **kw)

    def firmware_fetch(self, server: str, name: str, timeout: float, tick: Callable[[], None] | None = None,
                       on_output: Callable[[str], None] | None = None) -> str:
        """Le switch télécharge `name` depuis le serveur TFTP vers la racine de sa flash."""
        out = self._interact(f"tftp {server} get {name} flash:/{name}", [(r"overwrite.*" + YES_NO, "Y"), (YES_NO, "Y")],
                             timeout=timeout, on_output=on_output, tick=tick)
        if error := _fw_error(out):
            raise PluginError(f"Téléchargement TFTP en échec : {error}")
        return out

    def firmware_install(self, name: str, timeout: float = 1800, tick: Callable[[], None] | None = None,
                         on_output: Callable[[str], None] | None = None) -> str:
        """Vérifie et décompresse l'image IPE, puis la désigne comme image de démarrage principale de tous
        les membres (IRF compris) : `boot-loader file flash:/X.ipe all main`."""
        out = self._interact(f"boot-loader file flash:/{name} all main", [(YES_NO, "Y")],
                                timeout=timeout, on_output=on_output, tick=tick)
        if error := _fw_error(out):
            raise PluginError(f"Installation refusée par le switch : {error}")
        return out

    def firmware_delete(self, name: str) -> None:
        """Supprime définitivement un fichier de la flash (sans corbeille)."""
        out = self._interact(f"delete /unreserved flash:/{name}", [(YES_NO, "Y")], timeout=120)
        if error := _fw_error(out):
            raise PluginError(f"Suppression de {name} refusée : {error}")

    def firmware_reboot(self) -> str:
        """Redémarre le switch (configuration déjà enregistrée juste avant : pas de nouvel enregistrement)."""
        return self._interact("reboot", [(r"save current configuration.*" + YES_NO, "N"), (YES_NO, "Y")],
                              final=r"reboot the device.*" + YES_NO, timeout=180, disconnect_ok=True)

    @staticmethod
    def mac_auth_issue(cfg: ComwareConfig) -> str | None:
        """Prérequis globaux manquants alors que des ports sont en authentification MAC : sans eux, le switch
        n'envoie aucune requête RADIUS (ports configurés mais inopérants, devices laissés dans le VLAN du port)."""
        if not any(i.mac_auth for i in cfg.interfaces.values()):
            return None
        missing = []
        if not cfg.mac_auth_global:
            missing.append("authentification MAC désactivée globalement (« mac-authentication »)")
        if MAC_AUTH_SCHEME not in cfg.radius_schemes:
            missing.append(f"schéma RADIUS « {MAC_AUTH_SCHEME} » absent")
        if MAC_AUTH_SCHEME not in cfg.domains:
            missing.append(f"domaine « {MAC_AUTH_SCHEME} » absent")
        if cfg.mac_auth_domain != MAC_AUTH_SCHEME:
            missing.append(f"domaine d'authentification MAC différent de « {MAC_AUTH_SCHEME} »")
        if not missing:
            return None
        return "Ports en authentification MAC inopérants : " + " ; ".join(missing) + "."

    # ------------------------------------------------------------ PoE
    def _model_has_poe(self) -> bool:
        return "poe" in parse_version(self.run("display version")).get("model", "").lower()

    def _poe_ports(self, cfg: ComwareConfig) -> set[str]:
        """Ports PoE : listés par `display poe interface`, déjà configurés, ou — PoE encore
        désactivé partout (« PoE is disabled ») — ports cuivre d'un modèle PoE."""
        rows = parse_poe(self.try_run("display poe interface"))
        ports = set(rows) | {n for n, i in cfg.interfaces.items() if i.poe or i.poe_priority or i.poe_max_mw}
        if self._model_has_poe():
            ports |= {n for n in [*cfg.interfaces, *self.brief()] if n.startswith("GigabitEthernet")}
        return ports

    def poe_info(self) -> dict[str, Any] | None:
        cfg = self.config()
        ports = self._poe_ports(cfg)
        if not ports:
            return None
        pse = parse_kv(self.try_run("display poe pse"))

        def watts(*words: str) -> float | None:
            for k, v in pse.items():
                if all(w in k.lower() for w in words) and (m := re.match(r"\s*([\d.]+)", v)):
                    return float(m.group(1))
            return None

        current = {o["key"]: cfg.poe_global.get(o["key"], o["default"]) for o in POE_GLOBAL_OPTIONS}
        return {
            "supported": True,
            "ports": len(ports),
            "enabled_ports": sum(1 for p in ports if cfg.iface(p).poe),
            "budget_w": watts("max", "power"),
            "used_w": watts("current", "power") or watts("power", "consum"),
            "global": current,
            "options": POE_GLOBAL_OPTIONS,
            "port_options": ["priority", "max_power"],
            "max_power_range_w": [1, 30],
        }

    def op_poe_global(self, op: dict[str, Any]) -> list[Change]:
        cfg = self.config()
        settings = op.get("settings") or {}
        cmds: list[str] = []
        rb: list[str] = []
        for opt in POE_GLOBAL_OPTIONS:
            key = opt["key"]
            if key not in settings or settings[key] is None:
                continue
            cur = cfg.poe_global.get(key, opt["default"])
            new = settings[key]
            if opt["type"] == "int":
                new = int(new)
                if not opt["min"] <= new <= opt["max"]:
                    raise PluginError(f"{opt['label']} : valeur hors limites ({opt['min']}-{opt['max']})")
                if new == cur:
                    continue
                cmds.append(f"poe utilization-threshold {new}")
                rb.append(f"poe utilization-threshold {cur}" if key in cfg.poe_global else "undo poe utilization-threshold")
            else:
                new = bool(new)
                if new == bool(cur):
                    continue
                on = next(line for line, k in POE_GLOBAL_FLAGS.items() if k == key)
                cmds.append(on if new else f"undo {on}")
                rb.append(f"undo {on}" if new else on)
        changes = [cli_change("Options PoE globales", cmds, rb)] if cmds else []

        if op.get("enable_all") or op.get("disable_all"):
            want = bool(op.get("enable_all"))
            targets = sorted(p for p in self._poe_ports(cfg) if cfg.iface(p).poe != want)
            if targets:
                block = lambda line: [c for p in targets for c in _block(p, [line])]  # noqa: E731
                changes.append(cli_change(f"PoE {'activé' if want else 'désactivé'} sur {len(targets)} port(s)",
                                          block("poe enable" if want else "undo poe enable"),
                                          block("undo poe enable" if want else "poe enable")))
        return changes

    def neighbors(self) -> list[Neighbor]:
        out = []
        for n in parse_lldp_verbose(self.try_run("display lldp neighbor-information verbose")):
            platform, board = mikrotik_board(n.get("descr"))
            out.append(Neighbor(
                interface=n["local"], identity=neighbor_identity(n.get("name"), n.get("chassis")),
                address=n.get("address"), mac=norm_mac(n.get("chassis")) or norm_mac(n.get("port")),
                platform=platform, board=board,
                remote_interface=n.get("port"),
            ))
        return out

    def _uplinks(self, cfg: ComwareConfig | None = None) -> set[str]:
        return self.uplink_ports((cfg or self.config()).trunk_ports(), self.neighbors())

    def interfaces(self) -> list[Interface]:
        cfg = self.config()
        brief = self.brief()
        counters = parse_interface_counters(self.try_run("display interface"))
        poe = parse_poe(self.try_run("display poe interface"))
        poe_ports = self._poe_ports(cfg)
        uplinks = self._uplinks(cfg)
        sessions = None  # None : sessions illisibles → VLAN actif déduit côté web
        if any(i.mac_auth for i in cfg.interfaces.values()):
            raw = self.try_run("display mac-authentication connection")
            sessions = parse_mac_auth_connections(raw) if raw.strip() else None
        names = list(dict.fromkeys([*brief.keys(), *cfg.interfaces.keys()]))
        out = []
        for pos, name in enumerate(names):
            physical = is_physical(name)
            kind = iface_kind(name)
            if not physical and kind not in ("vlan", "bond"):
                continue
            st = brief.get(name)
            ic = cfg.iface(name)
            c = counters.get(name, {})
            pe = poe.get(name)
            mgmt = name.startswith("M-GigabitEthernet")
            out.append(Interface(
                name=name, type=kind, mac=c.get("mac"), position=pos, physical=physical,
                admin_up=not ic.shutdown and not (st.admin_down if st else False),
                oper_up=bool(st and st.up),
                speed_mbps=st.speed_mbps if st and st.up else None,
                comment=ic.description,
                mode=("routed" if mgmt else "trunk" if ic.link_type in ("trunk", "hybrid") and not ic.multi_vlan
                      else "access") if physical else "none",
                pvid=ic.pvid if physical and not mgmt else None,
                tagged_vlans=sorted(ic.permitted) if physical else [],
                is_uplink=name in uplinks,
                mac_auth=ic.mac_auth,
                mac_auth_multi_vlan=ic.mac_auth and ic.multi_vlan,
                active_vlans=sessions.get(name, []) if ic.mac_auth and sessions is not None else None,
                poe_supported=name in poe_ports,
                poe_mode=("auto-on" if ic.poe else "off") if name in poe_ports else None,
                poe_status=pe.get("status") if pe else ("disabled" if name in poe_ports and not ic.poe else None),
                poe_power_w=pe.get("power") if pe else None,
                poe_priority=(ic.poe_priority or "low") if name in poe_ports else None,
                poe_max_w=ic.poe_max_mw / 1000 if ic.poe_max_mw else None,
                rx_bytes=c.get("rx_bytes"), tx_bytes=c.get("tx_bytes"),
            ))
        return out

    def vlans(self) -> list[Vlan]:
        cfg = self.config()
        out = []
        for vid in sorted(cfg.vlans):
            # PVID d'un trunk non autorisé (absent de « port trunk permit vlan ») : le VLAN n'y passe pas
            untagged = sorted(n for n, i in cfg.interfaces.items() if is_physical(n) and i.pvid == vid
                              and (i.link_type != "trunk" or vid in i.trunk_permit))
            tagged = sorted(n for n, i in cfg.interfaces.items() if vid in i.tagged)
            out.append(Vlan(vid=vid, name=cfg.vlans[vid], tagged=tagged, untagged=untagged))
        return out

    def macs(self) -> list[MacEntry]:
        return [MacEntry(mac=mac, interface=port, vlan=vlan)
                for mac, vlan, port in parse_mac_table(self.try_run("display mac-address")) if mac]

    def collect(self) -> DeviceState:
        return DeviceState(facts=self.facts(), interfaces=self.interfaces(), vlans=self.vlans(),
                           macs=self.macs(), neighbors=self.neighbors())

    # ------------------------------------------------------------ écriture
    def handlers(self) -> dict[str, Callable[[dict[str, Any]], list[Change]]]:
        return {
            "port.set_admin": self.op_set_admin,
            "port.set_description": self.op_set_description,
            "port.set_access": self.op_set_access,
            "port.set_trunk": self.op_set_trunk,
            "vlan.propagate": self.op_vlan_propagate,
            "vlan.ensure": self.op_vlan_propagate,
            "poe.set": self.op_poe_set,
            "poe.cycle": self.op_poe_cycle,
            "poe.global": self.op_poe_global,
            "port.set_mac_auth": self.op_set_mac_auth,
            "mac_auth.ensure": self.op_mac_auth_ensure,
            "snmp.configure": self.op_snmp_configure,
        }

    @staticmethod
    def _to_multi_vlan(pvid: int) -> list[str]:
        """Port d'accès → hybride + VLAN par MAC (le PVID reste le VLAN des devices non authentifiés)."""
        cmds = ["port link-type hybrid", f"port hybrid vlan {pvid} untagged", f"port hybrid pvid vlan {pvid}"]
        if pvid != 1:
            cmds.append("undo port hybrid vlan 1")
        return cmds + ["mac-vlan enable"]

    def op_set_mac_auth(self, op: dict[str, Any]) -> list[Change]:
        """Authentification MAC Comware 7 : schéma RADIUS + domaine « netmanager », VLAN attribué
        par le RADIUS (Tunnel-Private-Group-Id).

        multi_vlan : port hybride avec VLAN par MAC, chaque device authentifié reçoit son propre VLAN.
        Sinon (port d'accès), le switch n'accepte que des devices d'un seul VLAN à la fois."""
        cfg = self.config()
        name, ic = self._iface(cfg, op["interface"])
        enabled = bool(op["enabled"])
        multi_now = ic.multi_vlan
        multi = enabled and bool(op["multi_vlan"] if op.get("multi_vlan") is not None else multi_now)
        if ic.mac_auth == enabled and multi == multi_now:
            # port déjà dans l'état voulu : seuls les prérequis globaux peuvent manquer (perdus au redémarrage…)
            return self.op_mac_auth_ensure(op) if enabled else []
        if enabled and ic.link_type != "access" and not multi_now:
            raise PluginError(f"{name} est en trunk : passez-le en accès avant d'activer l'authentification MAC")

        # Commandes du port. Le type de lien ne se change pas avec l'authentification MAC active.
        port: list[str] = []
        port_rb: list[str] = []
        if ic.mac_auth and (not enabled or multi != multi_now):
            port.append("undo mac-authentication")
        if enabled and (not ic.mac_auth or multi != multi_now):
            port_rb.append("undo mac-authentication")
        if multi != multi_now:
            pvid = ic.pvid
            if multi:
                port += self._to_multi_vlan(pvid)
                port_rb += ["undo mac-vlan enable", "port link-type access", f"port access vlan {ic.access_vlan}"]
            else:
                port += ["undo mac-vlan enable", "port link-type access", f"port access vlan {pvid}"]
                port_rb += [*self._restore(ic), "mac-vlan enable"]
        if enabled and (not ic.mac_auth or multi != multi_now):
            port.append("mac-authentication")
        if ic.mac_auth and (not enabled or multi != multi_now):
            port_rb.append("mac-authentication")
        on, off = _block(name, port), _block(name, port_rb)

        if not enabled:
            return [cli_change(f"{name} : authentification MAC désactivée", on, off)]
        mode = " multi-VLAN" if multi else ""
        if not ic.mac_auth:
            self._guard(name, op.get("force"), cfg)
        cmds, global_rb, server, secret = self._mac_auth_globals(cfg, op)
        if ic.mac_auth and not cmds:  # seul le mode change
            return [cli_change(f"{name} : authentification MAC{mode or ' VLAN unique'}", on, off)]
        label = f" (RADIUS {server})" if server else ""
        return [cli_change(f"{name} : authentification MAC{mode or ('' if not ic.mac_auth else ' VLAN unique')}{label}",
                           cmds + on, off + global_rb, mask=[secret] if secret else None)]

    def _mac_auth_globals(self, cfg: ComwareConfig, op: dict[str, Any]) -> tuple[list[str], list[str], str | None, str | None]:
        """Prérequis globaux de l'authentification MAC : schéma RADIUS, domaine, domaine par défaut de
        l'authentification MAC et activation globale. Seuls les éléments absents sont ajoutés.
        Retourne (commandes, annulation dans l'ordre inverse, serveur, secret à masquer)."""
        cmds: list[str] = []
        rb: list[str] = []
        server = secret = None
        if MAC_AUTH_SCHEME not in cfg.radius_schemes:
            server, secret = radius_params(op)
            cmds += [f"radius scheme {MAC_AUTH_SCHEME}", f"primary authentication {server} key simple {secret}",
                     "user-name-format without-domain", "quit"]
            rb.insert(0, f"undo radius scheme {MAC_AUTH_SCHEME}")
        if MAC_AUTH_SCHEME not in cfg.domains:
            cmds += [f"domain {MAC_AUTH_SCHEME}", f"authentication lan-access radius-scheme {MAC_AUTH_SCHEME}",
                     f"authorization lan-access radius-scheme {MAC_AUTH_SCHEME}", "accounting lan-access none", "quit"]
            rb.insert(0, f"undo domain {MAC_AUTH_SCHEME}")
        if cfg.mac_auth_domain != MAC_AUTH_SCHEME:
            cmds.append(f"mac-authentication domain {MAC_AUTH_SCHEME}")
            rb.insert(0, "undo mac-authentication domain" if cfg.mac_auth_domain is None
                      else f"mac-authentication domain {cfg.mac_auth_domain}")
        if not cfg.mac_auth_global:
            cmds.append("mac-authentication")
            rb.insert(0, "undo mac-authentication")
        if server is None and cmds:
            server = (op.get("radius") or {}).get("server")
        return cmds, rb, server, secret

    def op_mac_auth_ensure(self, op: dict[str, Any]) -> list[Change]:
        """Rétablit les prérequis globaux de l'authentification MAC (activation globale, domaine, schéma RADIUS),
        par exemple perdus au redémarrage d'un switch dont la configuration n'avait pas été enregistrée.
        Ne touche à aucun port."""
        cmds, rb, _server, secret = self._mac_auth_globals(self.config(), op)
        if not cmds:
            return []
        return [cli_change("Authentification MAC : réglages globaux (activation, domaine netmanager)", cmds, rb,
                           mask=[secret] if secret else None)]

    def op_snmp_configure(self, op: dict[str, Any]) -> list[Change]:
        """Supervision temps réel : agent SNMP v2c, communauté en lecture seule, traps vers netManager."""
        community, trap_host = snmp_params(op)
        cfg = self.config()
        lines = set(cfg.snmp)
        target = f"snmp-agent target-host trap address udp-domain {trap_host} params securityname {community}"
        version = next((s for s in cfg.snmp if s.startswith("snmp-agent sys-info version")), "")
        has_v2c = "v2c" in version or " all" in version
        if "snmp-agent" in lines and has_v2c and any(s.startswith(target) for s in cfg.snmp):
            return []
        cmds, rb = [], []
        if "snmp-agent" not in lines:
            cmds.append("snmp-agent")
            rb.insert(0, "undo snmp-agent")
        if not has_v2c:
            cmds.append("snmp-agent sys-info version v2c v3")
            rb.insert(0, "undo snmp-agent sys-info version v2c")
        # la communauté est stockée chiffrée dans la configuration : on la (ré)écrit toujours
        cmds.append(f"snmp-agent community read simple {community}")
        rb.insert(0, f"undo snmp-agent community {community}")
        cmds.append(f"{target} v2c")
        rb.insert(0, f"undo {target}")
        return [cli_change(f"Supervision SNMP : lecture seule + traps vers {trap_host}", cmds, rb, mask=[community])]

    def _iface(self, cfg: ComwareConfig, name: str) -> tuple[str, IfaceCfg]:
        name = full_name(name)
        if name not in cfg.interfaces and name not in self.brief():
            raise PluginError(f"Interface introuvable : {name}")
        return name, cfg.iface(name)

    def _guard(self, name: str, force: bool | None, cfg: ComwareConfig) -> None:
        if not force and name in self._uplinks(cfg):
            raise GuardrailError(f"{name} est un port montant / trunk : confirmation renforcée requise")

    @staticmethod
    def _ensure_vlans(cfg: ComwareConfig, vids: set[int], names: dict[int, str] | None = None) -> tuple[list[str], list[str]]:
        cmds, rb = [], []
        for v in sorted(vids - set(cfg.vlans)):
            name = (names or {}).get(v)
            cmds += [f"vlan {v}"] + ([f"name {name[:31]}"] if name else []) + ["quit"]
            rb.append(f"undo vlan {v}")
        return cmds, rb

    @staticmethod
    def _restore(ic: IfaceCfg) -> list[str]:
        """Commandes rétablissant la configuration VLAN d'origine du port."""
        if ic.link_type == "trunk":
            return ["port link-type access", "port link-type trunk", "undo port trunk permit vlan 1",
                    *_permit(ic.trunk_permit), f"port trunk pvid vlan {ic.trunk_pvid}"]
        if ic.link_type == "hybrid":
            cmds = ["port link-type access", "port link-type hybrid"]
            cmds += [f"port hybrid vlan {c} tagged" for c in format_vid_lists(ic.hybrid_tagged)]
            cmds += [f"port hybrid vlan {c} untagged" for c in format_vid_lists(ic.hybrid_untagged)]
            return cmds + [f"port hybrid pvid vlan {ic.hybrid_pvid}"]
        return ["port link-type access", f"port access vlan {ic.access_vlan}"]

    def op_set_description(self, op: dict[str, Any]) -> list[Change]:
        """Nom (description) du port sur l'équipement ; vide : supprimé."""
        cfg = self.config()
        name, ic = self._iface(cfg, op["interface"])
        want, old = str(op.get("description") or "").strip()[:80], ic.description or ""
        if old == want:
            return []
        cmd = lambda d: f"description {d}" if d else "undo description"  # noqa: E731
        return [cli_change(f"{name} : nom « {want or '—'} »", _block(name, [cmd(want)]), _block(name, [cmd(old)]))]

    def op_set_admin(self, op: dict[str, Any]) -> list[Change]:
        cfg = self.config()
        name, ic = self._iface(cfg, op["interface"])
        enabled = bool(op["enabled"])
        if not enabled:
            self._guard(name, op.get("force"), cfg)
        st = self.brief().get(name)
        currently_enabled = not ic.shutdown and not (st.admin_down if st else False)
        if currently_enabled == enabled:
            return []
        on, off = _block(name, ["undo shutdown"]), _block(name, ["shutdown"])
        return [cli_change(f"{'Activation' if enabled else 'Désactivation'} de {name}",
                           on if enabled else off, off if enabled else on)]

    def op_set_access(self, op: dict[str, Any]) -> list[Change]:
        cfg = self.config()
        name, ic = self._iface(cfg, op["interface"])
        vid = int(op["vlan"])
        self._guard(name, op.get("force"), cfg)
        pre, rb_vlans = self._ensure_vlans(cfg, {vid})
        if ic.multi_vlan:  # port multi-VLAN : on change le VLAN par défaut (PVID) sans quitter le mode hybride
            old = ic.hybrid_pvid
            if old == vid:
                return []
            cmds = [f"port hybrid vlan {vid} untagged", f"port hybrid pvid vlan {vid}", f"undo port hybrid vlan {old}"]
            rb = [f"port hybrid vlan {old} untagged", f"port hybrid pvid vlan {old}"]
            if vid not in ic.hybrid_untagged:
                rb.append(f"undo port hybrid vlan {vid}")
            return [cli_change(f"{name} : VLAN par défaut {vid} (multi-VLAN)", pre + _block(name, cmds),
                               _block(name, rb) + rb_vlans)]
        if ic.link_type == "access":
            if ic.access_vlan == vid:
                return []
            port_cmds = [f"port access vlan {vid}"]
        else:
            port_cmds = ["port link-type access", f"port access vlan {vid}"]
        return [cli_change(f"{name} : accès VLAN {vid}", pre + _block(name, port_cmds),
                           _block(name, self._restore(ic)) + rb_vlans)]

    def op_set_trunk(self, op: dict[str, Any]) -> list[Change]:
        cfg = self.config()
        name, ic = self._iface(cfg, op["interface"])
        self._guard(name, op.get("force"), cfg)
        if ic.multi_vlan:
            raise PluginError(f"{name} est en authentification MAC multi-VLAN : désactivez ce mode avant de passer en trunk")
        # « vlans » : liste exacte « port trunk permit vlan » ; le PVID n'y est ajouté que s'il est coché (sinon les
        # trames non taggées sont rejetées), comme dans la configuration du switch
        vids = {int(v) for v in op.get("vlans", [])}
        native = int(op["native"]) if op.get("native") else None
        pvid = native or (ic.trunk_pvid if ic.link_type == "trunk" else 1)
        wanted = set(vids)
        pre, rb_vlans = self._ensure_vlans(cfg, wanted | {pvid})

        if ic.link_type == "trunk":
            add, remove = wanted - ic.trunk_permit, ic.trunk_permit - wanted
            port_cmds = _permit(add) + _permit(remove, undo=True)
            if pvid != ic.trunk_pvid:
                port_cmds.append(f"port trunk pvid vlan {pvid}")
            if not port_cmds and not pre:
                return []
            rb = _permit(remove) + _permit(add, undo=True)
            if pvid != ic.trunk_pvid:
                rb.append(f"port trunk pvid vlan {ic.trunk_pvid}")
            rb_cmds = _block(name, rb) if rb else []
        else:
            # Comware refuse de changer le type de lien d'un port en authentification MAC : on la désactive d'abord
            # (rétablie en cas d'annulation) ; un trunk relie un équipement, pas un poste à authentifier
            mac_off = ["undo mac-authentication"] if ic.mac_auth else []
            port_cmds = mac_off + (["port link-type access"] if ic.link_type == "hybrid" else []) + ["port link-type trunk"]
            if 1 not in wanted:
                port_cmds.append("undo port trunk permit vlan 1")
            port_cmds += _permit(wanted) + [f"port trunk pvid vlan {pvid}"]
            rb_cmds = _block(name, self._restore(ic) + (["mac-authentication"] if ic.mac_auth else []))
        label = ", ".join(map(str, sorted(vids))) or "—"
        if pvid not in wanted:
            label += f" — PVID {pvid} non autorisé : trames non taggées rejetées"
        if ic.link_type != "trunk" and ic.mac_auth:
            label += " — authentification MAC désactivée (incompatible avec un trunk)"
        return [cli_change(f"{name} : trunk VLAN {label}" + (f" (PVID {native})" if native else ""),
                           pre + (_block(name, port_cmds) if port_cmds else []), rb_cmds + rb_vlans)]

    def op_vlan_propagate(self, op: dict[str, Any]) -> list[Change]:
        cfg = self.config()
        names: dict[int, str] = {}
        vids: set[int] = set()
        for item in op.get("vlans", []):
            vid = int(item["vid"] if isinstance(item, dict) else item)
            vids.add(vid)
            if isinstance(item, dict) and item.get("name"):
                names[vid] = item["name"]
        changes = []
        pre, rb = self._ensure_vlans(cfg, vids, names)
        if pre:
            changes.append(cli_change(f"Création des VLAN {', '.join(map(str, sorted(vids - set(cfg.vlans))))}", pre, rb))
        if op.get("rename"):
            for v in sorted(vids & set(cfg.vlans)):
                want, old = (names.get(v) or "")[:31], cfg.vlans.get(v)
                if want and (old or "") != want:
                    changes.append(cli_change(f"VLAN {v} : nom « {want} »", [f"vlan {v}", f"name {want}", "quit"],
                                              [f"vlan {v}", f"name {old}" if old else "undo name", "quit"]))
        selective = op.get("ports") is not None
        targets = sorted({full_name(str(p)) for p in op["ports"]}) if selective else sorted(cfg.trunk_ports())
        for port in targets:
            ic = cfg.iface(port)
            if ic.link_type == "trunk":
                add = vids - ic.trunk_permit
                if add:
                    changes.append(cli_change(f"{port} : VLAN {', '.join(map(str, sorted(add)))} autorisés (taggés)",
                                              _block(port, _permit(add)), _block(port, _permit(add, undo=True))))
            elif selective and ic.link_type == "hybrid":
                add = vids - set(ic.hybrid_tagged) - set(ic.hybrid_untagged)
                if add:
                    lists = format_vid_lists(add)
                    changes.append(cli_change(f"{port} : VLAN {', '.join(map(str, sorted(add)))} taggés (hybride)",
                                              _block(port, [f"port hybrid vlan {c} tagged" for c in lists]),
                                              _block(port, [f"undo port hybrid vlan {c}" for c in lists])))
            elif selective:
                raise PluginError(f"{port} est en mode accès : le passer en trunk avant d'y propager des VLAN")
        return changes

    def op_poe_set(self, op: dict[str, Any]) -> list[Change]:
        """PoE d'un port : activation (mode), priorité (low/high/critical), puissance maximale (W)."""
        name = full_name(op["interface"])
        cfg = self.config()
        if name not in self._poe_ports(cfg):
            raise PluginError(f"PoE non disponible sur {name}")
        ic = cfg.iface(name)
        cmds: list[str] = []
        rb: list[str] = []
        labels: list[str] = []
        if mode := op.get("mode"):
            if mode not in POE_MODES:
                raise PluginError(f"Mode PoE invalide : {mode}")
            want = mode != "off"
            if ic.poe != want:
                cmds.append("poe enable" if want else "undo poe enable")
                rb.append("undo poe enable" if want else "poe enable")
                labels.append("activé" if want else "désactivé")
        if prio := op.get("priority"):
            if prio not in ("low", "high", "critical"):
                raise PluginError(f"Priorité PoE invalide : {prio}")
            if prio != (ic.poe_priority or "low"):
                cmds.append(f"poe priority {prio}")
                rb.append(f"poe priority {ic.poe_priority}" if ic.poe_priority else "undo poe priority")
                labels.append(f"priorité {PRIO_LABELS.get(prio, prio)}")
        if op.get("max_power_w") is not None:
            mw = int(round(float(op["max_power_w"]) * 10)) * 100  # pas de 100 mW
            if not 1000 <= mw <= 30000:
                raise PluginError("Puissance maximale PoE : entre 1 et 30 W")
            if mw != ic.poe_max_mw:
                cmds.append(f"poe max-power {mw}")
                rb.append(f"poe max-power {ic.poe_max_mw}" if ic.poe_max_mw else "undo poe max-power")
                labels.append(f"max {mw / 1000:g} W")
        if not cmds:
            return []
        return [cli_change(f"PoE {name} : {', '.join(labels)}", _block(name, cmds), _block(name, list(reversed(rb))))]

    def op_poe_cycle(self, op: dict[str, Any]) -> list[Change]:
        name = full_name(op["interface"])
        if name not in self._poe_ports(self.config()):
            raise PluginError(f"PoE non disponible sur {name}")
        return [
            cli_change(f"Coupure PoE {name}", _block(name, ["undo poe enable"]), _block(name, ["poe enable"])),
            Change("Attente", "", "wait", {"seconds": int(op.get("duration", 5))}),
            cli_change(f"Rétablissement PoE {name}", _block(name, ["poe enable"])),
        ]
