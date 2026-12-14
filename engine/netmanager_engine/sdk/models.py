"""Modèle de données unifié échangé entre les plug-ins et le moteur."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class DeviceFacts:
    identity: str = ""
    vendor: str = ""
    model: str = ""
    serial: str | None = None
    os_version: str = ""
    os_major: int | None = None
    uptime_seconds: int | None = None
    cpu_load: int | None = None
    mac: str | None = None
    role: str | None = None  # router | switch | ap | other
    driver: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Interface:
    name: str
    type: str = "ether"  # ether | sfp | sfp-plus | combo | wlan | bridge | vlan | ...
    mac: str | None = None
    position: int = 0
    physical: bool = True
    admin_up: bool = True
    oper_up: bool = False
    speed_mbps: int | None = None
    mtu: int | None = None
    comment: str | None = None
    # nom d'usine du port quand l'équipement permet de renommer l'interface (MikroTik : default-name) ;
    # sert au numéro affiché et à retrouver le nom choisi (« ether8-SW-MAIN » → « SW-MAIN »)
    default_name: str | None = None
    mode: str = "none"  # access | trunk | routed | none
    pvid: int | None = None
    tagged_vlans: list[int] = field(default_factory=list)
    is_uplink: bool = False
    mac_auth: bool = False  # authentification MAC (RADIUS) active sur le port
    mac_auth_multi_vlan: bool = False  # plusieurs devices authentifiés, chacun dans son VLAN
    # VLAN attribués aux sessions authentifiées du port (None : le plug-in ne sait pas les lire)
    active_vlans: list[int] | None = None
    poe_supported: bool = False
    poe_mode: str | None = None  # auto-on | forced-on | off
    poe_status: str | None = None
    poe_power_w: float | None = None
    poe_priority: str | None = None  # low | high | critical
    poe_max_w: float | None = None  # puissance maximale configurée
    rx_bytes: int | None = None
    tx_bytes: int | None = None


@dataclass
class Vlan:
    vid: int
    name: str | None = None
    tagged: list[str] = field(default_factory=list)
    untagged: list[str] = field(default_factory=list)


@dataclass
class MacEntry:
    mac: str
    interface: str
    vlan: int | None = None


@dataclass
class Neighbor:
    interface: str
    identity: str | None = None
    address: str | None = None
    mac: str | None = None
    platform: str | None = None
    board: str | None = None
    version: str | None = None
    remote_interface: str | None = None


@dataclass
class ArpEntry:
    ip: str
    mac: str
    interface: str | None = None
    active: bool = True  # entrée confirmée récemment (joignable) ; False : périmée / en échec


@dataclass
class DhcpLease:
    ip: str
    mac: str
    hostname: str | None = None
    status: str | None = None
    class_id: str | None = None  # option 60 (vendor class) : indice du système (« MSFT 5.0 », « android-dhcp-13 »…)
    client_id: str | None = None
    server: str | None = None
    dynamic: bool | None = None
    expires_after: str | None = None
    last_seen: str | None = None


@dataclass
class IpAddress:
    address: str  # CIDR
    network: str | None = None
    interface: str | None = None


@dataclass
class WifiAp:
    identity: str
    address: str | None = None
    mac: str | None = None
    board: str | None = None
    serial: str | None = None
    version: str | None = None
    state: str | None = None
    radios: list[str] = field(default_factory=list)


@dataclass
class WifiClient:
    mac: str
    ap_identity: str | None = None
    interface: str | None = None
    ssid: str | None = None
    signal: int | None = None
    tx_rate: str | None = None
    rx_rate: str | None = None
    uptime: str | None = None


@dataclass
class WifiSsid:
    name: str
    ssid: str
    vlan: int | None = None
    security: str = "wpa2-psk"
    passphrase: str | None = None
    hidden: bool = False


@dataclass
class WifiAccessRule:
    """Règle de la liste d'accès wifi du contrôleur, dans l'ordre du routeur (la première qui s'applique gagne).
    ssid : SSID visé (None : tous) ; mac : None pour une règle générale (rejet de tous les autres appareils) ;
    conditions : critères supplémentaires (interface, horaire, signal…) — règle laissée telle quelle par netManager."""
    remote_id: str
    position: int
    action: str
    mac: str | None = None
    ssid: str | None = None
    ssid_regexp: str | None = None
    comment: str | None = None
    disabled: bool = False
    conditions: dict[str, Any] = field(default_factory=dict)


@dataclass
class DeviceState:
    facts: DeviceFacts
    interfaces: list[Interface] = field(default_factory=list)
    vlans: list[Vlan] = field(default_factory=list)
    macs: list[MacEntry] = field(default_factory=list)
    neighbors: list[Neighbor] = field(default_factory=list)
    arp: list[ArpEntry] = field(default_factory=list)
    leases: list[DhcpLease] = field(default_factory=list)
    addresses: list[IpAddress] = field(default_factory=list)
    wan_interface: str | None = None
    capsman: bool = False
    wifi_aps: list[WifiAp] = field(default_factory=list)
    wifi_clients: list[WifiClient] = field(default_factory=list)
    wifi_ssids: list[WifiSsid] = field(default_factory=list)
    wifi_acl: list[WifiAccessRule] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
