"""Voisins périmés : entrée LLDP restée sur un port éteint, appareil déplacé sur une autre prise."""
from netmanager_engine.sdk import DeviceFacts, DeviceState, Interface, MacEntry, Neighbor
from netmanager_engine.sync import current_neighbors

MAC = "B4:B6:86:1E:32:31"


def port(name: str, up: bool) -> Interface:
    return Interface(name=name, type="ether", oper_up=up)


def test_neighbor_on_down_port_is_dropped():
    state = DeviceState(
        facts=DeviceFacts(),
        interfaces=[port("ge26", False), port("ge41", True)],
        neighbors=[Neighbor(interface="ge26", mac=MAC), Neighbor(interface="ge41", mac=MAC)],
    )
    assert [n.interface for n in current_neighbors(state)] == ["ge41"]


def test_moved_device_kept_only_where_mac_table_sees_it():
    state = DeviceState(
        facts=DeviceFacts(),
        interfaces=[port("ge26", True), port("ge41", True)],
        macs=[MacEntry(mac=MAC.lower(), interface="ge41")],
        neighbors=[Neighbor(interface="ge26", mac=MAC), Neighbor(interface="ge41", mac=MAC)],
    )
    assert [n.interface for n in current_neighbors(state)] == ["ge41"]


def test_unknown_location_keeps_every_entry():
    # table MAC muette : rien ne permet de trancher, on garde tout
    state = DeviceState(
        facts=DeviceFacts(),
        interfaces=[port("ge26", True), port("ge41", True)],
        neighbors=[Neighbor(interface="ge26", mac=MAC), Neighbor(interface="ge41", mac=MAC)],
    )
    assert len(current_neighbors(state)) == 2


def test_neighbor_on_unlisted_interface_is_kept():
    state = DeviceState(facts=DeviceFacts(), interfaces=[port("ether1", True)], neighbors=[Neighbor(interface="bridge", identity="sw")])
    assert len(current_neighbors(state)) == 1
