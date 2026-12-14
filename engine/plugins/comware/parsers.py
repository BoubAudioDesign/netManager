"""Analyse des sorties CLI Comware 7 (HP 5130), avec tolérance Comware 5/3 (3Com 4500)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from netmanager_engine.sdk.cli import norm_mac

ABBREVIATIONS = {
    "GE": "GigabitEthernet",
    "XGE": "Ten-GigabitEthernet",
    "FGE": "FortyGigE",
    "HGE": "HundredGigE",
    "WGE": "Twenty-FiveGigE",
    "MGE": "M-GigabitEthernet",
    "BAGG": "Bridge-Aggregation",
    "RAGG": "Route-Aggregation",
    "Vlan": "Vlan-interface",
    "Loop": "LoopBack",
    "InLoop": "InLoopBack",
    "Eth": "Ethernet",
}
# Options PoE globales (vue système Comware 7) : ligne de configuration → clé unifiée
POE_GLOBAL_FLAGS = {
    "poe pd-policy priority": "priority_policy",
    "poe legacy enable": "legacy",
    "poe fast-on enable": "fast_on",
    "poe high-inrush enable": "high_inrush",
    "poe reset enable": "reset",
}
PHYSICAL_PREFIXES = ("GigabitEthernet", "Ten-GigabitEthernet", "FortyGigE", "HundredGigE",
                     "Twenty-FiveGigE", "Ethernet", "M-GigabitEthernet")


def full_name(name: str) -> str:
    m = re.match(r"^([A-Za-z][A-Za-z\-]*?)(\d.*)$", name or "")
    if not m:
        return name
    prefix = ABBREVIATIONS.get(m.group(1), m.group(1))
    return prefix + m.group(2)


def is_physical(name: str) -> bool:
    return name.startswith(PHYSICAL_PREFIXES)


def iface_kind(name: str) -> str:
    if name.startswith(("Ten-GigabitEthernet", "FortyGigE", "HundredGigE", "Twenty-FiveGigE")):
        return "sfp-plus"
    if name.startswith(PHYSICAL_PREFIXES):
        return "ether"
    if name.startswith("Vlan-interface"):
        return "vlan"
    if name.startswith(("Bridge-Aggregation", "Route-Aggregation")):
        return "bond"
    return "other"


def parse_vid_list(text: str) -> set[int]:
    """« 1 10 20 to 30 » → {1, 10, 20..30} ; « all » → {1..4094}."""
    text = (text or "").strip()
    if text == "all":
        return set(range(1, 4095))
    out: set[int] = set()
    tokens = text.split()
    i = 0
    while i < len(tokens):
        if tokens[i].isdigit():
            if i + 2 < len(tokens) and tokens[i + 1] == "to" and tokens[i + 2].isdigit():
                out.update(range(int(tokens[i]), int(tokens[i + 2]) + 1))
                i += 3
                continue
            out.add(int(tokens[i]))
        i += 1
    return out


def format_vid_lists(vids: set[int] | list[int], per_line: int = 10) -> list[str]:
    """{1,10,20,21,22} → ['1 10 20 to 22'] ; découpé par 10 éléments (limite Comware)."""
    items: list[str] = []
    run: list[int] = []
    for v in sorted(set(vids)):
        if run and v == run[-1] + 1:
            run.append(v)
            continue
        if run:
            items.append(str(run[0]) if len(run) == 1 else f"{run[0]} to {run[-1]}")
        run = [v]
    if run:
        items.append(str(run[0]) if len(run) == 1 else f"{run[0]} to {run[-1]}")
    return [" ".join(items[i:i + per_line]) for i in range(0, len(items), per_line)]


@dataclass
class IfaceCfg:
    name: str
    link_type: str = "access"
    access_vlan: int = 1
    trunk_permit: set[int] = field(default_factory=lambda: {1})
    trunk_pvid: int = 1
    hybrid_tagged: set[int] = field(default_factory=set)
    hybrid_untagged: set[int] = field(default_factory=lambda: {1})
    hybrid_pvid: int = 1
    shutdown: bool = False
    description: str | None = None
    poe: bool = False
    poe_priority: str | None = None
    poe_max_mw: int | None = None
    mac_auth: bool = False
    mac_vlan: bool = False  # VLAN par adresse MAC (mac-vlan enable)

    @property
    def multi_vlan(self) -> bool:
        """Port d'accès « multi-VLAN » : hybride, VLAN par MAC, sans VLAN taggé. Chaque device authentifié
        reçoit son propre VLAN (non taggé) ; le PVID est le VLAN des devices non authentifiés."""
        return self.link_type == "hybrid" and self.mac_vlan and not self.hybrid_tagged

    @property
    def pvid(self) -> int:
        return {"trunk": self.trunk_pvid, "hybrid": self.hybrid_pvid}.get(self.link_type, self.access_vlan)

    @property
    def permitted(self) -> set[int]:
        """VLAN du port tels que configurés : trunk → liste `port trunk permit vlan`, PVID compris s'il y figure
        (il passe alors non taggé) ; hybride → VLAN taggés. Liste montrée et modifiée dans l'interface."""
        if self.link_type == "trunk":
            return set(self.trunk_permit)
        return self.tagged

    @property
    def tagged(self) -> set[int]:
        if self.link_type == "trunk":
            return self.trunk_permit - {self.trunk_pvid}
        if self.link_type == "hybrid":
            return set(self.hybrid_tagged)
        return set()


@dataclass
class ComwareConfig:
    sysname: str | None = None
    vlans: dict[int, str | None] = field(default_factory=dict)
    interfaces: dict[str, IfaceCfg] = field(default_factory=dict)
    radius_schemes: set[str] = field(default_factory=set)
    domains: set[str] = field(default_factory=set)
    mac_auth_global: bool = False
    mac_auth_domain: str | None = None
    poe_global: dict[str, Any] = field(default_factory=dict)
    snmp: list[str] = field(default_factory=list)  # lignes « snmp-agent ... » de la configuration

    def trunk_ports(self) -> set[str]:
        return {n for n, i in self.interfaces.items()
                if i.link_type in ("trunk", "hybrid") and not i.multi_vlan and is_physical(n)}

    def iface(self, name: str) -> IfaceCfg:
        return self.interfaces.get(name) or IfaceCfg(name)


def _expand_iface_range(a: str, b: str) -> list[str]:
    ma, mb = re.match(r"^(.*?)(\d+)$", a), re.match(r"^(.*?)(\d+)$", b)
    if not ma or not mb or ma.group(1) != mb.group(1):
        return [a, b]
    return [f"{ma.group(1)}{i}" for i in range(int(ma.group(2)), int(mb.group(2)) + 1)]


def parse_current_config(text: str) -> ComwareConfig:
    cfg = ComwareConfig()
    ctx: tuple[str, Any] | None = None
    vlan_ports: dict[int, list[str]] = {}  # Comware 3 : « port Ethernet1/0/1 to Ethernet1/0/4 » en vue VLAN
    for raw in (text or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith("#") or s == "return":
            ctx = None
            continue
        if m := re.match(r"^sysname\s+(.+)$", s):  # indenté sous Comware 7
            cfg.sysname = m.group(1).strip()
            continue
        if ctx is None or ctx[0] != "if":  # commandes globales (indentées sous Comware 7)
            if s.startswith("snmp-agent"):
                cfg.snmp.append(s)
                continue
            if s == "mac-authentication":
                cfg.mac_auth_global = True
                continue
            if m := re.match(r"^mac-authentication domain\s+(\S+)$", s):
                cfg.mac_auth_domain = m.group(1)
                continue
            if m := re.match(r"^poe utilization-threshold\s+(\d+)$", s):
                cfg.poe_global["utilization_threshold"] = int(m.group(1))
                continue
            if s in POE_GLOBAL_FLAGS:
                cfg.poe_global[POE_GLOBAL_FLAGS[s]] = True
                continue
        if not raw.startswith(" "):
            ctx = None
            if m := re.match(r"^sysname\s+(.+)$", s):
                cfg.sysname = m.group(1).strip()
            elif m := re.match(r"^vlan\s+(\d+)$", s):
                vid = int(m.group(1))
                cfg.vlans.setdefault(vid, None)
                ctx = ("vlan", vid)
            elif m := re.match(r"^vlan\s+([\d\s]+to[\d\s]+)$", s):
                for v in parse_vid_list(m.group(1)):
                    cfg.vlans.setdefault(v, None)
            elif m := re.match(r"^interface\s+(\S+)$", s):
                name = full_name(m.group(1))
                cfg.interfaces.setdefault(name, IfaceCfg(name))
                ctx = ("if", name)
            elif m := re.match(r"^radius scheme\s+(\S+)$", s):
                cfg.radius_schemes.add(m.group(1))
            elif m := re.match(r"^domain\s+(\S+)$", s):
                cfg.domains.add(m.group(1))
            continue
        if ctx is None:
            continue
        kind, key = ctx
        if kind == "vlan":
            if m := re.match(r"^name\s+(.+)$", s):
                cfg.vlans[key] = m.group(1).strip()
            elif m := re.match(r"^port\s+(.+)$", s):
                toks = s.split()[1:]
                ports: list[str] = []
                i = 0
                while i < len(toks):
                    if i + 2 < len(toks) and toks[i + 1] == "to":
                        ports += _expand_iface_range(toks[i], toks[i + 2])
                        i += 3
                    else:
                        ports.append(toks[i])
                        i += 1
                vlan_ports.setdefault(key, []).extend(full_name(p) for p in ports)
            continue
        itf = cfg.interfaces[key]
        if m := re.match(r"^port link-type\s+(access|trunk|hybrid)$", s):
            itf.link_type = m.group(1)
        elif m := re.match(r"^port access vlan\s+(\d+)$", s):
            itf.access_vlan = int(m.group(1))
        elif m := re.match(r"^port trunk permit vlan\s+(.+)$", s):
            itf.trunk_permit |= parse_vid_list(m.group(1))
        elif m := re.match(r"^undo port trunk permit vlan\s+(.+)$", s):
            itf.trunk_permit -= parse_vid_list(m.group(1))
        elif m := re.match(r"^port trunk pvid vlan\s+(\d+)$", s):
            itf.trunk_pvid = int(m.group(1))
        elif m := re.match(r"^port hybrid vlan\s+(.+?)\s+(tagged|untagged)$", s):
            target = itf.hybrid_tagged if m.group(2) == "tagged" else itf.hybrid_untagged
            target |= parse_vid_list(m.group(1))
        elif m := re.match(r"^port hybrid pvid vlan\s+(\d+)$", s):
            itf.hybrid_pvid = int(m.group(1))
        elif s == "shutdown":
            itf.shutdown = True
        elif m := re.match(r"^description\s+(.+)$", s):
            itf.description = m.group(1).strip()
        elif s == "poe enable":
            itf.poe = True
        elif m := re.match(r"^poe priority\s+(critical|high|low)$", s):
            itf.poe_priority = m.group(1)
        elif m := re.match(r"^poe max-power\s+(\d+)$", s):
            itf.poe_max_mw = int(m.group(1))
        elif s == "mac-authentication":
            itf.mac_auth = True
        elif s == "mac-vlan enable":
            itf.mac_vlan = True
    for vid, ports in vlan_ports.items():
        for p in ports:
            cfg.interfaces.setdefault(p, IfaceCfg(p)).access_vlan = vid
    return cfg


@dataclass
class LinkStatus:
    name: str
    up: bool
    admin_down: bool
    speed_mbps: int | None


def parse_brief(text: str) -> dict[str, LinkStatus]:
    """`display interface brief` (Comware 5/7) ou `display brief interface` (Comware 3)."""
    out: dict[str, LinkStatus] = {}
    for line in (text or "").splitlines():
        toks = line.split()
        if len(toks) < 2 or not re.match(r"^[A-Za-z][\w\-]*\d+(/\d+)*(\.\d+)?$", toks[0]):
            continue
        link = toks[1].upper()
        if link not in ("UP", "DOWN", "ADM", "ADM-DOWN", "*DOWN", "STBY", "ADMDOWN", "DOWN(ADM)"):
            continue
        speed = None
        for t in toks[2:4]:
            if m := re.match(r"^(\d+(?:\.\d+)?)(G|M)", t, re.IGNORECASE):
                speed = int(float(m.group(1)) * (1000 if m.group(2).upper() == "G" else 1))
                break
        name = full_name(toks[0])
        out[name] = LinkStatus(name, link == "UP", link.startswith(("ADM", "*")) or "ADM" in link, speed)
    return out


def parse_interface_counters(text: str) -> dict[str, dict[str, Any]]:
    """`display interface` → {nom: {mac, rx_bytes, tx_bytes}}."""
    out: dict[str, dict[str, Any]] = {}
    current: str | None = None
    for line in (text or "").splitlines():
        if line and not line.startswith(" ") and re.match(r"^[A-Za-z][\w\-]*\d+(/\d+)*\s*$", line):
            current = full_name(line.strip())
            out[current] = {}
            continue
        if current is None:
            continue
        if m := re.search(r"hardware address(?: is|:)\s*([0-9a-fA-F\-.:]+)", line, re.IGNORECASE):
            out[current]["mac"] = norm_mac(m.group(1))
        if m := re.search(r"Input\s*\(total\):\s*([\d,]+)\s*packets,\s*([\d,]+)\s*bytes", line):
            out[current]["rx_bytes"] = int(m.group(2).replace(",", ""))
        if m := re.search(r"Output\s*\(total\):\s*([\d,]+)\s*packets,\s*([\d,]+)\s*bytes", line):
            out[current]["tx_bytes"] = int(m.group(2).replace(",", ""))
    return out


def parse_mac_table(text: str) -> list[tuple[str, int | None, str]]:
    out = []
    for line in (text or "").splitlines():
        m = re.match(r"^\s*([0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4})\s+(\d+)\s+(\S+)\s+(\S+)", line)
        # AUTH : MAC apprise après authentification (MAC-auth / 802.1X), dans le VLAN attribué
        if m and m.group(3).lower() in ("learned", "learning", "config", "dynamic", "static", "auth"):
            out.append((norm_mac(m.group(1)), int(m.group(2)), full_name(m.group(4))))
    return out


def parse_mac_auth_connections(text: str) -> dict[str, list[int]]:
    """`display mac-authentication connection` → {interface: [VLAN attribués]} (sessions réussies)."""
    out: dict[str, list[int]] = {}
    for block in re.split(r"\n(?=\s*Slot ID:)", text or ""):
        kv = {k.strip().lower(): v.strip() for k, v in re.findall(r"^\s*([^:\n]+?)\s*:\s*(.*?)\s*$", block, re.M)}
        iface, state = kv.get("access interface"), kv.get("user access state")
        # « User access state » absent des anciens firmwares (R31xx) : la commande ne liste alors que les
        # sessions en ligne
        if not iface or (state is not None and not state.lower().startswith("success")):
            continue
        vlan = kv.get("authorization untagged vlan", "")
        if not vlan.isdigit():
            vlan = kv.get("initial vlan", "")
        if vlan.isdigit():
            vids = out.setdefault(full_name(iface), [])
            if int(vlan) not in vids:
                vids.append(int(vlan))
    return out


def parse_poe(text: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for line in (text or "").splitlines():
        m = re.match(r"^\s*(\S+)\s+(enabled|disabled)\s+\S+\s+([\d.]+)\s+(\S+)\s+(\S+)\s+(\S+)", line, re.IGNORECASE)
        if m:
            out[full_name(m.group(1))] = {
                "enabled": m.group(2).lower() == "enabled",
                "power": float(m.group(3)),
                "status": m.group(6),
            }
    return out


def parse_lldp_verbose(text: str) -> list[dict[str, Any]]:
    """`display lldp neighbor-information verbose` → une entrée par voisin."""
    out: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in (text or "").splitlines():
        if m := re.search(r"LLDP neighbor-information of port \d+\[(\S+?)\]", line):
            current = {"local": full_name(m.group(1))}
            out.append(current)
            continue
        if current is None or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "chassis id" and "chassis" not in current:
            current["chassis"] = value
        elif key == "port id" and "port" not in current:
            current["port"] = value
        elif key == "system name":
            current["name"] = value
        elif key == "system description":
            current["descr"] = value
        elif key == "management address" and re.match(r"\d+\.\d+\.\d+\.\d+$", value):
            current["address"] = value
    return out


def parse_version(text: str) -> dict[str, Any]:
    info: dict[str, Any] = {}
    if m := re.search(r"Version\s+([\d.]+)(?:,\s*(?:Release|ESS|Feature)\s+(\S+))?", text or ""):
        info["version"] = m.group(1) + (f" R{m.group(2)}" if m.group(2) else "")
        info["major"] = int(m.group(1).split(".")[0])
    if m := re.search(r"^\s*(.+?)\s+uptime is\s+(.+)$", text or "", re.MULTILINE | re.IGNORECASE):
        model = re.sub(r"^(HPE|HP|H3C)\s+", "", m.group(1).strip())
        info["model"] = re.sub(r"\s+Switch$", "", model)
        info["uptime"] = m.group(2)
    low = (text or "").lower()
    info["vendor"] = "3Com" if "3com" in low else "HPE" if ("hpe" in low or "hewlett" in low or "hp " in low) else "H3C"
    return info


# ------------------------------------------------------------------ firmware
RELEASE_RE = re.compile(r"R(\d{4}(?:P\d{2})?)", re.I)
DIR_ROW_RE = re.compile(r"^\s*\d+\s+([-drwx]{4})\s+(\d+|-)\s+\w{3}\s+\d{1,2}\s+\d{4}\s+[\d:]+\s+(\S+)\s*$", re.M)


def release_of(text: str | None) -> str | None:
    """« 7.1.070 R3507P18 », « 5130EI-CMW710-R3507P18.ipe », « …-system-r3507p18.bin » → « R3507P18 »."""
    m = RELEASE_RE.search(text or "")
    return f"R{m.group(1).upper()}" if m else None


def ipe_info(filename: str) -> dict[str, Any]:
    """Nom d'une image IPE HPE/H3C : « 5130EI-CMW710-R3507P18.ipe » → famille 5130EI, Comware 7, R3507P18."""
    base = filename.rsplit("/", 1)[-1]
    m = re.match(r"^(\w+?)-CMW(\d)", base, re.I)
    return {"family": m.group(1).upper() if m else None, "comware": int(m.group(2)) if m else None,
            "release": release_of(base)}


def family_of_model(model: str | None) -> str | None:
    """Modèle lu sur le switch → famille des images : « 5130 48G PoE+ 4SFP+ EI » → « 5130EI »."""
    m = re.search(r"\b(\d{4})\b.*?\b(EI|HI|SI|LI)\b", model or "", re.I)
    return (m.group(1) + m.group(2)).upper() if m else None


def parse_dir(text: str) -> dict[str, Any]:
    """`dir` : fichiers à la racine de la flash {nom: taille} (dossiers exclus) et place libre, en octets."""
    files = {name: int(size) for perm, size, name in DIR_ROW_RE.findall(text or "") if not perm.startswith("d")}
    out: dict[str, Any] = {"files": files, "total": None, "free": None}
    if m := re.search(r"([\d,]+)\s*KB total\s*\(([\d,]+)\s*KB free\)", text or "", re.I):
        out["total"] = int(m.group(1).replace(",", "")) * 1024
        out["free"] = int(m.group(2).replace(",", "")) * 1024
    return out


def parse_boot_loader(text: str) -> dict[str, list[str]]:
    """`display boot-loader` → images {current, main, backup} (noms de fichier sans « flash:/ », tous membres)."""
    out: dict[str, list[str]] = {"current": [], "main": [], "backup": []}
    section = None
    for line in (text or "").splitlines():
        low = line.strip().lower()
        if low.startswith("current software images"):
            section = "current"
        elif low.startswith("main startup software images"):
            section = "main"
        elif low.startswith("backup startup software images"):
            section = "backup"
        elif low.startswith("software images on"):
            section = None
        elif section and (m := re.match(r"^\s*(?:slot\d+#)?\w+:/(\S+)\s*$", line, re.I)):
            if m.group(1) not in out[section]:
                out[section].append(m.group(1))
    return out
