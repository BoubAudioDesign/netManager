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
def cli_change(description: str, commands: list[str], rollback: list[str] | None = None,
               mask: list[str] | None = None) -> Change:
    params: dict[str, Any] = {"commands": commands}
    if mask:
        params["mask"] = mask  # secrets à masquer dans l'affichage
    return Change(description, "", "cli", params, before={"commands": rollback} if rollback else None)


def radius_params(op: dict[str, Any]) -> tuple[str, str]:
    """Serveur et secret RADIUS injectés par le moteur dans les opérations d'authentification MAC."""
    radius = op.get("radius") or {}
    if not radius.get("server") or not radius.get("secret"):
        raise PluginError("Serveur RADIUS non configuré dans netManager")
    return str(radius["server"]), str(radius["secret"])


def snmp_params(op: dict[str, Any]) -> tuple[str, str]:
    """Communauté SNMP (lecture seule) et destinataire des traps injectés par le moteur (op « snmp.configure »)."""
    snmp = op.get("snmp") or {}
    if not snmp.get("community") or not snmp.get("trap_host"):
        raise PluginError("Supervision SNMP non configurée dans netManager (Paramètres)")
    return str(snmp["community"]), str(snmp["trap_host"])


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


ENDPOINT_HINTS = ("phone", "sip", "windows", "ubuntu", "debian", "android", "printer", "camera", "laserjet", "macos", "darwin")


def neighbor_identity(name: str | None, chassis: str | None) -> str | None:
    """Nom du voisin : « SysName », sinon le « Chassis ID » quand c'est un nom (PC Windows : « PC-4 »)."""
    if name and name.strip():
        return name.strip()
    c = (chassis or "").strip()
    if not c or norm_mac(c) or re.fullmatch(r"[0-9.:a-fA-F]+", c):
        return None
    return c


def looks_infra(neighbor: Any) -> bool:
    """Voisin LLDP / CDP / MNDP qui est un équipement réseau (routeur, switch), pas une borne ni un poste :
    un PC ou un téléphone IP qui s'annonce en LLDP ne fait pas d'un port un port montant."""
    platform, board = neighbor.platform or "", neighbor.board or ""
    text = f"{platform} {board} {neighbor.identity or ''}"
    if looks_ap(text) or any(k in text.lower() for k in ENDPOINT_HINTS):
        return False
    return bool(platform or board) or infra_vendor(neighbor.mac) is not None


# Préfixes MAC (OUI) des constructeurs d'équipements réseau gérés : identifie un voisin qui n'annonce
# que son adresse MAC (LLDP minimal). Liste volontairement restreinte aux équipements d'infrastructure.
INFRA_OUI = {
    "netgear": {"00:09:5B", "00:14:6C", "00:1B:2F", "00:1E:2A", "00:22:3F", "00:24:B2", "08:BD:43", "10:0D:7F",
                "20:4E:7F", "28:C6:8E", "2C:B0:5D", "30:46:9A", "44:A5:6E", "4C:60:DE", "6C:CD:D6", "84:1B:5E",
                "94:A6:7E", "9C:3D:CF", "A0:40:A0", "A4:2B:8C", "B0:7F:B9", "C4:04:15", "E0:91:F5"},
    "mikrotik": {"00:0C:42", "04:F4:1C", "08:55:31", "18:FD:74", "2C:C8:1B", "48:8F:5A", "48:A9:8A", "4C:5E:0C",
                 "64:D1:54", "6C:3B:6B", "74:4D:28", "78:9A:18", "B8:69:F4", "C4:AD:34", "CC:2D:E0", "D4:01:C3",
                 "D4:CA:6D", "DC:2C:6E", "E4:8D:8C", "F4:1E:57"},
    # HP / H3C : plug-in ProCurve ou Comware selon le modèle (choisi à l'adoption)
    "hp": {"00:18:71", "64:31:50", "4C:AE:A3", "3C:D9:2B", "70:10:6F", "94:57:A5", "9C:8E:99", "D0:7E:28",
           "98:F2:B3", "00:23:89", "00:0F:CB"},
}


def infra_vendor(mac: str | None) -> str | None:
    """« netgear » / « mikrotik » / « hp » d'après le préfixe de l'adresse MAC, sinon None."""
    prefix = (norm_mac(mac) or "")[:8]
    return next((v for v, ouis in INFRA_OUI.items() if prefix in ouis), None) if prefix else None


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

    # Affichages que nos modifications de configuration ne changent pas : conservés entre deux opérations
    # (une modification groupée de 48 ports ne relit pas 48 fois les voisins LLDP).
    STABLE_PREFIXES = ("display lldp", "show lldp", "display version", "show version", "show system")

    def invalidate(self) -> None:
        self._cache = {k: v for k, v in self._cache.items() if k.startswith(self.STABLE_PREFIXES)}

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
        infra = {n.interface for n in neighbors if looks_infra(n)}
        return trunks | infra
