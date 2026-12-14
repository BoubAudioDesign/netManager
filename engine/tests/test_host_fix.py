"""Correction de l'adresse de gestion d'un équipement d'après ses voisins."""
from netmanager_engine.sync import _maybe_fix_host


class FakeDb:
    def __init__(self, hosts=None):
        self.updates, self.jobs, self.hosts = [], [], hosts or {}

    def setting(self, key, default=None):
        return {"snmp_trap_host": "192.168.130.105"}.get(key, default)

    def one(self, sql, args):
        return {"id": 99} if "host=%s" in sql and args[0] in self.hosts else None

    def run(self, sql, args):
        self.updates.append(args)

    def has_pending_job(self, *a):
        return False

    def enqueue(self, *a):
        self.jobs.append(a)


def dev(**kw):
    return {"id": 18, "name": "GW-BAD-1", "host": "192.168.88.200", "status": "offline", "adoption_state": "managed", **kw}


def test_unreachable_device_takes_neighbor_address():
    db, d, s = FakeDb(), dev(), {}
    _maybe_fix_host(db, d, "192.168.130.110", s)
    assert d["host"] == "192.168.130.110" and s["host_changes"][0]["from"] == "192.168.88.200"
    assert db.jobs == [("collect", 18)]


def test_reachable_device_keeps_address_unless_server_lan():
    db = FakeDb()
    d = dev(status="online", host="10.0.0.1")
    _maybe_fix_host(db, d, "10.0.5.1", {})
    assert d["host"] == "10.0.0.1"  # joignable, ni l'une ni l'autre sur le réseau du serveur
    _maybe_fix_host(db, d, "192.168.130.110", {})
    assert d["host"] == "192.168.130.110"  # réseau du serveur préféré
    _maybe_fix_host(db, d, "192.168.88.200", {})
    assert d["host"] == "192.168.130.110"  # pas de retour en arrière


def test_ignores_link_local_and_taken_addresses():
    d = dev()
    _maybe_fix_host(FakeDb(), d, "169.254.1.1", {})
    _maybe_fix_host(FakeDb(hosts={"192.168.130.110"}), d, "192.168.130.110", {})
    assert d["host"] == "192.168.88.200"


# ------------------------------------------------------------------ découverte : identification des voisins
def test_guess_netgear_s350_and_silent_neighbors():
    from netmanager_engine.sync import guess_plugin, guess_role
    assert guess_plugin("S350", None, "SW04") == "netgear" and guess_role("S350", None) == "switch"
    # LLDP minimal (MAC seule, port « g1 ») : Netgear d'après l'OUI
    assert guess_plugin(None, None, None, "6C:CD:D6:9D:F7:2E", "g1") == "netgear"
    assert guess_role(None, None, "6C:CD:D6:9D:F7:2E") == "switch"
    # PC Windows annoncé en LLDP : ni plug-in ni rôle
    assert guess_plugin(None, None, "ANIM-13", "AC:B4:80:3C:4B:0F", "ac b4 80 3c 4b 0f") is None
    assert guess_role(None, None, "AC:B4:80:3C:4B:0F") is None


def test_looks_infra():
    from netmanager_engine.sdk import Neighbor
    from netmanager_engine.sdk.cli import looks_infra
    assert looks_infra(Neighbor(interface="24", platform="MikroTik", board="RB4011iGS+"))
    assert looks_infra(Neighbor(interface="13", mac="6C:CD:D6:9D:F7:2E"))
    assert not looks_infra(Neighbor(interface="1", identity="PC-4", mac="B4:2E:99:92:05:D1"))
    assert not looks_infra(Neighbor(interface="22", platform="sip78xx.11-0-0MPP-7Cisco IP Phone 7811"))
    assert not looks_infra(Neighbor(interface="5", platform="MikroTik", board="RBcAPGi-5acD2nD", identity="cAP ac"))


def test_local_cap_detection():
    from netmanager_engine.sync import _is_local_cap
    assert _is_local_cap("127.0.0.1") and _is_local_cap("fe80::1%bridge") and not _is_local_cap("192.168.88.11")


# ------------------------------------------------------------------ clients filaires : emplacement
class ClientDb:
    def __init__(self, row=None):
        self.row, self.writes = row, []

    def one(self, sql, args):
        return self.row

    def run(self, sql, args):
        self.writes.append(args)


def test_record_wired_priority():
    from datetime import datetime, timedelta
    from netmanager_engine.sync import record_wired
    now = datetime(2026, 12, 7, 18, 0)
    assert record_wired(ClientDb(), "AA:BB:CC:00:00:01", now, 4, "13", 10, via_uplink=True)  # inconnu → retenu
    precise = {"connection": "wired", "via_uplink": 0, "last_seen_at": now - timedelta(minutes=2)}
    assert not record_wired(ClientDb(precise), "AA:BB:CC:00:00:01", now, 4, "13", 10, via_uplink=True)
    assert record_wired(ClientDb(precise), "AA:BB:CC:00:00:01", now, 19, "GE1/0/5", 10)  # port d'accès : toujours
    stale = {**precise, "last_seen_at": now - timedelta(hours=1)}
    assert record_wired(ClientDb(stale), "AA:BB:CC:00:00:01", now, 4, "13", 10, via_uplink=True)
    # même switch : son port d'abord pris pour un accès est reconnu montant → il corrige son propre emplacement
    own = {**precise, "device_id": 27, "interface_name": "GigabitEthernet4"}
    assert record_wired(ClientDb(own), "AA:BB:CC:00:00:01", now, 27, "GigabitEthernet4", 1, via_uplink=True)
    assert not record_wired(ClientDb(own), "AA:BB:CC:00:00:01", now, 2, "ether3-DMZ", 130, via_uplink=True)
    wifi = {"connection": "wifi", "via_uplink": 0, "last_seen_at": now - timedelta(minutes=1)}
    assert not record_wired(ClientDb(wifi), "AA:BB:CC:00:00:01", now, 19, "GE1/0/5", 10)


def test_infra_macs():
    from netmanager_engine.sync import InfraMacs

    class Db:
        def all(self, sql, args=None):
            if "FROM devices" in sql:
                return [{"id": 19, "mac": "4C:AE:A3:39:C0:D8", "adoption_state": "managed"},
                        {"id": 17, "mac": "6C:CD:D6:9D:F7:2E", "adoption_state": "pending"}]
            return [{"device_id": 19, "mac": "4C:AE:A3:39:C0:E7"}]

    infra = InfraMacs(Db())
    assert infra.owner("4C:AE:A3:39:C1:30")["id"] == 19      # adresse voisine de la base (+0x58)
    assert infra.owner("6C:CD:D6:9D:F7:30")["id"] == 17
    assert infra.owner("4c:ae:a3:39:c0:e7")["id"] == 19      # adresse d'un port
    assert infra.owner("AC:B4:80:3C:3B:70") is None          # PC
    assert infra.owner("4C:AE:A3:39:F0:00") is None          # même constructeur mais trop loin
    ports = infra.managed_ports([("4C:AE:A3:39:C1:30", "g7"), ("6C:CD:D6:9D:F7:30", "g3"), ("AC:B4:80:3C:3B:70", "g8")], 20)
    assert ports == {"g7"}  # 17 n'est pas adopté


# ------------------------------------------------------------------ doublons d'équipements
class DupDb:
    def __init__(self, devices, interfaces=()):
        self.devices = devices
        self.interfaces = list(interfaces)
        self.deleted = []

    def all(self, sql, args=None):
        if "FROM interfaces" in sql:
            return self.interfaces
        return [d for d in self.devices if d["id"] not in self.deleted]

    def run(self, sql, args=None):
        if sql.startswith("DELETE FROM devices"):
            self.deleted.append(args[0])


def dev2(id, name, host, mac, state="pending", synced=False, addresses=()):
    import json
    return {"id": id, "name": name, "host": host, "mac": mac, "adoption_state": state, "role": "router",
            "last_sync_at": "2026-12-07" if synced else None, "facts": json.dumps({"addresses": list(addresses)})}


MAINGW = dev2(2, "MainGW", "192.168.130.1", "00:04:23:E1:72:49", "managed", True,
              ["192.168.130.1/24 (vlan130)", "192.168.88.1/24 (bridge)"])


def test_merge_same_mac_keeps_managed_with_admin_address():
    from netmanager_engine.sync import merge_duplicates
    db = DupDb([MAINGW, dev2(14, "MAIN-GW", "192.168.88.1", "00:04:23:E1:72:49", "ignored")])
    merged = merge_duplicates(db)
    assert db.deleted == [14] and merged[0]["kept"] == 2


def test_merge_other_ip_without_mac():
    from netmanager_engine.sync import merge_duplicates
    db = DupDb([MAINGW, dev2(30, "192.168.88.1", "192.168.88.1", None)])
    merge_duplicates(db)
    assert db.deleted == [30]


def test_factory_mikrotik_on_same_ip_is_not_merged():
    from netmanager_engine.sync import merge_duplicates
    db = DupDb([MAINGW, dev2(31, "MikroTik", "192.168.88.1", "48:A9:8A:00:00:01")])  # autre équipement
    assert merge_duplicates(db) == [] and db.deleted == []
    # … sauf si sa MAC est celle d'un port du routeur
    db = DupDb([MAINGW, dev2(32, "MainGW-ether2", "192.168.88.1", "00:04:23:E1:72:4A")],
               [{"device_id": 2, "mac": "00:04:23:E1:72:4A"}])
    merge_duplicates(db)
    assert db.deleted == [32]


def test_two_managed_devices_are_never_merged():
    from netmanager_engine.sync import merge_duplicates
    db = DupDb([MAINGW, dev2(15, "Copie", "192.168.0.9", "00:04:23:E1:72:49", "managed", True)])
    assert merge_duplicates(db) == [] and db.deleted == []


def test_admin_address_of_collected_device_never_changes():
    db, d = FakeDb(), dev(status="offline", host="192.168.130.1", last_sync_at="2026-12-07")
    _maybe_fix_host(db, d, "192.168.88.1", {})
    assert d["host"] == "192.168.130.1" and db.jobs == []


# ------------------------------------------------------------------ découverte par l'adresse MAC des clients
def test_infra_client_candidates():
    from netmanager_engine.sync import infra_client_candidate
    # BAD-8-01 : Netgear sans SNMP ni LLDP, derrière un switch non adopté
    c = infra_client_candidate({"mac": "6c:cd:d6:9e:0a:32", "ip": "192.168.130.156", "hostname": "BAD-8-01"})
    assert c == {"name": "BAD-8-01", "host": "192.168.130.156", "mac": "6C:CD:D6:9E:0A:32", "plugin": "netgear",
                 "role": "switch", "vendor": "Netgear"}
    hp = infra_client_candidate({"mac": "64:31:50:00:00:07", "ip": "192.0.2.7"})
    assert (hp["name"], hp["plugin"], hp["role"]) == ("192.0.2.7", None, "switch")  # ProCurve ou Comware
    assert infra_client_candidate({"mac": "E8:9C:25:6D:E0:5C", "ip": "192.168.130.142"}) is None  # PC
    assert infra_client_candidate({"mac": "6C:CD:D6:9E:0A:32", "ip": None}) is None  # sans adresse : injoignable


class DiscoverDb:
    def __init__(self, devices=()):
        self.devices, self.inserted, self.deleted = list(devices), [], []
        self.clients = [{"id": 103, "mac": "6C:CD:D6:9E:0A:32", "ip": "192.168.130.156", "hostname": "BAD-8-01", "alias": None},
                        {"id": 104, "mac": "E8:9C:25:6D:E0:5C", "ip": "192.168.130.142", "hostname": "DESKTOP", "alias": None}]

    def all(self, sql, args=None):
        if "FROM clients" in sql:
            return self.clients
        if "FROM devices" in sql:
            return self.devices
        return []

    def one(self, sql, args=None):
        args = list(args or [])
        return next((d for d in self.devices if d.get("mac") in args or d.get("host") in args), None)

    def run(self, sql, args=None):
        if sql.startswith("INSERT INTO devices"):
            self.inserted.append(args)
            return 500 + len(self.inserted)
        if sql.startswith("DELETE FROM clients"):
            self.deleted.append(args[0])


def test_discover_infra_clients_creates_pending_once():
    from netmanager_engine.sync import discover_infra_clients
    db = DiscoverDb()
    assert discover_infra_clients(db) == [501]
    assert db.inserted[0][:6] == ("BAD-8-01", "192.168.130.156", "6C:CD:D6:9E:0A:32", "netgear", "switch", "Netgear")
    assert db.deleted == [103]  # retiré de la liste des clients
    # déjà connu (fiche en attente, ignorée ou gérée) : pas de nouvelle fiche
    db2 = DiscoverDb(devices=[{"id": 30, "mac": "6C:CD:D6:9E:0A:32", "host": "192.168.130.156", "adoption_state": "ignored"}])
    assert discover_infra_clients(db2) == [] and db2.inserted == []


class Rec:
    """Base minimale : VLAN 2 (192.168.2.0/24) et VLAN 10 (192.168.0.0/24) routés ; clients et leur VLAN."""
    def __init__(self, vlans=None):
        self.rows, self.vlans = [], vlans or {}
        self.subnets = {2: "192.168.2.1/24", 10: "192.168.0.1/24"}

    def all(self, sql, args=None):
        if "FROM vlans" in sql:
            assert "vid <> 1" in sql  # VLAN par défaut exclu
            return [{"vid": v, "l3": f'{{"address": "{a}"}}'} for v, a in self.subnets.items()]
        return [{"mac": m, "vlan": v} for m, v in self.vlans.items()]

    def run(self, sql, args=None):
        self.rows.append((sql, args))


class NoInfra:
    def owner(self, mac):
        return None


def test_stale_arp_entry_is_not_a_sighting():
    """Entrée ARP « failed » d'un équipement débranché : l'adresse est notée, mais pas de date « vu le » ;
    la découverte (clients vus depuis 7 jours) ne repropose donc pas l'équipement retiré."""
    from datetime import datetime
    from types import SimpleNamespace as NS
    from netmanager_engine.sync import store_addresses

    now = datetime(2026, 12, 11, 12, 0)
    state = NS(leases=[], arp=[NS(mac="64:31:50:00:00:07", ip="192.0.2.7", active=False),
                               NS(mac="AA:BB:CC:00:00:01", ip="192.0.2.8", active=True)])
    db = Rec()
    store_addresses(db, state, NoInfra(), now)
    stale, live = sorted(db.rows, key=lambda r: r[1][0] != "64:31:50:00:00:07")
    assert "0,%s,NULL)" in stale[0] and stale[1] == ("64:31:50:00:00:07", "192.0.2.7", None, now)  # vu le : vide
    assert "online=1" in live[0] and live[1][-1] == now


class RootDb:
    """MainGW (2) routeur principal ; BAD-8-01 (27) voit sa MAC sur GigabitEthernet4, SW04 (23) sur GigabitEthernet10."""
    def __init__(self, row):
        self.row, self.writes = row, []

    def one(self, sql, args=None):
        if "is_seed" in sql:
            return {"id": 2}
        if "FROM clients" in sql:
            return self.row
        if "mac_devices FROM interfaces" in sql:
            ports = {(27, "GigabitEthernet4"): "[2, 11, 16, 18]", (23, "GigabitEthernet9"): "[18]"}
            return {"mac_devices": ports.get(tuple(args))}
        return None

    def all(self, sql, args=None):
        return []

    def run(self, sql, args=None):
        self.writes.append(args)


def test_root_facing_port_does_not_move_client_behind_downstream_port():
    """HD96 : derrière SW04 GigabitEthernet9 (PS308G non géré), vu aussi par diffusion sur le port de BAD-8-01
    tourné vers le routeur : ce dernier ne le déplace pas ; l'inverse corrige l'emplacement."""
    from datetime import datetime, timedelta
    from netmanager_engine.sync import record_wired
    now = datetime(2026, 12, 11, 17, 0)
    mac = "10:C7:3F:00:00:01"
    on_sw04 = {"connection": "wired", "via_uplink": 1, "device_id": 23, "interface_name": "GigabitEthernet9",
               "last_seen_at": now - timedelta(minutes=1)}
    assert not record_wired(RootDb(on_sw04), mac, now, 27, "GigabitEthernet4", 130, via_uplink=True, toward_root=True)
    on_bad = {**on_sw04, "device_id": 27, "interface_name": "GigabitEthernet4"}
    assert record_wired(RootDb(on_bad), mac, now, 23, "GigabitEthernet9", 130, via_uplink=True)
    # deux ports tournés vers le routeur : le dernier vu l'emporte (comportement inchangé)
    assert record_wired(RootDb(on_bad), mac, now, 26, "GigabitEthernet1/0/48", 130, via_uplink=True, toward_root=True)


def test_root_ports():
    from netmanager_engine.sync import root_ports

    class Infra:
        def owner(self, mac):
            return {"id": 2} if mac.startswith("78:9A:18:16") else None

    pairs = [("78:9A:18:16:6F:C0", "GigabitEthernet10"), ("10:C7:3F:00:00:01", "GigabitEthernet9")]
    assert root_ports(RootDb(None), Infra(), 23, pairs) == {"GigabitEthernet10"}
    assert root_ports(RootDb(None), Infra(), 2, pairs) == set()  # le routeur principal n'a pas de port « vers lui »


def test_address_of_client_moved_to_another_vlan():
    """Signage-1 passé du VLAN 10 au VLAN 2 : MainGW garde l'entrée ARP périmée 192.168.0.21 (vlan10) et le bail
    actif 192.168.2.17 ; l'adresse retenue est celle du VLAN où il est vu, jamais l'ancienne."""
    from datetime import datetime
    from types import SimpleNamespace as NS
    from netmanager_engine.sync import store_addresses
    now = datetime(2026, 12, 11, 18, 0)
    mac = "B8:27:EB:00:00:3C"
    lease = NS(mac=mac, ip="192.168.2.17", status="bound", hostname="Signage-1")
    old = NS(mac=mac, ip="192.168.0.21", active=False)
    # bail actif + ARP périmé : le bail l'emporte, quel que soit l'ordre des entrées
    for arp in ([old], [old, old]):
        db = Rec({mac: 2})
        store_addresses(db, NS(leases=[lease], arp=arp), NoInfra(), now)
        assert db.rows[0][1][1] == "192.168.2.17" and "ip=VALUES(ip)" in db.rows[0][0]
    # ARP périmé seul, hors du sous-réseau du VLAN 2 : l'adresse connue n'est pas remplacée
    db = Rec({mac: 2})
    store_addresses(db, NS(leases=[], arp=[old]), NoInfra(), now)
    assert "ip=ip" in db.rows[0][0]
    # deux entrées ARP actives : celle du VLAN où le client est vu
    db = Rec({mac: 2})
    store_addresses(db, NS(leases=[], arp=[NS(mac=mac, ip="192.168.0.21", active=True),
                                           NS(mac=mac, ip="192.168.2.17", active=True)]), NoInfra(), now)
    assert db.rows[0][1][1] == "192.168.2.17" and "online=1" in db.rows[0][0]


def test_lease_shown_is_the_one_of_the_chosen_address():
    """A510-IP passé du VLAN 130 au VLAN 5 : MainGW garde deux baux « bound » (dhcp-130 et dhcp-50 VOIP). La fiche
    affiche celui de l'adresse retenue, quel que soit l'ordre des baux."""
    from datetime import datetime
    from types import SimpleNamespace as NS
    from netmanager_engine.sync import lease_for, store_addresses
    mac = "7C:2F:80:A4:C8:9C"
    old = NS(mac=mac, ip="192.168.130.100", status="bound", hostname=None, server="dhcp-130")
    new = NS(mac=mac, ip="192.168.50.95", status="bound", hostname=None, server="dhcp-50 VOIP")
    for leases in ([old, new], [new, old]):
        db = Rec({mac: 5})
        db.subnets = {5: "192.168.50.1/24", 130: "192.168.130.1/24"}
        chosen = store_addresses(db, NS(leases=leases, arp=[]), NoInfra(), datetime(2026, 12, 12, 0, 18))
        assert chosen == {mac: "192.168.50.95"}
        assert lease_for(leases, chosen[mac]) is new
    # adresse connue gardée (aucune retenue) : un bail actif plutôt qu'un bail expiré
    expired = NS(mac=mac, ip="192.168.130.100", status="waiting")
    assert lease_for([expired, new], None) is new
    assert lease_for([expired], None) is expired


# ------------------------------------------------------------------ routeur isolé (NAT)
def test_isolated_router_keeps_only_wan_neighbors():
    from types import SimpleNamespace as NS
    from netmanager_engine.sdk import Neighbor
    from netmanager_engine.sync import wan_neighbors
    lan = Neighbor(interface="ether6-TRUNK1", identity="192.168.10.2")
    wan = Neighbor(interface="bridge-WAN/ether1-WAN", identity="SW04")
    assert wan_neighbors(NS(neighbors=[lan, wan], wan_interface="ether1-WAN")) == [wan]
    assert wan_neighbors(NS(neighbors=[lan, wan], wan_interface=None)) == []  # WAN inconnu : rien


def test_isolated_router_does_not_locate_clients():
    """GW-BAD-1 isolé : un switch qui voit ses adresses MAC sur un port garde les clients de ce port."""
    from netmanager_engine.sync import InfraMacs, is_managed

    class Db:
        def all(self, sql, args=None):
            if "FROM devices" in sql:
                return [{"id": 18, "mac": "78:9A:18:7B:67:07", "adoption_state": "managed", "isolated": 1},
                        {"id": 19, "mac": "4C:AE:A3:39:C0:D8", "adoption_state": "managed", "isolated": 0}]
            return []

    infra = InfraMacs(Db())
    assert infra.managed_ports([("78:9A:18:7B:67:08", "g9"), ("4C:AE:A3:39:C0:E0", "g10")], 23) == {"g10"}
    assert not is_managed({"adoption_state": "managed", "isolated": 1}) and not is_managed(None)


def test_mikrotik_nat_rules():
    from plugins.mikrotik.plugin import nat_rules
    rows = [{"chain": "srcnat", "action": "masquerade", "out-interface": "ether1-WAN", "disabled": "false"},
            {"chain": "srcnat", "action": "masquerade", "out-interface-list": "WAN", "disabled": "true"},
            {"chain": "dstnat", "action": "dst-nat", "in-interface": "ether1-WAN"},
            {"chain": "srcnat", "action": "accept"}]
    assert nat_rules(rows) == [{"action": "masquerade", "out_interface": "ether1-WAN", "src_address": None}]


# ------------------------------------------------------------------ switch sans VLAN
def test_vlan_unaware_switch():
    from types import SimpleNamespace as NS
    from netmanager_engine.sync import vlan_unaware
    port = lambda name, pvid=1, tagged=(), mode="access": NS(name=name, physical=True, pvid=pvid, tagged_vlans=list(tagged), mode=mode)
    flat = NS(interfaces=[port("g1"), port("g4"), NS(name="vlan1", physical=False, pvid=None, tagged_vlans=[], mode=None)],
              vlans=[NS(vid=1), NS(vid=2), NS(vid=4089)])  # VLAN déclarés sans port membre : sans effet
    assert vlan_unaware(flat)
    assert not vlan_unaware(NS(interfaces=[port("g1"), port("g4", 1, [130])], vlans=[NS(vid=1), NS(vid=130)]))
    assert vlan_unaware(NS(interfaces=[port("g1", 10), port("g2")], vlans=[NS(vid=1), NS(vid=10)]))  # accès seuls
    assert not vlan_unaware(NS(interfaces=[port("g1"), port("g2", 5, (), "trunk")], vlans=[NS(vid=1)]))  # trunk


def test_upstream_vlan_picks_closest_port_not_facing_router():
    """BAD-8-01 (27) : vu par MainGW ether3-DMZ (accès VLAN 130, derrière SW-DMZ) et par le port de SW-Info-DEV tourné
    vers MainGW (trunk, natif 1) : le VLAN retenu est 130."""
    from netmanager_engine.sync import upstream_vlan

    class Db:
        def one(self, sql, args=None):
            return {"id": 2}  # routeur principal

        def all(self, sql, args=None):
            return [{"device_id": 20, "device": "SW-Info-DEV", "name": "GigabitEthernet8", "pvid": 1,
                     "mac_devices": "[2, 11, 18, 19, 25, 27, 32]"},
                    {"device_id": 2, "device": "MainGW", "name": "ether3-DMZ", "pvid": 130, "mac_devices": "[16, 27]"}]

    assert upstream_vlan(Db(), 27) == {"vid": 130, "device_id": 2, "via": "MainGW ether3-DMZ", "tagged": []}


def test_flat_client_vlan():
    """Trame non taggée → VLAN natif du port amont ; trame taggée qui traverse le switch (SW-WiFi, bornes) → inchangée."""
    from netmanager_engine.sync import flat_client_vlan
    flat = {"vid": 130}
    assert flat_client_vlan(flat, 1) == 130 and flat_client_vlan(flat, None) == 130
    assert flat_client_vlan(flat, 55) == 55
    assert flat_client_vlan(None, 1) == 1


def test_resolve_port():
    from netmanager_engine.sync import resolve_port
    comware = ["GigabitEthernet1/0/1", "GigabitEthernet1/0/47", "GigabitEthernet1/0/48", "Ten-GigabitEthernet1/0/49"]
    assert resolve_port(comware, "48 Interface") == "GigabitEthernet1/0/48"
    assert resolve_port(comware, "47") == "GigabitEthernet1/0/47"
    assert resolve_port(comware, "1") == "GigabitEthernet1/0/1"
    netgear = [f"GigabitEthernet{i}" for i in range(1, 9)]
    assert resolve_port(netgear, "g7") == "GigabitEthernet7"
    assert resolve_port(netgear, "gigabitethernet4") == "GigabitEthernet4"
    assert resolve_port(["ether1", "ether2"], "Port #1") is None          # inconnu : nom annoncé gardé
    assert resolve_port(["1/1", "2/1"], "1") is None                    # ambigu : rien


def test_follow_renames_moves_references_to_new_name():
    """Port renommé (même nom d'usine) : nouveau nom reporté (port, voisins, clients, pare-feu) au lieu d'un nouveau port."""
    from types import SimpleNamespace

    from netmanager_engine.sdk import Interface
    from netmanager_engine.sync import follow_renames

    class Db:
        def __init__(self):
            self.runs = []

        def all(self, sql, args=()):
            if "FROM interfaces" in sql:
                return [{"name": "ether8", "default_name": "ether8"}, {"name": "ether2", "default_name": "ether2"}]
            if "FROM firewall_zones" in sql:
                return [{"id": 3, "interfaces": '["ether8", "ether3"]'}]
            return []

        def run(self, sql, args=()):
            self.runs.append((sql, args))

    db = Db()
    state = SimpleNamespace(interfaces=[Interface(name="ether8-SW-MAIN", default_name="ether8"),
                                    Interface(name="ether2", default_name="ether2")])
    assert follow_renames(db, 7, state) == [("ether8", "ether8-SW-MAIN")]
    tables = {sql.split()[1] if sql.startswith("UPDATE") else "delete" for sql, _ in db.runs}
    assert {"interfaces", "neighbors", "clients", "firewall_rules", "firewall_zones"} <= tables
    import json
    [zone] = [a for sql, a in db.runs if sql.startswith("UPDATE firewall_zones")]
    assert json.loads(zone[0]) == ["ether8-SW-MAIN", "ether3"] and zone[1] == 3
