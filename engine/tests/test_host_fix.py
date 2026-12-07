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
