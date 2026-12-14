"""Mise à jour de RouterOS : noms des paquets .npk, état lu sur l'équipement, méthodes directe et manuelle,
lecture des réponses intermédiaires de l'API."""
from __future__ import annotations

import socket

import pytest

from netmanager_engine import firmware, firmware_routeros
from netmanager_engine.jobs import JobError
from netmanager_engine.sdk import PluginError
from plugins.mikrotik.client import LibrouterosClient
from plugins.mikrotik.upgrade import RouterOsFirmware, arch_of, extra_packages, parse_npk


def test_parse_npk():
    assert parse_npk("routeros-7.16.2-arm64.npk") == {"package": "routeros", "release": "7.16.2", "family": "arm64"}
    assert parse_npk("wifi-qcom-ac-7.16.2-arm.npk") == {"package": "wifi-qcom-ac", "release": "7.16.2", "family": "arm"}
    assert parse_npk("routeros-7.16.2.npk") == {"package": "routeros", "release": "7.16.2", "family": "x86"}
    assert parse_npk("routeros-mipsbe-6.49.10.npk") == {"package": "routeros", "release": "6.49.10", "family": "mipsbe"}
    assert parse_npk("ntp-6.49.10-mipsbe.npk") == {"package": "ntp", "release": "6.49.10", "family": "mipsbe"}
    assert parse_npk("routeros-7.17rc3-arm.npk")["release"] == "7.17rc3"
    assert parse_npk("5130EI-CMW710-R3507P18.ipe") is None
    assert arch_of("x86_64") == "x86" and arch_of("ARM") == "arm"


def test_extra_packages():
    v7 = [{"name": "routeros"}, {"name": "wireless"}, {"name": "container", "disabled": "true"}]
    assert extra_packages(v7, 7) == ["wireless"]
    v6 = [{"name": "routeros-mipsbe"}, {"name": "system"}, {"name": "wireless"}, {"name": "ntp"}]
    assert extra_packages(v6, 6) == ["ntp"]


def test_version_order():
    k = firmware_routeros._key
    assert k("7.16.2") > k("7.16") > k("7.16rc4") > k("7.16beta9")
    assert k("7.9") < k("7.10") and k("6.49.10") < k("7.1")


# ------------------------------------------------------------------ équipement simulé
class FakeRos:
    """API RouterOS simulée (relevés réels d'un cAP ac : racine des fichiers en mémoire vive)."""

    def __init__(self, version="7.21.3"):
        self.version = version
        self.channel = "stable"
        self.latest = "7.25.3"
        self.files = {"flash": ("disk", None), "flash/skins": ("directory", None)}
        self.update_status = None
        self.calls: list[str] = []

    def print(self, path, **where):
        if path == "/system/resource":
            return [{"version": f"{self.version} (stable)", "architecture-name": "arm", "board-name": "cAP ac",
                     "free-hdd-space": 864256, "total-hdd-space": 16777216, "free-memory": 80 * 1024 * 1024}]
        if path == "/system/package/update":
            return [{"channel": self.channel, "installed-version": self.version, "latest-version": self.latest,
                     "status": self.update_status}]
        if path == "/system/routerboard":
            return [{"model": "RBcAPGi-5acD2nD", "current-firmware": "6.48.7", "upgrade-firmware": self.version}]
        if path == "/system/package":
            return [{"name": "routeros", "version": self.version, "disabled": False},
                    {"name": "wireless", "version": self.version, "disabled": False}]
        if path == "/file":
            return [{"name": n, "type": t, "size": s, ".id": f"*{i}"} for i, (n, (t, s)) in enumerate(self.files.items())]
        raise AssertionError(path)

    def set(self, path, item_id, **params):
        self.calls.append(f"set {path} {params}")
        self.channel = params.get("channel", self.channel)

    def remove(self, path, item_id):
        name = next(n for i, n in enumerate(self.files) if f"*{i}" == item_id)
        self.calls.append(f"remove {name}")
        del self.files[name]

    def call(self, path, command, **params):
        self.calls.append(f"{path}/{command} {params}".strip())
        return []

    def stream(self, path, command, on_reply=None, tick=None, timeout=0, **params):
        self.calls.append(f"{path}/{command}")
        if command == "check-for-updates":
            rows = [{"channel": self.channel, "installed-version": self.version, "status": "finding out latest version..."},
                    {"channel": self.channel, "installed-version": self.version, "latest-version": self.latest,
                     "status": "New version is available"}]
        elif command == "download":
            rows = [{"status": "Downloading 40%"}, {"status": "Downloading 100%"},
                    {"status": "Downloaded, please reboot router to upgrade it"}]
            # RouterOS 7.2x (relevé sur AP Salle BLP) : paquets gardés en interne, aucun fichier visible
            self.update_status = "Downloaded, please reboot router to upgrade it"
        elif command == "fetch":
            self.files[params["dst-path"]] = ("package", 1000)
            rows = [{"status": "downloading"}, {"status": "finished"}]
        else:
            raise AssertionError(command)
        for r in rows:
            if on_reply:
                on_reply(r)
        return rows


class FakeRouter(RouterOsFirmware):
    def __init__(self, ros):
        self.ros = ros
        self.conn = type("C", (), {"port": None, "use_tls": False})()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None

    def export_config(self):
        return {"content": "/system identity set name=AP\n"}


def test_status_cap_ac():
    st = FakeRouter(FakeRos()).firmware_status()
    assert st["release"] == "7.21.3" and st["family"] == "arm" and st["ram_root"]
    assert st["extras"] == ["wireless"] and st["routerboot"] == {"current": "6.48.7", "upgrade": "7.21.3"}
    assert "flash" not in st["files"] and FakeRouter(FakeRos()).mgmt_port() == 8728


class FakeDb:
    def __init__(self, images):
        self.images = images
        self.runs: list[tuple] = []

    def one(self, sql, params=()):
        if "package=%s" in sql:
            return next((i for i in self.images if i["package"] == params[0] and i["release"] == params[1]), None)
        if "firmware_images" in sql:
            return next((i for i in self.images if i["id"] == params[0]), None)
        return None

    def run(self, sql, params=()):
        self.runs.append((sql, params))
        return 1

    def setting(self, key, default=None):
        return "192.168.130.105" if key == "tftp_server_address" else default


DEVICE = {"id": 7, "name": "AP Bureaux", "host": "192.168.88.12", "plugin": "mikrotik"}


@pytest.fixture
def ros_upgrade(tmp_path, monkeypatch):
    images = []
    for i, name in enumerate(("routeros-7.25.3-arm.npk", "wireless-7.25.3-arm.npk"), start=1):
        (tmp_path / name).write_bytes(b"x" * 1000)
        images.append({"id": i, "filename": name, "size": 1000, **parse_npk(name)})
    ros = FakeRos()
    router = FakeRouter(ros)
    settings = lambda: type("S", (), {"firmware_dir": str(tmp_path)})()  # noqa: E731
    monkeypatch.setattr(firmware_routeros, "get_settings", settings)
    monkeypatch.setattr(firmware_routeros, "store_export", lambda ctx, device, exp, uid: {"export_id": 9})
    monkeypatch.setattr(firmware, "open_plugin", lambda ctx, device: router)

    class Grant:
        attempts, sent, blksize, started_at, finished_at, rate = 1, 1000, 512, 0.0, 1.0, 1000.0

    monkeypatch.setattr(firmware.SERVER, "grant", lambda ip, p, n: Grant())
    monkeypatch.setattr(firmware.SERVER, "revoke", lambda t: None)
    ctx = type("Ctx", (), {"db": FakeDb(images)})()
    return ctx, ros


def _pending(ctx):
    return [p for sql, p in ctx.db.runs if "firmware_pending" in sql]


def test_manual_upgrade_sends_routeros_and_companions(ros_upgrade):
    ctx, ros = ros_upgrade
    ros.files["routeros-7.20.1-arm.npk"] = ("package", 500)  # reste d'un précédent téléchargement
    out = firmware.handle_firmware_upgrade(ctx, {}, {"method": "manual", "image_id": 1}, DEVICE)
    assert out["reboot_ready"] and out["release"] == "7.25.3" and not out["downgrade"]
    # sauvegarde sur la flash (racine en mémoire vive), paquet resté supprimé, puis les deux transferts
    assert ros.calls[0].startswith("/system/backup/save {'name': 'flash/netmanager-avant-7_21_3'}")
    assert "remove routeros-7.20.1-arm.npk" in ros.calls
    assert [c for c in ros.calls if c == "/tool/fetch"] == ["/tool/fetch", "/tool/fetch"]
    assert "routeros-7.25.3-arm.npk" in ros.files and "wireless-7.25.3-arm.npk" in ros.files
    assert '"method": "manual"' in _pending(ctx)[0][0]


def test_manual_upgrade_refuses_missing_companion(ros_upgrade):
    ctx, ros = ros_upgrade
    ctx.db.images.pop()  # wireless absent de la bibliothèque
    with pytest.raises(JobError, match="wireless-7.25.3-arm.npk"):
        firmware.handle_firmware_upgrade(ctx, {}, {"method": "manual", "image_id": 1}, DEVICE)
    assert not any(c.startswith(("/tool", "/system/backup")) for c in ros.calls)


def test_manual_upgrade_wrong_arch(ros_upgrade):
    ctx, ros = ros_upgrade
    ctx.db.images[0]["family"] = "arm64"
    with pytest.raises(JobError, match="architecture arm64"):
        firmware.handle_firmware_upgrade(ctx, {}, {"method": "manual", "image_id": 1}, DEVICE)


def test_manual_downgrade_flagged(ros_upgrade):
    ctx, ros = ros_upgrade
    ros.version = "7.26"
    out = firmware.handle_firmware_upgrade(ctx, {}, {"method": "manual", "image_id": 1}, DEVICE)
    assert out["downgrade"] and '"downgrade": true' in _pending(ctx)[0][0]


def test_auto_upgrade_downloads_on_channel(ros_upgrade):
    ctx, ros = ros_upgrade
    out = firmware.handle_firmware_upgrade(ctx, {}, {"method": "auto", "channel": "long-term"}, DEVICE)
    assert ros.channel == "long-term" and "/system/package/update/download" in ros.calls
    assert out["release"] == "7.25.3" and out["reboot_ready"]
    assert any("firmware_latest" in sql for sql, _ in ctx.db.runs)


def test_auto_upgrade_already_latest(ros_upgrade):
    ctx, ros = ros_upgrade
    ros.latest = "7.21.3"
    out = firmware.handle_firmware_upgrade(ctx, {}, {"method": "auto"}, DEVICE)
    assert out["up_to_date"] and "/system/package/update/download" not in ros.calls
    assert not _pending(ctx) and not any(c.startswith("/system/backup") for c in ros.calls)


def test_check_changes_nothing(ros_upgrade):
    ctx, ros = ros_upgrade
    out = firmware.handle_firmware_check(ctx, {}, {}, DEVICE)
    assert out["newer"] and out["latest"] == "7.25.3"
    assert ros.calls == ["/system/package/update/check-for-updates"]


# ------------------------------------------------------------------ réponses intermédiaires de l'API
class FakeApi:
    """Réponses de l'API livrées une par une sur une paire de sockets : `select` voit chaque réponse arriver."""

    def __init__(self, replies):
        self.mine, self.peer = socket.socketpair()
        self.replies = list(replies)
        self.protocol = type("P", (), {})()
        self.protocol.transport = type("T", (), {"sock": self.mine})()
        self.protocol.writeSentence = lambda cmd, *words: self.sent.append((cmd, words))
        self.sent = []

    def push(self):
        self.peer.send(b"x")

    def readSentence(self):  # noqa: N802 - nom de librouteros
        self.mine.recv(1)
        return self.replies.pop(0)


def test_stream_reports_each_reply_and_ticks():
    api = FakeApi([("!re", {"status": "Downloading 40%"}), ("!re", {"status": "Downloaded"}), ("!done", {})])
    client = LibrouterosClient(type("C", (), {})())
    client.api = api
    seen, ticks = [], []

    def tick():
        ticks.append(1)
        if len(ticks) <= 3:
            api.push()  # une réponse arrive après chaque seconde sans réponse

    rows = client.stream("/system/package/update", "download", on_reply=lambda r: seen.append(r["status"]),
                         tick=tick, timeout=30, channel="stable")
    assert seen == ["Downloading 40%", "Downloaded"] and len(rows) == 2
    assert api.sent == [("/system/package/update/download", ("=channel=stable",))]


def test_stream_raises_on_trap():
    api = FakeApi([("!trap", {"message": "not enough disk space"}), ("!done", {})])
    api.push()
    api.push()
    client = LibrouterosClient(type("C", (), {})())
    client.api = api
    with pytest.raises(PluginError, match="not enough disk space"):
        client.stream("/tool", "fetch", timeout=5)


@pytest.mark.parametrize("prepared, ok", [("download", True), ("files", True), ("nothing", False)])
def test_reboot_checks_packages_are_ready(ros_upgrade, monkeypatch, prepared, ok):
    ctx, ros = ros_upgrade
    if prepared == "download":
        ros.update_status = "Downloaded, please reboot router to upgrade it"
    elif prepared == "files":
        ros.files["routeros-7.25.3-arm.npk"] = ("package", 1000)
    monkeypatch.setattr(firmware, "_wait_restart", lambda *a: None)
    ros.calls.clear()

    def after(*a):
        ros.version = "7.25.3"
        return FakeRouter(ros).firmware_status()

    monkeypatch.setattr(firmware, "_status_after", after)
    ctx.db.enqueue = lambda *a: None
    device = {**DEVICE, "facts": '{"firmware_pending": {"release": "7.25.3", "method": "auto"}}'}
    router = FakeRouter(ros)
    router.connect = router.close = lambda: None
    monkeypatch.setattr(firmware, "open_plugin", lambda ctx, d: router)
    if ok:
        out = firmware.handle_firmware_reboot(ctx, {}, {}, device)
        assert out["release"] == "7.25.3" and "/system/reboot {}" in ros.calls
    else:
        with pytest.raises(JobError, match="Aucun paquet prêt"):
            firmware.handle_firmware_reboot(ctx, {}, {}, device)
        assert "/system/reboot {}" not in ros.calls
