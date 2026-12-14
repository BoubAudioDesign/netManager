"""Mises à jour de firmware : analyse des sorties Comware, serveur TFTP intégré, déroulé d'une mise à jour."""
from __future__ import annotations

import socket
import struct
import threading

import pytest

from netmanager_engine import firmware
from netmanager_engine.jobs import JobError
from netmanager_engine.tftp import ACK, DATA, ERROR, OACK, RRQ, TftpServer
from plugins.comware.parsers import family_of_model, ipe_info, parse_boot_loader, parse_dir, release_of

# sorties réelles relevées sur SW-MAIN-5 / SW-Main (HPE 5130 48G PoE+ 4SFP+ EI, Comware 7.1.070)
DIR = """Directory of flash:
   0 -rw-     2211840 Dec 14 2026 16:59:44   5130EI-CMW710-R3506-US.ipe
   1 -rw-    75750912 Dec 14 2026 17:38:31   5130EI-CMW710-R3507P18.ipe
   2 -rw-     5579776 Aug 08 2008 21:00:00   5130ei-cmw710-boot-r3506p06.bin
   3 -rw-     1008640 Aug 08 2008 21:00:00   5130ei-cmw710-freeradius-r3506p06.bin
   4 -rw-    69937152 Aug 08 2008 21:00:00   5130ei-cmw710-system-r3506p06.bin
   5 drw-           - Jan 01 2013 01:00:41   diagfile
  14 -rw-        6996 Dec 14 2026 16:36:35   startup.cfg

524288 KB total (371780 KB free)
"""
BOOT = """Software images on slot 1:
Current software images:
  flash:/5130ei-cmw710-boot-r3506p06.bin
  flash:/5130ei-cmw710-system-r3506p06.bin
  flash:/5130ei-cmw710-freeradius-r3506p06.bin
Main startup software images:
  flash:/5130ei-cmw710-boot-r3506p06.bin
  flash:/5130ei-cmw710-freeradius-r3506p06.bin
  flash:/5130ei-cmw710-system-r3506p06.bin
Backup startup software images:
  None
"""


def test_parsers():
    d = parse_dir(DIR)
    assert d["files"]["5130EI-CMW710-R3507P18.ipe"] == 75750912 and "diagfile" not in d["files"]
    assert d["free"] == 371780 * 1024 and d["total"] == 524288 * 1024
    b = parse_boot_loader(BOOT)
    assert b["current"][1] == "5130ei-cmw710-system-r3506p06.bin" and len(b["main"]) == 3 and b["backup"] == []
    assert ipe_info("5130EI-CMW710-R3507P18.ipe") == {"family": "5130EI", "comware": 7, "release": "R3507P18"}
    assert release_of("7.1.070 R3506P06") == "R3506P06" and release_of("x-system-r3113p05.bin") == "R3113P05"
    assert family_of_model("5130 48G PoE+ 4SFP+ EI") == "5130EI"
    assert family_of_model("5130-48G-PoE+-4SFP+ (370W) EI") == "5130EI"


def test_old_images():
    st = {"files": parse_dir(DIR)["files"], "boot": parse_boot_loader(BOOT)}
    old = firmware._old_images(st, "5130EI-CMW710-R3507P18.ipe")
    assert old == [("5130EI-CMW710-R3506-US.ipe", 2211840)]  # images en service et image choisie conservées


# ------------------------------------------------------------------ serveur TFTP
def _fetch(port: int, name: str, options: dict[str, str] | None = None, wrap: int = 0x10000) -> tuple[bytes, dict]:
    """Client TFTP minimal (lecture) : renvoie le contenu et les options acceptées."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(3)
    opts = b"".join(k.encode() + b"\0" + v.encode() + b"\0" for k, v in (options or {}).items())
    s.sendto(struct.pack("!H", RRQ) + name.encode() + b"\0octet\0" + opts, ("127.0.0.1", port))
    data, accepted, expected = b"", {}, 1
    while True:
        pkt, addr = s.recvfrom(70000)
        op = struct.unpack("!H", pkt[:2])[0]
        if op == ERROR:
            raise PermissionError(pkt[4:].split(b"\0")[0].decode())
        if op == OACK:
            parts = pkt[2:].split(b"\0")
            accepted = {parts[i].decode(): parts[i + 1].decode() for i in range(0, len(parts) - 1, 2)}
            s.sendto(struct.pack("!HH", ACK, 0), addr)
            continue
        assert op == DATA
        block = struct.unpack("!H", pkt[2:4])[0]
        if block == expected % wrap:
            data += pkt[4:]
            expected += 1
        s.sendto(struct.pack("!HH", ACK, block), addr)
        if len(pkt) - 4 < int(accepted.get("blksize", 512)):
            s.close()
            return data, accepted


@pytest.fixture
def image(tmp_path):
    content = bytes(range(256)) * 800 + b"fin"  # 200 Ko : 401 blocs de 512 octets
    path = tmp_path / "5130EI-CMW710-R3507P18.ipe"
    path.write_bytes(content)
    return path, content


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_tftp_transfer_with_options(image):
    path, content = image
    server = TftpServer(port=_free_port(), bind="127.0.0.1")
    t = server.grant("127.0.0.1", str(path))
    try:
        data, accepted = _fetch(server.port, path.name.lower(), {"blksize": "8192", "tsize": "0"})
        assert t.wait(5) and data == content and t.sent == len(content) and t.attempts == 1
        assert accepted == {"blksize": "1468", "tsize": str(len(content))}  # bloc plafonné (pas de fragmentation)
    finally:
        server.revoke(t)
    assert server._sock is None  # plus aucune autorisation : port fermé


def test_tftp_block_rollover_without_options(image):
    path, content = image
    server = TftpServer(port=_free_port(), bind="127.0.0.1")
    server.block_wrap = 256  # comme 65535 → 0, sur un petit fichier : 401 blocs, numéros 0 à 255 réutilisés
    t = server.grant("127.0.0.1", str(path))
    try:
        data, _ = _fetch(server.port, path.name, wrap=256)
        assert data == content and t.blksize == 512 and len(content) // 512 > 256
    finally:
        server.revoke(t)


def test_tftp_refuses_other_files(image):
    path, _ = image
    server = TftpServer(port=_free_port(), bind="127.0.0.1")
    t = server.grant("127.0.0.1", str(path))
    try:
        with pytest.raises(PermissionError):
            _fetch(server.port, "startup.cfg")
        assert t.attempts == 0
    finally:
        server.revoke(t)


# ------------------------------------------------------------------ déroulé d'une mise à jour
class FakeSwitch:
    """Switch Comware simulé : flash, images de démarrage, commandes de firmware."""

    def __init__(self, free=371780 * 1024):
        self.release = "R3506P06"
        self.files = dict(parse_dir(DIR)["files"])
        self.boot = parse_boot_loader(BOOT)
        self.free = free
        self.calls: list[str] = []
        self.options = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None

    def firmware_status(self):
        return {"version": f"7.1.070 {self.release}", "release": self.release, "family": "5130EI",
                "model": "5130 48G PoE+ 4SFP+ EI", "boot": {k: list(v) for k, v in self.boot.items()},
                "files": dict(self.files), "free": self.free, "total": 512 * 1024 * 1024}

    def firmware_save(self):
        self.calls.append("save force")

    def export_config(self):
        return {"content": "sysname SW-MAIN-5\n"}

    def firmware_fetch(self, server, name, timeout, tick=None, on_output=None):
        self.calls.append(f"tftp {server} get {name}")
        self.files[name] = 1000
        self.free -= 1000

    def firmware_install(self, name, timeout=0, tick=None, on_output=None):
        self.calls.append(f"boot-loader {name}")
        r = name.split("-")[-1].split(".")[0].lower()
        self.boot["main"] = [f"5130ei-cmw710-boot-{r}.bin", f"5130ei-cmw710-system-{r}.bin"]

    def firmware_delete(self, name):
        self.calls.append(f"delete {name}")
        self.free += self.files.pop(name)


class FakeDb:
    def __init__(self, image):
        self.image = image
        self.runs: list[tuple] = []

    def one(self, sql, params=()):
        return self.image if "firmware_images" in sql else None

    def run(self, sql, params=()):
        self.runs.append((sql, params))
        return 1

    def setting(self, key, default=None):
        return "192.168.130.105" if key == "tftp_server_address" else default


@pytest.fixture
def upgrade(tmp_path, monkeypatch):
    path = tmp_path / "5130EI-CMW710-R3507P99.ipe"
    path.write_bytes(b"x" * 1000)
    row = {"id": 1, "filename": path.name, "size": 1000, "release": "R3507P99", "family": "5130EI"}
    monkeypatch.setattr(firmware, "get_settings", lambda: type("S", (), {"firmware_dir": str(tmp_path)})())
    switch = FakeSwitch()
    monkeypatch.setattr(firmware, "open_plugin", lambda ctx, device: switch)
    monkeypatch.setattr(firmware, "store_export", lambda ctx, device, exp, uid: {"export_id": 7})

    class Grant:
        attempts, sent, blksize, started_at, finished_at, rate = 1, 1000, 512, 0.0, 1.0, 1000.0

    monkeypatch.setattr(firmware.SERVER, "grant", lambda ip, p, n: Grant())
    monkeypatch.setattr(firmware.SERVER, "revoke", lambda t: None)
    ctx = type("Ctx", (), {"db": FakeDb(row)})()
    return ctx, switch


DEVICE = {"id": 36, "name": "SW-MAIN-5", "host": "192.168.130.244", "plugin": "comware"}


def test_upgrade_flow(upgrade):
    ctx, switch = upgrade
    out = firmware.handle_firmware_upgrade(ctx, {"user_id": 1}, {"image_id": 1, "delete_ipe": True}, DEVICE)
    assert out["reboot_ready"] and out["release"] == "R3507P99" and out["previous"] == "R3506P06"
    # sauvegarde AVANT tout transfert, puis transfert, installation, suppression du .ipe
    assert switch.calls == ["save force", "tftp 192.168.130.105 get 5130EI-CMW710-R3507P99.ipe",
                            "boot-loader 5130EI-CMW710-R3507P99.ipe", "delete 5130EI-CMW710-R3507P99.ipe"]
    assert any("firmware_pending" in sql for sql, _ in ctx.db.runs)


def test_upgrade_refuses_without_space(upgrade):
    ctx, switch = upgrade
    switch.free = 1000
    with pytest.raises(JobError, match="Place insuffisante.*5130EI-CMW710-R3506-US.ipe"):
        firmware.handle_firmware_upgrade(ctx, {}, {"image_id": 1}, DEVICE)
    assert switch.calls == ["save force"]  # rien supprimé sans l'accord de l'opérateur


def test_upgrade_cleanup_frees_space(upgrade):
    ctx, switch = upgrade
    switch.free = 7 * 1024 * 1024  # 8 Mo nécessaires : il manque ~1 Mo, l'ancien .ipe de 2,1 Mo suffit
    firmware.handle_firmware_upgrade(ctx, {}, {"image_id": 1, "cleanup": True}, DEVICE)
    # le plus petit fichier qui suffit : l'ancien .ipe de 2,1 Mo, pas celui de 76 Mo
    assert [c for c in switch.calls if c.startswith("delete")] == ["delete 5130EI-CMW710-R3506-US.ipe"]
    assert not any("system-r3506p06" in c for c in switch.calls)  # image en service jamais supprimée


def test_upgrade_wrong_family(upgrade):
    ctx, switch = upgrade
    ctx.db.image["family"] = "5130HI"
    with pytest.raises(JobError, match="famille 5130HI"):
        firmware.handle_firmware_upgrade(ctx, {}, {"image_id": 1}, DEVICE)
    assert switch.calls == []


def test_upgrade_already_installed(upgrade):
    ctx, switch = upgrade
    switch.boot["main"] = ["5130ei-cmw710-system-r3507p99.bin"]
    out = firmware.handle_firmware_upgrade(ctx, {}, {"image_id": 1}, DEVICE)
    assert out["reboot_ready"] and switch.calls == []


class FakeHandle:
    """Canal netmiko simulé : chaque écriture déclenche la réponse suivante du script."""
    RETURN = "\n"
    base_prompt = "SW-MAIN-5"

    def __init__(self, script):
        self.script = list(script)
        self.written: list[str] = []
        self.pending = ""
        self.remote_conn = type("C", (), {"closed": False})()

    def write_channel(self, text):
        self.written.append(text.strip())
        if self.script:
            self.pending += self.script.pop(0)
        elif self.script == [] and self.written[-1] == "Y" and "reboot" in self.written[0]:
            self.remote_conn.closed = True

    def read_channel(self):
        out, self.pending = self.pending, ""
        return out


def _session(script):
    from netmanager_engine.sdk.cli import NetmikoSession
    from netmanager_engine.sdk.plugin import ConnectionInfo
    s = NetmikoSession(ConnectionInfo(host="sw"), "hp_comware")
    s.handle = FakeHandle(script)
    return s


def test_interact_answers_prompts(monkeypatch):
    monkeypatch.setattr("netmanager_engine.sdk.cli.time.sleep", lambda _s: None)
    s = _session([
        "boot-loader file flash:/x.ipe all main\nVerifying the file flash:/x.ipe on slot 1...Done.\n"
        "The images that have the same names as those in the IPE file will be overwritten. Continue? [Y/N]:",
        "Y\nDecompressing file 5130ei-cmw710-system-r3507p18.bin to flash:/...Done.\n<SW-MAIN-5>",
    ])
    out = s.interact("boot-loader file flash:/x.ipe all main", [(r"\[Y/N\]\s*:?\s*$", "Y")], timeout=10)
    assert s.handle.written == ["boot-loader file flash:/x.ipe all main", "Y"] and "Decompressing" in out


def test_interact_reboot_refuses_save_and_survives_disconnect(monkeypatch):
    monkeypatch.setattr("netmanager_engine.sdk.cli.time.sleep", lambda _s: None)
    s = _session([
        "reboot\n Start to check configuration with next startup configuration file, please wait.........DONE!\n"
        " Current configuration may be lost after the reboot, save current configuration? [Y/N]:",
        "N\nThis command will reboot the device. Continue? [Y/N]:",
    ])
    yes_no = r"\[Y/N\]\s*:?\s*$"
    s.interact("reboot", [(r"save current configuration.*" + yes_no, "N"), (yes_no, "Y")], timeout=10, disconnect_ok=True)
    assert s.handle.written == ["reboot", "N", "Y"]


def test_fw_error_ignores_confirmations():
    from plugins.comware.plugin import _fw_error
    # sortie réelle de `delete /unreserved` sur SW-MAIN-5 : la question n'est pas une erreur
    assert _fw_error("delete /unreserved flash:/nm-tftp-test.bin\nThe file cannot be restored. "
                     "Delete flash:/nm-tftp-test.bin? [Y/N]:Y\nDeleting the file permanently will take a long time. Please wait...\n"
                     "Deleting file flash:/nm-tftp-test.bin...Done.\n<SW-MAIN-5>") is None
    # sortie réelle de `tftp … get` : barre de progression façon curl, pas d'erreur
    assert _fw_error("  % Total    % Received % Xferd  Average Speed   Time\n100 2048k  100 2048k    0     0   140k\n"
                     "Writing file...Done.\n<SW-MAIN-5>") is None
    assert _fw_error("Error: Failed to get the file.") == "Error: Failed to get the file."
    assert _fw_error("boot-loader file flash:/nofile.ipe all main\nThe IPE file on slot 1 doesn't exist.\n<SW-MAIN-5>") \
        == "The IPE file on slot 1 doesn't exist."


def test_firmware_commands_leave_system_view():
    """SW-MAIN-5 : après `save force` (netmiko), session en vue système [SW-MAIN-5] où `boot-loader` est
    « Unrecognized command » : retour en vue utilisateur avant chaque commande de firmware."""
    from netmanager_engine.sdk.plugin import ConnectionInfo
    from plugins.comware.plugin import ComwarePlugin

    class Handle:
        config_mode, exits = True, 0

        def check_config_mode(self):
            return self.config_mode

        def exit_config_mode(self):
            self.exits += 1
            self.config_mode = False

    class Session:
        def __init__(self):
            self.handle, self.sent = Handle(), []

        def interact(self, command, answers, **kw):
            assert not self.handle.config_mode, "commande envoyée en vue système"
            self.sent.append(command)
            return "Decompressing file ...Done.\n<SW-MAIN-5>"

    s = Session()
    p = ComwarePlugin(ConnectionInfo(host="sw"), session=s)
    p.firmware_install("5130EI-CMW710-R3507P18.ipe")
    assert s.handle.exits == 1 and s.sent == ["boot-loader file flash:/5130EI-CMW710-R3507P18.ipe all main"]


def test_interact_reboot_ends_on_final_answer(monkeypatch):
    """SW-MAIN-5 : après le « Y » final, le switch redémarre sans fermer la session SSH (ni fermée, ni
    répondante) : la réponse à la dernière question termine la commande, sans attendre 180 s."""
    monkeypatch.setattr("netmanager_engine.sdk.cli.time.sleep", lambda _s: None)
    clock = iter(range(0, 10_000))
    monkeypatch.setattr("netmanager_engine.sdk.cli.time.monotonic", lambda: next(clock))
    s = _session(["reboot\nThis command will reboot the device. Continue? [Y/N]:", ""])
    yes_no = r"\[Y/N\]\s*:?\s*$"
    s.interact("reboot", [(r"save current configuration.*" + yes_no, "N"), (yes_no, "Y")], timeout=180,
               disconnect_ok=True, final=r"reboot the device.*" + yes_no)
    assert s.handle.written == ["reboot", "Y"] and not s.handle.remote_conn.closed


def test_release_of_boot_image():
    assert firmware._release("5130ei-cmw710-system-r3507p18.bin") == "R3507P18"
    assert firmware._release("5130ei-cmw710-boot-r3507p18.bin") is None


def test_tftp_threads_released(image):
    before = threading.active_count()
    path, _ = image
    server = TftpServer(port=_free_port(), bind="127.0.0.1")
    t = server.grant("127.0.0.1", str(path))
    _fetch(server.port, path.name)
    server.revoke(t)
    t.wait(2)
    assert threading.active_count() <= before + 1
