"""Historique du trafic : paliers d'agrégation, purge, intervalle de sondage et points enregistrés par le sondeur."""
from netmanager_engine import poller, stats
from netmanager_engine.poller import Memory, Poller


class Db:
    """Base factice : réponses programmées par fragment de requête, requêtes exécutées mémorisées."""

    def __init__(self, answers=None, rowcounts=None, settings=None):
        self.answers, self.rowcounts, self.settings = answers or {}, list(rowcounts or []), settings or {}
        self.runs = []

    def one(self, sql, args=None):
        for key, value in self.answers.items():
            if key in sql:
                return value
        return None

    def all(self, sql, args=None):
        for key, value in self.answers.items():
            if key in sql:
                return value
        return []

    def run(self, sql, args=None):
        self.runs.append((sql, args))
        return self.rowcounts.pop(0) if self.rowcounts else 0

    def setting(self, key, default=None):
        return self.settings.get(key, default)


def test_tiers_never_coarser_than_one_hour_for_a_month():
    covered = 0
    for res, _source, keep in stats.TIERS:
        if res <= 3600:
            covered = max(covered, keep)
    assert covered >= 31 * stats.DAY
    # chaque palier est alimenté par le précédent
    assert [s for _r, s, _k in stats.TIERS] == [0, 300, 3600]


def test_rollup_sql_from_raw_and_from_tier():
    raw = stats.rollup_sql(300, 0)
    assert "FROM interface_stats WHERE ts >= FROM_UNIXTIME(%s)" in raw
    assert "FLOOR(UNIX_TIMESTAMP(ts) / 300) * 300" in raw and "ON DUPLICATE KEY UPDATE" in raw
    hour = stats.rollup_sql(3600, 300)
    assert "WHERE res = 300 AND t >= %s" in hour and "SUM(rx_avg * samples) / SUM(samples)" in hour


def test_rollup_restarts_from_last_bucket_or_oldest_point():
    db = Db({"MAX(t) AS t FROM interface_stats_rollup WHERE res=%s": {"t": None},
             "UNIX_TIMESTAMP(MIN(ts))": {"t": 1_000_123.0},
             "MIN(t) AS t FROM interface_stats_rollup": {"t": None}})
    stats.rollup(db)
    assert len(db.runs) == 1 and db.runs[0][1] == (1_000_123 // 300 * 300,)  # paliers 1 h / 1 j : rien encore

    db = Db({"MAX(t) AS t FROM interface_stats_rollup WHERE res=%s": {"t": 1_800_000}})
    stats.rollup(db)
    assert [a for _s, a in db.runs] == [(1_800_000,)] * 3


def test_purge_in_chunks_with_retention():
    db = Db(rowcounts=[stats.PURGE_CHUNK, 5, 0, 0, 0], settings={"stats_raw_hours": 48})
    removed = stats.purge(db, 10_000_000)
    assert removed == stats.PURGE_CHUNK + 5
    raw = [a for s, a in db.runs if "FROM interface_stats WHERE" in s]
    assert raw == [(10_000_000 - 48 * 3600,)] * 2  # second lot : moins que PURGE_CHUNK → fin
    assert (10_000_000 - 8 * stats.DAY,) in [a for _s, a in db.runs]
    assert stats.raw_hours(Db(settings={"stats_raw_hours": 9999})) == 168
    assert stats.raw_hours(Db(settings={"stats_raw_hours": "x"})) == stats.RAW_HOURS_DEFAULT


def test_maintain_runs_once_per_minute(monkeypatch):
    calls = []
    monkeypatch.setattr(stats, "rollup", lambda db: calls.append("rollup"))
    monkeypatch.setattr(stats, "purge", lambda db, now: calls.append("purge") or 0)
    now = [100_000.0]
    monkeypatch.setattr(stats.time, "time", lambda: now[0])
    state = {}
    stats.maintain(Db(), state)
    stats.maintain(Db(), state)
    assert calls == ["rollup", "purge"]
    now[0] += 61
    stats.maintain(Db(), state)
    assert calls == ["rollup", "purge", "rollup"]  # purge : une fois par heure


def test_poll_interval_bounds():
    assert Poller.interval(None, 30) == 30
    assert Poller.interval(5) == 10 and Poller.interval(900) == 300 and Poller.interval("60") == 60
    assert Poller.interval(0, 20) == 20 and Poller.interval("abc", 20) == 20


def test_poll_records_every_connected_interface(monkeypatch):
    monkeypatch.setattr(poller.linkcheck, "evaluate", lambda *a: None)
    rows = [
        {"id": 1, "name": "ether1", "physical": 1, "oper_up": 1, "is_uplink": 0, "mac_auth": 0, "poe_supported": 0,
         "rx_bytes": 0, "tx_bytes": 0, "rx_bps": 0, "tx_bps": 0},
        {"id": 2, "name": "wg-site", "physical": 0, "oper_up": 1, "is_uplink": 0, "mac_auth": 0, "poe_supported": 0,
         "rx_bytes": 0, "tx_bytes": 0, "rx_bps": 0, "tx_bps": 0},
        {"id": 3, "name": "ether2", "physical": 1, "oper_up": 0, "is_uplink": 0, "mac_auth": 0, "poe_supported": 0,
         "rx_bytes": 0, "tx_bytes": 0, "rx_bps": 0, "tx_bps": 0},
    ]
    db = Db({"FROM interfaces WHERE device_id": rows})
    p = Poller.__new__(Poller)
    mem = Memory(names={1: "ether1", 2: "wg-site", 3: "ether2"})
    mem.counters = {1: (1000, 2000, 90.0), 2: (0, 0, 90.0), 3: (0, 0, 90.0)}
    data = {"oper": {1: 1, 2: 1, 3: 2}, "admin": {1: 1, 2: 1, 3: 1}, "speed": {1: 1000}, "rx": {1: 126_000, 2: 1250, 3: 0},
            "tx": {1: 2000, 2: 0, 3: 0}, "t": 100.0, "poe": {}, "fdb": None, "uptime": 10}
    dev = {"id": 2, "name": "MainGW", "status": "online", "isolated": 0}
    p.link_events = lambda *a: None
    p.store(db, dev, mem, data)
    insert = next((s, a) for s, a in db.runs if s.startswith("INSERT INTO interface_stats"))
    assert insert[0].count("(%s,%s,%s,%s)") == 2  # port et tunnel connectés ; port déconnecté ignoré
    assert insert[1][0] == 1 and insert[1][2:4] == [100_000, 0]  # 125 000 o en 10 s = 100 kbit/s
    assert insert[1][4] == 2 and insert[1][6] == 1000
