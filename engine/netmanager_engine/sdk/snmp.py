"""Base des plug-ins SNMP : MIB standard IF / BRIDGE / Q-BRIDGE / LLDP / POWER-ETHERNET / ENTITY.

Identifiants : SNMP v2c → communauté dans le champ « mot de passe » (ou « utilisateur » si vide) ;
SNMP v3 → options {"version": "3"}, utilisateur + mot de passe (SHA / AES-128).
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from . import progress
from .cli import looks_ap, looks_infra, mikrotik_board, norm_mac
from .models import DeviceFacts, DeviceState, Interface, MacEntry, Neighbor, Vlan
from .plugin import (
    Capability,
    Change,
    ConnectionInfo,
    DevicePlugin,
    DeviceUnreachable,
    GuardrailError,
    PluginError,
    UnsupportedOperation,
)

OID = {
    "sysDescr": "1.3.6.1.2.1.1.1.0",
    "sysObjectID": "1.3.6.1.2.1.1.2.0",
    "sysUpTime": "1.3.6.1.2.1.1.3.0",
    "sysName": "1.3.6.1.2.1.1.5.0",
    "ifDescr": "1.3.6.1.2.1.2.2.1.2",
    "ifType": "1.3.6.1.2.1.2.2.1.3",
    "ifMtu": "1.3.6.1.2.1.2.2.1.4",
    "ifPhysAddress": "1.3.6.1.2.1.2.2.1.6",
    "ifAdminStatus": "1.3.6.1.2.1.2.2.1.7",
    "ifOperStatus": "1.3.6.1.2.1.2.2.1.8",
    "ifName": "1.3.6.1.2.1.31.1.1.1.1",
    "ifHCInOctets": "1.3.6.1.2.1.31.1.1.1.6",
    "ifHCOutOctets": "1.3.6.1.2.1.31.1.1.1.10",
    "ifHighSpeed": "1.3.6.1.2.1.31.1.1.1.15",
    "ifAlias": "1.3.6.1.2.1.31.1.1.1.18",
    "baseBridgeAddress": "1.3.6.1.2.1.17.1.1.0",
    "basePortIfIndex": "1.3.6.1.2.1.17.1.4.1.2",
    "vlanStaticName": "1.3.6.1.2.1.17.7.1.4.3.1.1",
    "vlanStaticEgress": "1.3.6.1.2.1.17.7.1.4.3.1.2",
    "vlanStaticUntagged": "1.3.6.1.2.1.17.7.1.4.3.1.4",
    "vlanStaticRowStatus": "1.3.6.1.2.1.17.7.1.4.3.1.5",
    "pvid": "1.3.6.1.2.1.17.7.1.4.5.1.1",
    "qFdbPort": "1.3.6.1.2.1.17.7.1.2.2.1.2",
    "qFdbStatus": "1.3.6.1.2.1.17.7.1.2.2.1.3",
    "dFdbPort": "1.3.6.1.2.1.17.4.3.1.2",
    "lldpRemChassisId": "1.0.8802.1.1.2.1.4.1.1.5",
    "lldpRemPortId": "1.0.8802.1.1.2.1.4.1.1.7",
    "lldpRemSysName": "1.0.8802.1.1.2.1.4.1.1.9",
    "lldpRemSysDesc": "1.0.8802.1.1.2.1.4.1.1.10",
    "lldpRemManAddrIfSubtype": "1.0.8802.1.1.2.1.4.2.1.3",
    "pethAdmin": "1.3.6.1.2.1.105.1.1.1.3",
    "pethDetection": "1.3.6.1.2.1.105.1.1.1.6",
    "entDescr": "1.3.6.1.2.1.47.1.1.1.1.2",
    "entSoftwareRev": "1.3.6.1.2.1.47.1.1.1.1.10",
    "entSerial": "1.3.6.1.2.1.47.1.1.1.1.11",
    "entModel": "1.3.6.1.2.1.47.1.1.1.1.13",
}
PHYSICAL_IFTYPES = {6, 62, 69, 117}
LOGICAL_IFTYPES = {136: "vlan", 161: "bond", 53: "vlan"}
PETH_STATUS = {1: "disabled", 2: "searching", 3: "delivering-power", 4: "fault", 5: "test", 6: "other-fault"}
ROW_CREATE_AND_GO, ROW_DESTROY = 4, 6


# ------------------------------------------------------------------ session
class SnmpSession(Protocol):
    def connect(self) -> None: ...
    def close(self) -> None: ...
    def get(self, oids: list[str]) -> dict[str, Any]: ...
    def walk(self, oid: str) -> dict[str, Any]: ...
    def set(self, varbinds: list[list[Any]]) -> None: ...


def _py(value: Any) -> Any:
    name = value.__class__.__name__
    if name in ("NoSuchObject", "NoSuchInstance", "EndOfMibView", "Null"):
        return None
    if name in ("Integer", "Integer32", "Counter32", "Counter64", "Gauge32", "Unsigned32", "TimeTicks"):
        return int(value)
    if name in ("OctetString", "IpAddress", "Opaque", "Bits", "PhysAddress", "DisplayString"):
        return bytes(value.asOctets())
    return str(value)


class PysnmpSession:
    """Session SNMP synchrone (pysnmp 7, asyncio en interne)."""

    def __init__(self, conn: ConnectionInfo):
        self.conn = conn
        self.loop: asyncio.AbstractEventLoop | None = None
        self.engine: Any = None
        self.auth: Any = None
        self.target: Any = None

    def _hl(self) -> Any:
        try:
            from pysnmp.hlapi.v3arch import asyncio as hl
        except ImportError as exc:  # pragma: no cover
            raise PluginError("Le paquet Python 'pysnmp' (>= 7) est requis") from exc
        return hl

    def connect(self) -> None:
        hl = self._hl()
        self.loop = asyncio.new_event_loop()
        self.engine = hl.SnmpEngine()
        opts = self.conn.options or {}
        if str(opts.get("version", "2c")) == "3":
            self.auth = hl.UsmUserData(
                self.conn.username, authKey=self.conn.password,
                privKey=opts.get("priv_key") or self.conn.password,
                authProtocol=hl.usmHMACSHAAuthProtocol, privProtocol=hl.usmAesCfb128Protocol,
            )
        else:
            self.auth = hl.CommunityData(self.conn.password or self.conn.username or "public", mpModel=1)
        timeout = min(float(self.conn.timeout or 3), 3.0)
        self.target = self.loop.run_until_complete(
            hl.UdpTransportTarget.create((self.conn.host, self.conn.port or 161), timeout=timeout, retries=2)
        )
        try:
            self.get([OID["sysName"]])
        except DeviceUnreachable:
            self.close()
            raise

    def close(self) -> None:
        if self.engine is not None:
            for meth in ("close_dispatcher", "closeDispatcher"):
                if hasattr(self.engine, meth):
                    try:
                        getattr(self.engine, meth)()
                    except Exception:  # noqa: BLE001
                        pass
                    break
        if self.loop is not None:
            self.loop.close()
        self.engine = self.loop = None

    def _check(self, err_ind: Any, err_status: Any, err_index: Any, varbinds: Any) -> None:
        if err_ind:
            raise DeviceUnreachable(f"SNMP {self.conn.host} : {err_ind}")
        if err_status and int(err_status):
            where = varbinds[int(err_index) - 1][0] if err_index and varbinds else "?"
            raise PluginError(f"SNMP refusé ({err_status.prettyPrint()}) sur {where}")

    def get(self, oids: list[str]) -> dict[str, Any]:
        hl = self._hl()

        async def run() -> dict[str, Any]:
            res = await hl.get_cmd(self.engine, self.auth, self.target, hl.ContextData(),
                                   *[hl.ObjectType(hl.ObjectIdentity(o)) for o in oids], lookupMib=False)
            self._check(*res)
            return {str(n): _py(v) for n, v in res[3]}

        return self.loop.run_until_complete(run())

    def walk(self, oid: str) -> dict[str, Any]:
        progress.detail(f"SNMP : lecture de la table {oid}")
        hl = self._hl()

        async def run() -> dict[str, Any]:
            out: dict[str, Any] = {}
            async for res in hl.bulk_walk_cmd(self.engine, self.auth, self.target, hl.ContextData(), 0, 25,
                                              hl.ObjectType(hl.ObjectIdentity(oid)),
                                              lexicographicMode=False, lookupMib=False):
                self._check(*res)
                for n, v in res[3]:
                    out[str(n)] = _py(v)
            return out

        return self.loop.run_until_complete(run())

    def set(self, varbinds: list[list[Any]]) -> None:
        progress.detail(f"SNMP : écriture de {len(varbinds)} valeur(s)")
        hl = self._hl()
        from pysnmp.proto.rfc1902 import Integer32, OctetString, Unsigned32

        def typed(kind: str, value: Any) -> Any:
            if kind == "i":
                return Integer32(int(value))
            if kind == "u":  # Unsigned32 / Gauge32 (ex. dot1qPvid : VlanIndex)
                return Unsigned32(int(value))
            if kind == "x":
                return OctetString(hexValue=value)
            return OctetString(str(value))

        async def run() -> None:
            res = await hl.set_cmd(self.engine, self.auth, self.target, hl.ContextData(),
                                   *[hl.ObjectType(hl.ObjectIdentity(o), typed(k, v)) for o, k, v in varbinds],
                                   lookupMib=False)
            self._check(*res)

        self.loop.run_until_complete(run())


# ------------------------------------------------------------------ helpers
def sub(table: dict[str, Any], base: str) -> dict[str, Any]:
    """{oid complet: valeur} → {suffixe d'index: valeur}."""
    prefix = base + "."
    return {k[len(prefix):]: v for k, v in table.items() if k.startswith(prefix)}


def text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace").strip("\x00 ").strip()
    return "" if value is None else str(value)


def _port_id(raw: Any) -> str | None:
    """Port ID LLDP : texte imprimable, sinon adresse MAC."""
    if isinstance(raw, bytes):
        if raw and all(32 <= c < 127 for c in raw):
            return raw.decode()
        if len(raw) == 6:
            return norm_mac(raw.hex())
    return text(raw) or None


def bits_to_ports(data: bytes | None) -> set[int]:
    return {i * 8 + b + 1 for i, byte in enumerate(data or b"") for b in range(8) if byte & (0x80 >> b)}


def ports_to_hex(ports: set[int], width: int) -> str:
    buf = bytearray(max(width, (max(ports) + 7) // 8 if ports else 0))
    for p in ports:
        buf[(p - 1) // 8] |= 0x80 >> ((p - 1) % 8)
    return buf.hex()


def snmp_change(description: str, sets: list[list[Any]], rollback: list[list[Any]] | None,
                display: list[str], verify: list[list[Any]] | None = None) -> Change:
    """verify : valeurs attendues après l'écriture sans être écrites (ex. PVID déduit par le switch)."""
    params: dict[str, Any] = {"set": sets, "display": display}
    if verify:
        params["verify"] = verify
    return Change(description, "", "snmp", params, before={"set": rollback} if rollback else None)


@dataclass
class VlanRow:
    vid: int
    name: str = ""
    egress: set[int] = field(default_factory=set)
    untagged: set[int] = field(default_factory=set)
    exists: bool = True


@dataclass
class SwitchModel:
    """Vue SNMP du switch : interfaces, ports de pont, VLAN statiques, PVID."""

    if_name: dict[int, str]
    bp_to_if: dict[int, int]
    vlans: dict[int, VlanRow]
    pvid: dict[int, int]
    width: int

    @property
    def if_to_bp(self) -> dict[int, int]:
        return {i: b for b, i in self.bp_to_if.items()}

    def port_name(self, bp: int) -> str:
        return self.if_name.get(self.bp_to_if.get(bp, bp), str(bp))

    def bp_of(self, name: str) -> int:
        for bp, ifx in self.bp_to_if.items():
            if self.if_name.get(ifx) == name:
                return bp
        raise PluginError(f"Port introuvable : {name}")

    def tagged(self, bp: int) -> list[int]:
        return sorted(v.vid for v in self.vlans.values() if bp in v.egress and bp not in v.untagged)

    def trunk_ports(self) -> set[int]:
        return {bp for bp in self.bp_to_if if self.tagged(bp)}


# ------------------------------------------------------------------ plug-in
class SnmpSwitchPlugin(DevicePlugin):
    """Switch géré par SNMP. Les écritures (Q-BRIDGE, IF-MIB, POWER-ETHERNET) demandent une
    communauté en écriture. `writable = False` → lecture seule sauf option {"write": true}."""

    writable = True
    vendor = ""
    capabilities = frozenset({Capability.DISCOVERY, Capability.PORTS, Capability.VLANS,
                              Capability.TRUNK, Capability.POE})
    # Particularités de certains firmwares (Netgear S350 notamment) :
    # - sequential_sets : une écriture par requête, dans l'ordre (pas de requête SNMP à plusieurs variables) ;
    # - egress_resets_untagged : réécrire la liste des membres d'un VLAN repasse ses ports en taggé, le masque
    #   non taggé est donc réécrit après chaque liste des membres ;
    # - pvid_deferred : le PVID écrit n'est appliqué qu'une fois le port non taggé dans ce VLAN (ou bien plus
    #   tard) ; il est écrit à sa place habituelle mais vérifié après le passage en non taggé, avec plus de délai.
    sequential_sets = False
    egress_resets_untagged = False
    pvid_deferred = False

    def __init__(self, conn: ConnectionInfo, options: dict[str, Any] | None = None,
                 session: SnmpSession | None = None):
        super().__init__(conn, options)
        self.snmp: SnmpSession = session or PysnmpSession(conn)
        self._walks: dict[str, dict[str, Any]] = {}

    def connect(self) -> None:
        self.snmp.connect()

    def close(self) -> None:
        self.snmp.close()

    # ------------------------------------------------------------ lecture
    def w(self, key: str) -> dict[str, Any]:
        """Walk mis en cache, renvoyé sous forme {index: valeur} ; {} si la MIB est absente."""
        if key not in self._walks:
            try:
                self._walks[key] = sub(self.snmp.walk(OID[key]), OID[key])
            except DeviceUnreachable:
                raise
            except Exception:  # noqa: BLE001
                self._walks[key] = {}
        return self._walks[key]

    def invalidate(self) -> None:
        self._walks.clear()

    def port_maps(self) -> tuple[dict[int, str], dict[int, int]]:
        """({ifIndex: nom}, {port de pont: ifIndex}) d'après IF-MIB / BRIDGE-MIB."""
        names = {int(k): text(v) for k, v in self.w("ifName").items() if k.isdigit()}
        for k, v in self.w("ifDescr").items():
            if k.isdigit() and not names.get(int(k)):
                names[int(k)] = text(v)
        types = {int(k): v for k, v in self.w("ifType").items() if k.isdigit()}
        bp_to_if = {int(k): int(v) for k, v in self.w("basePortIfIndex").items() if k.isdigit()}
        if not bp_to_if:  # pas de BRIDGE-MIB : port de pont = ifIndex des ports physiques
            bp_to_if = {i: i for i, t in types.items() if t in PHYSICAL_IFTYPES}
        return names, bp_to_if

    def model(self) -> SwitchModel:
        names, bp_to_if = self.port_maps()
        egress = {int(k): v for k, v in self.w("vlanStaticEgress").items() if k.isdigit()}
        untagged = {int(k): v for k, v in self.w("vlanStaticUntagged").items() if k.isdigit()}
        vlan_names = {int(k): text(v) for k, v in self.w("vlanStaticName").items() if k.isdigit()}
        vids = set(egress) | set(vlan_names)
        vlans = {vid: VlanRow(vid, vlan_names.get(vid, ""), bits_to_ports(egress.get(vid)),
                              bits_to_ports(untagged.get(vid))) for vid in vids}
        width = max([len(v) for v in egress.values() if isinstance(v, bytes)] or [(max(bp_to_if or [8]) + 7) // 8])
        pvid = {int(k): int(v) for k, v in self.w("pvid").items() if k.isdigit()}
        return SwitchModel(names, bp_to_if, vlans, pvid, width)

    def system(self) -> dict[str, Any]:
        return self.snmp.get([OID["sysDescr"], OID["sysObjectID"], OID["sysUpTime"], OID["sysName"]])

    def facts(self) -> DeviceFacts:
        s = self.system()
        descr = text(s.get(OID["sysDescr"]))
        first = lambda key: next((text(v) for v in self.w(key).values() if text(v)), "")  # noqa: E731
        try:
            base_mac = self.snmp.get([OID["baseBridgeAddress"]]).get(OID["baseBridgeAddress"])
        except Exception:  # noqa: BLE001
            base_mac = None
        uptime = s.get(OID["sysUpTime"])
        return DeviceFacts(
            identity=text(s.get(OID["sysName"])),
            vendor=self.vendor,
            model=first("entModel") or descr.split(",")[0][:60],
            serial=first("entSerial") or None,
            os_version=first("entSoftwareRev") or (re.search(r"\b(?:v|V|version\s*)(\d+(?:\.\d+)+)", descr) or [None, ""])[1],
            uptime_seconds=int(uptime) // 100 if isinstance(uptime, int) else None,
            mac=norm_mac(base_mac.hex()) if isinstance(base_mac, bytes) else None,
            role="switch",
            driver=self.name,
            extra={"sys_descr": descr, "sys_object_id": text(s.get(OID["sysObjectID"]))},
        )

    def neighbors(self) -> list[Neighbor]:
        names = self.w("lldpRemSysName")
        if not names:
            return []
        chassis, ports, descs = self.w("lldpRemChassisId"), self.w("lldpRemPortId"), self.w("lldpRemSysDesc")
        addrs: dict[tuple[str, str], str] = {}
        for idx in self.w("lldpRemManAddrIfSubtype"):
            parts = idx.split(".")  # timemark.local.index.subtype.len.a.b.c.d
            if len(parts) >= 9 and parts[3] == "1" and parts[4] == "4":
                addrs[(parts[1], parts[2])] = ".".join(parts[5:9])
        m = self.model()
        out = []
        for idx, name in names.items():
            parts = idx.split(".")
            if len(parts) < 3:
                continue
            local = int(parts[1])
            ifx = local if local in m.if_name else m.bp_to_if.get(local, local)
            port = _port_id(ports.get(idx))
            platform, board = mikrotik_board(text(descs.get(idx)))
            ch = chassis.get(idx)
            out.append(Neighbor(
                interface=m.if_name.get(ifx, str(local)), identity=text(name) or None,
                address=addrs.get((parts[1], parts[2])),
                mac=norm_mac(ch.hex()) if isinstance(ch, bytes) and len(ch) == 6 else norm_mac(text(ch)),
                platform=platform, board=board, remote_interface=port,
            ))
        return out

    def _poe(self, m: SwitchModel) -> dict[int, dict[str, Any]]:
        """{ifIndex: {admin, status, index}} ; index PoE « groupe.port » rattaché par ifIndex puis port de pont."""
        out: dict[int, dict[str, Any]] = {}
        detection = self.w("pethDetection")
        for idx, admin in self.w("pethAdmin").items():
            parts = idx.split(".")
            if len(parts) != 2:
                continue
            port = int(parts[1])
            ifx = port if port in m.if_name else m.bp_to_if.get(port, port)
            out[ifx] = {"admin": admin == 1, "status": PETH_STATUS.get(detection.get(idx)), "index": idx}
        return out

    def uplinks(self, m: SwitchModel | None = None) -> set[str]:
        m = m or self.model()
        trunks = {m.port_name(bp) for bp in m.trunk_ports()}
        return trunks | {n.interface for n in self.neighbors() if looks_infra(n)}

    def interfaces(self) -> list[Interface]:
        m = self.model()
        types = {int(k): v for k, v in self.w("ifType").items() if k.isdigit()}
        get = lambda key: {int(k): v for k, v in self.w(key).items() if k.isdigit()}  # noqa: E731
        admin, oper, speed = get("ifAdminStatus"), get("ifOperStatus"), get("ifHighSpeed")
        mac, alias, rx, tx, mtu, descr = (get("ifPhysAddress"), get("ifAlias"), get("ifHCInOctets"),
                                          get("ifHCOutOctets"), get("ifMtu"), get("ifDescr"))
        poe = self._poe(m)
        uplinks = self.uplinks(m)
        if_to_bp = m.if_to_bp
        out = []
        for pos, ifx in enumerate(sorted(types)):
            t = types[ifx]
            physical = t in PHYSICAL_IFTYPES
            if not physical and t not in LOGICAL_IFTYPES:
                continue
            name = m.if_name.get(ifx, str(ifx))
            d = text(descr.get(ifx)).lower()
            kind = ("sfp-plus" if "10g" in d or "sfp+" in d else "sfp" if "sfp" in d or "fiber" in d else "ether") \
                if physical else LOGICAL_IFTYPES[t]
            bp = if_to_bp.get(ifx)
            tagged = m.tagged(bp) if bp else []
            pe = poe.get(ifx)
            up = oper.get(ifx) == 1
            out.append(Interface(
                name=name, type=kind, physical=physical, position=pos,
                mac=norm_mac(mac[ifx].hex()) if isinstance(mac.get(ifx), bytes) and len(mac[ifx]) == 6 else None,
                admin_up=admin.get(ifx, 1) == 1, oper_up=up,
                speed_mbps=(speed.get(ifx) or None) if up else None,
                mtu=mtu.get(ifx), comment=text(alias.get(ifx)) or None,
                mode=("trunk" if tagged else "access") if bp else ("routed" if physical else "none"),
                pvid=m.pvid.get(bp) if bp else None, tagged_vlans=tagged,
                is_uplink=name in uplinks,
                poe_supported=pe is not None, poe_mode=("auto-on" if pe["admin"] else "off") if pe else None,
                poe_status=pe.get("status") if pe else None,
                rx_bytes=rx.get(ifx), tx_bytes=tx.get(ifx),
            ))
        return out

    def vlans(self) -> list[Vlan]:
        m = self.model()
        return [Vlan(vid=v.vid, name=v.name or None,
                     tagged=sorted(m.port_name(b) for b in v.egress - v.untagged),
                     untagged=sorted(m.port_name(b) for b in v.untagged))
                for v in sorted(m.vlans.values(), key=lambda v: v.vid)]

    def macs(self) -> list[MacEntry]:
        m = self.model()
        out: list[MacEntry] = []
        status = self.w("qFdbStatus")
        for idx, bp in self.w("qFdbPort").items():
            parts = idx.split(".")
            if len(parts) != 7 or not bp or status.get(idx, 3) != 3:
                continue
            mac = ":".join(f"{int(p):02X}" for p in parts[1:])
            out.append(MacEntry(mac=mac, interface=m.port_name(int(bp)), vlan=int(parts[0])))
        if not out:
            for idx, bp in self.w("dFdbPort").items():
                parts = idx.split(".")
                if len(parts) == 6 and bp:
                    out.append(MacEntry(mac=":".join(f"{int(p):02X}" for p in parts), interface=m.port_name(int(bp))))
        return out

    def export_config(self) -> dict[str, Any]:
        """Pas de configuration texte accessible en SNMP : instantané structuré (identité, ports, VLAN, PVID, PoE)."""
        import json
        from dataclasses import asdict
        facts = self.facts()
        snapshot = {
            "format": "netmanager-snapshot", "source": "snmp",
            "device": {"name": facts.identity, "vendor": facts.vendor, "model": facts.model,
                       "serial": facts.serial, "os_version": facts.os_version},
            "vlans": [asdict(v) for v in self.vlans()],
            "interfaces": [{k: v for k, v in asdict(i).items()
                            if k not in ("rx_bytes", "tx_bytes", "oper_up", "speed_mbps", "poe_power_w", "poe_status")}
                           for i in self.interfaces()],
        }
        return {"format": "json", "extension": "json",
                "content": json.dumps(snapshot, ensure_ascii=False, indent=2) + chr(10)}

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
        }

    def plan_op(self, op: dict[str, Any]) -> list[Change]:
        if not (self.writable or self.options.get("write")):
            raise UnsupportedOperation(f"Plug-in {self.name} en lecture seule")
        handler = self.handlers().get(op.get("op", ""))
        if handler is None:
            raise UnsupportedOperation(f"Opération non supportée par {self.name} : {op.get('op')}")
        return handler(op)

    def execute(self, change: Change) -> None:
        if change.action == "snmp":
            try:
                self._write(change.params["set"])
            except Exception:
                # étape interrompue à mi-chemin (écritures successives) : on défait ce qui a pu passer
                if self.sequential_sets and change.before:
                    try:
                        self._write(change.before["set"])
                    except Exception:  # noqa: BLE001
                        pass
                self.invalidate()
                raise
            self.invalidate()
            if not change.params.get("no_verify"):
                attempts = 45 if self.pvid_deferred and change.params.get("verify") else 8
                self._verify(change.params["set"] + (change.params.get("verify") or []), attempts)
        elif change.action == "wait":
            time.sleep(float(change.params.get("seconds", 1)))
        else:
            raise ValueError(f"Action inconnue : {change.action}")

    def _verify(self, varbinds: list[list[Any]], attempts: int = 8) -> None:
        """Relit les valeurs écrites : certains firmwares (ex. Netgear GS310TP 1.0.0.12) répondent « OK » à une
        écriture SNMP sans l'appliquer. On s'arrête alors (annulation des étapes déjà faites) avec un message clair."""
        # certains switches (Netgear GS310TP) appliquent l'écriture avec quelques secondes de retard :
        # relectures espacées avant de conclure
        for attempt in range(attempts):
            try:
                current = self.snmp.get([oid for oid, _k, _v in varbinds])
            except PluginError:
                return  # relecture impossible : on ne conclut pas
            if self._matches(varbinds, current):
                return
            time.sleep(1)
        self._matches(varbinds, current, raise_on_mismatch=True)

    @staticmethod
    def _matches(varbinds: list[list[Any]], current: dict[str, Any], raise_on_mismatch: bool = False) -> bool:
        for oid, kind, value in varbinds:
            got = current.get(oid)
            if oid.startswith(OID["vlanStaticRowStatus"] + "."):
                # RowStatus : createAndGo (4) → active (1), createAndWait (5) → notInService (2/3) ou active,
                # destroy (6) → ligne absente
                want = int(value)
                ok = (got in (None, 0) if want == ROW_DESTROY
                      else got in (1, 2, 3) if want in (ROW_CREATE_AND_GO, 5) else got == want)
                if not ok:
                    if raise_on_mismatch:
                        raise PluginError(f"L'équipement n'a pas appliqué l'état demandé pour {oid}")
                    return False
                continue
            if got is None:
                continue
            if kind == "x":
                same = bits_to_ports(got if isinstance(got, bytes) else b"") == bits_to_ports(bytes.fromhex(value))
            elif kind in ("i", "u"):
                same = isinstance(got, int) and got == int(value)
            else:
                same = (got.decode(errors="replace") if isinstance(got, bytes) else str(got)) == str(value)
            if not same:
                if raise_on_mismatch:
                    raise PluginError(
                        f"L'équipement a accepté l'écriture SNMP de {oid} sans l'appliquer (après plusieurs secondes) : son "
                        "firmware ne permet pas de modifier cette configuration par SNMP (à faire depuis son interface "
                        "web, ou après mise à jour du firmware)")
                return False
        return True

    def _write(self, varbinds: list[list[Any]]) -> None:
        if not self.sequential_sets:
            self.snmp.set(varbinds)
            return
        for vb in varbinds:
            self.snmp.set([vb])
            if vb[0].startswith(OID["vlanStaticEgress"] + ".") or vb[0].startswith(OID["vlanStaticUntagged"] + "."):
                # écriture appliquée en différé (~1 s) : la suivante doit partir de l'état écrit
                self._settle(vb)

    def _settle(self, vb: list[Any], attempts: int = 20) -> None:
        """Attend (≤ 10 s) que l'écriture soit visible avant la suivante ; la vérification finale tranche."""
        for _ in range(attempts):
            try:
                if self._matches([vb], self.snmp.get([vb[0]])):
                    return
            except PluginError:
                return
            time.sleep(0.5)

    def revert(self, change: Change) -> None:
        if change.action == "snmp" and change.before:
            self._write(change.before["set"])
            self.invalidate()

    def _guard(self, name: str, force: bool | None, m: SwitchModel) -> None:
        if not force and name in self.uplinks(m):
            raise GuardrailError(f"Le port {name} est un port montant / trunk : confirmation renforcée requise")

    def _alias(self, name: str) -> tuple[int, str]:
        m = self.model()
        ifx = next((i for i, n in m.if_name.items() if n == name), None)
        if ifx is None:
            raise PluginError(f"Port introuvable : {name}")
        return ifx, text({int(k): v for k, v in self.w("ifAlias").items() if k.isdigit()}.get(ifx)) or ""

    def op_set_description(self, op: dict[str, Any]) -> list[Change]:
        """Nom (description) du port sur l'équipement ; vide : supprimé."""
        name, want = str(op["interface"]), str(op.get("description") or "").strip()[:64]
        ifx, old = self._alias(name)
        if old == want:
            return []
        oid = f"{OID['ifAlias']}.{ifx}"
        return [snmp_change(f"Port {name} : nom « {want or '—'} »", [[oid, "s", want]], [[oid, "s", old]],
                            [f"ifAlias.{ifx} ({name}) = {want or '—'}"])]

    def op_set_admin(self, op: dict[str, Any]) -> list[Change]:
        m = self.model()
        name, enabled = str(op["interface"]), bool(op["enabled"])
        ifx = next((i for i, n in m.if_name.items() if n == name), None)
        if ifx is None:
            raise PluginError(f"Port introuvable : {name}")
        if not enabled:
            self._guard(name, op.get("force"), m)
        current = {int(k): v for k, v in self.w("ifAdminStatus").items() if k.isdigit()}.get(ifx, 1) == 1
        if current == enabled:
            return []
        oid = f"{OID['ifAdminStatus']}.{ifx}"
        return [snmp_change(f"{'Activation' if enabled else 'Désactivation'} du port {name}",
                            [[oid, "i", 1 if enabled else 2]], [[oid, "i", 1 if current else 2]],
                            [f"ifAdminStatus.{ifx} ({name}) = {'up' if enabled else 'down'}"])]

    def _vlan_changes(self, m: SwitchModel, target: dict[int, VlanRow], pvid_change: tuple[int, int] | None,
                      label: str) -> list[Change]:
        """Ordre sûr, accepté par les switches qui refusent un port non taggé dans deux VLAN (Netgear…) ou un
        PVID vers un VLAN dont le port n'est pas membre :
        1. création des VLAN ; 2. ajout des nouveaux membres, en taggé seulement ; 3. PVID ;
        4. retraits (dont l'ancien non taggé) ; 5. passage en non taggé dans le nouveau VLAN."""
        creates, adds, removes, untags = [], [], [], []

        def write(vid: int, egress: set[int], untagged: set[int], shrinking: bool) -> list[list[Any]]:
            # untagged ⊆ egress à tout instant : on agrandit egress d'abord, on réduit untagged d'abord
            e = [f"{OID['vlanStaticEgress']}.{vid}", "x", ports_to_hex(egress, m.width)]
            u = [f"{OID['vlanStaticUntagged']}.{vid}", "x", ports_to_hex(untagged, m.width)]
            if self.egress_resets_untagged:
                # le masque non taggé est toujours réécrit après la liste des membres
                return [u, e, list(u)] if shrinking else [e, u]
            return [u, e] if shrinking else [e, u]

        def step(vid: int, before: VlanRow, after_e: set[int], after_u: set[int]) -> Change | None:
            if before.egress == after_e and before.untagged == after_u:
                return None
            shrinking = not (after_e >= before.egress and after_u >= before.untagged)
            sets = write(vid, after_e, after_u, shrinking)
            rollback = write(vid, before.egress, before.untagged, not shrinking)
            tag = sorted(m.port_name(b) for b in after_e - after_u)
            untag = sorted(m.port_name(b) for b in after_u)
            return snmp_change(f"VLAN {vid} : non taggés [{', '.join(untag) or '—'}], taggés [{', '.join(tag) or '—'}]",
                               sets, rollback, [f"VLAN {vid} egress = {', '.join(sorted(m.port_name(b) for b in after_e)) or '—'}",
                                                f"VLAN {vid} untagged = {', '.join(untag) or '—'}"])

        for vid, row in sorted(target.items()):
            orig = m.vlans.get(vid)
            if orig is None:
                sets = [[f"{OID['vlanStaticRowStatus']}.{vid}", "i", ROW_CREATE_AND_GO]]
                if row.name:
                    sets.append([f"{OID['vlanStaticName']}.{vid}", "s", row.name[:32]])
                creates.append(snmp_change(f"Création du VLAN {vid}", sets,
                                           [[f"{OID['vlanStaticRowStatus']}.{vid}", "i", ROW_DESTROY]],
                                           [f"dot1qVlanStaticRowStatus.{vid} = createAndGo" + (f", nom « {row.name} »" if row.name else "")]))
                orig = VlanRow(vid, exists=False)
            # états intermédiaires
            e1, u1 = orig.egress | row.egress, set(orig.untagged)            # 2. ajouts (taggés)
            e2, u2 = set(row.egress), orig.untagged & row.untagged             # 4. retraits
            e3, u3 = set(row.egress), set(row.untagged)                        # 5. non taggés
            s1 = VlanRow(vid, egress=e1, untagged=u1)
            s2 = VlanRow(vid, egress=e2, untagged=u2)
            for bucket, before, ae, au in ((adds, orig, e1, u1), (removes, s1, e2, u2), (untags, s2, e3, u3)):
                if (c := step(vid, before, ae, au)) is not None:
                    bucket.append(c)
        pv = []
        if pvid_change:
            bp, new = pvid_change
            old = m.pvid.get(bp, 1)
            if old != new:
                oid = f"{OID['pvid']}.{bp}"
                change = snmp_change(f"{label} : PVID {old} → {new}", [[oid, "u", new]], [[oid, "u", old]],
                                     [f"dot1qPvid.{bp} ({m.port_name(bp)}) = {new}"])
                last_untag = next((c for c in reversed(untags)
                                   if c.params["set"][-1][0] == f"{OID['vlanStaticUntagged']}.{new}"), None)
                if self.pvid_deferred and last_untag is not None:
                    # appliqué par le switch au passage en non taggé : vérifié à ce moment-là
                    change.params["no_verify"] = True
                    last_untag.params["verify"] = [[oid, "u", new]]
                pv.append(change)
        return creates + adds + pv + removes + untags

    @staticmethod
    def _copy(m: SwitchModel) -> dict[int, VlanRow]:
        return {v: VlanRow(v, r.name, set(r.egress), set(r.untagged)) for v, r in m.vlans.items()}

    def op_set_access(self, op: dict[str, Any]) -> list[Change]:
        m = self.model()
        name, vid = str(op["interface"]), int(op["vlan"])
        bp = m.bp_of(name)
        self._guard(name, op.get("force"), m)
        target = self._copy(m)
        target.setdefault(vid, VlanRow(vid, f"VLAN{vid}"))
        for row in target.values():
            member = row.vid == vid
            (row.egress.add if member else row.egress.discard)(bp)
            (row.untagged.add if member else row.untagged.discard)(bp)
        return self._vlan_changes(m, target, (bp, vid), f"Port {name}")

    def op_set_trunk(self, op: dict[str, Any]) -> list[Change]:
        m = self.model()
        name = str(op["interface"])
        bp = m.bp_of(name)
        self._guard(name, op.get("force"), m)
        native = int(op["native"]) if op.get("native") else m.pvid.get(bp, 1)
        vids = {int(v) for v in op.get("vlans", [])} - {native}
        target = self._copy(m)
        for v in vids | {native}:
            target.setdefault(v, VlanRow(v, f"VLAN{v}"))
        for row in target.values():
            row.egress.discard(bp)
            row.untagged.discard(bp)
            if row.vid in vids:
                row.egress.add(bp)
            elif row.vid == native:
                row.egress.add(bp)
                row.untagged.add(bp)
        return self._vlan_changes(m, target, (bp, native), f"Port {name}")

    def op_vlan_propagate(self, op: dict[str, Any]) -> list[Change]:
        m = self.model()
        trunks = {m.bp_of(str(p)) for p in op["ports"]} if op.get("ports") is not None else m.trunk_ports()
        target = self._copy(m)
        renames = []
        for item in op.get("vlans", []):
            vid = int(item["vid"] if isinstance(item, dict) else item)
            given = item.get("name") if isinstance(item, dict) else None
            name = given or f"VLAN{vid}"
            row = target.setdefault(vid, VlanRow(vid, name))
            row.egress |= trunks
            old = m.vlans[vid].name if vid in m.vlans else None
            if given and op.get("rename") and vid in m.vlans and (old or "") != given[:32]:
                oid = f"{OID['vlanStaticName']}.{vid}"
                renames.append(snmp_change(f"VLAN {vid} : nom « {given[:32]} »", [[oid, "s", given[:32]]],
                                           [[oid, "s", old or ""]], [f"dot1qVlanStaticName.{vid} = {given[:32]}"]))
        return self._vlan_changes(m, target, None, "Propagation") + renames

    def _poe_entry(self, name: str) -> tuple[SwitchModel, dict[str, Any]]:
        m = self.model()
        ifx = next((i for i, n in m.if_name.items() if n == name), None)
        entry = self._poe(m).get(ifx) if ifx is not None else None
        if entry is None:
            raise PluginError(f"PoE non disponible sur le port {name}")
        return m, entry

    def op_poe_set(self, op: dict[str, Any]) -> list[Change]:
        name, mode = str(op["interface"]), op.get("mode")
        if not mode:
            return []
        if mode not in ("auto-on", "forced-on", "off"):
            raise PluginError(f"Mode PoE invalide : {mode}")
        _m, entry = self._poe_entry(name)
        want = mode != "off"
        if entry["admin"] == want:
            return []
        oid = f"{OID['pethAdmin']}.{entry['index']}"
        return [snmp_change(f"PoE port {name} : {'activé' if want else 'désactivé'}",
                            [[oid, "i", 1 if want else 2]], [[oid, "i", 1 if entry["admin"] else 2]],
                            [f"pethPsePortAdminEnable.{entry['index']} ({name}) = {'true' if want else 'false'}"])]

    def op_poe_cycle(self, op: dict[str, Any]) -> list[Change]:
        name = str(op["interface"])
        _m, entry = self._poe_entry(name)
        oid = f"{OID['pethAdmin']}.{entry['index']}"
        return [
            snmp_change(f"Coupure PoE port {name}", [[oid, "i", 2]], [[oid, "i", 1]], [f"pethPsePortAdminEnable ({name}) = false"]),
            Change("Attente", "", "wait", {"seconds": int(op.get("duration", 5))}),
            snmp_change(f"Rétablissement PoE port {name}", [[oid, "i", 1]], None, [f"pethPsePortAdminEnable ({name}) = true"]),
        ]
