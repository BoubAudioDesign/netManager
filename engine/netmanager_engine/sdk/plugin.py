"""Contrat des plug-ins d'équipement.

Un plug-in transforme des *opérations* unifiées (dict ``{"op": "port.set_access", ...}``)
en *changements* concrets (:class:`Change`) propres à l'équipement. Le même code sert à la
prévisualisation (``dry_run``) et à l'application, avec retour arrière automatique en cas
d'échec.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from . import progress
from .models import DeviceFacts, DeviceState

SDK_API_VERSION = 1

SECRET_KEYS = ("passphrase", "password", "secret")


class Capability:
    PORTS = "ports"
    VLANS = "vlans"
    TRUNK = "trunk"
    POE = "poe"
    MAC_VLAN = "mac_vlan"
    WIFI = "wifi"
    IP = "ip"
    DHCP = "dhcp"
    DNS = "dns"
    FIREWALL = "firewall"
    QOS = "qos"
    BACKUP = "backup"
    DISCOVERY = "discovery"
    LOG = "log"  # journal de l'équipement lisible en temps réel (DevicePlugin.read_log)


class PluginError(Exception):
    """Erreur fonctionnelle remontée à l'utilisateur."""


class DeviceUnreachable(PluginError):
    """Connexion impossible à l'équipement."""


class GuardrailError(PluginError):
    """Opération bloquée par un garde-fou (port montant, management...)."""


class UnsupportedOperation(PluginError):
    pass


@dataclass
class ConnectionInfo:
    host: str
    username: str = ""
    password: str = ""
    port: int | None = None
    use_tls: bool = True
    timeout: float = 10.0
    options: dict[str, Any] = field(default_factory=dict)


def _fmt(key: str, value: Any) -> str:
    if any(s in key for s in SECRET_KEYS):
        return "••••••"
    if isinstance(value, bool):
        return "yes" if value else "no"
    text = str(value)
    return f'"{text}"' if (" " in text or text == "") else text


@dataclass
class Change:
    description: str
    path: str
    action: str  # add | set | remove | call | wait
    params: dict[str, Any] = field(default_factory=dict)
    target_id: str | None = None
    before: dict[str, Any] | None = None
    command: str | None = None
    result_id: str | None = None

    def command_text(self) -> str:
        """Texte affiché dans la prévisualisation et le journal (secrets masqués)."""
        text = self._raw_text()
        for secret in self.params.get("mask", []) or []:
            if secret:
                text = text.replace(str(secret), "••••••")
        return text

    def _raw_text(self) -> str:
        args = " ".join(f"{k}={_fmt(k, v)}" for k, v in self.params.items() if k != "mask")
        if self.action == "wait":
            return f"(attente {self.params.get('seconds', 1)} s)"
        if self.action == "cli":
            return "\n".join(self.params.get("commands", []))
        if self.action == "save":
            return str(self.params.get("command") or "(enregistrement de la configuration)")
        if self.action == "snmp":
            return "\n".join(self.params.get("display") or
                             [f"SET {oid} = {value}" for oid, _t, value in self.params.get("set", [])])
        if self.action == "call":
            return f"{self.path}/{self.command} {args}".strip()
        target = f" numbers={self.target_id}" if self.target_id else ""
        if self.action == "set" and self.target_id and self.path.startswith("/ip/firewall/"):
            # valeur vide : propriété effacée (`unset`, voir le plug-in MikroTik), affichée comme telle
            cleared = [k for k, v in self.params.items() if v == "" and k not in ("mask", "comment", "log-prefix")]
            if cleared:
                kept = " ".join(f"{k}={_fmt(k, v)}" for k, v in self.params.items() if k != "mask" and k not in cleared)
                lines = [f"{self.path}/set{target} {kept}".strip()] if kept else []
                lines += [f"{self.path}/unset{target} value-name={k}" for k in cleared]
                return "\n".join(lines)
        return f"{self.path}/{self.action}{target} {args}".strip()

    def to_dict(self) -> dict[str, Any]:
        return {
            "description": self.description,
            "command": self.command_text(),
            "action": self.action,
            "path": self.path,
        }


@dataclass
class ApplyResult:
    changes: list[Change]
    applied: bool
    rolled_back: bool = False
    error: str | None = None
    timings: dict[str, float] | None = None  # durée des étapes (s) : planification, envoi, vérification…
    guardrail: bool = False  # erreur due à un garde-fou (port montant…) : l'interface propose la confirmation renforcée

    def to_dict(self) -> dict[str, Any]:
        out = {
            "changes": [c.to_dict() for c in self.changes],
            "applied": self.applied,
            "rolled_back": self.rolled_back,
            "error": self.error,
        }
        if self.guardrail:
            out["guardrail"] = True
        if self.timings:
            out["timings"] = {k: round(v, 1) for k, v in self.timings.items()}
        return out


def report_change(change: Change) -> None:
    """Suivi d'avancement : le changement (synthèse) et sa commande (détail)."""
    progress.info(change.description)
    progress.detail(change.command_text())


class DevicePlugin(ABC):
    """Classe de base de tous les plug-ins."""

    name: str = "base"
    capabilities: frozenset[str] = frozenset()

    def __init__(self, conn: ConnectionInfo, options: dict[str, Any] | None = None):
        self.conn = conn
        self.options = options or {}

    # -- cycle de vie -------------------------------------------------
    def __enter__(self) -> "DevicePlugin":
        self.connect()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    @abstractmethod
    def connect(self) -> None: ...

    @abstractmethod
    def close(self) -> None: ...

    # -- lecture ------------------------------------------------------
    @abstractmethod
    def facts(self) -> DeviceFacts: ...

    @abstractmethod
    def collect(self) -> DeviceState: ...

    def firewall_state(self) -> dict[str, Any]:
        """Règles de pare-feu en place : {"rules": [{position, chain, action, comment, origin, key, summary…}], …}.
        origin : netmanager | defconf | hotspot | dynamic | manual. Opérations associées : firewall.sync, firewall.order."""
        raise UnsupportedOperation(f"Gestion du pare-feu non prise en charge par {self.name}")

    def export_config(self) -> dict[str, Any]:
        """Configuration complète de l'équipement : {"format": "text" | "json", "extension": "cfg"…, "content": str}."""
        raise UnsupportedOperation(f"Export de configuration non pris en charge par {self.name}")

    def read_log(self, cursor: str | None = None, limit: int = 200) -> dict[str, Any]:
        """Journal de l'équipement (capacité ``log``), lu en boucle par la fenêtre « Journal en direct ».

        Sans curseur : les ``limit`` dernières entrées. Avec curseur : seulement les entrées plus récentes.
        Retour : {"entries": [{"id", "time", "level": info|warn|error|debug, "topics", "message"}],
        "cursor": str | None} (curseur à renvoyer à l'appel suivant)."""
        raise UnsupportedOperation(f"Journal en temps réel non pris en charge par {self.name}")

    # -- écriture -----------------------------------------------------
    def plan_op(self, op: dict[str, Any]) -> list[Change]:
        raise UnsupportedOperation(f"Opération non supportée : {op.get('op')}")

    def plan(self, ops: list[dict[str, Any]]) -> list[Change]:
        changes: list[Change] = []
        for op in ops:
            changes.extend(self.plan_op(op))
        return changes

    def execute(self, change: Change) -> None:
        raise NotImplementedError

    def revert(self, change: Change) -> None:
        raise NotImplementedError

    def commit(self, changes: list[Change]) -> None:
        """Appelé après une application réussie (ex. sauvegarde de la configuration)."""

    def apply(self, ops: list[dict[str, Any]], dry_run: bool = False) -> ApplyResult:
        """Prévisualise (dry_run) ou applique les opérations.

        En application, chaque opération est replanifiée sur l'état courant puis
        exécutée ; à la première erreur, les changements déjà faits sont annulés.
        """
        if dry_run:
            progress.step(f"Prévisualisation : calcul des changements ({len(ops)} opération(s))")
            changes = self.plan(ops)
            progress.info(f"{len(changes)} changement(s) prévu(s)")
            return ApplyResult(changes=changes, applied=False)

        progress.step(f"Application de {len(ops)} opération(s)")
        done: list[Change] = []
        planned: list[Change] = []
        try:
            for op in ops:
                for change in self.plan_op(op):
                    planned.append(change)
                    report_change(change)
                    self.execute(change)
                    done.append(change)
            if done:
                self.commit(done)
        except Exception as exc:  # noqa: BLE001 - on veut tout attraper pour annuler
            progress.error(f"Erreur : {exc}")
            rolled_back = self._rollback(done) if done else False
            return ApplyResult(changes=planned, applied=False, rolled_back=rolled_back, error=str(exc),
                               guardrail=isinstance(exc, GuardrailError))
        progress.info(f"{len(done)} changement(s) appliqué(s)")
        return ApplyResult(changes=planned, applied=True)

    def _rollback(self, done: list[Change]) -> bool:
        progress.warn(f"Annulation de {len(done)} changement(s) déjà appliqué(s)")
        ok = True
        for change in reversed(done):
            try:
                self.revert(change)
            except Exception:  # noqa: BLE001
                ok = False
        return ok
