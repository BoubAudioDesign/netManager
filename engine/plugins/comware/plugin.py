"""Plug-in Comware : HP 5130 (Comware 7) et, au mieux, 3Com 4500 (Comware 3)."""
from __future__ import annotations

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
from netmanager_engine.sdk.cli import CliPlugin, cli_change, mikrotik_board, norm_mac, parse_kv, parse_uptime_words

from .parsers import (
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
    parse_mac_table,
    parse_poe,
    parse_version,
)

POE_MODES = ("auto-on", "forced-on", "off")


def _block(iface: str, cmds: list[str]) -> list[str]:
    return [f"interface {iface}", *cmds, "quit"]


def _permit(vids: set[int], undo: bool = False) -> list[str]:
    prefix = "undo port trunk permit vlan" if undo else "port trunk permit vlan"
    return [f"{prefix} {chunk}" for chunk in format_vid_lists(vids)] if vids else []


class ComwarePlugin(CliPlugin):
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
        )

    def neighbors(self) -> list[Neighbor]:
        out = []
        for n in parse_lldp_verbose(self.try_run("display lldp neighbor-information verbose")):
            platform, board = mikrotik_board(n.get("descr"))
            out.append(Neighbor(
                interface=n["local"], identity=n.get("name") or None, address=n.get("address"),
                mac=norm_mac(n.get("chassis")), platform=platform, board=board,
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
        uplinks = self._uplinks(cfg)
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
                mode=("routed" if mgmt else "trunk" if ic.link_type in ("trunk", "hybrid") else "access") if physical else "none",
                pvid=ic.pvid if physical and not mgmt else None,
                tagged_vlans=sorted(ic.tagged) if physical else [],
                is_uplink=name in uplinks,
                poe_supported=pe is not None,
                poe_mode=("auto-on" if pe["enabled"] else "off") if pe else None,
                poe_status=pe.get("status") if pe else None,
                poe_power_w=pe.get("power") if pe else None,
                rx_bytes=c.get("rx_bytes"), tx_bytes=c.get("tx_bytes"),
            ))
        return out

    def vlans(self) -> list[Vlan]:
        cfg = self.config()
        out = []
        for vid in sorted(cfg.vlans):
            untagged = sorted(n for n, i in cfg.interfaces.items() if is_physical(n) and i.pvid == vid)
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
            "port.set_access": self.op_set_access,
            "port.set_trunk": self.op_set_trunk,
            "vlan.propagate": self.op_vlan_propagate,
            "vlan.ensure": self.op_vlan_propagate,
            "poe.set": self.op_poe_set,
            "poe.cycle": self.op_poe_cycle,
        }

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
        vids = {int(v) for v in op.get("vlans", [])}
        native = int(op["native"]) if op.get("native") else None
        pvid = native or (ic.trunk_pvid if ic.link_type == "trunk" else 1)
        wanted = vids | ({native} if native else set())
        pre, rb_vlans = self._ensure_vlans(cfg, wanted)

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
            port_cmds = (["port link-type access"] if ic.link_type == "hybrid" else []) + ["port link-type trunk"]
            if 1 not in wanted:
                port_cmds.append("undo port trunk permit vlan 1")
            port_cmds += _permit(wanted) + [f"port trunk pvid vlan {pvid}"]
            rb_cmds = _block(name, self._restore(ic))
        label = ", ".join(map(str, sorted(vids))) or "—"
        return [cli_change(f"{name} : trunk VLAN {label}" + (f" (natif {native})" if native else ""),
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
        for port in sorted(cfg.trunk_ports()):
            ic = cfg.iface(port)
            if ic.link_type != "trunk":
                continue
            add = vids - ic.trunk_permit
            if add:
                changes.append(cli_change(f"{port} : VLAN {', '.join(map(str, sorted(add)))} autorisés (taggés)",
                                          _block(port, _permit(add)), _block(port, _permit(add, undo=True))))
        return changes

    def op_poe_set(self, op: dict[str, Any]) -> list[Change]:
        name, mode = full_name(op["interface"]), op["mode"]
        if mode not in POE_MODES:
            raise PluginError(f"Mode PoE invalide : {mode}")
        poe = parse_poe(self.try_run("display poe interface"))
        if name not in poe:
            raise PluginError(f"PoE non disponible sur {name}")
        want = mode != "off"
        if poe[name]["enabled"] == want:
            return []
        on, off = _block(name, ["poe enable"]), _block(name, ["undo poe enable"])
        return [cli_change(f"PoE {name} : {'activé' if want else 'désactivé'}", on if want else off, off if want else on)]

    def op_poe_cycle(self, op: dict[str, Any]) -> list[Change]:
        name = full_name(op["interface"])
        if name not in parse_poe(self.try_run("display poe interface")):
            raise PluginError(f"PoE non disponible sur {name}")
        return [
            cli_change(f"Coupure PoE {name}", _block(name, ["undo poe enable"]), _block(name, ["poe enable"])),
            Change("Attente", "", "wait", {"seconds": int(op.get("duration", 5))}),
            cli_change(f"Rétablissement PoE {name}", _block(name, ["poe enable"])),
        ]
