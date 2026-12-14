"""Base commune des plug-ins pilotés en ligne de commande (SSH / Telnet via netmiko)."""
from __future__ import annotations

import re
import time
from typing import Any, Callable, Protocol

from . import progress
from .models import Neighbor
from .plugin import report_change, ApplyResult, Change, ConnectionInfo, DevicePlugin, DeviceUnreachable, GuardrailError, PluginError, UnsupportedOperation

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
        progress.detail(f"> {command}")
        return self.handle.send_command(command, read_timeout=90)

    def send_config(self, commands: list[str]) -> str:
        progress.detail(f"Envoi de {len(commands)} ligne(s) de configuration")
        output = self.handle.send_config_set(commands, read_timeout=90, cmd_verify=False)
        error = find_error(output)
        if error:
            raise PluginError(f"Commande refusée par l'équipement : {error}")
        return output

    def save(self) -> str:
        progress.detail("Enregistrement de la configuration (save)")
        return self.handle.save_config()

    def interact(self, command: str, answers: list[tuple[str, str]], timeout: float,
                 on_output: Callable[[str], None] | None = None, tick: Callable[[], None] | None = None,
                 disconnect_ok: bool = False, final: str | None = None) -> str:
        """Commande longue et interactive (transfert, installation, redémarrage) : sortie lue au fil de l'eau,
        questions de l'équipement (« [Y/N] », nom de fichier…) répondues d'après `answers` [(regex, réponse)],
        fin au retour de l'invite. `tick` est appelé à chaque tour (jauge). `disconnect_ok` : la coupure de la
        session (redémarrage) termine la commande au lieu d'être une erreur. `final` : question dont la réponse
        termine la commande (5 s de lecture encore) — un switch qui redémarre ne ferme pas toujours la session
        SSH proprement (constaté sur SW-MAIN-5 : session ni fermée ni répondante)."""
        h = self.handle
        prompt = re.compile(r"[<\[]" + re.escape(h.base_prompt) + r"[^\n<>\[\]]*[>\]]\s*$")
        progress.detail(f"> {command}")
        h.write_channel(command + h.RETURN)
        out, answered_at = "", 0
        deadline = time.monotonic() + timeout
        while True:
            try:
                chunk = h.read_channel()
            except Exception as exc:  # noqa: BLE001 - session coupée
                if disconnect_ok:
                    return out
                raise DeviceUnreachable(f"Session interrompue pendant « {command} » : {exc}") from exc
            if chunk:
                out += chunk
                if on_output:
                    on_output(chunk)
                pending = out[answered_at:]
                for rx, reply in answers:
                    if re.search(rx, pending, re.I):
                        progress.detail(f"Réponse « {reply or '(Entrée)'} » à : {pending.strip().splitlines()[-1][:160]}")
                        h.write_channel(reply + h.RETURN)
                        answered_at = len(out)
                        if final and re.search(final, pending, re.I):
                            end = time.monotonic() + 5
                            while time.monotonic() < end:
                                try:
                                    out += h.read_channel() or ""
                                except Exception:  # noqa: BLE001 - session coupée : attendu
                                    break
                                time.sleep(0.5)
                            return out
                        break
                else:
                    if len(out) > len(command) and prompt.search(out[answered_at:]):
                        return out
            elif disconnect_ok and getattr(getattr(h, "remote_conn", None), "closed", False):
                return out  # session fermée par l'équipement (redémarrage)
            if tick:
                tick()
            if time.monotonic() > deadline:
                raise PluginError(f"« {command} » sans fin après {int(timeout)} s")
            time.sleep(0.3)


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

    # configuration courante, telle que l'affiche l'équipement
    EXPORT_COMMAND = "show running-config"

    def export_config(self) -> dict[str, Any]:
        out = self.cli.send_command(self.EXPORT_COMMAND) or ""
        if error := find_error(out):
            raise PluginError(f"Export refusé par l'équipement : {error}")
        return {"format": "text", "extension": "cfg", "content": out.strip(chr(10)) + chr(10)}

    # commande d'enregistrement affichée dans la prévisualisation (netmiko l'envoie : save_config)
    SAVE_COMMAND = "save"

    def op_config_save(self, op: dict[str, Any]) -> list[Change]:
        """Enregistre la configuration courante comme configuration de démarrage (changements faits ailleurs
        que dans netManager : console, interface web…). netManager l'enregistre déjà après chacune de ses
        modifications."""
        return [Change("Enregistrement de la configuration courante (démarrage)", "", "save",
                       {"command": self.SAVE_COMMAND})]

    def plan_op(self, op: dict[str, Any]) -> list[Change]:
        if op.get("op") == "config.save":
            return self.op_config_save(op)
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
        elif change.action == "save":
            output = self.cli.save() or ""
            if error := find_error(output):
                raise PluginError(f"Enregistrement refusé par l'équipement : {error}")
        else:
            raise ValueError(f"Action inconnue : {change.action}")

    def revert(self, change: Change) -> None:
        if change.action == "cli" and change.before:
            self.cli.send_config(change.before["commands"])
            self.invalidate()

    def commit(self, changes: list[Change]) -> None:
        # (une opération « config.save » vient d'enregistrer : pas de second enregistrement)
        if self.options.get("save", True) and any(c.action == "cli" for c in changes) \
                and not any(c.action == "save" for c in changes):
            progress.step("Enregistrement de la configuration")
            self.cli.save()

    # ------------------------------------------------------- application groupée
    def change_scope(self, change: Change) -> str | None:
        """Port concerné si le changement ne touche que ce port (bloc « interface X … quit »), sinon None.
        Les changements limités à un port peuvent être envoyés ensemble, sans relire la configuration."""
        cmds = (change.params.get("commands") or []) if change.action == "cli" else []
        if len(cmds) < 3 or not cmds[0].startswith("interface ") or cmds[-1] not in ("quit", "exit"):
            return None
        inner = cmds[1:-1]
        if any(c.startswith(("interface ", "quit", "exit", "return", "vlan ")) for c in inner):
            return None
        return cmds[0].split(None, 1)[1]

    def apply(self, ops: list[dict[str, Any]], dry_run: bool = False) -> ApplyResult:
        """Comme DevicePlugin.apply, mais les changements limités à un port (PoE, authentification MAC, VLAN
        d'accès…) sont regroupés : planifiés sur la configuration déjà lue, puis envoyés en une seule session de
        configuration. Une modification groupée de 48 ports ne relit plus 48 fois la configuration. Tout
        changement touchant la configuration globale vide d'abord le lot, puis est replanifié sur l'état réel."""
        if dry_run:
            return super().apply(ops, dry_run=True)
        progress.step(f"Application de {len(ops)} opération(s)")
        done: list[Change] = []
        planned: list[Change] = []
        batch: list[Change] = []
        touched: dict[str, list[dict[str, Any]]] = {}  # port -> opérations déjà dans le lot
        timings = {"planification": 0.0, "envoi": 0.0, "verification": 0.0, "enregistrement": 0.0}
        flushes = 0

        def timed(key: str, fn: Callable[[], Any]) -> Any:
            t = time.monotonic()
            try:
                return fn()
            finally:
                timings[key] += time.monotonic() - t

        def flush() -> None:
            nonlocal flushes
            if not batch:
                return
            pending = list(batch)
            batch.clear()
            touched.clear()
            done.extend(pending)  # pour l'annulation, même si l'envoi échoue en cours de route
            flushes += 1
            progress.step(f"Envoi de {len(pending)} changement(s) groupé(s)")
            for ch in pending:
                report_change(ch)
            timed("envoi", lambda: self.cli.send_config([cmd for ch in pending for cmd in ch.params["commands"]]))
            self.invalidate()

        def plan(op: dict[str, Any]) -> list[Change]:
            try:
                return timed("planification", lambda: self.plan_op(op))
            except PluginError:
                if not batch:
                    raise
                flush()  # planifiée sur une configuration dépassée : on envoie le lot et on replanifie sur l'état réel
                return timed("planification", lambda: self.plan_op(op))

        try:
            for op in ops:
                changes = plan(op)
                scopes = [self.change_scope(c) for c in changes]
                if changes and all(scopes) and all(self.batchable(op, touched.get(s, [])) for s in scopes):
                    batch.extend(changes)
                    planned.extend(changes)
                    for s in set(scopes):
                        touched.setdefault(s, []).append(op)
                    continue
                if batch:
                    flush()
                    changes = timed("planification", lambda: self.plan_op(op))  # replanifié sur la configuration à jour
                for change in changes:
                    planned.append(change)
                    report_change(change)
                    timed("envoi", lambda: self.execute(change))
                    done.append(change)
            flush()
            if done and self.options.get("verify", True):
                progress.step("Vérification : relecture de la configuration")
                timed("verification", lambda: self._verify(ops))
            if done:
                timed("enregistrement", lambda: self.commit(done))
        except Exception as exc:  # noqa: BLE001 - on veut tout attraper pour annuler
            progress.error(f"Erreur : {exc}")
            rolled_back = self._rollback(done) if done else False
            # garde-fou (port montant / trunk vu par l'équipement) : signalé à l'interface, qui propose la confirmation
            return ApplyResult(changes=planned, applied=False, rolled_back=rolled_back, error=str(exc),
                               guardrail=isinstance(exc, GuardrailError),
                               timings={**timings, "sessions": flushes})
        return ApplyResult(changes=planned, applied=True, timings={**timings, "sessions": flushes})

    # opérations sans effet sur la planification des autres opérations du même port : regroupables
    INDEPENDENT_OPS = frozenset({"poe.set", "port.set_description", "port.set_admin"})
    # paires indépendantes l'une de l'autre sur un même port (hors mode multi-VLAN, qui change le type de lien)
    COMPATIBLE_OPS = frozenset({"port.set_access", "port.set_mac_auth"})

    def batchable(self, op: dict[str, Any], previous: list[dict[str, Any]]) -> bool:
        """L'opération peut-elle être planifiée sur la configuration déjà lue, malgré les opérations du lot qui
        touchent le même port ? Sinon le lot est envoyé et la configuration relue avant de la planifier."""
        if op.get("op") in self.INDEPENDENT_OPS:
            return True
        deps = [o for o in previous if o.get("op") not in self.INDEPENDENT_OPS]
        if not deps:
            return True
        kinds = {op.get("op"), *(o.get("op") for o in deps)}
        return kinds <= self.COMPATIBLE_OPS and not any(o.get("multi_vlan") for o in [op, *deps])

    # opérations idempotentes : une fois appliquées, les replanifier ne doit plus rien donner
    VERIFIED_OPS = frozenset({"port.set_access", "port.set_trunk", "port.set_admin", "poe.set",
                              "vlan.propagate", "vlan.ensure", "port.set_mac_auth", "port.set_description"})

    def _verify(self, ops: list[dict[str, Any]]) -> None:
        """Relit la configuration après application : une commande refusée par l'équipement avec un message non
        reconnu (Comware…) laisse un écart, signalé comme un échec (et annulé) au lieu d'un faux succès."""
        self.invalidate()
        left: list[str] = []
        for op in ops:
            if op.get("op") not in self.VERIFIED_OPS:
                continue
            try:
                left += [c.description for c in self.plan_op({**op, "force": True})]
            except Exception:  # noqa: BLE001 - la vérification ne doit pas masquer l'application
                continue
        if left:
            more = f" (+{len(left) - 4})" if len(left) > 4 else ""
            raise PluginError("L'équipement n'a pas appliqué la modification (commande refusée sans message reconnu) : "
                              + " ; ".join(left[:4]) + more)

    # --------------------------------------------------------- garde-fous
    @staticmethod
    def uplink_ports(trunks: set[str], neighbors: list[Neighbor]) -> set[str]:
        infra = {n.interface for n in neighbors if looks_infra(n)}
        return trunks | infra
