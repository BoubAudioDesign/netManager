"""Bande passante MikroTik : lecture des files, politiques (qos.policy.*) et capacité Internet (qos.capacity.set)."""
import pytest

from netmanager_engine.sdk import GuardrailError, PluginError
from test_mikrotik import _routing_router

M = 1_000_000


def _qos_router():
    t = _routing_router()
    t["/ip/address"].append({".id": "*A3", "address": "10.10.0.1/24", "interface": "ether5", "dynamic": False})
    t.update({
        "/queue/simple": [],
        "/queue/tree": [{"name": "Q_UP", "parent": "ether1", "max-limit": "1000000000", "priority": "8", "rate": "5796200"}],
        "/ip/firewall/filter": [
            {".id": "*F1", "chain": "forward", "action": "fasttrack-connection", "connection-state": "established,related"},
            {".id": "*F2", "chain": "forward", "action": "accept", "connection-state": "established,related,untracked"},
        ],
        "/ip/firewall/mangle": [{".id": "*G1", "chain": "forward", "action": "mark-connection", "new-connection-mark": "ToGamers"}],
        "/ip/firewall/address-list": [],
        "/interface/list": [{"name": "WAN"}, {"name": "LAN"}],
        "/interface/list/member": [{".id": "*M1", "list": "WAN", "interface": "ether1"}],
    })
    return t


def _policy(**kw):
    return {"op": "qos.policy.set", "id": 7, "label": "VLAN 30", "targets": ["10.10.0.0/24"], "max_down": 600 * M,
            "max_up": 0, "priority": "normal", "wan": "ether1", **kw}


def test_qos_state_reads_queues_and_fasttrack(make_plugin):
    from plugins.mikrotik.qos import Qos

    t = _qos_router()
    t["/queue/simple"] = [{"name": "nm-qos-7", "target": "10.10.0.0/24", "dst": "ether1", "max-limit": "0/600000000",
                           "priority": "4/4", "rate": "12000/350000000", "comment": "nm#qos7 VLAN 30"},
                          {"name": "client-x", "target": "10.0.0.5/32", "max-limit": "1M/2M", "parent": "none"}]
    st = Qos(make_plugin(t)[0]).state()
    assert st["policies"]["7"]["max_down"] == 600 * M and st["policies"]["7"]["rate_down"] == 350 * M
    assert st["simple"][1]["targets"] == ["10.0.0.5"] and st["simple"][1]["max_up"] == M and st["simple"][1]["parent"] is None
    assert st["tree"][0]["name"] == "Q_UP" and st["tree"][0]["max_limit"] == 1000 * M
    assert st["fasttrack"] == {"rules": 1, "excludes_marked": False} and st["parent"] is None


def test_qos_policy_limit_add_update_idempotent(make_plugin):
    p, fake = make_plugin(_qos_router())
    chs = p.plan([_policy()])
    assert [(c.path, c.action) for c in chs] == [
        ("/ip/firewall/filter", "set"),  # fasttrack : connexions marquées exclues
        ("/interface/list", "add"),
        *[("/ip/firewall/mangle", "add")] * 4,
        ("/ip/firewall/address-list", "add"),
        ("/queue/simple", "add"),
    ]
    assert chs[0].params == {"connection-mark": "no-mark"} and chs[0].target_id == "*F1"
    assert chs[2].params["connection-mark"] == "no-mark" and chs[2].params["new-connection-mark"] == "nm-qos"
    q = chs[-1].params
    assert q == {"name": "nm-qos-7", "target": "10.10.0.0/24", "dst": "ether1", "max-limit": "0/600000000",
                 "priority": "4/4", "comment": "nm#qos7 VLAN 30", "disabled": "no"}
    assert p.apply([_policy()]).applied
    assert fake.row("/ip/firewall/address-list", list="nm-qos", address="10.10.0.0/24", comment="nm#qos7")
    assert p.plan([_policy()]) == []  # déjà conforme
    # modification du plafond : seule la propriété changée est envoyée, avec sa valeur d'avant
    chs = p.plan([_policy(max_down=300 * M, max_up=50 * M)])
    assert [(c.action, c.params, c.before) for c in chs] == [
        ("set", {"max-limit": "50000000/300000000"}, {"max-limit": "0/600000000"})]


def test_qos_policy_targets_and_guards(make_plugin):
    p, fake = make_plugin(_qos_router())
    with pytest.raises(PluginError):
        p.plan([_policy(targets=[])])  # client sans adresse
    with pytest.raises(PluginError):
        p.plan([_policy(targets=["10.0.0.5", "ether5"])])  # adresses et interface mêlées
    with pytest.raises(PluginError):
        p.plan([_policy(targets=["ether9"])])  # interface inconnue
    with pytest.raises(GuardrailError):
        p.plan([_policy(targets=["ether1"])])  # liaison Internet
    assert p.plan([_policy(targets=["ether1"], force=True)])
    # serveur netManager dans la cible, plafond sous 1 Mbit/s
    with pytest.raises(GuardrailError):
        p.plan([_policy(targets=["10.0.0.0/24"], max_down=500_000, manager="10.0.0.20")])
    assert p.plan([_policy(targets=["10.0.0.0/24"], max_down=5 * M, manager="10.0.0.20")])
    # interface : liste d'interfaces nm-qos, pas de liste d'adresses
    chs = p.plan([_policy(targets=["ether5"])])
    assert ("/interface/list/member", "add") in [(c.path, c.action) for c in chs]
    assert ("/ip/firewall/address-list", "add") not in [(c.path, c.action) for c in chs]
    # priorité sans capacité Internet : refusée
    with pytest.raises(PluginError):
        p.plan([_policy(priority="high")])


def test_qos_capacity_and_priority(make_plugin):
    p, fake = make_plugin(_qos_router())
    assert p.apply([_policy()]).applied
    cap = {"op": "qos.capacity.set", "down": 900 * M, "up": 300 * M, "wan": "ether1"}
    chs = p.plan([cap])
    parent = next(c for c in chs if c.params.get("name") == "nm-qos")
    assert parent.params["target"] == "10.0.0.0/24,10.10.0.0/24" and parent.params["max-limit"] == "300000000/900000000"
    assert [c.params.get("out-interface") or c.params.get("in-interface") for c in chs
            if c.path == "/ip/firewall/mangle"] == ["ether1", "ether1"]  # trafic Internet marqué
    assert any(c.action == "set" and c.params == {"parent": "nm-qos", "dst": "ether1"} for c in chs)  # politique rattachée
    assert chs[-1].params["name"] == "nm-qos-reste"  # reste en dernier
    assert p.apply([cap]).applied and p.plan([cap]) == []
    # priorité haute : sous la parente, placée avant le reste
    rest = fake.row("/queue/simple", name="nm-qos-reste")
    chs = p.plan([_policy(id=8, label="PBX", targets=["10.0.0.55"], max_down=0, priority="high")])
    q = chs[-1].params
    assert q["parent"] == "nm-qos" and q["priority"] == "1/1" and q["place-before"] == rest[".id"]
    # capacité retirée : politiques détachées, reste et parente supprimés, marquage Internet retiré
    chs = p.plan([{"op": "qos.capacity.set", "down": 0, "up": 0}])
    assert [(c.path, c.action) for c in chs] == [("/queue/simple", "set"), ("/queue/simple", "remove"),
                                                 ("/queue/simple", "remove"), ("/ip/firewall/mangle", "remove"),
                                                 ("/ip/firewall/mangle", "remove")]


def test_qos_policy_remove_and_rollback(make_plugin):
    p, fake = make_plugin(_qos_router())
    assert p.apply([_policy()]).applied
    chs = p.plan([{"op": "qos.policy.remove", "id": 7}])
    # dernière politique : file, entrée de liste, règles de marquage et liste d'interfaces retirées
    assert [(c.path, c.action) for c in chs] == [("/queue/simple", "remove"), ("/ip/firewall/address-list", "remove"),
                                                 *[("/ip/firewall/mangle", "remove")] * 4, ("/interface/list", "remove")]
    assert p.apply([{"op": "qos.policy.remove", "id": 7}]).applied
    assert not fake.row("/queue/simple", name="nm-qos-7")
    assert not [r for r in fake.tables["/ip/firewall/mangle"] if r.get("new-connection-mark") == "nm-qos"]
    assert [r["new-connection-mark"] for r in fake.tables["/ip/firewall/mangle"]] == ["ToGamers"]  # marque existante gardée
    # échec en cours d'application : tout est annulé, fasttrack compris
    fake2 = make_plugin(_qos_router())
    p2, f2 = fake2
    f2.fail_on = ("/queue/simple", "add")
    res = p2.apply([_policy()])
    assert res.error and res.rolled_back
    assert "connection-mark" not in f2.row("/ip/firewall/filter", action="fasttrack-connection")
    assert not [r for r in f2.tables["/ip/firewall/mangle"] if str(r.get("comment", "")).startswith("nm#qos")]


def test_qos_state_rates_from_print_stats(make_plugin):
    """Le débit en cours ne figure que dans `print stats` : lu à part et rattaché à la file par son identifiant."""
    from plugins.mikrotik.qos import Qos

    t = _qos_router()
    t["/queue/simple"] = [{".id": "*3", "name": "nm-qos-1", "target": "10.10.0.0/24", "max-limit": "0/600000000"}]
    t["/queue/tree"][0][".id"] = "*T1"
    t["/queue/tree"][0].pop("rate")
    p, fake = make_plugin(t)
    fake.monitors["/queue/simple:print"] = [{".id": "*3", "rate": "17000000/599000000"}]
    fake.monitors["/queue/tree:print"] = [{".id": "*T1", "rate": "18000000"}]
    st = Qos(p).state()
    assert st["policies"]["1"]["rate_down"] == 599 * M and st["policies"]["1"]["rate_up"] == 17 * M
    assert st["tree"][0]["rate"] == 18 * M
    assert ("/queue/simple", "print", {"stats": True}) in fake.calls
