"""Mise à jour de RouterOS (méthodes firmware_* du plug-in MikroTik), via l'API.

Deux méthodes, enchaînées par netmanager_engine/firmware_routeros.py :
- directe : l'équipement interroge les serveurs MikroTik (canal stable, long-term…) et télécharge lui-même les
  paquets de la version la plus récente (/system/package/update check-for-updates puis download) ;
- manuelle : netManager sert en TFTP les fichiers .npk de sa bibliothèque, que l'équipement récupère avec
  /tool/fetch à la racine de ses fichiers.
Dans les deux cas, les paquets déposés sont installés au redémarrage suivant (proposé à la fin, jamais
automatique). Rétrogradation : /system/package/downgrade à la place du redémarrage. RouterBOOT (chargeur de
démarrage des RouterBOARD) : /system/routerboard/upgrade, actif après un redémarrage de plus.
"""
from __future__ import annotations

import re
from typing import Any, Callable

from netmanager_engine.sdk import PluginError

from .util import safe, to_int

CHANNELS = ("stable", "long-term", "testing", "development")
# RouterOS 6 : paquets du bundle « routeros-<arch> » (mis à jour avec lui) ; les autres sont des paquets à part
V6_BUNDLE = {"system", "ppp", "dhcp", "wireless", "security", "routing", "hotspot", "ipv6", "mpls",
             "advanced-tools", "wireless-cm2", "wireless-rep", "wireless-fp"}

NPK_RE = re.compile(r"^(?P<left>.+?)-(?P<ver>\d+\.\d+(?:\.\d+)?(?:(?:beta|rc)\d+)?)(?:-(?P<right>[a-z0-9_]+))?\.npk$",
                    re.I)
PERCENT_RE = re.compile(r"(\d{1,3})\s*%")


def arch_of(name: str | None) -> str | None:
    """Architecture des paquets : « x86_64 » (CHR, PC) → « x86 », sinon telle que lue (arm, arm64, mipsbe…)."""
    if not name:
        return None
    name = name.lower()
    return "x86" if name in ("x86_64", "x86", "i386") else name


def parse_npk(filename: str) -> dict[str, str] | None:
    """« routeros-7.16.2-arm64.npk » → paquet routeros, 7.16.2, arm64. Formats reconnus :
    RouterOS 7 « <paquet>-<version>-<arch>.npk » (x86 : sans arch), RouterOS 6 « routeros-<arch>-<version>.npk »
    et « <paquet>-<version>-<arch>.npk » pour les paquets à part."""
    m = NPK_RE.match(filename)
    if not m:
        return None
    left, right = m.group("left").lower(), (m.group("right") or "").lower()
    if right:
        package, arch = left, right
    elif left.startswith("routeros-"):
        package, arch = "routeros", left[len("routeros-"):]
    else:
        package, arch = left, "x86"
    return {"package": package, "release": m.group("ver").lower(), "family": arch_of(arch) or arch}


def release_of(version: str | None) -> str | None:
    """« 7.21.3 (stable) » → « 7.21.3 »."""
    return (version or "").split(" ")[0] or None


def extra_packages(packages: list[dict[str, Any]], major: int) -> list[str]:
    """Paquets installés en plus de routeros (wireless, wifi-qcom, container…) : à mettre à jour avec lui."""
    out = []
    for p in packages:
        name = str(p.get("name") or "")
        if not name or str(p.get("disabled")).lower() in ("true", "yes") or name.startswith("routeros"):
            continue
        if major < 7 and name in V6_BUNDLE:
            continue
        out.append(name)
    return sorted(set(out))


class RouterOsFirmware:
    """Méthodes firmware du plug-in MikroTik (mélangées à MikrotikPlugin)."""

    firmware_kind = "routeros"
    ros: Any
    conn: Any

    def mgmt_port(self) -> int:
        return int(self.conn.port or (8729 if self.conn.use_tls else 8728))

    def firmware_status(self) -> dict[str, Any]:
        res = (self.ros.print("/system/resource") or [{}])[0]
        upd = (safe(lambda: self.ros.print("/system/package/update"), [{}]) or [{}])[0]
        rb = (safe(lambda: self.ros.print("/system/routerboard"), [{}]) or [{}])[0]
        packages = [{"name": p.get("name"), "version": p.get("version"),
                     "disabled": str(p.get("disabled")).lower() in ("true", "yes")}
                    for p in self.ros.print("/system/package")]
        files, ids, ram_root = {}, {}, False
        for f in safe(lambda: self.ros.print("/file"), []):
            name, kind = str(f.get("name") or ""), str(f.get("type") or "")
            if kind == "disk" and name == "flash":
                ram_root = True  # flash de 16 Mo : seul flash/ est conservé, la racine est en mémoire vive
            elif kind not in ("disk", "directory"):
                files[name] = to_int(f.get("size")) or 0
                ids[name] = f.get(".id")
        version = str(res.get("version") or "")
        major = to_int(version.split(".")[0]) or 0
        routerboot = None
        if rb.get("current-firmware"):
            routerboot = {"current": rb.get("current-firmware"), "upgrade": rb.get("upgrade-firmware")}
        return {
            "version": version, "release": release_of(version), "major": major,
            "model": str(rb.get("model") or res.get("board-name") or ""),
            "family": arch_of(res.get("architecture-name")), "architecture": res.get("architecture-name"),
            "packages": packages, "extras": extra_packages(packages, major),
            "files": files, "file_ids": ids, "ram_root": ram_root,
            "free": to_int(res.get("free-hdd-space")), "total": to_int(res.get("total-hdd-space")),
            "free_memory": to_int(res.get("free-memory")),
            "channel": upd.get("channel"), "latest": upd.get("latest-version"), "update_status": upd.get("status"),
            "routerboot": routerboot,
        }

    def firmware_save(self, name: str = "netmanager-avant-maj") -> str:
        """Sauvegarde binaire sur l'équipement (la configuration RouterOS est enregistrée en continu)."""
        self.ros.call("/system/backup", "save", name=name)
        return f"{name}.backup"

    def firmware_check(self, channel: str | None = None, tick: Callable[[], None] | None = None) -> dict[str, Any]:
        """Dernière version publiée sur le canal (choisi, sinon celui de l'équipement). Changer de canal est une
        modification de l'équipement : seulement depuis une mise à jour."""
        if channel:
            if channel not in CHANNELS:
                raise PluginError(f"Canal inconnu : {channel}")
            current = (self.ros.print("/system/package/update") or [{}])[0].get("channel")
            if current != channel:
                self.ros.set("/system/package/update", None, channel=channel)
        rows = self.ros.stream("/system/package/update", "check-for-updates", tick=tick, timeout=120)
        last = rows[-1] if rows else {}
        status = str(last.get("status") or "")
        if not last.get("latest-version"):
            raise PluginError(f"Dernière version inconnue : {status or 'pas de réponse'} "
                              "(l'équipement doit pouvoir joindre upgrade.mikrotik.com)")
        return {"channel": last.get("channel"), "installed": last.get("installed-version"),
                "latest": last.get("latest-version"), "status": status}

    def firmware_download(self, on_status: Callable[[str, int | None], None] | None = None,
                          tick: Callable[[], None] | None = None, timeout: float = 3600) -> str:
        """Téléchargement par l'équipement des paquets de la dernière version (installés au redémarrage)."""
        last = ""

        def reply(row: dict[str, Any]) -> None:
            nonlocal last
            last = str(row.get("status") or last)
            m = PERCENT_RE.search(last)
            if on_status:
                on_status(last, int(m.group(1)) if m else None)

        self.ros.stream("/system/package/update", "download", on_reply=reply, tick=tick, timeout=timeout)
        if re.search(r"error|fail|not enough", last, re.I):
            raise PluginError(f"Téléchargement en échec : {last}")
        return last

    def firmware_fetch(self, server: str, name: str, timeout: float = 3600, tick: Callable[[], None] | None = None,
                       on_output: Callable[[str], None] | None = None) -> None:
        """Récupération d'un fichier servi en TFTP par netManager, à la racine des fichiers."""
        seen = set()

        def reply(row: dict[str, Any]) -> None:
            status = str(row.get("status") or "")
            if on_output and status and status not in seen:
                seen.add(status)
                on_output(f"fetch {name} : {status}\n")

        rows = self.ros.stream("/tool", "fetch", on_reply=reply, tick=tick, timeout=timeout,
                               mode="tftp", address=server, **{"src-path": name, "dst-path": name})
        status = str((rows[-1] if rows else {}).get("status") or "")
        if status and status != "finished":
            raise PluginError(f"Récupération de {name} : {status}")

    def firmware_delete(self, name: str) -> None:
        for f in self.ros.print("/file"):
            if f.get("name") == name:
                self.ros.remove("/file", f[".id"])
                return
        raise PluginError(f"Fichier {name} introuvable sur l'équipement")

    def firmware_reboot(self, downgrade: bool = False) -> None:
        """Redémarrage (installe les paquets déposés) ; `downgrade` : rétrogradation vers les paquets déposés.
        L'équipement coupe la session aussitôt : une réponse manquante n'est pas une erreur."""
        try:
            if downgrade:
                self.ros.call("/system/package", "downgrade")
            else:
                self.ros.call("/system", "reboot")
        except PluginError:
            raise
        except Exception as exc:  # noqa: BLE001 - connexion coupée par le redémarrage, sauf refus explicite
            if type(exc).__name__ in ("TrapError", "MultiTrapError"):
                raise PluginError(f"Redémarrage refusé : {exc}") from exc

    def routerboot_upgrade(self) -> None:
        """Nouveau RouterBOOT (celui livré avec la version en service), actif au redémarrage suivant."""
        self.ros.call("/system/routerboard", "upgrade")
