"""Analyse des sorties CLI ProCurve (firmwares K/Y/YA/WC)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from netmanager_engine.sdk.cli import norm_mac, parse_kv


def _natural(name: str) -> list[Any]:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name)]


def expand_ports(text: str) -> list[str]:
    """« 1-3,5,A1-A2,Trk1 » → ['1','2','3','5','A1','A2','Trk1']."""
    out: list[str] = []
    for part in re.split(r"[,\s]+", (text or "").strip()):
        if not part:
            continue
        m = re.match(r"^([A-Za-z]*)(\d+)-([A-Za-z]*)(\d+)$", part)
        if m and m.group(1) == m.group(3):
            out += [f"{m.group(1)}{i}" for i in range(int(m.group(2)), int(m.group(4)) + 1)]
        else:
            out.append(part)
    return out


def compress_ports(ports: set[str] | list[str]) -> str:
    """['1','2','3','5','A1'] → '1-3,5,A1'."""
    parts: list[str] = []
    run: list[tuple[str, str, int]] = []

    def flush() -> None:
        if run:
            parts.append(run[0][0] if len(run) == 1 else f"{run[0][0]}-{run[-1][0]}")

    for p in sorted(set(ports), key=_natural):
        m = re.match(r"^([A-Za-z]*)(\d+)$", p)
        if not m:
            flush()
            run = []
            parts.append(p)
            continue
        prefix, num = m.group(1), int(m.group(2))
        if run and run[-1][1] == prefix and run[-1][2] == num - 1:
            run.append((p, prefix, num))
        else:
            flush()
            run = [(p, prefix, num)]
    flush()
    return ",".join(parts)


@dataclass
class VlanCfg:
    vid: int
    name: str | None = None
    untagged: set[str] = field(default_factory=set)
    tagged: set[str] = field(default_factory=set)


@dataclass
class RunningConfig:
    hostname: str | None = None
    vlans: dict[int, VlanCfg] = field(default_factory=dict)
    disabled: set[str] = field(default_factory=set)
    names: dict[str, str] = field(default_factory=dict)
    no_poe: set[str] = field(default_factory=set)
    mac_auth: set[str] = field(default_factory=set)
    radius_hosts: set[str] = field(default_factory=set)

    def untagged_vlan(self, port: str) -> int | None:
        return next((v.vid for v in self.vlans.values() if port in v.untagged), None)

    def tagged_vlans(self, port: str) -> list[int]:
        return sorted(v.vid for v in self.vlans.values() if port in v.tagged)

    def trunk_ports(self) -> set[str]:
        out: set[str] = set()
        for v in self.vlans.values():
            out |= v.tagged
        return out


def parse_running_config(text: str) -> RunningConfig:
    cfg = RunningConfig()
    ctx: tuple[str, Any] | None = None
    for raw in (text or "").splitlines():
        line = raw.rstrip()
        s = line.strip()
        if not s or s.startswith(";"):
            continue
        top = not raw.startswith(" ")
        if top:
            ctx = None
            if m := re.match(r'^hostname\s+"?([^"]+)"?$', s):
                cfg.hostname = m.group(1)
            elif m := re.match(r"^vlan\s+(\d+)$", s):
                vid = int(m.group(1))
                cfg.vlans.setdefault(vid, VlanCfg(vid))
                ctx = ("vlan", vid)
            elif m := re.match(r"^interface\s+(\S+)$", s):
                ctx = ("if", m.group(1))
            elif m := re.match(r"^interface\s+(\S+)\s+disable$", s):
                cfg.disabled.update(expand_ports(m.group(1)))
            elif m := re.match(r"^no interface\s+(\S+)\s+power-over-ethernet$", s):
                cfg.no_poe.update(expand_ports(m.group(1)))
            elif m := re.match(r"^aaa port-access mac-based\s+((?:[A-Za-z]*\d+(?:-[A-Za-z]*\d+)?,?)+)$", s):
                cfg.mac_auth.update(expand_ports(m.group(1)))
            elif m := re.match(r"^radius-server host\s+(\S+)", s):
                cfg.radius_hosts.add(m.group(1))
            continue
        if s == "exit" or ctx is None:
            continue
        kind, key = ctx
        if kind == "vlan":
            vlan = cfg.vlans[key]
            if m := re.match(r'^name\s+"?([^"]*)"?$', s):
                vlan.name = m.group(1)
            elif m := re.match(r"^untagged\s+(\S+)$", s):
                vlan.untagged.update(expand_ports(m.group(1)))
            elif m := re.match(r"^tagged\s+(\S+)$", s):
                vlan.tagged.update(expand_ports(m.group(1)))
        elif kind == "if":
            if s == "disable":
                cfg.disabled.add(key)
            elif m := re.match(r'^name\s+"?([^"]*)"?$', s):
                cfg.names[key] = m.group(1)
            elif s == "no power-over-ethernet":
                cfg.no_poe.add(key)
    return cfg


@dataclass
class PortStatus:
    port: str
    type: str
    enabled: bool
    up: bool
    mode: str


def parse_interfaces_brief(text: str) -> list[PortStatus]:
    out = []
    row = re.compile(r"^\s*(\S+)\s+(\S+)\s*\|\s*\S+\s+(Yes|No)\s+(Up|Down)\s+(\S+)", re.IGNORECASE)
    for line in (text or "").splitlines():
        if m := row.match(line):
            out.append(PortStatus(m.group(1), m.group(2), m.group(3).lower() == "yes",
                                  m.group(4).lower() == "up", m.group(5)))
    return out


def speed_from_mode(mode: str) -> int | None:
    m = re.match(r"^(\d+)(Gig)?", mode or "", re.IGNORECASE)
    if not m:
        return None
    return int(m.group(1)) * (1000 if m.group(2) else 1)


def port_kind(type_: str) -> str:
    t = (type_ or "").upper()
    if "10G" in t or "SFP+" in t or "10GBE" in t:
        return "sfp-plus"
    if any(k in t for k in ("SX", "LX", "SFP", "LH", "ZX")):
        return "sfp"
    return "ether"


def parse_port_counters(text: str) -> dict[str, dict[str, Any]]:
    """`show interfaces <ports>` (détail) → {port: {rx_bytes, tx_bytes, mac}}."""
    out: dict[str, dict[str, Any]] = {}
    current: str | None = None
    for line in (text or "").splitlines():
        if m := re.search(r"Port Counters for port\s+(\S+)", line):
            current = m.group(1)
            out[current] = {}
            continue
        if current is None:
            continue
        if m := re.search(r"Bytes Rx\s*:\s*([\d,]+)", line):
            out[current]["rx_bytes"] = int(m.group(1).replace(",", ""))
        if m := re.search(r"Bytes Tx\s*:\s*([\d,]+)", line):
            out[current]["tx_bytes"] = int(m.group(1).replace(",", ""))
        if m := re.search(r"MAC Address\s*:\s*(\S+)", line):
            out[current]["mac"] = norm_mac(m.group(1))
    return out


def parse_mac_table(text: str) -> list[tuple[str, str, int | None]]:
    out = []
    for line in (text or "").splitlines():
        if m := re.match(r"^\s*([0-9a-fA-F]{6}-[0-9a-fA-F]{6})\s+(\S+)(?:\s+(\d+))?\s*$", line):
            mac = norm_mac(m.group(1))
            if mac:
                out.append((mac, m.group(2), int(m.group(3)) if m.group(3) else None))
    return out


def parse_poe_brief(text: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for line in (text or "").splitlines():
        m = re.match(r"^\s*(\S+)\s*\|\s*(Yes|No)\b(.*)$", line, re.IGNORECASE)
        if not m:
            continue
        watts = re.findall(r"([\d.]+)\s*W", m.group(3))
        status = re.search(r"(Searching|Delivering|Disabled|Fault|Denied|Other\w*)", m.group(3), re.IGNORECASE)
        out[m.group(1)] = {
            "enabled": m.group(2).lower() == "yes",
            "power": float(watts[1]) if len(watts) >= 2 else (float(watts[0]) if watts else None),
            "status": status.group(1).lower() if status else None,
        }
    return out


def parse_lldp_summary_ports(text: str) -> list[str]:
    ports = []
    for line in (text or "").splitlines():
        if m := re.match(r"^\s*(\S+)\s*\|\s*\S", line):
            if not m.group(1).startswith("-") and m.group(1).lower() != "localport":
                ports.append(m.group(1))
    return ports


def parse_lldp_detail(text: str) -> list[dict[str, Any]]:
    """Blocs « Local Port : 24 … » de `show lldp info remote-device <ports>`."""
    blocks: list[dict[str, Any]] = []
    for chunk in re.split(r"(?=^\s*Local Port\s*:)", text or "", flags=re.MULTILINE):
        if "Local Port" not in chunk:
            continue
        kv = parse_kv(chunk)
        addr = re.search(r"Address\s*:\s*(\d{1,3}(?:\.\d{1,3}){3})", chunk)
        blocks.append({
            "local": kv.get("Local Port"),
            "chassis": kv.get("ChassisId"),
            "port": kv.get("PortId"),
            "name": kv.get("SysName"),
            "descr": kv.get("System Descr"),
            "address": addr.group(1) if addr else None,
        })
    return blocks


def parse_local_lldp(text: str) -> dict[str, str]:
    return parse_kv(text or "")


def parse_snmp_server(text: str) -> tuple[set[str], set[tuple[str, str]]]:
    """`show snmp-server` → ({communautés}, {(destinataire des traps, communauté)})."""
    communities: set[str] = set()
    receivers: set[tuple[str, str]] = set()
    section = None
    for line in (text or "").splitlines():
        s = line.strip()
        if s.startswith("Community Name"):
            section = "community"
            continue
        if s.startswith("Address") and "Community" in s:
            section = "receivers"
            continue
        if not s or s.startswith("---"):
            if not s:
                section = None  # ligne vide : fin du tableau
            continue
        parts = s.split()
        if section == "community" and len(parts) >= 2:
            communities.add(parts[0])
        elif section == "receivers" and len(parts) >= 2 and re.match(r"^[\d.:a-fA-F]+$", parts[0]):
            receivers.add((parts[0], parts[1]))
    return communities, receivers
