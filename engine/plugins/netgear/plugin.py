"""Netgear S350 (GS308T, GS310TP, GS324T…).

- Lecture : SNMP (rapide ; alimente aussi le sondage temps réel) — ports, VLAN, LLDP, table MAC, PoE.
- Écriture, export et enregistrement : ligne de commande SSH dès que l'identifiant a un utilisateur
  (compte d'administration du switch), la communauté SNMP étant alors dans « Communauté SNMP ». Sans compte
  SSH, repli sur l'écriture SNMP (Q-BRIDGE), plus lente et plus limitée sur ce firmware.

CLI constatée sur GS310TP 1.0.5.12 : invite « SW04# », `configure` / `end`, `interface g6`,
`switchport hybrid pvid N`, `switchport hybrid allowed vlan add|remove LISTE [tagged|untagged]`,
`power inline auto|never`, `shutdown`, `vlan N` + `name "…"`, `save`, pagination « --More-- » non désactivable.
"""
from __future__ import annotations

import re
import time
from dataclasses import replace
from typing import Any, Callable

from netmanager_engine.sdk import Change, ConnectionInfo, DeviceFacts, DeviceUnreachable, GuardrailError, PluginError
from netmanager_engine.sdk.snmp import PysnmpSession, SnmpSession, SnmpSwitchPlugin, SwitchModel

MODEL_RE = re.compile(r"\b((?:GS|GC|MS|XS|JGS)\d{3}[A-Z]*(?:v\d)?)\b")
PROMPT_RE = re.compile(r"(?:^|\n)[\w.\-]+(?:\([\w\-]+\))?# ?$")
ERROR_RE = re.compile(r"^(Unknown command|Bad parameter.*|Invalid.*|Incomplete.*|Error.*|.*[Ff]ail(ed|ure).*|%.*)$", re.M)
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\r|\x08")


def vid_list(vids: set[int] | list[int]) -> str:
    """{1,2,3,7} → « 1-3,7 » (syntaxe des listes de VLAN de la CLI)."""
    out, run = [], []
    for v in sorted(set(vids)):
        if run and v == run[-1] + 1:
            run.append(v)
            continue
        if run:
            out.append(f"{run[0]}-{run[-1]}" if len(run) > 1 else str(run[0]))
        run = [v]
    if run:
        out.append(f"{run[0]}-{run[-1]}" if len(run) > 1 else str(run[0]))
    return ",".join(out)


class NetgearCli:
    """Session SSH interactive (paramiko) : gère l'invite, la pagination et les erreurs de la CLI S350."""

    def __init__(self, conn: ConnectionInfo):
        self.conn = conn
        self.client: Any = None
        self.shell: Any = None

    def connect(self) -> None:
        if self.shell is not None:
            return
        import paramiko
        self.client = paramiko.SSHClient()
        self.client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            self.client.connect(self.conn.host, port=self.conn.port or 22, username=self.conn.username,
                                password=self.conn.password, timeout=10, look_for_keys=False, allow_agent=False)
        except Exception as exc:  # noqa: BLE001
            raise DeviceUnreachable(f"Connexion SSH impossible ({self.conn.host}) : {exc}") from exc
        self.shell = self.client.invoke_shell(width=250, height=1000)
        self._read_until_prompt(10)

    def close(self) -> None:
        if self.client is not None:
            try:
                self.client.close()
            except Exception:  # noqa: BLE001
                pass
        self.client = self.shell = None

    def _read_until_prompt(self, timeout: float) -> str:
        out, deadline = "", time.time() + timeout
        while time.time() < deadline:
            time.sleep(0.2)
            while self.shell.recv_ready():
                out += self.shell.recv(65535).decode(errors="replace")
            if out.rstrip(" ").endswith("--More--") or out[-40:].find("--More--") >= 0:
                out = out[:out.rfind("--More--")]
                self.shell.send(" ")
                deadline = time.time() + timeout
                continue
            clean = ANSI_RE.sub("", out)
            if PROMPT_RE.search(clean):
                return clean
            if re.search(r"\((y/n|Y/N)\)\s*$|\[(y/n|Y/N)\]\s*$", clean):
                self.shell.send("y\n")  # confirmation (ex. enregistrement)
        raise PluginError(f"Pas de réponse de la CLI Netgear ({self.conn.host}) dans les {timeout:.0f} s")

    def run(self, command: str, timeout: float = 60) -> str:
        """Commande d'affichage : sortie sans l'écho de la commande ni l'invite finale."""
        self.connect()
        self.shell.send(command + "\n")
        out = self._read_until_prompt(timeout)
        lines = out.split("\n")
        if lines and command.strip() and lines[0].strip().endswith(command.strip()):
            lines = lines[1:]
        if lines and PROMPT_RE.search("\n" + lines[-1]):
            lines = lines[:-1]
        return "\n".join(lines).strip("\n")

    def configure(self, commands: list[str]) -> None:
        """Mode configuration ; s'arrête à la première commande refusée (erreur levée, puis `end`)."""
        self.connect()
        try:
            for cmd in ["configure", *commands]:
                out = self.run(cmd, timeout=20)
                if m := ERROR_RE.search(out):
                    raise PluginError(f"Commande refusée par le switch : « {cmd} » → {m.group(0).strip()}")
        finally:
            self.run("end", timeout=10)

    def save(self) -> str:
        out = self.run("save", timeout=60)
        if m := ERROR_RE.search(out):
            raise PluginError(f"Enregistrement refusé par le switch : {m.group(0).strip()}")
        return out


class NetgearS350Plugin(SnmpSwitchPlugin):
    name = "netgear"
    vendor = "Netgear"
    writable = True
    # écriture SNMP (repli sans compte SSH), constaté sur GS310TP 1.0.5.12 : écritures appliquées en différé
    # (~1 s), une variable par requête ; réécrire la liste des membres d'un VLAN repasse ses ports en taggé ;
    # le PVID écrit n'est appliqué qu'une fois le port non taggé dans ce VLAN
    sequential_sets = True
    egress_resets_untagged = True
    pvid_deferred = True

    def __init__(self, conn: ConnectionInfo, options: dict[str, Any] | None = None,
                 session: SnmpSession | None = None, cli: NetgearCli | None = None):
        # avec un compte SSH, la communauté SNMP vient de « Communauté SNMP » (options.community) ;
        # sans compte SSH (identifiant SNMP seul), elle est dans le mot de passe, comme avant
        snmp_conn = conn
        if conn.username or conn.options.get("community"):
            snmp_conn = replace(conn, username="", password=conn.options.get("community") or "", port=161)
        super().__init__(conn, options, session=session or PysnmpSession(snmp_conn))
        self.cli: NetgearCli | None = cli or (NetgearCli(conn) if conn.username else None)

    def close(self) -> None:
        super().close()
        if self.cli is not None:
            self.cli.close()

    # ------------------------------------------------------------ lecture
    def facts(self) -> DeviceFacts:
        f = super().facts()
        descr = f.extra.get("sys_descr", "")
        if m := MODEL_RE.search(f"{f.model} {descr}"):
            f.model = m.group(1)
        if not f.os_version and (v := re.search(r"(\d+\.\d+\.\d+\.\d+)", descr)):
            f.os_version = v.group(1)
        f.extra["cli"] = self.cli is not None
        f.extra["config_save"] = self.cli is not None
        return f

    def model(self) -> SwitchModel:
        """Les S350 exposent ifName « g1 »… ; sinon on nomme « Port N » d'après ifDescr."""
        m = super().model()
        for ifx, name in list(m.if_name.items()):
            if p := re.search(r"Port:?\s*(\d+)", name or "", re.IGNORECASE):
                m.if_name[ifx] = f"g{p.group(1)}"
        return m

    def export_config(self) -> dict[str, Any]:
        if self.cli is None:
            return super().export_config()  # instantané JSON (SNMP)
        out = self.cli.run("show running-config", timeout=90)
        if "SYSTEM CONFIG FILE" not in out and ERROR_RE.search(out):
            raise PluginError(f"Export refusé par le switch : {ERROR_RE.search(out).group(0)}")
        # ligne « System Up Time » retirée : sinon chaque export différerait du précédent
        out = re.sub(r"^! System Up Time:.*\n", "", out, flags=re.M)
        return {"format": "text", "extension": "cfg", "content": out.strip("\n") + "\n"}

    # ------------------------------------------------------------ écriture
    def handlers(self) -> dict[str, Callable[[dict[str, Any]], list[Change]]]:
        if self.cli is None:
            return super().handlers()
        return {
            "port.set_admin": self.cli_set_admin,
            "port.set_description": self.cli_set_description,
            "port.set_access": self.cli_set_access,
            "port.set_trunk": self.cli_set_trunk,
            "vlan.propagate": self.cli_vlan_propagate,
            "vlan.ensure": self.cli_vlan_propagate,
            "poe.set": self.cli_poe_set,
            "poe.cycle": self.cli_poe_cycle,
            "config.save": lambda op: [Change("Enregistrement de la configuration courante (démarrage)", "", "save",
                                              {"command": "save"})],
        }

    def plan_op(self, op: dict[str, Any]) -> list[Change]:
        if self.cli is not None and op.get("op") in self.handlers():
            return self.handlers()[op["op"]](op)
        return super().plan_op(op)

    def execute(self, change: Change) -> None:
        if change.action == "cli":
            self.cli.configure(change.params["commands"])
            self.invalidate()
            time.sleep(1.5)  # l'état SNMP (relu pour l'opération suivante) suit la CLI avec un léger retard
        elif change.action == "save":
            self.cli.save()
        else:
            super().execute(change)

    def revert(self, change: Change) -> None:
        if change.action == "cli" and change.before:
            self.cli.configure(change.before["commands"])
            self.invalidate()
        elif change.action != "save":
            super().revert(change)

    def commit(self, changes: list[Change]) -> None:
        # configuration modifiée en CLI : enregistrée (sauf si l'opération était déjà un enregistrement)
        if (self.cli is not None and self.options.get("save", True) and any(c.action == "cli" for c in changes)
                and not any(c.action == "save" for c in changes)):
            self.cli.save()

    # -- helpers
    @staticmethod
    def _cli_port(bp: int) -> str:
        if bp >= 1000:
            raise PluginError("Agrégats de liens (LAG) : configuration non prise en charge")
        return f"g{bp}"

    @staticmethod
    def _members(m: SwitchModel, bp: int) -> dict[int, str]:
        """{vid: "u" | "t"} : appartenance actuelle du port aux VLAN."""
        return {vid: ("u" if bp in row.untagged else "t") for vid, row in m.vlans.items() if bp in row.egress}

    @staticmethod
    def _membership_cmds(members: dict[int, str], pvid: int, drop: set[int]) -> list[str]:
        """Commandes d'interface rétablissant une appartenance (ajouts, PVID, retraits)."""
        cmds = []
        untagged = {v for v, t in members.items() if t == "u"}
        tagged = {v for v, t in members.items() if t == "t"}
        if untagged:
            cmds.append(f"switchport hybrid allowed vlan add {vid_list(untagged)} untagged")
        if tagged:
            cmds.append(f"switchport hybrid allowed vlan add {vid_list(tagged)} tagged")
        cmds.append(f"switchport hybrid pvid {pvid}")
        if drop:
            cmds.append(f"switchport hybrid allowed vlan remove {vid_list(drop)}")
        return cmds

    def _ensure_vlans(self, m: SwitchModel, vids: set[int], names: dict[int, str] | None = None) -> tuple[list[Change], set[int]]:
        changes, created = [], set()
        for vid in sorted(vids - set(m.vlans)):
            name = (names or {}).get(vid) or f"VLAN{vid}"
            changes.append(Change(f"Création du VLAN {vid} « {name} »", "", "cli",
                                  {"commands": [f"vlan {vid}", f'name "{name[:32]}"', "exit"]},
                                  before={"commands": [f"no vlan {vid}"]}))
            created.add(vid)
        return changes, created

    def _guard(self, name: str, force: bool | None, m: SwitchModel) -> None:
        if not force and name in self.uplinks(m):
            raise GuardrailError(f"Le port {name} est un port montant / trunk : confirmation renforcée requise")

    def _port_change(self, name: str, bp: int, description: str, cmds: list[str], rollback: list[str]) -> Change:
        port = self._cli_port(bp)
        return Change(description, "", "cli", {"commands": [f"interface {port}", *cmds, "exit"]},
                      before={"commands": [f"interface {port}", *rollback, "exit"]})

    # -- opérations
    def cli_set_description(self, op: dict[str, Any]) -> list[Change]:
        """Nom (description) du port sur l'équipement ; vide : supprimé."""
        name, want = str(op["interface"]), str(op.get("description") or "").strip()[:64]
        bp = self.model().bp_of(name)
        _ifx, old = self._alias(name)
        if old == want:
            return []
        cmd = lambda d: f'description "{d}"' if d else "no description"  # noqa: E731
        return [self._port_change(name, bp, f"Port {name} : nom « {want or '—'} »", [cmd(want)], [cmd(old)])]

    def cli_set_admin(self, op: dict[str, Any]) -> list[Change]:
        m = self.model()
        name, enabled = str(op["interface"]), bool(op["enabled"])
        bp = m.bp_of(name)
        if not enabled:
            self._guard(name, op.get("force"), m)
        ifx = m.bp_to_if.get(bp, bp)
        admin = {int(k): v for k, v in self.w("ifAdminStatus").items() if k.isdigit()}
        if (admin.get(ifx, 1) == 1) == enabled:
            return []
        on, off = ["no shutdown"], ["shutdown"]
        return [self._port_change(name, bp, f"{'Activation' if enabled else 'Désactivation'} du port {name}",
                                  on if enabled else off, off if enabled else on)]

    def cli_set_access(self, op: dict[str, Any]) -> list[Change]:
        m = self.model()
        name, vid = str(op["interface"]), int(op["vlan"])
        bp = m.bp_of(name)
        self._guard(name, op.get("force"), m)
        members, pvid = self._members(m, bp), m.pvid.get(bp, 1)
        if members == {vid: "u"} and pvid == vid:
            return []
        pre, _created = self._ensure_vlans(m, {vid})
        cmds = [f"switchport hybrid allowed vlan add {vid} untagged", f"switchport hybrid pvid {vid}"]
        if others := set(members) - {vid}:
            cmds.append(f"switchport hybrid allowed vlan remove {vid_list(others)}")
        rollback = self._membership_cmds(members, pvid, {vid} - set(members))
        return pre + [self._port_change(name, bp, f"Port {name} : accès VLAN {vid}", cmds, rollback)]

    def cli_set_trunk(self, op: dict[str, Any]) -> list[Change]:
        m = self.model()
        name = str(op["interface"])
        bp = m.bp_of(name)
        self._guard(name, op.get("force"), m)
        members, pvid = self._members(m, bp), m.pvid.get(bp, 1)
        native = int(op["native"]) if op.get("native") else pvid
        tagged = {int(v) for v in op.get("vlans", [])} - {native}
        wanted = {v: "t" for v in tagged} | {native: "u"}
        if members == wanted and pvid == native:
            return []
        pre, _created = self._ensure_vlans(m, set(wanted))
        cmds = self._membership_cmds(wanted, native, set(members) - set(wanted))
        rollback = self._membership_cmds(members, pvid, set(wanted) - set(members))
        label = vid_list(tagged) or "—"
        return pre + [self._port_change(name, bp, f"Port {name} : trunk VLAN {label} (natif {native})", cmds, rollback)]

    def cli_vlan_propagate(self, op: dict[str, Any]) -> list[Change]:
        m = self.model()
        names, vids = {}, set()
        for item in op.get("vlans", []):
            vid = int(item["vid"] if isinstance(item, dict) else item)
            vids.add(vid)
            if isinstance(item, dict) and item.get("name"):
                names[vid] = item["name"]
        changes, _created = self._ensure_vlans(m, vids, names)
        if op.get("rename"):
            for v in sorted(vids & set(m.vlans)):
                want, old = (names.get(v) or "")[:32], m.vlans[v].name
                if want and (old or "") != want:
                    changes.append(Change(f"VLAN {v} : nom « {want} »", "", "cli",
                                          {"commands": [f"vlan {v}", f'name "{want}"', "exit"]},
                                          before={"commands": [f"vlan {v}", f'name "{old or f"VLAN{v}"}"', "exit"]}))
        bps = {m.bp_of(str(p)) for p in op["ports"]} if op.get("ports") is not None else m.trunk_ports()
        for bp in sorted(bps):
            missing = {v for v in vids if bp not in (m.vlans[v].egress if v in m.vlans else set())}
            if missing and bp < 1000:
                pname = m.port_name(bp)
                changes.append(self._port_change(pname, bp, f"{pname} : VLAN {vid_list(missing)} autorisés (taggés)",
                                                 [f"switchport hybrid allowed vlan add {vid_list(missing)} tagged"],
                                                 [f"switchport hybrid allowed vlan remove {vid_list(missing)}"]))
        return changes

    def _poe_admin(self, name: str) -> bool:
        _m, entry = self._poe_entry(name)
        return bool(entry["admin"])

    def cli_poe_set(self, op: dict[str, Any]) -> list[Change]:
        name, mode = str(op["interface"]), op.get("mode")
        if not mode:
            return []
        if mode not in ("auto-on", "forced-on", "off"):
            raise PluginError(f"Mode PoE invalide : {mode}")
        want = mode != "off"
        if self._poe_admin(name) == want:
            return []
        bp = self.model().bp_of(name)
        on, off = ["power inline auto"], ["power inline never"]
        return [self._port_change(name, bp, f"PoE port {name} : {'activé' if want else 'désactivé'}",
                                  on if want else off, off if want else on)]

    def cli_poe_cycle(self, op: dict[str, Any]) -> list[Change]:
        name = str(op["interface"])
        self._poe_entry(name)  # vérifie que le port est PoE
        bp = self.model().bp_of(name)
        return [
            self._port_change(name, bp, f"Coupure PoE port {name}", ["power inline never"], ["power inline auto"]),
            Change("Attente", "", "wait", {"seconds": int(op.get("duration", 5))}),
            self._port_change(name, bp, f"Rétablissement PoE port {name}", ["power inline auto"], ["power inline never"]),
        ]
