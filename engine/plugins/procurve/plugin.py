"""Plug-in HP ProCurve (2510G-24 et famille) : lecture et configuration par CLI."""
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
    RunningConfig,
    compress_ports,
    parse_interfaces_brief,
    parse_lldp_detail,
    parse_lldp_summary_ports,
    parse_mac_table,
    parse_poe_brief,
    parse_port_counters,
    parse_running_config,
    parse_snmp_server,
    port_kind,
    speed_from_mode,
)

POE_MODES = ("auto-on", "forced-on", "off")


def _q(name: str | None) -> str:
    return '"' + (name or "").replace('"', "")[:32] + '"'


class ProcurvePlugin(CliPlugin):
    SAVE_COMMAND = "write memory"
    name = "procurve"
    device_type = "hp_procurve"
    capabilities = frozenset({Capability.DISCOVERY, Capability.PORTS, Capability.VLANS,
                              Capability.TRUNK, Capability.POE})

    # ------------------------------------------------------------ lecture
    def config(self) -> RunningConfig:
        return parse_running_config(self.run("show running-config"))

    def facts(self) -> DeviceFacts:
        system = parse_kv(self.run("show system"))
        local = parse_kv(self.try_run("show lldp info local-device"))
        descr = local.get("System Description", "")
        model = re.search(r"(?:ProCurve|HP|Aruba)\s+(\w+)\s+Switch\s+([\w-]+)", descr)
        version = system.get("Software revision") or (re.search(r"revision\s+([\w.]+)", descr) or [None, ""])[1]
        cpu = re.match(r"\d+", system.get("CPU Util (%)", ""))
        return DeviceFacts(
            identity=system.get("System Name") or local.get("System Name") or "",
            vendor="HP",
            model=f"{model.group(2)} ({model.group(1)})" if model else (descr.split(",")[0] if descr else "ProCurve"),
            serial=system.get("Serial Number") or None,
            os_version=version or "",
            os_major=None,
            uptime_seconds=parse_uptime_words(system.get("Up Time", "")),
            cpu_load=int(cpu.group(0)) if cpu else None,
            mac=norm_mac(system.get("Base MAC Addr") or local.get("Chassis Id")),
            role="switch",
            driver="procurve",
            extra={"rom": system.get("ROM Version"), "mac_auth_supported": True, "snmp_configurable": True, "config_save": True},
        )

    def neighbors(self) -> list[Neighbor]:
        ports = parse_lldp_summary_ports(self.try_run("show lldp info remote-device"))
        if not ports:
            return []
        detail = parse_lldp_detail(self.try_run(f"show lldp info remote-device {','.join(ports)}"))
        out = []
        for d in detail:
            platform, board = mikrotik_board(d.get("descr"))
            out.append(Neighbor(
                interface=d.get("local") or "",
                identity=neighbor_identity(d.get("name"), d.get("chassis")),
                address=d.get("address"),
                mac=norm_mac(d.get("chassis")) or norm_mac(d.get("port")),
                platform=platform,
                board=board,
                remote_interface=d.get("port"),
            ))
        return out

    def _uplinks(self, cfg: RunningConfig | None = None) -> set[str]:
        cfg = cfg or self.config()
        return self.uplink_ports(cfg.trunk_ports(), self.neighbors())

    def interfaces(self) -> list[Interface]:
        cfg = self.config()
        brief = parse_interfaces_brief(self.run("show interfaces brief"))
        all_ports = [p.port for p in brief]
        counters = parse_port_counters(self.try_run(f"show interfaces {compress_ports(all_ports)}")) if all_ports else {}
        poe = parse_poe_brief(self.try_run("show power-over-ethernet brief"))
        uplinks = self._uplinks(cfg)
        out = []
        for pos, p in enumerate(brief):
            tagged = cfg.tagged_vlans(p.port)
            c = counters.get(p.port, {})
            pe = poe.get(p.port)
            out.append(Interface(
                name=p.port,
                type=port_kind(p.type),
                mac=c.get("mac"),
                position=pos,
                admin_up=p.enabled,
                oper_up=p.up,
                speed_mbps=speed_from_mode(p.mode) if p.up else None,
                comment=cfg.names.get(p.port),
                mode="trunk" if tagged else "access",
                pvid=cfg.untagged_vlan(p.port),
                tagged_vlans=tagged,
                is_uplink=p.port in uplinks,
                mac_auth=p.port in cfg.mac_auth,
                poe_supported=pe is not None,
                poe_mode=(("auto-on" if pe["enabled"] else "off") if pe else None),
                poe_status=pe.get("status") if pe else None,
                poe_power_w=pe.get("power") if pe else None,
                rx_bytes=c.get("rx_bytes"),
                tx_bytes=c.get("tx_bytes"),
            ))
        return out

    def vlans(self) -> list[Vlan]:
        return [Vlan(vid=v.vid, name=v.name, tagged=sorted(v.tagged), untagged=sorted(v.untagged))
                for v in sorted(self.config().vlans.values(), key=lambda v: v.vid)]

    def macs(self) -> list[MacEntry]:
        return [MacEntry(mac=mac, interface=port, vlan=vlan)
                for mac, port, vlan in parse_mac_table(self.try_run("show mac-address"))]

    def collect(self) -> DeviceState:
        facts = self.facts()
        interfaces = self.interfaces()
        return DeviceState(facts=facts, interfaces=interfaces, vlans=self.vlans(), macs=self.macs(),
                           neighbors=self.neighbors())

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
            "port.set_mac_auth": self.op_set_mac_auth,
            "snmp.configure": self.op_snmp_configure,
        }

    def op_set_mac_auth(self, op: dict[str, Any]) -> list[Change]:
        """Authentification MAC (« MAC Authentication ») avec VLAN attribué par le RADIUS."""
        port, enabled = str(op["interface"]), bool(op["enabled"])
        self._port(port)
        cfg = self.config()
        on, off = f"aaa port-access mac-based {port}", f"no aaa port-access mac-based {port}"
        if (port in cfg.mac_auth) == enabled:
            return []
        if not enabled:
            return [cli_change(f"Port {port} : authentification MAC désactivée", [off], [on])]
        self._guard(port, op.get("force"))
        server, secret = radius_params(op)
        cmds: list[str] = []
        rb = [off]
        if server not in cfg.radius_hosts:
            cmds.append(f'radius-server host {server} key "{secret}"')
            rb.append(f"no radius-server host {server}")
        cmds.append(on)
        return [cli_change(f"Port {port} : authentification MAC (RADIUS {server})", cmds, rb, mask=[secret])]

    def op_snmp_configure(self, op: dict[str, Any]) -> list[Change]:
        """Supervision temps réel : communauté en lecture seule + destinataire des traps (link-change)."""
        community, trap_host = snmp_params(op)
        communities, receivers = parse_snmp_server(self.try_run("show snmp-server"))
        cmds, rb = [], []
        if community not in communities:
            cmds.append(f'snmp-server community "{community}" operator restricted')
            rb.insert(0, f'no snmp-server community "{community}"')
        if (trap_host, community) not in receivers:
            cmds.append(f'snmp-server host {trap_host} "{community}"')
            rb.insert(0, f'no snmp-server host {trap_host} "{community}"')
        if not cmds:
            return []
        return [cli_change(f"Supervision SNMP : lecture seule + traps vers {trap_host}", cmds, rb, mask=[community])]

    PORT_LINE = re.compile(r"^(?:no )?(?:interface (\S+) (?:enable|disable|power-over-ethernet)\b|aaa port-access mac-based (\S+)$)")

    def change_scope(self, change: Change) -> str | None:
        """ProCurve : commandes d'une ligne par port (« interface 5 disable », « aaa port-access mac-based 5 »…)."""
        cmds = (change.params.get("commands") or []) if change.action == "cli" else []
        ports = set()
        for cmd in cmds:
            m = self.PORT_LINE.match(cmd)
            if not m:
                return None
            ports.add(m.group(1) or m.group(2))
        return ports.pop() if len(ports) == 1 else None

    def _guard(self, port: str, force: bool | None) -> None:
        if not force and port in self._uplinks():
            raise GuardrailError(f"Le port {port} est un port montant / trunk : confirmation renforcée requise")

    def _port(self, port: str) -> Any:
        status = next((p for p in parse_interfaces_brief(self.run("show interfaces brief")) if p.port == port), None)
        if status is None:
            raise PluginError(f"Port introuvable : {port}")
        return status

    def op_set_admin(self, op: dict[str, Any]) -> list[Change]:
        port, enabled = str(op["interface"]), bool(op["enabled"])
        if not enabled:
            self._guard(port, op.get("force"))
        if self._port(port).enabled == enabled:
            return []
        on, off = f"interface {port} enable", f"interface {port} disable"
        return [cli_change(f"{'Activation' if enabled else 'Désactivation'} du port {port}",
                           [on if enabled else off], [off if enabled else on])]

    def op_set_description(self, op: dict[str, Any]) -> list[Change]:
        """Nom (description) du port sur l'équipement ; vide : supprimé."""
        port, want = str(op["interface"]), str(op.get("description") or "").strip()[:64]
        self._port(port)
        old = self.config().names.get(port) or ""
        if old == want:
            return []
        set_, clear = (lambda n: f"interface {port} name {_q(n)}"), f"no interface {port} name"
        return [cli_change(f"Port {port} : nom « {want or '—'} »", [set_(want) if want else clear],
                           [set_(old) if old else clear])]

    def _ensure_vlan(self, cfg: RunningConfig, vid: int, name: str | None = None) -> tuple[list[str], list[str]]:
        if vid in cfg.vlans:
            return [], []
        return [f"vlan {vid} name {_q(name or f'VLAN{vid}')}"], [f"no vlan {vid}"]

    def op_set_access(self, op: dict[str, Any]) -> list[Change]:
        port, vid = str(op["interface"]), int(op["vlan"])
        self._guard(port, op.get("force"))
        self._port(port)
        cfg = self.config()
        cmds, rb = self._ensure_vlan(cfg, vid)
        rb_tail = list(rb)
        rb = []
        current = cfg.untagged_vlan(port)
        if current != vid:
            cmds.append(f"vlan {vid} untagged {port}")
            rb.append(f"vlan {current} untagged {port}" if current else f"vlan {vid} no untagged {port}")
        for t in cfg.tagged_vlans(port):
            if t != vid:
                cmds.append(f"vlan {t} no tagged {port}")
                rb.append(f"vlan {t} tagged {port}")
        if not cmds:
            return []
        return [cli_change(f"Port {port} : accès VLAN {vid}", cmds, rb + rb_tail)]

    def op_set_trunk(self, op: dict[str, Any]) -> list[Change]:
        port = str(op["interface"])
        native = int(op["native"]) if op.get("native") else None
        vids = {int(v) for v in op.get("vlans", [])} - ({native} if native else set())
        self._guard(port, op.get("force"))
        self._port(port)
        cfg = self.config()
        cmds: list[str] = []
        rb_tail: list[str] = []
        for v in sorted(vids | ({native} if native else set())):
            c, r = self._ensure_vlan(cfg, v)
            cmds += c
            rb_tail += r
        rb: list[str] = []
        current_tagged = set(cfg.tagged_vlans(port))
        current_untagged = cfg.untagged_vlan(port)
        if native and native != current_untagged:
            cmds.append(f"vlan {native} untagged {port}")
            rb.append(f"vlan {current_untagged} untagged {port}" if current_untagged else f"vlan {native} no untagged {port}")
        elif not native and current_untagged:
            cmds.append(f"vlan {current_untagged} no untagged {port}")
            rb.append(f"vlan {current_untagged} untagged {port}")
        for v in sorted(vids - current_tagged):
            cmds.append(f"vlan {v} tagged {port}")
            rb.append(f"vlan {v} no tagged {port}")
        for v in sorted(current_tagged - vids):
            cmds.append(f"vlan {v} no tagged {port}")
            rb.append(f"vlan {v} tagged {port}")
        if not cmds:
            return []
        label = ", ".join(map(str, sorted(vids))) or "—"
        return [cli_change(f"Port {port} : trunk VLAN {label}" + (f" (natif {native})" if native else ""), cmds, rb + rb_tail)]

    def op_vlan_propagate(self, op: dict[str, Any]) -> list[Change]:
        """VLAN déclarés et taggés sur les ports donnés (`ports`) ou sur tous les trunks ; `rename` aligne le nom."""
        cfg = self.config()
        if op.get("ports") is not None:
            trunks = {str(p) for p in op["ports"]}
            for p in trunks:
                self._port(p)
        else:
            trunks = cfg.trunk_ports()
        changes = []
        for item in op.get("vlans", []):
            vid = int(item["vid"] if isinstance(item, dict) else item)
            name = item.get("name") if isinstance(item, dict) else None
            cmds, rb = self._ensure_vlan(cfg, vid, name)
            label = "déclaré et taggé"
            if vid in cfg.vlans and name and op.get("rename") and (cfg.vlans[vid].name or "") != name[:32]:
                old = cfg.vlans[vid].name
                cmds.append(f"vlan {vid} name {_q(name[:32])}")
                rb = [f"vlan {vid} name {_q(old or f'VLAN{vid}')}"] + rb
                label = f"renommé « {name[:32]} », taggé"
            cur = cfg.vlans[vid] if vid in cfg.vlans else None
            missing = trunks - (cur.tagged | cur.untagged if cur else set())
            if missing:
                ports = compress_ports(missing)
                cmds.append(f"vlan {vid} tagged {ports}")
                rb = [f"vlan {vid} no tagged {ports}"] + rb
            if cmds:
                changes.append(cli_change(f"VLAN {vid} : {label} sur [{compress_ports(missing) or '—'}]", cmds, rb))
        return changes

    def op_poe_set(self, op: dict[str, Any]) -> list[Change]:
        port, mode = str(op["interface"]), op.get("mode")
        if not mode:
            return []
        if mode not in POE_MODES:
            raise PluginError(f"Mode PoE invalide : {mode}")
        poe = parse_poe_brief(self.try_run("show power-over-ethernet brief"))
        if port not in poe:
            raise PluginError(f"PoE non disponible sur le port {port}")
        want = mode != "off"
        if poe[port]["enabled"] == want:
            return []
        on, off = f"interface {port} power-over-ethernet", f"no interface {port} power-over-ethernet"
        return [cli_change(f"PoE port {port} : {'activé' if want else 'désactivé'}", [on if want else off], [off if want else on])]

    def op_poe_cycle(self, op: dict[str, Any]) -> list[Change]:
        port = str(op["interface"])
        if port not in parse_poe_brief(self.try_run("show power-over-ethernet brief")):
            raise PluginError(f"PoE non disponible sur le port {port}")
        return [
            cli_change(f"Coupure PoE port {port}", [f"no interface {port} power-over-ethernet"],
                       [f"interface {port} power-over-ethernet"]),
            Change("Attente", "", "wait", {"seconds": int(op.get("duration", 5))}),
            cli_change(f"Rétablissement PoE port {port}", [f"interface {port} power-over-ethernet"]),
        ]
