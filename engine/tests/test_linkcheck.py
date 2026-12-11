"""Contrôle de liaison : un seul sens de trafic à zéro sur un port connecté, confirmé sur deux fenêtres."""
from datetime import datetime, timedelta

from netmanager_engine.linkcheck import assess

T0 = datetime(2026, 12, 10, 12, 0, 0)
W = 30
END = T0 + timedelta(seconds=W)


def port(**kw):
    base = {"physical": True, "oper_up": True, "rx_bytes": 1000, "tx_bytes": 5000,
            "link_base_rx": 1000, "link_base_tx": 5000, "link_base_at": T0, "link_issue": None}
    return base | kw


def test_first_sample_starts_observation():
    upd = assess(port(link_base_at=None, link_base_rx=None, link_base_tx=None), T0, W)
    assert upd == {"link_base_rx": 1000, "link_base_tx": 5000, "link_base_at": T0}


def test_nothing_before_window_end():
    assert assess(port(tx_bytes=90000), T0 + timedelta(seconds=15), W) is None


def test_no_rx_suspected_then_confirmed_on_second_window():
    first = assess(port(tx_bytes=50000), END, W)
    assert first["link_issue"] == "?no_rx" and first["link_issue_since"] == T0 and first["link_base_at"] == END
    second = assess(port(tx_bytes=90000, link_base_tx=50000, link_base_at=END, link_issue="?no_rx"), END + timedelta(seconds=W), W)
    assert second["link_issue"] == "no_rx" and "link_issue_since" not in second


def test_quiet_phone_is_not_flagged():
    # téléphone : rien pendant une fenêtre (annonce LLDP toutes les 30-60 s), puis quelques octets
    first = assess(port(tx_bytes=50000), END, W)
    assert first["link_issue"] == "?no_rx"
    second = assess(port(rx_bytes=1200, tx_bytes=90000, link_base_tx=50000, link_base_at=END, link_issue="?no_rx"),
                    END + timedelta(seconds=W), W)
    assert second["link_issue"] is None and second["link_issue_since"] is None


def test_no_tx_suspected():
    assert assess(port(rx_bytes=80000), END, W)["link_issue"] == "?no_tx"


def test_unbalanced_but_alive_device_is_not_flagged():
    upd = assess(port(rx_bytes=1000 + 300, tx_bytes=5000 + 4_000_000), END, W)
    assert "link_issue" not in upd and upd["link_base_at"] == END


def test_too_little_traffic_extends_the_window():
    assert assess(port(tx_bytes=5000 + 100), END, W) is None


def test_confirmed_issue_ongoing_then_cleared():
    ongoing = assess(port(tx_bytes=50000, link_issue="no_rx"), END, W)
    assert "link_issue" not in ongoing and ongoing["link_base_at"] == END
    back = assess(port(rx_bytes=3000, tx_bytes=50000, link_issue="no_rx"), END, W)
    assert back["link_issue"] is None and back["link_issue_since"] is None


def test_counter_reset_restarts_observation():
    upd = assess(port(rx_bytes=10, tx_bytes=20), END, W)
    assert upd == {"link_base_rx": 10, "link_base_tx": 20, "link_base_at": END}


def test_down_port_is_cleared():
    upd = assess(port(oper_up=False, link_issue="no_rx"), T0, W)
    assert upd["link_issue"] is None and upd["link_base_at"] is None
    assert assess(port(oper_up=False, link_base_at=None, link_issue=None), T0, W) is None


def test_no_alert_while_a_mac_is_still_learned_on_the_port():
    upd = assess(port(tx_bytes=50000, link_issue="?no_rx"), END, W, mac_learned=True)
    assert upd["link_issue"] is None


def test_long_inconclusive_period_clears_the_issue():
    upd = assess(port(link_issue="no_rx"), T0 + timedelta(seconds=W * 10), W)
    assert upd["link_issue"] is None and upd["link_base_at"] == T0 + timedelta(seconds=W * 10)
