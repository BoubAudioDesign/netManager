"""Base commune des plug-ins pilotés en ligne de commande (SSH / Telnet via netmiko)."""
from __future__ import annotations

import re
import time
from typing import Any, Callable, Protocol

from .models import Neighbor
from .plugin import Change, ConnectionInfo, DevicePlugin, DeviceUnreachable, PluginError, UnsupportedOperation

# Messages d'erreur des CLI ProCurve / Comware / 3Com
ERROR_RE = re.compile(
    r"(Invalid input|Unrecognized command|Wrong parameter|Incomplete command|Too many parameters|"
    r"Ambiguous command|^\s*%\s*\w.*|^\s*Error:.*|does not exist|not exist)",
    re.IGNORECASE | re.MULTILINE,
)


def find_error(output: str) -> str | None:
    m = ERROR_RE.search(output or "")
    if not m:
        return None
    line = next((ln for ln in output.splitlines() if m.group(0).strip() in ln), m.group(0))
    return line.strip()


class CliSession(Protocol):
    def connect(self) -> None: ...
    def close(self) -> None: ...
    def send_command(self, command: str) -> str: ...
    def send_config(self, commands: list[str]) -> str: ...
    def save(self) -> str: ...


class NetmikoSession:
    """Session netmiko ; Telnet si le port est 23 ou si options.transport == 'telnet'."""

    def __init__(self, conn: ConnectionInfo, device_type: str):
        self.conn = conn
        self.device_type = device_type
        self.handle: Any = None

    @property
    def telnet(self) -> bool:
        return self.conn.port == 23 or self.conn.options.get("transport") == "telnet"

    def connect(self) -> None:
        try:
            from netmiko import ConnectHandler
        except ImportError as exc:  # pragma: no cover
            raise PluginError("Le paquet Python 'netmiko' est requis") from exc
        port = self.conn.port or (23 if self.telnet else 22)
        try:
            self.handle = ConnectHandler(
                device_type=self.device_type + ("_telnet" if self.telnet else ""),
                host=self.conn.host,
                username=self.conn.username,
                password=self.conn.password,
                port=port,
                timeout=self.conn.timeout,
                conn_timeout=self.conn.timeout,
                fast_cli=False,
            )
        except Exception as exc:  # noqa: BLE001
            kind = "Telnet" if self.telnet else "SSH"
            raise DeviceUnreachable(f"Connexion {kind} impossible ({self.conn.host}:{port}) : {exc}") from exc

    def close(self) -> None:
        if self.handle is not None:
            try:
                self.handle.disconnect()
            finally:
                self.handle = None

    def send_command(self, command: str) -> str:
        return self.handle.send_command(command, read_timeout=90)

    def send_config(self, commands: list[str]) -> str:
        output = self.handle.send_config_set(commands, read_timeout=90, cmd_verify=False)
        error = find_error(output)
        if error:
            raise PluginError(f"Commande refusée par l'équipement : {error}")
        return output

    def save(self) -> str:
        return self.handle.save_config()


# ------------------------------------------------------------------ helpers
def cli_change(description: str, commands: list[str], rollback: list[str] | None = None) -> Change:
    return Change(description, "", "cli", {"commands": commands},
                  before={"commands": rollback} if rollback else None)


def norm_mac(value: str | None) -> str | None:
    hexa = re.sub(r"[^0-9a-fA-F]", "", value or "")
    if len(hexa) != 12:
        return None
    return ":".join(hexa[i:i + 2] for i in range(0, 12, 2)).upper()


def parse_kv(text: str) -> dict[str, str]:
    """« Clé : valeur », éventuellement deux paires par ligne (sorties ProCurve)."""
    out: dict[str, str] = {}
    key_re = re.compile(r"([A-Za-z][A-Za-z0-9()%/._\-]*(?: [A-Za-z0-9()%/._\-]+)*)\s*:(?:\s|$)")
    for line in text.splitlines():
        matches = list(key_re.finditer(line))
        # ne garder que les clés en début de ligne ou précédées d'au moins 2 espaces
        keys = [m for m in matches if m.start() == len(line) - len(line.lstrip()) or line[max(0, m.start() - 2):m.start()] == "  "]
        for i, m in enumerate(keys):
            end = keys[i + 1].start() if i + 1 < len(keys) else len(line)
            out.setdefault(m.group(1).strip(), line[m.end():end].strip())
    return out


def parse_uptime_words(text: str) -> int | None:
    units = {"week": 604800, "day": 86400, "hour": 3600, "min": 60, "sec": 1}
    total, found = 0, False
    for num, unit in re.findall(r"(\d+)\s*(week|day|hour|min|sec)", text or "", re.IGNORECASE):
        total += int(num) * units[unit.lower()]
        found = True
    return total if found else None


def looks_ap(text: str | None) -> bool:
    t = (text or "").lower()
    return any(k in t for k in ("cap ac", "cap ax", "capgi", "wap ", "rbcap", "access point"))


def mikrotik_board(description: str | None) -> tuple[str | None, str | None]:
    """« MikroTik RouterOS 7.16.1 (stable) RB4011iGS+ » → (platform, board)."""
    if not description:
        return None, None
    if "mikrotik" in description.lower():
        return "MikroTik", description.split()[-1]
    return description[:80], None


# ------------------------------------------------------------------ plug-in
class CliPlugin(DevicePlugin):
    """Plug-in CLI générique : les changements sont des listes de commandes de configuration."""

    device_type = ""

    def __init__(self, conn: ConnectionInfo, options: dict[str, Any] | None = None,
                 session: CliSession | None = None):
        super().__init__(conn, options)
        self.cli: CliSession = session or NetmikoSession(conn, self.device_type)
        self._cache: dict[str, str] = {}

    def connect(self) -> None:
        self.cli.connect()

    def close(self) -> None:
        self.cli.close()

    def run(self, command: str) -> str:
        """Commande d'affichage (mise en cache jusqu'à la prochaine modification)."""
        if command not in self._cache:
            self._cache[command] = self.cli.send_command(command) or ""
        return self._cache[command]

    def try_run(self, command: str) -> str:
        """Comme run(), mais renvoie '' si la commande n'existe pas sur ce modèle."""
        try:
            out = self.run(command)
        except Exception:  # noqa: BLE001
            return ""
        return "" if find_error(out) else out

    def invalidate(self) -> None:
        self._cache.clear()

    def handlers(self) -> dict[str, Callable[[dict[str, Any]], list[Change]]]:
        return {}

    def plan_op(self, op: dict[str, Any]) -> list[Change]:
        handler = self.handlers().get(op.get("op", ""))
        if handler is None:
            raise UnsupportedOperation(f"Opération non supportée par {self.name} : {op.get('op')}")
        return handler(op)

    def execute(self, change: Change) -> None:
        if change.action == "cli":
            self.cli.send_config(change.params["commands"])
            self.invalidate()
        elif change.action == "wait":
            time.sleep(float(change.params.get("seconds", 1)))
        else:
            raise ValueError(f"Action inconnue : {change.action}")

    def revert(self, change: Change) -> None:
        if change.action == "cli" and change.before:
            self.cli.send_config(change.before["commands"])
            self.invalidate()

    def commit(self, changes: list[Change]) -> None:
        if self.options.get("save", True) and any(c.action == "cli" for c in changes):
            self.cli.save()

    # --------------------------------------------------------- garde-fous
    @staticmethod
    def uplink_ports(trunks: set[str], neighbors: list[Neighbor]) -> set[str]:
        infra = {n.interface for n in neighbors if not looks_ap(f"{n.platform} {n.board} {n.identity}")}
        return trunks | infra
