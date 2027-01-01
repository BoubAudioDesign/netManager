"""Netgear S350 (GS308T, GS310TP, GS324T…).

Avec un compte SSH dans l'identifiant (cas normal), la ligne de commande est la référence :
- configuration lue en CLI : VLAN et appartenance des ports (`show vlan 1-4094`), PVID, nom des ports,
  désactivation, PoE coupé (`show running-config`), voisins LLDP (`show lldp neighbor`) ;
- écriture, export et enregistrement en CLI, chaque modification relue ensuite : le switch accepte sans
  message des commandes qu'il n'applique pas (PVID vers un VLAN absent, VLAN inexistant ajouté à un port) ;
- SNMP (communauté de « Communauté SNMP ») gardé pour l'état de fonctionnement : liens, vitesses, compteurs,
  table MAC, état et puissance PoE, sondage temps réel et traps.
SSH prioritaire : si SNMP ne répond pas (switch neuf, SNMP désactivé ou communauté absente), tout est lu en
CLI (« mode SSH seul ») : identité, modèle, firmware et numéro de série d'après l'en-tête de `show running-config`,
état et compteurs des ports (`show interfaces GigabitEthernet 1-N`), table MAC (`show mac address-table`) ;
seuls la vitesse des liens, l'état PoE, le sondage temps réel et les traps manquent. La CLI de ces firmwares
ne permet pas de configurer SNMP (interface web uniquement).
Sans compte SSH (identifiant SNMP seul, ancien mode) : lecture et écriture en SNMP (Q-BRIDGE), plus lentes
et plus limitées sur ce firmware.

CLI constatée sur GS308T / GS310TP 1.0.5.12 : invite « SW04# », `configure` / `end`, `interface g6`,
`switchport hybrid pvid N`, `switchport hybrid allowed vlan add LISTE tagged|untagged` (change aussi un VLAN
déjà membre de taggé à non taggé et inversement), `switchport hybrid allowed vlan remove LISTE` (y compris le
VLAN du PVID), `power inline auto|never`, `shutdown`, `description "…"`, `vlan N` + `name "…"`, `save`,
pagination « --More-- » non désactivable. Un port peut avoir pour PVID un VLAN où il est membre taggé.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable

from netmanager_engine.sdk import Change, ConnectionInfo, DeviceFacts, DeviceUnreachable, GuardrailError, PluginError
from netmanager_engine.sdk import progress
from netmanager_engine.sdk.cli import infra_vendor, norm_mac, parse_uptime_words
from netmanager_engine.sdk.models import Interface, MacEntry, Neighbor
from netmanager_engine.sdk.snmp import PysnmpSession, SnmpSession, SnmpSwitchPlugin, SwitchModel, VlanRow, text

SFP_COUNT_RE = re.compile(r"\bwith (\d+) SFP\+? Ports?\b", re.I)
MODEL_RE = re.compile(r"\b((?:GS|GC|MS|XS|JGS)\d{3}[A-Z]*(?:v\d)?)\b")
# le nom d'hôte peut contenir des espaces (« SW MIX LIVE# »)
PROMPT_RE = re.compile(r"(?:^|\n)[\w.\-]+(?: [\w.\-]+)*(?:\([\w\-]+\))?# ?$")
ERROR_RE = re.compile(r"^(Unknown command|Bad parameter.*|Invalid.*|Incomplete.*|Error.*|.*[Ff]ail(ed|ure).*|%.*)$", re.M)
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\r|\x08")


def vid_list(vids: set[int] | list[int]) -> str:
    """{1,2,3,7} → « 1-3,7 » (syntaxe des listes de VLAN de la CLI)."""
    out, run = [], []
    for v in sorted(set(vids)):
        if run and v == run[-1] + 1:
            run.append(v)
            continue
        if run:
            out.append(f"{run[0]}-{run[-1]}" if len(run) > 1 else str(run[0]))
        run = [v]
    if run:
        out.append(f"{run[0]}-{run[-1]}" if len(run) > 1 else str(run[0]))
    return ",".join(out)


LLDP_ROW_RE = re.compile(r"^\s*([a-z]+)(\d+)\s*\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|\s*\d*\s*$", re.M)


def parse_lldp_neighbors(text: str, m: SwitchModel) -> list[Neighbor]:
    """Tableau de `show lldp neighbor` (Port | Device ID | Port ID | SysName | Capabilities | TTL) → voisins.
    Pas d'adresse d'administration dans ce tableau ; un même voisin annoncé plusieurs fois sur un port
    (une ligne par interface VLAN d'un routeur MikroTik) n'est gardé qu'une fois."""
    out: list[Neighbor] = []
    seen: set[tuple[str, str | None, str | None]] = set()
    for kind, num, chassis, port_id, sysname, caps in LLDP_ROW_RE.findall(text or ""):
        if kind != "g":
            continue  # agrégats (« l1 ») : pas de port physique correspondant
        interface = m.port_name(int(num))
        mac = norm_mac(chassis.strip())
        identity = sysname.strip() or None
        if (interface, mac, identity) in seen:
            continue
        seen.add((interface, mac, identity))
        out.append(Neighbor(interface=interface, identity=identity, mac=mac,
                            remote_interface=port_id.strip() or None,
                            platform="MikroTik" if infra_vendor(mac) == "mikrotik" else None))
    return out


PortKey = tuple[str, int]  # (« g » | « lag », numéro)
PORT_TOKEN_RE = re.compile(r"(g|lag)(\d+)(?:-(?:g|lag)?(\d+))?", re.I)


def parse_port_list(text: str) -> list[PortKey]:
    """« g3-6,lag1-8 » → [("g", 3) … ("g", 6), ("lag", 1) … ("lag", 8)] ; « --- » → []."""
    out: list[PortKey] = []
    for kind, start, end in PORT_TOKEN_RE.findall(text or ""):
        for n in range(int(start), int(end or start) + 1):
            out.append((kind.lower(), n))
    return out


@dataclass
class PortConfig:
    pvid: int = 1
    description: str = ""
    shutdown: bool = False
    poe_off: bool = False


@dataclass
class NetgearConfig:
    """Configuration lue en CLI : noms de VLAN, appartenance (non taggés / taggés), réglages par port."""
    vlan_names: dict[int, str] = field(default_factory=dict)
    members: dict[int, tuple[list[PortKey], list[PortKey]]] = field(default_factory=dict)
    ports: dict[PortKey, PortConfig] = field(default_factory=dict)
    header: dict[str, str] = field(default_factory=dict)  # « ! Model: GS308T », « ! Serial Number: … »
    system_name: str = ""

    def port(self, key: PortKey) -> PortConfig:
        return self.ports.get(key) or PortConfig()


def parse_running_config(text: str) -> NetgearConfig:
    """`show running-config` : noms de VLAN et blocs `interface gN` / `interface lagN`."""
    cfg = NetgearConfig()
    vlan: int | None = None
    port: PortConfig | None = None
    for raw in (text or "").splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue  # le switch insère des lignes vides dans les blocs
        if m := re.fullmatch(r"! ([A-Za-z][\w ]*?):\s*(.*)", line):
            cfg.header.setdefault(m.group(1), m.group(2).strip())
            continue
        if m := re.fullmatch(r'system name "(.*)"', line):
            cfg.system_name = m.group(1)
            continue
        if m := re.fullmatch(r"vlan (\d+)", line):
            vlan, port = int(m.group(1)), None
            continue
        if m := re.fullmatch(r"interface (g|lag)(\d+)", line, re.I):
            port, vlan = PortConfig(), None
            cfg.ports[(m.group(1).lower(), int(m.group(2)))] = port
            continue
        if not line.startswith(" "):
            vlan = port = None
            continue
        item = line.strip()
        if vlan is not None and (m := re.fullmatch(r'name "(.*)"', item)):
            cfg.vlan_names[vlan] = m.group(1)
        elif port is not None:
            if m := re.fullmatch(r"switchport hybrid pvid (\d+)", item):
                port.pvid = int(m.group(1))
            elif m := re.fullmatch(r'description "(.*)"', item):
                port.description = m.group(1)
            elif item == "shutdown":
                port.shutdown = True
            elif item == "power inline never":
                port.poe_off = True
    return cfg


def parse_show_vlan(text: str) -> dict[int, tuple[str, list[PortKey], list[PortKey]]]:
    """`show vlan 1-4094` (VID | nom | ports non taggés | ports taggés | type) → {vid: (nom, non taggés, taggés)}.
    Une liste de ports trop longue continue sur la ligne suivante (colonne VID vide)."""
    out: dict[int, tuple[str, list[PortKey], list[PortKey]]] = {}
    last: int | None = None
    for line in (text or "").splitlines():
        cols = [c.strip() for c in line.split("|")]
        if len(cols) < 4:
            continue
        if cols[0].isdigit():
            last = int(cols[0])
            out[last] = (cols[1], parse_port_list(cols[2]), parse_port_list(cols[3]))
        elif not cols[0] and last is not None:
            name, u, t = out[last]
            out[last] = (name, u + parse_port_list(cols[2]), t + parse_port_list(cols[3]))
    return out


def parse_interfaces_detail(text: str) -> dict[int, dict[str, Any]]:
    """`show interfaces GigabitEthernet 1-N` → {n° de port: {up, rx, tx, media}} (octets reçus / émis)."""
    out: dict[int, dict[str, Any]] = {}
    cur: dict[str, Any] | None = None
    for line in (text or "").splitlines():
        if m := re.match(r"^GigabitEthernet(\d+) is (.+?)\s*$", line):
            cur = out.setdefault(int(m.group(1)), {"up": m.group(2).lower().startswith("up"),
                                                   "rx": None, "tx": None, "media": None})
        elif cur is not None:
            if m := re.search(r"\d+ packets input, (\d+) bytes", line):
                cur["rx"] = int(m.group(1))
            elif m := re.search(r"\d+ packets output, (\d+) bytes", line):
                cur["tx"] = int(m.group(1))
            elif m := re.search(r"media type is (\w+)", line):
                cur["media"] = m.group(1).lower()
    return out


MAC_ROW_RE = re.compile(r"^\s*(\d+)\s*\|\s*([0-9A-Fa-f:]{17})\s*\|\s*([^|]*?)\s*\|\s*(\S+)", re.M)


def parse_mac_table(text: str) -> list[MacEntry]:
    """`show mac address-table` (VID | MAC | Type | Ports) → entrées des ports (adresse du switch exclue)."""
    out = []
    for vid, mac, kind, port in MAC_ROW_RE.findall(text or ""):
        if kind.lower() == "management" or not re.fullmatch(r"(g|lag)\d+", port, re.I):
            continue
        out.append(MacEntry(mac=norm_mac(mac) or mac.upper(), interface=port.lower(), vlan=int(vid)))
    return out


class NetgearCli:
    """Session SSH interactive (paramiko) : gère l'invite, la pagination et les erreurs de la CLI S350."""

    def __init__(self, conn: ConnectionInfo):
        self.conn = conn
        self.client: Any = None
        self.shell: Any = None

    def connect(self) -> None:
        if self.shell is not None:
            return
        import paramiko
        self.client = paramiko.SSHClient()
        self.client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            self.client.connect(self.conn.host, port=self.conn.port or 22, username=self.conn.username,
                                password=self.conn.password, timeout=10, look_for_keys=False, allow_agent=False)
        except Exception as exc:  # noqa: BLE001
            raise DeviceUnreachable(f"Connexion SSH impossible ({self.conn.host}) : {exc}") from exc
        self.shell = self.client.invoke_shell(width=250, height=1000)
        self._read_until_prompt(10)

    def close(self) -> None:
        if self.client is not None:
            try:
                self.client.close()
            except Exception:  # noqa: BLE001
                pass
        self.client = self.shell = None

    def _read_until_prompt(self, timeout: float) -> str:
        out, deadline = "", time.time() + timeout
        while time.time() < deadline:
            time.sleep(0.2)
            while self.shell.recv_ready():
                out += self.shell.recv(65535).decode(errors="replace")
            if out.rstrip(" ").endswith("--More--") or out[-40:].find("--More--") >= 0:
                out = out[:out.rfind("--More--")]
                self.shell.send(" ")
                deadline = time.time() + timeout
                continue
            clean = ANSI_RE.sub("", out)
            if PROMPT_RE.search(clean):
                return clean
            if re.search(r"\((y/n|Y/N)\)\s*$|\[(y/n|Y/N)\]\s*$", clean):
                self.shell.send("y\n")  # confirmation (ex. enregistrement)
        raise PluginError(f"Pas de réponse de la CLI Netgear ({self.conn.host}) dans les {timeout:.0f} s")

    def run(self, command: str, timeout: float = 60) -> str:
        """Commande d'affichage : sortie sans l'écho de la commande ni l'invite finale."""
        self.connect()
        self.shell.send(command + "\n")
        out = self._read_until_prompt(timeout)
        lines = out.split("\n")
        if lines and command.strip() and lines[0].strip().endswith(command.strip()):
            lines = lines[1:]
        if lines and PROMPT_RE.search("\n" + lines[-1]):
            lines = lines[:-1]
        return "\n".join(lines).strip("\n")

    def configure(self, commands: list[str]) -> None:
        """Mode configuration ; s'arrête à la première commande refusée (erreur levée, puis `end`)."""
        self.connect()
        try:
            for cmd in ["configure", *commands]:
                out = self.run(cmd, timeout=20)
                if m := ERROR_RE.search(out):
                    raise PluginError(f"Commande refusée par le switch : « {cmd} » → {m.group(0).strip()}")
        finally:
            self.run("end", timeout=10)

    def save(self) -> str:
        out = self.run("save", timeout=60)
        if m := ERROR_RE.search(out):
            raise PluginError(f"Enregistrement refusé par le switch : {m.group(0).strip()}")
        return out


class NetgearS350Plugin(SnmpSwitchPlugin):
    name = "netgear"
    vendor = "Netgear"
    writable = True
    # écriture SNMP (repli sans compte SSH), constaté sur GS310TP 1.0.5.12 : écritures appliquées en différé
    # (~1 s), une variable par requête ; réécrire la liste des membres d'un VLAN repasse ses ports en taggé ;
    # le PVID écrit n'est appliqué qu'une fois le port non taggé dans ce VLAN
    sequential_sets = True
    egress_resets_untagged = True
    pvid_deferred = True

    def __init__(self, conn: ConnectionInfo, options: dict[str, Any] | None = None,
                 session: SnmpSession | None = None, cli: NetgearCli | None = None):
        # avec un compte SSH, la communauté SNMP vient de « Communauté SNMP » (options.community) ;
        # sans compte SSH (identifiant SNMP seul), elle est dans le mot de passe, comme avant
        snmp_conn = conn
        if conn.username or conn.options.get("community"):
            snmp_conn = replace(conn, username="", password=conn.options.get("community") or "", port=161)
        super().__init__(conn, options, session=session or PysnmpSession(snmp_conn))
        self.cli: NetgearCli | None = cli or (NetgearCli(conn) if conn.username else None)
        self._cli_neighbors: list[Neighbor] | None = None
        self._cli_cfg: NetgearConfig | None = None
        self._verify_ops: list[dict[str, Any]] = []
        # False : SNMP muet, tout est lu en CLI (mode SSH seul) ; motif gardé pour la fiche de l'équipement
        self.snmp_ok: bool | None = None
        self.snmp_error: str | None = None

    def close(self) -> None:
        super().close()
        if self.cli is not None:
            self.cli.close()

    def connect(self) -> None:
        if self.cli is None:  # identifiant SNMP seul (ancien mode)
            super().connect()
            self.snmp_ok = True
            return
        # SSH prioritaire : c'est la référence pour la configuration ; SNMP n'apporte que l'état temps réel
        try:
            self.cli.connect()
        except DeviceUnreachable as exc:
            raise DeviceUnreachable(f"{exc} — vérifier que SSH est activé sur le switch (interface web : "
                                    "Security → Access → SSH) et le compte de l'identifiant") from exc
        try:
            super().connect()
            self.snmp_ok = True
        except DeviceUnreachable as exc:
            self.snmp_ok = False
            hint = "" if self.conn.options.get("community") else (
                " — l'identifiant n'a pas de « Communauté SNMP » : y saisir celle configurée sur le switch")
            self.snmp_error = f"{exc}{hint}"
            progress.detail("SNMP sans réponse : lecture en ligne de commande uniquement (mode SSH seul)")

    def w(self, key: str) -> dict[str, Any]:
        return {} if self.snmp_ok is False else super().w(key)

    def invalidate(self) -> None:
        super().invalidate()
        self._cli_cfg = None
        self._cli_neighbors = None

    # ------------------------------------------------------------ lecture
    def _cli_facts(self) -> DeviceFacts:
        """Mode SSH seul : identité d'après l'en-tête de `show running-config`."""
        cfg = self.cli_config()
        h = cfg.header
        fw = (h.get("Firmware Version") or "").split(" ")[0]
        return DeviceFacts(
            identity=cfg.system_name or h.get("System Name", ""), vendor=self.vendor, model=h.get("Model", ""),
            serial=h.get("Serial Number") or None, os_version=fw,
            uptime_seconds=parse_uptime_words(h.get("System Up Time", "")),
            mac=norm_mac(h.get("MAC Address")), role="switch", driver=self.name,
            extra={"sys_descr": h.get("System Description", "")})

    def facts(self) -> DeviceFacts:
        f = self._cli_facts() if self.snmp_ok is False else super().facts()
        descr = f.extra.get("sys_descr", "")
        if m := MODEL_RE.search(f"{f.model} {descr}"):
            f.model = m.group(1)
        if not f.os_version and (v := re.search(r"(\d+\.\d+\.\d+\.\d+)", descr)):
            f.os_version = v.group(1)
        f.extra["cli"] = self.cli is not None
        f.extra["config_save"] = self.cli is not None
        # trunk : un VLAN natif (PVID) également coché en taggé reste taggé (aucun VLAN non taggé sur le port)
        f.extra["trunk_tagged_pvid"] = self.cli is not None
        f.extra["snmp"] = self.snmp_ok is not False
        if self.snmp_ok is False:
            f.extra["snmp_error"] = self.snmp_error
        return f

    def cli_config(self) -> NetgearConfig:
        """Configuration lue en CLI (mise en cache jusqu'à la prochaine écriture)."""
        if self._cli_cfg is None:
            running = self.cli.run("show running-config", timeout=90)
            if "SYSTEM CONFIG FILE" not in running:
                raise PluginError("Configuration illisible en ligne de commande (show running-config) : "
                                  + (running.strip().splitlines() or ["réponse vide"])[0][:120])
            cfg = parse_running_config(running)
            table = parse_show_vlan(self.cli.run("show vlan 1-4094", timeout=60))
            if not table:
                raise PluginError("Liste des VLAN illisible en ligne de commande (show vlan 1-4094)")
            cfg.members = {vid: (u, t) for vid, (_n, u, t) in table.items()}
            for vid, (name, _u, _t) in table.items():
                cfg.vlan_names.setdefault(vid, name)
            self._cli_cfg = cfg
        return self._cli_cfg

    def port_maps(self) -> tuple[dict[int, str], dict[int, int]]:
        """Les S350 exposent ifName « g1 »… ; sinon on nomme « Port N » d'après ifDescr. Mode SSH seul : ports
        d'après les blocs `interface gN` / `interface lagN` (port de pont = n°, agrégats à partir de 1000)."""
        if self.snmp_ok is False:
            names = {(n if kind == "g" else 999 + n): f"{kind}{n}" for kind, n in self.cli_config().ports}
            return names, {k: k for k in names}
        names, bp_to_if = super().port_maps()
        for ifx, name in list(names.items()):
            if p := re.search(r"Port:?\s*(\d+)", name or "", re.IGNORECASE):
                names[ifx] = f"g{p.group(1)}"
        return names, bp_to_if

    @staticmethod
    def _lag_bps(names: dict[int, str], bp_to_if: dict[int, int]) -> dict[int, int]:
        """{n° d'agrégat: port de pont} (agrégats nommés « LAG1 »… en SNMP, ports de pont 1000 et suivants)."""
        out = {}
        for bp, ifx in bp_to_if.items():
            if m := re.fullmatch(r"lag\s*(\d+)", (names.get(ifx) or "").strip(), re.I):
                out[int(m.group(1))] = bp
        return out

    def _bp(self, key: PortKey, lags: dict[int, int]) -> int:
        kind, n = key
        return n if kind == "g" else lags.get(n, 999 + n)

    def _key(self, bp: int, lags: dict[int, int]) -> PortKey:
        if bp < 1000:
            return ("g", bp)
        return ("lag", next((n for n, b in lags.items() if b == bp), bp - 999))

    def model(self) -> SwitchModel:
        if self.cli is None:
            return super().model()  # ancien mode : Q-BRIDGE en SNMP (noms « Port N » corrigés par port_maps)
        names, bp_to_if = self.port_maps()
        cfg, lags = self.cli_config(), self._lag_bps(names, bp_to_if)
        vlans = {}
        for vid, (untagged, tagged) in cfg.members.items():
            u = {self._bp(k, lags) for k in untagged}
            vlans[vid] = VlanRow(vid, cfg.vlan_names.get(vid, ""), u | {self._bp(k, lags) for k in tagged}, u)
        for vid, name in cfg.vlan_names.items():
            vlans.setdefault(vid, VlanRow(vid, name))
        pvid = {bp: cfg.port(self._key(bp, lags)).pvid for bp in bp_to_if}
        return SwitchModel(names, bp_to_if, vlans, pvid, (max(bp_to_if or [8]) + 7) // 8)

    def _port_config(self, name: str) -> PortConfig:
        names, bp_to_if = self.port_maps()
        m = SwitchModel(names, bp_to_if, {}, {}, 0)
        return self.cli_config().port(self._key(m.bp_of(name), self._lag_bps(names, bp_to_if)))

    def sfp_count(self) -> int:
        """Nombre de cages SFP d'après la description matérielle (ENTITY-MIB), ex. « … Smart Managed Pro Switch
        with 2 SFP Ports » (GS310TP) : ces firmwares ne donnent le type de port ni dans ifDescr ni en MAU-MIB."""
        descrs = [text(v) for v in self.w("entDescr").values()]
        if self.snmp_ok is False:
            descrs = [self.cli_config().header.get("System Description", "")]
        for d in descrs:
            if m := SFP_COUNT_RE.search(d):
                return int(m.group(1))
        return 0

    def interfaces(self) -> list[Interface]:
        """État de fonctionnement en SNMP ; nom, activation et PoE coupé d'après la configuration CLI.
        Les cages SFP (toujours les derniers ports de la façade sur ces modèles) sont typées « sfp »."""
        if self.snmp_ok is False:
            return self._cli_interfaces()
        out = super().interfaces()
        ports = [i for i in out if i.physical]
        if n := min(self.sfp_count(), len(ports)):
            for i in ports[-n:]:
                if i.type == "ether":
                    i.type = "sfp"
        if self.cli is None:
            return out
        for i in out:
            try:
                pc = self._port_config(i.name)
            except PluginError:
                continue  # interface hors pont (VLAN, CPU)
            i.comment = pc.description or None
            i.admin_up = not pc.shutdown
            if i.poe_supported:
                i.poe_mode = "off" if pc.poe_off else "auto-on"
        return out

    def _cli_interfaces(self) -> list[Interface]:
        """Mode SSH seul : état et compteurs en CLI ; vitesse et PoE inconnus (SNMP uniquement)."""
        m, cfg = self.model(), self.cli_config()
        ports = sorted(n for kind, n in cfg.ports if kind == "g")
        if not ports:
            return []
        detail = parse_interfaces_detail(self.cli.run(f"show interfaces GigabitEthernet 1-{ports[-1]}", timeout=60))
        uplinks, nsfp = self.uplinks(m), min(self.sfp_count(), len(ports))
        out = []
        for pos, n in enumerate(ports):
            pc, d, tagged = cfg.port(("g", n)), detail.get(n, {}), m.tagged(n)
            sfp = (nsfp and pos >= len(ports) - nsfp) or d.get("media") == "fiber"
            out.append(Interface(
                name=f"g{n}", type="sfp" if sfp else "ether", position=pos, physical=True,
                admin_up=not pc.shutdown, oper_up=bool(d.get("up")), comment=pc.description or None,
                mode="trunk" if tagged else "access", pvid=m.pvid.get(n), tagged_vlans=tagged,
                is_uplink=f"g{n}" in uplinks, rx_bytes=d.get("rx"), tx_bytes=d.get("tx")))
        return out

    def macs(self) -> list[MacEntry]:
        if self.snmp_ok is False:
            return parse_mac_table(self.cli.run("show mac address-table", timeout=60))
        return super().macs()

    def _alias(self, name: str) -> tuple[int, str]:
        if self.cli is None:
            return super()._alias(name)
        return 0, self._port_config(name).description

    def neighbors(self) -> list[Neighbor]:
        """LLDP en CLI (`show lldp neighbor`) : ces firmwares n'exposent pas la LLDP-MIB en SNMP."""
        if self.cli is None:
            return super().neighbors()
        if self._cli_neighbors is None:
            try:
                text = self.cli.run("show lldp neighbor", timeout=30)
            except (PluginError, DeviceUnreachable):
                text = ""
            self._cli_neighbors = parse_lldp_neighbors(text, self.model())
        return self._cli_neighbors

    def export_config(self) -> dict[str, Any]:
        if self.cli is None:
            return super().export_config()  # instantané JSON (SNMP)
        out = self.cli.run("show running-config", timeout=90)
        if "SYSTEM CONFIG FILE" not in out and ERROR_RE.search(out):
            raise PluginError(f"Export refusé par le switch : {ERROR_RE.search(out).group(0)}")
        # ligne « System Up Time » retirée : sinon chaque export différerait du précédent
        out = re.sub(r"^! System Up Time:.*\n", "", out, flags=re.M)
        return {"format": "text", "extension": "cfg", "content": out.strip("\n") + "\n"}

    # ------------------------------------------------------------ écriture
    def handlers(self) -> dict[str, Callable[[dict[str, Any]], list[Change]]]:
        if self.cli is None:
            return super().handlers()
        return {
            "port.set_admin": self.cli_set_admin,
            "port.set_description": self.cli_set_description,
            "port.set_access": self.cli_set_access,
            "port.set_trunk": self.cli_set_trunk,
            "vlan.propagate": self.cli_vlan_propagate,
            "vlan.ensure": self.cli_vlan_propagate,
            "poe.set": self.cli_poe_set,
            "poe.cycle": self.cli_poe_cycle,
            "config.save": lambda op: [Change("Enregistrement de la configuration courante (démarrage)", "", "save",
                                              {"command": "save"})],
        }

    def plan_op(self, op: dict[str, Any]) -> list[Change]:
        if self.cli is not None and op.get("op") in self.handlers():
            return self.handlers()[op["op"]](op)
        return super().plan_op(op)

    def execute(self, change: Change) -> None:
        if change.action == "cli":
            self.cli.configure(change.params["commands"])
            self.invalidate()  # configuration relue en CLI pour l'opération suivante
        elif change.action == "save":
            self.cli.save()
        else:
            super().execute(change)

    def revert(self, change: Change) -> None:
        if change.action == "cli" and change.before:
            self.cli.configure(change.before["commands"])
            self.invalidate()
        elif change.action != "save":
            super().revert(change)

    def apply(self, ops: list[dict[str, Any]], dry_run: bool = False):
        self._verify_ops = [] if dry_run or self.cli is None else list(ops)
        return super().apply(ops, dry_run)

    # opérations idempotentes : une fois appliquées, les replanifier ne doit plus rien donner
    VERIFIED_OPS = frozenset({"port.set_access", "port.set_trunk", "port.set_admin", "port.set_description",
                              "poe.set", "vlan.propagate", "vlan.ensure"})

    def _verify_applied(self, ops: list[dict[str, Any]]) -> None:
        """Relit la configuration en CLI et replanifie chaque opération : le switch accepte sans message des
        commandes qu'il n'applique pas ; un écart restant est un échec (les changements sont alors annulés)."""
        self.invalidate()
        left: list[str] = []
        for op in ops:
            if op.get("op") in self.VERIFIED_OPS:
                left += [c.description for c in self.plan_op({**op, "force": True})]
        if left:
            more = f" (+{len(left) - 4})" if len(left) > 4 else ""
            raise PluginError("Le switch a accepté les commandes sans les appliquer : " + " ; ".join(left[:4]) + more)

    def commit(self, changes: list[Change]) -> None:
        # relecture avant l'enregistrement : en cas d'écart, rien n'est enregistré et tout est annulé
        if self.cli is not None and self._verify_ops and any(c.action == "cli" for c in changes):
            progress.step("Vérification : relecture de la configuration du switch")
            self._verify_applied(self._verify_ops)
        # configuration modifiée en CLI : enregistrée (sauf si l'opération était déjà un enregistrement)
        if (self.cli is not None and self.options.get("save", True) and any(c.action == "cli" for c in changes)
                and not any(c.action == "save" for c in changes)):
            progress.step("Enregistrement de la configuration")
            self.cli.save()

    # -- helpers
    @staticmethod
    def _cli_port(bp: int) -> str:
        if bp >= 1000:
            raise PluginError("Agrégats de liens (LAG) : configuration non prise en charge")
        return f"g{bp}"

    @staticmethod
    def _members(m: SwitchModel, bp: int) -> dict[int, str]:
        """{vid: "u" | "t"} : appartenance actuelle du port aux VLAN."""
        return {vid: ("u" if bp in row.untagged else "t") for vid, row in m.vlans.items() if bp in row.egress}

    @staticmethod
    def _membership_cmds(members: dict[int, str], pvid: int, drop: set[int]) -> list[str]:
        """Commandes d'interface rétablissant une appartenance (ajouts, PVID, retraits)."""
        cmds = []
        untagged = {v for v, t in members.items() if t == "u"}
        tagged = {v for v, t in members.items() if t == "t"}
        if untagged:
            cmds.append(f"switchport hybrid allowed vlan add {vid_list(untagged)} untagged")
        if tagged:
            cmds.append(f"switchport hybrid allowed vlan add {vid_list(tagged)} tagged")
        cmds.append(f"switchport hybrid pvid {pvid}")
        if drop:
            cmds.append(f"switchport hybrid allowed vlan remove {vid_list(drop)}")
        return cmds

    def _ensure_vlans(self, m: SwitchModel, vids: set[int], names: dict[int, str] | None = None) -> tuple[list[Change], set[int]]:
        changes, created = [], set()
        for vid in sorted(vids - set(m.vlans)):
            name = (names or {}).get(vid) or f"VLAN{vid}"
            changes.append(Change(f"Création du VLAN {vid} « {name} »", "", "cli",
                                  {"commands": [f"vlan {vid}", f'name "{name[:32]}"', "exit"]},
                                  before={"commands": [f"no vlan {vid}"]}))
            created.add(vid)
        return changes, created

    def _guard(self, name: str, force: bool | None, m: SwitchModel) -> None:
        if not force and name in self.uplinks(m):
            raise GuardrailError(f"Le port {name} est un port montant / trunk : confirmation renforcée requise")

    def _port_change(self, name: str, bp: int, description: str, cmds: list[str], rollback: list[str]) -> Change:
        port = self._cli_port(bp)
        return Change(description, "", "cli", {"commands": [f"interface {port}", *cmds, "exit"]},
                      before={"commands": [f"interface {port}", *rollback, "exit"]})

    # -- opérations
    def cli_set_description(self, op: dict[str, Any]) -> list[Change]:
        """Nom (description) du port sur l'équipement ; vide : supprimé."""
        name, want = str(op["interface"]), str(op.get("description") or "").strip()[:64]
        bp = self.model().bp_of(name)
        _ifx, old = self._alias(name)
        if old == want:
            return []
        cmd = lambda d: f'description "{d}"' if d else "no description"  # noqa: E731
        return [self._port_change(name, bp, f"Port {name} : nom « {want or '—'} »", [cmd(want)], [cmd(old)])]

    def cli_set_admin(self, op: dict[str, Any]) -> list[Change]:
        m = self.model()
        name, enabled = str(op["interface"]), bool(op["enabled"])
        bp = m.bp_of(name)
        if not enabled:
            self._guard(name, op.get("force"), m)
        if (not self._port_config(name).shutdown) == enabled:
            return []
        on, off = ["no shutdown"], ["shutdown"]
        return [self._port_change(name, bp, f"{'Activation' if enabled else 'Désactivation'} du port {name}",
                                  on if enabled else off, off if enabled else on)]

    def cli_set_access(self, op: dict[str, Any]) -> list[Change]:
        m = self.model()
        name, vid = str(op["interface"]), int(op["vlan"])
        bp = m.bp_of(name)
        self._guard(name, op.get("force"), m)
        members, pvid = self._members(m, bp), m.pvid.get(bp, 1)
        if members == {vid: "u"} and pvid == vid:
            return []
        pre, _created = self._ensure_vlans(m, {vid})
        cmds = [f"switchport hybrid allowed vlan add {vid} untagged", f"switchport hybrid pvid {vid}"]
        if others := set(members) - {vid}:
            cmds.append(f"switchport hybrid allowed vlan remove {vid_list(others)}")
        rollback = self._membership_cmds(members, pvid, {vid} - set(members))
        return pre + [self._port_change(name, bp, f"Port {name} : accès VLAN {vid}", cmds, rollback)]

    def cli_set_trunk(self, op: dict[str, Any]) -> list[Change]:
        m = self.model()
        name = str(op["interface"])
        bp = m.bp_of(name)
        self._guard(name, op.get("force"), m)
        members, pvid = self._members(m, bp), m.pvid.get(bp, 1)
        native = int(op["native"]) if op.get("native") else pvid
        vlans = {int(v) for v in op.get("vlans", [])}
        # VLAN natif non coché en taggé : non taggé (cas courant). Coché : PVID taggé, c'est-à-dire trames non
        # taggées reçues placées dans ce VLAN, qui sort taggé, et aucun VLAN non taggé sur le port.
        wanted = {v: "t" for v in vlans} | ({} if native in vlans else {native: "u"})
        if members == wanted and pvid == native:
            return []
        pre, _created = self._ensure_vlans(m, set(wanted))
        cmds = self._membership_cmds(wanted, native, set(members) - set(wanted))
        rollback = self._membership_cmds(members, pvid, set(wanted) - set(members))
        label = vid_list(vlans - {native} if native not in vlans else vlans) or "—"
        detail = f"PVID {native} taggé, sans VLAN non taggé" if native in vlans else f"natif {native}"
        return pre + [self._port_change(name, bp, f"Port {name} : trunk VLAN {label} ({detail})", cmds, rollback)]

    def cli_vlan_propagate(self, op: dict[str, Any]) -> list[Change]:
        m = self.model()
        names, vids = {}, set()
        for item in op.get("vlans", []):
            vid = int(item["vid"] if isinstance(item, dict) else item)
            vids.add(vid)
            if isinstance(item, dict) and item.get("name"):
                names[vid] = item["name"]
        changes, _created = self._ensure_vlans(m, vids, names)
        if op.get("rename"):
            for v in sorted(vids & set(m.vlans)):
                want, old = (names.get(v) or "")[:32], m.vlans[v].name
                if want and (old or "") != want:
                    changes.append(Change(f"VLAN {v} : nom « {want} »", "", "cli",
                                          {"commands": [f"vlan {v}", f'name "{want}"', "exit"]},
                                          before={"commands": [f"vlan {v}", f'name "{old or f"VLAN{v}"}"', "exit"]}))
        bps = {m.bp_of(str(p)) for p in op["ports"]} if op.get("ports") is not None else m.trunk_ports()
        for bp in sorted(bps):
            missing = {v for v in vids if bp not in (m.vlans[v].egress if v in m.vlans else set())}
            if missing and bp < 1000:
                pname = m.port_name(bp)
                changes.append(self._port_change(pname, bp, f"{pname} : VLAN {vid_list(missing)} autorisés (taggés)",
                                                 [f"switchport hybrid allowed vlan add {vid_list(missing)} tagged"],
                                                 [f"switchport hybrid allowed vlan remove {vid_list(missing)}"]))
        return changes

    def _poe_admin(self, name: str) -> bool:
        self._poe_entry(name)  # vérifie que le port est PoE (SNMP)
        return not self._port_config(name).poe_off

    def cli_poe_set(self, op: dict[str, Any]) -> list[Change]:
        name, mode = str(op["interface"]), op.get("mode")
        if not mode:
            return []
        if mode not in ("auto-on", "forced-on", "off"):
            raise PluginError(f"Mode PoE invalide : {mode}")
        want = mode != "off"
        if self._poe_admin(name) == want:
            return []
        bp = self.model().bp_of(name)
        on, off = ["power inline auto"], ["power inline never"]
        return [self._port_change(name, bp, f"PoE port {name} : {'activé' if want else 'désactivé'}",
                                  on if want else off, off if want else on)]

    def cli_poe_cycle(self, op: dict[str, Any]) -> list[Change]:
        name = str(op["interface"])
        self._poe_entry(name)  # vérifie que le port est PoE
        bp = self.model().bp_of(name)
        return [
            self._port_change(name, bp, f"Coupure PoE port {name}", ["power inline never"], ["power inline auto"]),
            Change("Attente", "", "wait", {"seconds": int(op.get("duration", 5))}),
            self._port_change(name, bp, f"Rétablissement PoE port {name}", ["power inline auto"], ["power inline never"]),
        ]
