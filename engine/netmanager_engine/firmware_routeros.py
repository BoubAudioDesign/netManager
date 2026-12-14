"""Mise à jour de RouterOS (MikroTik), appelée par firmware.handle_firmware_upgrade.

Méthode directe (payload method=auto) : l'équipement consulte les serveurs MikroTik sur le canal choisi et
télécharge lui-même les paquets (jauge d'après son pourcentage). Méthode manuelle (method=manual) : netManager
sert en TFTP le paquet routeros choisi et les paquets complémentaires de même version (wireless, wifi-qcom…)
déposés dans sa bibliothèque. Dans les deux cas : copie de la configuration dans netManager et sauvegarde .backup
sur l'équipement avant tout ; installation au redémarrage proposé à la fin (tâche firmware_reboot).
"""
from __future__ import annotations

import os
import re
import time
from typing import Any

from .config import get_settings
from .db import jdump, utcnow
from .jobs import Context, JobError, store_export
from .sdk import PluginError, progress

MB = 1024 * 1024
RAM_MARGIN = 16 * MB   # racine en mémoire vive (flash de 16 Mo) : mémoire gardée libre
DISK_MARGIN = 2 * MB


def _mb(n: float | None) -> str:
    return f"{(n or 0) / MB:.1f} Mo"


def _key(v: str | None) -> tuple | None:
    """« 7.16.2 » → (7, 16, 2, 2, 0) ; beta < rc < version finale (« 7.17rc3 » → (7, 17, 0, 1, 3))."""
    m = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?(?:(beta|rc)(\d+))?", (v or "").strip(), re.I)
    if not m:
        return None
    stage = {"beta": 0, "rc": 1}.get((m.group(4) or "").lower(), 2)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0), stage, int(m.group(5) or 0))


def _vkey(v: str | None) -> tuple:
    k = _key(v)
    return k if k is not None else (0,)


def _set_latest(ctx: Context, device_id: int, check: dict[str, Any]) -> None:
    value = {"release": check.get("latest"), "channel": check.get("channel"), "at": utcnow().isoformat() + "Z"}
    ctx.db.run("UPDATE devices SET facts=JSON_SET(COALESCE(facts, JSON_OBJECT()), '$.firmware_latest', "
               "JSON_EXTRACT(%s, '$')) WHERE id=%s", (jdump(value), device_id))


def _check(plugin: Any, channel: str | None) -> dict[str, Any]:
    start = time.monotonic()
    tick = lambda: progress.gauge("Consultation des serveurs MikroTik", None, None,  # noqa: E731
                                  text=f"{int(time.monotonic() - start)} s")
    try:
        return plugin.firmware_check(channel, tick=tick)
    finally:
        progress.gauge(None)


def handle_check(ctx: Context, job: dict, payload: dict, device: dict, plugin: Any) -> dict:
    """Tâche firmware_check : dernière version publiée sur le canal de l'équipement (aucune modification)."""
    progress.step("Recherche de mise à jour auprès des serveurs MikroTik")
    chk = _check(plugin, None)
    _set_latest(ctx, device["id"], chk)
    newer = _vkey(chk["latest"]) > _vkey(chk["installed"])
    progress.info(f"Canal {chk['channel']} : {chk['latest']} publiée, {chk['installed']} en service")
    return {"message": f"{chk['latest']} disponible (canal {chk['channel']})" if newer
            else f"À jour : {chk['installed']} (canal {chk['channel']})",
            "latest": chk["latest"], "installed": chk["installed"], "channel": chk["channel"], "newer": newer}


def _backup(ctx: Context, job: dict, device: dict, plugin: Any, st: dict) -> None:
    progress.step("Sauvegarde de la configuration")
    try:
        exp = store_export(ctx, device, plugin.export_config(), job.get("user_id"))
        progress.info(f"Copie de la configuration conservée dans netManager (export n°{exp['export_id']})")
    except Exception as exc:  # noqa: BLE001 - la sauvegarde .backup ci-dessous reste faite
        progress.warn(f"Copie de la configuration dans netManager impossible : {exc}")
    name = f"netmanager-avant-{(st.get('release') or 'maj').replace('.', '_')}"
    if st.get("ram_root"):
        name = f"flash/{name}"  # la racine est en mémoire vive : perdue au redémarrage
    try:
        progress.info(f"Sauvegarde {plugin.firmware_save(name)} créée sur l'équipement")
    except PluginError as exc:
        progress.warn(f"Sauvegarde .backup sur l'équipement impossible : {exc}")


def _stray_packages(st: dict, keep: set[str]) -> list[str]:
    """Paquets .npk déjà à la racine (téléchargement précédent…) : installés au redémarrage s'ils restaient."""
    return [f for f in st["files"] if f.lower().endswith(".npk") and "/" not in f and f not in keep]


def _remove_stray(plugin: Any, st: dict, keep: set[str]) -> None:
    for f in _stray_packages(st, keep):
        plugin.firmware_delete(f)
        progress.info(f"{f} supprimé (paquet d'une précédente mise à jour, il aurait été installé au redémarrage)")


def upgrade(ctx: Context, job: dict, payload: dict, device: dict, plugin: Any) -> dict:
    from .firmware import _Output, _set_pending, _transfer  # noqa: PLC0415 - import circulaire évité

    method = payload.get("method") or ("manual" if payload.get("image_id") else "auto")
    progress.step("Contrôles préalables : version, paquets, place libre")
    st = plugin.firmware_status()
    progress.info(f"Version en service : {st['version'] or '?'} — {st['model']} ({st['architecture']})"
                  + (f" — paquets en plus de routeros : {', '.join(st['extras'])}" if st["extras"] else ""))
    installed = st.get("release")

    if method == "auto":
        return _upgrade_auto(ctx, job, payload, device, plugin, st)

    # --------------------------------------------------------------- manuelle : contrôles
    image = ctx.db.one("SELECT * FROM firmware_images WHERE id=%s", (payload.get("image_id"),))
    if not image:
        raise JobError("Paquet introuvable dans la bibliothèque (supprimé ?)")
    target, arch = image["release"], image["family"]
    if (image.get("package") or "routeros") != "routeros":
        raise JobError(f"{image['filename']} n'est pas le paquet principal routeros : choisir routeros-{target}…npk")
    if arch and st.get("family") and arch != st["family"]:
        raise JobError(f"Paquet pour l'architecture {arch}, l'équipement est en {st['family']} : mise à jour refusée")
    if target == installed:
        raise JobError(f"L'équipement est déjà en {target}")
    downgrade = _vkey(target) < _vkey(installed)
    if _vkey(target)[:1] == (7,) and st["major"] == 6 and _vkey(installed) < (6, 49):
        raise JobError(f"Passage en RouterOS 7 possible depuis la 6.49 au moins ({installed} en service) : "
                       "passer d'abord en 6.49 (canal long-term)")

    # paquets complémentaires : même version, même architecture
    files = [image]
    missing = []
    for extra in st["extras"]:
        row = ctx.db.one("SELECT * FROM firmware_images WHERE platform='mikrotik' AND package=%s AND `release`=%s "
                         "AND (family=%s OR family IS NULL) ORDER BY id DESC LIMIT 1", (extra, target, arch))
        if row:
            files.append(row)
        else:
            missing.append(f"{extra}-{target}-{arch}.npk")
    if missing:
        raise JobError("Paquets complémentaires absents de la bibliothèque (installés sur l'équipement, ils "
                       "seraient désactivés) : " + ", ".join(missing) + ". Les déposer (archive « Extra packages » "
                       "de mikrotik.com) ou utiliser la mise à jour directe.")
    paths = []
    for f in files:
        path = os.path.join(get_settings().firmware_dir, f["filename"])
        if not os.path.isfile(path) or os.path.getsize(path) != int(f["size"]):
            raise JobError(f"Fichier {f['filename']} absent ou incomplet sur le serveur ({path})")
        paths.append((f["filename"], path, int(f["size"])))
    progress.info("Paquets à transférer : " + ", ".join(f"{n} ({_mb(s)})" for n, _, s in paths)
                  + (" — rétrogradation" if downgrade else ""))

    _backup(ctx, job, device, plugin, st)

    # --------------------------------------------------------------- place libre
    keep = {n for n, _, _ in paths}
    _remove_stray(plugin, st, keep)
    st = plugin.firmware_status()
    need = sum(s for n, _, s in paths if st["files"].get(n) != s)
    if st["ram_root"]:
        free, margin, where = st.get("free_memory") or 0, RAM_MARGIN, "mémoire vive (racine des fichiers)"
    else:
        free, margin, where = st.get("free") or 0, DISK_MARGIN, "stockage"
    progress.info(f"{where.capitalize()} : {_mb(free)} libres, {_mb(need + margin)} nécessaires")
    if free < need + margin:
        raise JobError(f"Place insuffisante : {_mb(free)} libres en {where}, {_mb(need + margin)} nécessaires")

    # --------------------------------------------------------------- transferts
    for name, path, size in paths:
        if st["files"].get(name) == size:
            progress.step(f"Transfert inutile : {name} déjà présent, même taille")
            continue
        _transfer(ctx, device, plugin, path, name, size, what="l'équipement")
    st = plugin.firmware_status()
    for name, _, size in paths:
        if st["files"].get(name) != size:
            raise JobError(f"Fichier {name} incomplet sur l'équipement ({st['files'].get(name) or 0} octets au lieu de {size})")
    progress.info("Tailles vérifiées sur l'équipement")

    _set_pending(ctx, device["id"], {"release": target, "image": image["filename"], "previous": installed,
                                     "method": "manual", "downgrade": downgrade, "at": utcnow().isoformat() + "Z"})
    verb = "rétrogradation" if downgrade else "installation"
    return {"message": f"{target} prêt : redémarrer pour lancer l'{verb}", "reboot_ready": True,
            "release": target, "previous": installed, "downgrade": downgrade}


def _upgrade_auto(ctx: Context, job: dict, payload: dict, device: dict, plugin: Any, st: dict) -> dict:
    from .firmware import _set_pending  # noqa: PLC0415

    channel = payload.get("channel") or st.get("channel") or "stable"
    progress.step(f"Recherche de mise à jour (canal {channel})")
    chk = _check(plugin, channel)
    _set_latest(ctx, device["id"], chk)
    latest, installed = chk["latest"], chk["installed"]
    progress.info(f"Canal {chk['channel']} : {latest} publiée, {installed} en service ({chk['status']})")
    if _vkey(latest) <= _vkey(installed):
        return {"message": f"Déjà à jour : {installed} (canal {chk['channel']})", "up_to_date": True,
                "release": installed}

    _backup(ctx, job, device, plugin, st)
    _remove_stray(plugin, st, set())

    progress.step(f"Téléchargement de {latest} par l'équipement depuis les serveurs MikroTik")
    start = time.monotonic()
    state = {"pct": None, "status": "démarrage…"}

    def on_status(status: str, pct: int | None) -> None:
        if status != state["status"]:
            progress.detail(status)
        state.update(status=status, pct=pct if pct is not None else state["pct"])
        tick()

    def tick() -> None:
        el = int(time.monotonic() - start)
        if state["pct"] is None:
            progress.gauge("Téléchargement par l'équipement", None, None, text=f"{state['status']} · {el} s")
        else:
            progress.gauge("Téléchargement par l'équipement", state["pct"], 100, text=f"{state['pct']} % · {el} s")

    tick()
    try:
        status = plugin.firmware_download(on_status=on_status, tick=tick)
    finally:
        progress.gauge(None)
    progress.info(f"Téléchargement terminé en {int(time.monotonic() - start)} s : {status}")
    st = plugin.firmware_status()
    got = [f for f in st["files"] if f.lower().endswith(".npk") and latest in f]
    if got:  # RouterOS 6 : fichiers visibles ; RouterOS 7 garde les paquets téléchargés en interne
        progress.info("Paquets prêts : " + ", ".join(f"{f} ({_mb(st['files'][f])})" for f in got))
    elif not str(st.get("update_status") or "").lower().startswith("downloaded"):
        raise JobError(f"Téléchargement non confirmé par l'équipement (état : {st.get('update_status') or '?'})")
    _set_pending(ctx, device["id"], {"release": latest, "image": None, "previous": installed, "method": "auto",
                                     "channel": chk["channel"], "downgrade": False, "at": utcnow().isoformat() + "Z"})
    return {"message": f"{latest} téléchargée : redémarrer pour l'installer", "reboot_ready": True,
            "release": latest, "previous": installed}
