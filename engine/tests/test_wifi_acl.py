"""Liste d'accès wifi CAPsMAN : listes blanches / noires par SSID, règles communes à tous les SSID."""
from __future__ import annotations

import pytest

from test_firewall import OrderedRos
from test_mikrotik import rb4011

from netmanager_engine.sdk import ConnectionInfo

from plugins.mikrotik.capsman import acl_regexp, acl_ssid

ACL = "/caps-man/access-list"
# extrait de la liste réelle de MainGW : listes blanches MJC_DOMO / MJC_TV, autorisations sur tous les SSID
MAINGW_ACL = [
    {".id": "*1", "mac-address": "B8:06:0D:DF:E0:A7", "ssid-regexp": "MJC_DOMO", "action": "accept", "disabled": False},
    {".id": "*7", "mac-address": "4C:C9:5E:33:55:94", "ssid-regexp": "MJC_TV", "action": "accept", "disabled": False},
    {".id": "*8", "mac-address": "28:3D:E8:8E:68:36", "ssid-regexp": "MJC_TV", "action": "accept", "disabled": False},
    {".id": "*B", "mac-address": "B8:27:EB:DB:88:69", "ssid-regexp": "", "action": "accept", "disabled": False},
    {".id": "*A", "mac-address": "18:DE:50:60:88:C0", "ssid-regexp": "", "action": "accept", "disabled": False, "comment": "Tuya ?"},
    {".id": "*5", "ssid-regexp": "MJC_DOMO", "action": "reject", "disabled": False, "comment": "Filter and DROP - MJC_DOMO"},
    {".id": "*9", "ssid-regexp": "MJC_TV", "action": "reject", "disabled": False, "comment": "Filter and DROP - MJC_TV"},
]


@pytest.fixture
def ctrl(registry):
    t = rb4011()
    t[ACL] = [dict(r) for r in MAINGW_ACL]
    fake = OrderedRos(t, {})
    return registry.get("mikrotik").cls(ConnectionInfo(host="r"), client=fake), fake


def view(fake):
    return [(r.get("mac-address"), r.get("ssid-regexp"), r.get("action")) for r in fake.tables[ACL]]


def test_ssid_of_regexp():
    assert acl_ssid("MJC_TV") == "MJC_TV" and acl_ssid("^MJC_TV$") == "MJC_TV" and acl_ssid("") is None
    assert acl_ssid(acl_regexp("a.b (x)")) == "a.b (x)"
    assert acl_ssid("^MJC.*") == "^MJC.*"  # vraie expression : rendue telle quelle


def test_collect_reads_rules_in_order(ctrl):
    p, _ = ctrl
    rules = p.collect().wifi_acl
    assert [(r.mac, r.ssid, r.action) for r in rules][-2:] == [(None, "MJC_DOMO", "reject"), (None, "MJC_TV", "reject")]
    assert rules[4].ssid is None and rules[4].comment == "Tuya ?"


def test_whitelist_add_goes_before_catch_all_and_keeps_regexp_form(ctrl):
    p, fake = ctrl
    entries = [{"mac": "4C:C9:5E:33:55:94"}, {"mac": "28:3D:E8:8E:68:36"}, {"mac": "aa-bb-cc-dd-ee-ff", "comment": "TV hall"}]
    res = p.apply([{"op": "wifi.acl.set", "ssid": "MJC_TV", "default": "reject", "entries": entries}])
    assert res.applied, res.error
    rows = view(fake)
    new = rows.index(("AA:BB:CC:DD:EE:FF", "MJC_TV", "accept"))
    assert new < rows.index((None, "MJC_TV", "reject"))
    assert fake.row(ACL, **{"mac-address": "AA:BB:CC:DD:EE:FF"})["comment"] == "TV hall"
    # autres listes intactes
    assert (None, "MJC_DOMO", "reject") in rows and ("B8:27:EB:DB:88:69", "", "accept") in rows


def test_whitelist_remove_entry_and_nothing_to_do(ctrl):
    p, fake = ctrl
    res = p.apply([{"op": "wifi.acl.set", "ssid": "MJC_TV", "default": "reject", "entries": [{"mac": "4C:C9:5E:33:55:94"}]}])
    assert res.applied and fake.row(ACL, **{"mac-address": "28:3D:E8:8E:68:36"}) is None
    again = p.apply([{"op": "wifi.acl.set", "ssid": "MJC_TV", "default": "reject", "entries": [{"mac": "4C:C9:5E:33:55:94"}]}],
                    dry_run=True)
    assert again.changes == []


def test_switch_to_blacklist_drops_catch_all(ctrl):
    p, fake = ctrl
    res = p.apply([{"op": "wifi.acl.set", "ssid": "MJC_TV", "default": "accept",
                    "entries": [{"mac": "28:3D:E8:8E:68:36", "action": "reject", "enabled": False}]}])
    assert res.applied, res.error
    assert fake.row(ACL, comment="Filter and DROP - MJC_TV") is None
    row = fake.row(ACL, **{"mac-address": "28:3D:E8:8E:68:36"})
    assert row["action"] == "reject" and row["disabled"] is True
    assert fake.row(ACL, **{"mac-address": "4C:C9:5E:33:55:94"}) is None


def test_new_whitelist_appends_catch_all_with_anchored_regexp(ctrl):
    p, fake = ctrl
    res = p.apply([{"op": "wifi.acl.set", "ssid": "MJC-GA", "default": "reject", "entries": [{"mac": "11:22:33:44:55:66"}]}])
    assert res.applied, res.error
    rows = view(fake)
    assert rows[0] == ("11:22:33:44:55:66", "^MJC-GA$", "accept")  # en tête : avant les rejets des autres SSID
    assert rows[-1] == (None, "^MJC-GA$", "reject")


def test_accept_after_catch_all_is_moved_up(ctrl):
    p, fake = ctrl
    fake.tables[ACL].append({".id": "*20", "mac-address": "AA:AA:AA:AA:AA:AA", "ssid-regexp": "MJC_TV", "action": "accept"})
    entries = [{"mac": m} for m in ("4C:C9:5E:33:55:94", "28:3D:E8:8E:68:36", "AA:AA:AA:AA:AA:AA")]
    res = p.apply([{"op": "wifi.acl.set", "ssid": "MJC_TV", "default": "reject", "entries": entries}])
    assert res.applied, res.error
    rows = view(fake)
    assert rows.index(("AA:AA:AA:AA:AA:AA", "MJC_TV", "accept")) < rows.index((None, "MJC_TV", "reject"))


def test_global_list_keeps_ssid_rules(ctrl):
    p, fake = ctrl
    res = p.apply([{"op": "wifi.acl.set", "ssid": None, "entries": [
        {"mac": "B8:27:EB:DB:88:69", "action": "accept"}, {"mac": "66:66:66:66:66:66", "action": "reject", "comment": "volé"}]}])
    assert res.applied, res.error
    assert fake.row(ACL, **{"mac-address": "18:DE:50:60:88:C0"}) is None  # retirée des règles communes
    new = fake.row(ACL, **{"mac-address": "66:66:66:66:66:66"})
    assert new["action"] == "reject" and "ssid-regexp" not in new and fake.tables[ACL][0] is new
    assert fake.row(ACL, comment="Filter and DROP - MJC_TV") is not None


def test_rules_with_conditions_and_expiry_block_untouched(ctrl):
    p, fake = ctrl
    fake.tables[ACL] += [
        {".id": "*30", "mac-address": "77:77:77:77:77:77", "ssid-regexp": "MJC_TV", "action": "accept", "interface": "cap5"},
        {".id": "*31", "ssid-regexp": "^MJC_TV$", "action": "reject", "comment": "nm-expire-cfg_TV"},
    ]
    res = p.apply([{"op": "wifi.acl.set", "ssid": "MJC_TV", "default": "accept", "entries": []}], dry_run=True)
    targets = {c.target_id for c in res.changes}
    assert "*30" not in targets and "*31" not in targets and {"*7", "*8", "*9"} <= targets


def test_invalid_mac_rejected(ctrl):
    p, _ = ctrl
    res = p.apply([{"op": "wifi.acl.set", "ssid": "MJC_TV", "default": "reject", "entries": [{"mac": "pas-une-mac"}]}])
    assert not res.applied and "MAC invalide" in (res.error or "")
