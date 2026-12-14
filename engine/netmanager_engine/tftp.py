"""Serveur TFTP intégré au worker, en lecture seule, pour les mises à jour de firmware.

Il n'écoute que pendant un transfert autorisé : `TftpServer.grant(ip, chemin)` autorise UNE adresse (le switch
mis à jour) à lire UN fichier ; toute autre demande reçoit une erreur TFTP « accès refusé ». Le port se ferme
quand plus aucun transfert n'est autorisé. Le serveur compte les octets envoyés : c'est la jauge d'avancement.

Protocole : RFC 1350 (lecture), options RFC 2347 / 2348 (blksize) / 2349 (tsize, timeout). Au-delà de 65535
blocs, le numéro de bloc repart à 0 (comportement des clients TFTP courants pour les gros fichiers).
"""
from __future__ import annotations

import logging
import os
import socket
import struct
import threading
import time
from dataclasses import dataclass, field

log = logging.getLogger("netmanager.tftp")

RRQ, WRQ, DATA, ACK, ERROR, OACK = 1, 2, 3, 4, 5, 6
MAX_BLKSIZE = 1468  # tient dans une trame Ethernet sans fragmentation IP
RETRIES = 8


@dataclass
class Transfer:
    """Autorisation de lecture d'un fichier par une adresse, et avancement du transfert."""
    client_ip: str
    path: str
    name: str  # nom demandé par le client (comparé sans tenir compte de la casse)
    total: int = 0
    sent: int = 0  # octets acquittés par le client
    started_at: float | None = None
    finished_at: float | None = None
    error: str | None = None
    blksize: int = 512
    attempts: int = 0
    active: tuple[str, int] | None = None  # (adresse, port) du transfert en cours
    _done: threading.Event = field(default_factory=threading.Event, repr=False)

    @property
    def done(self) -> bool:
        return self._done.is_set()

    @property
    def rate(self) -> float:
        """Débit moyen en octets par seconde."""
        if not self.started_at:
            return 0.0
        return self.sent / max(0.001, (self.finished_at or time.monotonic()) - self.started_at)

    def wait(self, timeout: float) -> bool:
        return self._done.wait(timeout)


class TftpServer:
    block_wrap = 0x10000  # numéros de bloc sur 16 bits : 65535 → 0 (réduit dans les tests)

    def __init__(self, port: int = 69, bind: str = "0.0.0.0"):
        self.port = port
        self.bind = bind
        self._lock = threading.Lock()
        self._grants: dict[str, Transfer] = {}
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------ autorisations
    def grant(self, client_ip: str, path: str, name: str | None = None) -> Transfer:
        """Autorise `client_ip` à lire `path` ; démarre l'écoute si besoin (OSError si le port est indisponible)."""
        t = Transfer(client_ip=client_ip, path=path, name=name or os.path.basename(path), total=os.path.getsize(path))
        with self._lock:
            self._grants[client_ip] = t
            if self._sock is None:
                try:
                    self._start()
                except OSError:
                    self._grants.pop(client_ip, None)
                    raise
        return t

    def revoke(self, transfer: Transfer) -> None:
        with self._lock:
            if self._grants.get(transfer.client_ip) is transfer:
                del self._grants[transfer.client_ip]
            if not self._grants:
                self._stop()

    def _start(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.bind, self.port))
        sock.settimeout(0.5)
        self._sock = sock
        self._thread = threading.Thread(target=self._listen, args=(sock,), name="tftp", daemon=True)
        self._thread.start()
        log.info("Serveur TFTP à l'écoute (UDP %s)", self.port)

    def _stop(self) -> None:
        sock, self._sock = self._sock, None
        if sock is not None:
            sock.close()
            log.info("Serveur TFTP arrêté")

    # ------------------------------------------------------------ réception des demandes
    def _listen(self, sock: socket.socket) -> None:
        while self._sock is sock:
            try:
                packet, addr = sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self._request(sock, packet, addr)
            except Exception:  # noqa: BLE001 - une demande malformée ne doit pas arrêter le serveur
                log.exception("Demande TFTP de %s ignorée", addr[0])

    def _request(self, sock: socket.socket, packet: bytes, addr: tuple[str, int]) -> None:
        opcode = struct.unpack("!H", packet[:2])[0] if len(packet) >= 2 else 0
        if opcode not in (RRQ, WRQ):
            return
        parts = packet[2:].split(b"\0")
        name = parts[0].decode(errors="replace").lstrip("/") if parts else ""
        options = {}
        for i in range(2, len(parts) - 1, 2):
            if parts[i]:
                options[parts[i].decode(errors="replace").lower()] = parts[i + 1].decode(errors="replace")
        with self._lock:
            transfer = self._grants.get(addr[0])
            if transfer is None:
                # switch qui émet depuis une autre de ses adresses (interface VLAN de sortie) : accepté si un seul
                # transfert autorisé porte ce nom
                same = [t for t in self._grants.values() if t.name.lower() == name.lower() and not t.done]
                transfer = same[0] if len(same) == 1 else None
        if opcode == WRQ:
            sock.sendto(_error(2, "Ecriture refusee"), addr)
            return
        if transfer is None or transfer.done or name.lower() != transfer.name.lower():
            log.warning("TFTP : demande refusée de %s (%s)", addr[0], name)
            sock.sendto(_error(2, "Acces refuse"), addr)
            return
        if transfer.active == addr:
            return  # demande répétée pendant que le transfert démarre : déjà prise en charge
        transfer.active = addr
        transfer.attempts += 1
        threading.Thread(target=self._send, args=(transfer, addr, options), name="tftp-send", daemon=True).start()

    # ------------------------------------------------------------ envoi
    def _send(self, t: Transfer, addr: tuple[str, int], options: dict[str, str]) -> None:
        # nouveau port (TID) par transfert, comme le veut la RFC 1350
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind((self.bind, 0))
        timeout = 2.0
        oack: dict[str, str] = {}
        if "blksize" in options and options["blksize"].isdigit():
            t.blksize = max(8, min(int(options["blksize"]), MAX_BLKSIZE))
            oack["blksize"] = str(t.blksize)
        if "tsize" in options:
            oack["tsize"] = str(t.total)
        if options.get("timeout", "").isdigit():
            timeout = float(max(1, min(int(options["timeout"]), 30)))
            oack["timeout"] = options["timeout"]
        sock.settimeout(timeout)
        t.sent, t.error = 0, None
        t.started_at, t.finished_at = time.monotonic(), None
        try:
            with open(t.path, "rb") as fh:
                if oack:
                    payload = b"".join(k.encode() + b"\0" + v.encode() + b"\0" for k, v in oack.items())
                    self._exchange(sock, addr, struct.pack("!H", OACK) + payload, 0)
                block = 0
                while True:
                    data = fh.read(t.blksize)
                    block = (block + 1) % self.block_wrap
                    self._exchange(sock, addr, struct.pack("!HH", DATA, block) + data, block)
                    t.sent += len(data)
                    if len(data) < t.blksize:
                        break
            t.finished_at = time.monotonic()
            log.info("TFTP : %s envoyé à %s (%d octets, %.0f Ko/s)", t.name, addr[0], t.sent, t.rate / 1024)
            t._done.set()
        except _Aborted as exc:
            t.error = str(exc)
            t.finished_at = time.monotonic()
            log.warning("TFTP : transfert de %s vers %s interrompu : %s", t.name, addr[0], exc)
            # pas de fin définitive : le client peut relancer sa demande (nouvelle tentative du switch)
        finally:
            t.active = None
            sock.close()

    @staticmethod
    def _exchange(sock: socket.socket, addr: tuple[str, int], packet: bytes, block: int) -> None:
        """Envoie un paquet et attend l'acquittement du bloc `block`, avec réémissions."""
        for _ in range(RETRIES):
            sock.sendto(packet, addr)
            deadline = time.monotonic() + (sock.gettimeout() or 2.0)
            while time.monotonic() < deadline:
                try:
                    reply, src = sock.recvfrom(1024)
                except socket.timeout:
                    break
                if src != addr or len(reply) < 4:
                    continue
                op, num = struct.unpack("!HH", reply[:4])
                if op == ERROR:
                    message = reply[4:].split(b"\0")[0].decode(errors="replace")
                    raise _Aborted(f"erreur du client : {message}")
                if op == ACK and num == block:
                    return
                # ACK d'un bloc précédent (doublon) : ignoré, on attend le bon
        raise _Aborted(f"pas d'acquittement du bloc {block} après {RETRIES} essais")


class _Aborted(Exception):
    pass


def _error(code: int, message: str) -> bytes:
    return struct.pack("!HH", ERROR, code) + message.encode() + b"\0"


def local_address_for(host: str) -> str:
    """Adresse de ce serveur vue par `host` (interface de sortie vers lui) : celle à donner au switch."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((host, 69))
        return s.getsockname()[0]
    finally:
        s.close()


SERVER = TftpServer()
