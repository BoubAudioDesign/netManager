"""Mises à jour de firmware (tâches firmware_upgrade et firmware_reboot), exécutées dans la file dédiée du
worker. Le plug-in fournit les commandes de l'équipement (firmware_status / save / fetch / install / delete /
reboot, voir le plug-in comware) ; ce module enchaîne les étapes, sert l'image en TFTP et suit l'avancement.

Mise à jour : contrôles → sauvegarde (save force + copie de la configuration dans netManager) → place libre
→ transfert TFTP (jauge) → installation (image de démarrage principale) → vérification. Le redémarrage n'est
jamais automatique : il est proposé à la fin, puis lancé par l'opérateur (tâche firmware_reboot), qui suit
l'arrêt, le retour du switch et contrôle la version en service.
"""
from __future__ import annotations

import os
import re
import socket
import time
from typing import Any

from .config import get_settings
from .db import jdump, jload, utcnow
from .jobs import Context, JobError, _require, open_plugin, store_export
from .sdk import PluginError, progress
from .tftp import SERVER, local_address_for

MB = 1024 * 1024
MARGIN = 8 * MB  # place gardée libre en plus de l'image et de ses fichiers décompressés


def _mb(n: float | None) -> str:
    return f"{(n or 0) / MB:.1f} Mo"


def _image(ctx: Context, payload: dict) -> tuple[dict, str]:
    image = ctx.db.one("SELECT * FROM firmware_images WHERE id=%s", (payload.get("image_id"),))
    if not image:
        raise JobError("Image de firmware introuvable (supprimée ?)")
    path = os.path.join(get_settings().firmware_dir, image["filename"])
    if not os.path.isfile(path):
        raise JobError(f"Fichier {image['filename']} absent du serveur ({path})")
    if os.path.getsize(path) != int(image["size"]):
        raise JobError(f"Fichier {image['filename']} incomplet ou modifié sur le serveur (taille différente)")
    return image, path


def _set_pending(ctx: Context, device_id: int, value: dict | None) -> None:
    ctx.db.run("UPDATE devices SET facts=JSON_SET(COALESCE(facts, JSON_OBJECT()), '$.firmware_pending', "
               "JSON_EXTRACT(%s, '$')) WHERE id=%s", (jdump(value), device_id))


def _flash_name(files: dict[str, int], name: str) -> str | None:
    """Nom du fichier sur la flash (casse comprise) correspondant à `name`."""
    return next((f for f in files if f.lower() == name.lower()), None)


def _old_images(status: dict, keep: str) -> list[tuple[str, int]]:
    """Images (.bin / .ipe) de la flash qui ne servent à aucun démarrage : supprimables, les plus grosses d'abord."""
    used = {f.lower() for kind in ("current", "main", "backup") for f in status["boot"].get(kind, [])}
    used.add(keep.lower())
    return sorted(((f, s) for f, s in status["files"].items()
                   if f.lower().endswith((".bin", ".ipe")) and f.lower() not in used), key=lambda x: -x[1])


def _to_delete(old: list[tuple[str, int]], missing: int) -> list[tuple[str, int]]:
    """Le moins de suppressions possible : le plus petit fichier qui suffit à lui seul, sinon les plus gros."""
    single = [x for x in sorted(old, key=lambda x: x[1]) if x[1] >= missing]
    if single:
        return single[:1]
    out, freed = [], 0
    for f, s in old:  # déjà triés du plus gros au plus petit
        if freed >= missing:
            break
        out.append((f, s))
        freed += s
    return out


class _Output:
    """Sortie d'une commande longue de l'équipement → lignes de détail dans la fenêtre de suivi."""

    def __init__(self) -> None:
        self.buf = ""

    def __call__(self, chunk: str) -> None:
        self.buf += chunk.replace("\r\n", "\n")
        *lines, self.buf = self.buf.split("\n")
        for line in lines:
            # barre de progression réécrite sur place : dernier état ; retrait gardé (« ^ » sous le mot refusé)
            line = line.rsplit("\r", 1)[-1].rstrip()
            if line.strip() and not line.strip().startswith(("% Total", "Dload")):
                progress.detail(line[:300])


def handle_firmware_check(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    """Recherche d'une nouvelle version publiée (RouterOS : serveurs MikroTik), sans rien modifier."""
    device = _require(device)
    with open_plugin(ctx, device) as plugin:
        if getattr(plugin, "firmware_kind", None) != "routeros":
            raise JobError(f"Recherche de mise à jour non prise en charge par le plug-in {device.get('plugin')}")
        from . import firmware_routeros  # noqa: PLC0415
        return firmware_routeros.handle_check(ctx, job, payload, device, plugin)


def handle_firmware_upgrade(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    device = _require(device)
    with open_plugin(ctx, device) as plugin:
        if not hasattr(plugin, "firmware_status"):
            raise JobError(f"Mise à jour du firmware non prise en charge par le plug-in {device.get('plugin')}")
        if getattr(plugin, "firmware_kind", None) == "routeros":
            from . import firmware_routeros  # noqa: PLC0415
            return firmware_routeros.upgrade(ctx, job, payload, device, plugin)
        return _comware_upgrade(ctx, job, payload, device, plugin)


def _comware_upgrade(ctx: Context, job: dict, payload: dict, device: dict, plugin: Any) -> dict:
    image, path = _image(ctx, payload)
    name, size, target = image["filename"], int(image["size"]), image["release"]

    # 1. contrôles
    progress.step("Contrôles préalables : version, images de démarrage, flash")
    st = plugin.firmware_status()
    progress.info(f"Version en service : {st['version'] or '?'} — image choisie : {name} ({target or '?'})")
    if image.get("family") and st.get("family") and image["family"].upper() != st["family"].upper() \
            and not payload.get("ignore_family"):
        raise JobError(f"Image prévue pour la famille {image['family']}, le switch est un {st['family']} "
                       f"({st['model']}) : mise à jour refusée")
    if target and st.get("release") == target:
        raise JobError(f"Le switch est déjà en {target}")
    if target and any(target.lower() in f.lower() for f in st["boot"]["main"]):
        # déjà installée lors d'une précédente mise à jour : il ne manque que le redémarrage
        progress.info(f"{target} est déjà l'image de démarrage principale : il ne reste qu'à redémarrer")
        _set_pending(ctx, device["id"], {"release": target, "image": name, "previous": st.get("release"),
                                         "at": utcnow().isoformat() + "Z"})
        return {"message": f"{target} déjà installée : redémarrage nécessaire pour l'activer",
                "reboot_ready": True, "release": target, "previous": st.get("release")}

    # 2. sauvegarde
    progress.step("Sauvegarde de la configuration (save force)")
    plugin.firmware_save()
    try:
        exp = store_export(ctx, device, plugin.export_config(), job.get("user_id"))
        progress.info(f"Copie de la configuration conservée dans netManager (export n°{exp['export_id']})")
    except Exception as exc:  # noqa: BLE001 - la sauvegarde sur le switch est faite ; la copie est un plus
        progress.warn(f"Copie de la configuration dans netManager impossible : {exc}")

    # 3. place libre
    on_flash = _flash_name(st["files"], name)
    present = on_flash is not None and st["files"][on_flash] == size
    need = (0 if present else size) + int(size * 1.1) + MARGIN
    free = st.get("free") or 0
    progress.info(f"Flash : {_mb(free)} libres, {_mb(need)} nécessaires"
                  + (" (image déjà présente)" if present else ""))
    if free < need:
        old = _old_images(st, on_flash or name)
        if not payload.get("cleanup"):
            names = ", ".join(f"{f} ({_mb(s)})" for f, s in old) or "aucune"
            raise JobError(f"Place insuffisante sur la flash ({_mb(free)} libres, {_mb(need)} nécessaires). "
                           f"Anciennes images supprimables : {names}. Cocher « Libérer de la place » pour les supprimer.")
        progress.step("Libération de place : suppression des anciennes images inutilisées")
        for f, s in _to_delete(old, need - free):
            plugin.firmware_delete(f)
            free += s
            progress.info(f"{f} supprimé ({_mb(s)})")
        st = plugin.firmware_status()
        if (st.get("free") or 0) < need:
            raise JobError(f"Toujours pas assez de place ({_mb(st.get('free'))} libres, {_mb(need)} nécessaires)")

    # 4. transfert
    if present:
        progress.step(f"Transfert inutile : {on_flash} déjà sur la flash, même taille")
    else:
        _transfer(ctx, device, plugin, path, name, size)
        st = plugin.firmware_status()
        got = st["files"].get(_flash_name(st["files"], name) or name)
        if got != size:
            raise JobError(f"Fichier incomplet sur la flash ({got or 0} octets au lieu de {size})")
        progress.info("Taille vérifiée sur la flash")

    # 5. installation
    progress.step("Installation : vérification et décompression de l'image, images de démarrage (plusieurs minutes)")
    start = time.monotonic()
    tick = lambda: progress.gauge("Installation de l'image", None, None,  # noqa: E731
                                  text=f"{int(time.monotonic() - start)} s écoulées")
    tick()
    plugin.firmware_install(_flash_name(st["files"], name) or name, timeout=2400, tick=tick, on_output=_Output())
    progress.gauge(None)

    # 6. vérification
    progress.step("Vérification des images de démarrage")
    st = plugin.firmware_status()
    main = st["boot"]["main"]
    progress.info("Images de démarrage principales : " + ", ".join(main))
    if target and not any(target.lower() in f.lower() for f in main):
        raise JobError(f"{target} n'est pas l'image de démarrage principale après l'installation : "
                       + ", ".join(main))
    if payload.get("delete_ipe"):
        try:
            plugin.firmware_delete(_flash_name(st["files"], name) or name)
            progress.info(f"{name} supprimé de la flash (images décompressées conservées)")
        except PluginError as exc:
            progress.warn(f"Suppression de {name} impossible : {exc}")

    previous = st.get("release")
    _set_pending(ctx, device["id"], {"release": target, "image": name, "previous": previous,
                                     "at": utcnow().isoformat() + "Z"})
    return {"message": f"{target} installée : redémarrer le switch pour l'activer", "reboot_ready": True,
            "release": target, "previous": previous}


def _transfer(ctx: Context, device: dict, plugin: Any, path: str, name: str, size: int,
              what: str = "le switch") -> None:
    server = ctx.db.setting("tftp_server_address") or local_address_for(device["host"])
    progress.step(f"Transfert TFTP de {name} ({_mb(size)}) depuis {server}")
    try:
        t = SERVER.grant(device["host"], path, name)
    except OSError as exc:
        raise JobError(f"Serveur TFTP indisponible (UDP {SERVER.port}) : {exc}") from exc

    def tick() -> None:
        if t.started_at is None:
            progress.gauge(f"Transfert TFTP — {name}", 0, size, text=f"en attente {_de(what)}…")
            return
        rate = t.rate
        left = (size - t.sent) / rate if rate > 0 else None
        progress.gauge(f"Transfert TFTP — {name}", t.sent, size,
                       text=f"{_mb(t.sent)} / {_mb(size)} · {rate / 1024:.0f} Ko/s"
                            + (f" · reste {int(left // 60)} min {int(left % 60):02d} s" if left else ""))

    who = what[0].upper() + what[1:]
    try:
        tick()
        plugin.firmware_fetch(server, name, timeout=3600, tick=tick, on_output=_Output())
    except PluginError as exc:
        if t.attempts == 0:
            raise JobError(f"{who} n'a pas contacté le serveur TFTP {server} (UDP 69 filtré ? adresse "
                           f"injoignable depuis {what} ?) : {exc}") from exc
        raise
    finally:
        SERVER.revoke(t)
    if t.attempts == 0:
        raise JobError(f"{who} n'a pas contacté le serveur TFTP {server}")
    progress.gauge(f"Transfert TFTP — {name}", size, size, text=f"{_mb(size)} · {t.rate / 1024:.0f} Ko/s", force=True)
    progress.info(f"Transfert terminé : {_mb(t.sent)} en {int((t.finished_at or time.monotonic()) - t.started_at)} s "
                  f"(blocs de {t.blksize} octets)")


# --------------------------------------------------------------------- redémarrage
def _port_open(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _de(what: str) -> str:
    """« de » + complément, avec contraction : le switch → du switch, l'équipement → de l'équipement."""
    if what.startswith("le "):
        return "du " + what[3:]
    if what.startswith("les "):
        return "des " + what[4:]
    return "de " + what


def _wait_restart(ctx: Context, device: dict, port: int, what: str, typical: str) -> None:
    """Suivi d'un redémarrage : arrêt (port de gestion fermé), puis retour (port de nouveau ouvert)."""
    start = time.monotonic()
    progress.step(f"Attente de l'arrêt {_de(what)}")
    while _port_open(device["host"], port):
        progress.gauge(f"Arrêt {_de(what)}", None, None, text=f"{int(time.monotonic() - start)} s")
        if time.monotonic() - start > 300:
            raise JobError(f"{what[0].upper() + what[1:]} répond toujours 5 min après la commande de redémarrage")
        time.sleep(3)
    ctx.db.run("UPDATE devices SET status='offline', last_error=%s, updated_at=%s WHERE id=%s",
               ("Redémarrage (mise à jour du firmware)", utcnow(), device["id"]))

    progress.step(f"Redémarrage en cours : attente du retour {_de(what)} ({typical} en général)")
    down_at = time.monotonic()
    while not _port_open(device["host"], port):
        elapsed = time.monotonic() - down_at
        progress.gauge(f"Redémarrage {_de(what)}", None, None, text=f"{int(elapsed // 60)} min {int(elapsed % 60):02d} s")
        if elapsed > 1500:
            raise JobError(f"{what[0].upper() + what[1:]} n'est pas revenu 25 min après son redémarrage : "
                           "vérifier sur place (console)")
        time.sleep(5)
    progress.gauge(None)
    progress.info(f"De nouveau joignable après {int(time.monotonic() - down_at)} s")


def _status_after(ctx: Context, device: dict, what: str) -> dict:
    """État firmware relu après un redémarrage (le port s'ouvre un peu avant que la session soit utilisable)."""
    st, last = None, None
    for _ in range(12):
        try:
            with open_plugin(ctx, _require(ctx.db.one("SELECT * FROM devices WHERE id=%s", (device["id"],)))) as plugin:
                st = plugin.firmware_status()
            break
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(10)
    if st is None:
        raise JobError(f"{what[0].upper() + what[1:]} revenu mais session impossible : {last}")
    return st


def _close(plugin: Any) -> None:
    try:
        plugin.close()
    except Exception:  # noqa: BLE001 - session déjà coupée par le redémarrage
        pass


def handle_firmware_reboot(ctx: Context, job: dict, payload: dict, device: dict | None) -> dict:
    device = _require(device)
    pending = (jload(device.get("facts"), {}) or {}).get("firmware_pending") or {}
    plugin = open_plugin(ctx, device)
    ros = getattr(plugin, "firmware_kind", None) == "routeros"
    what, typical = ("l'équipement", "1 à 5 min") if ros else ("le switch", "5 à 10 min")
    if hasattr(plugin, "mgmt_port"):
        port = plugin.mgmt_port()
    else:
        cred = ctx.db.one("SELECT port FROM credentials WHERE id=%s", (device.get("credential_id"),)) or {}
        port = int(cred.get("port") or 22)
    plugin.connect()
    try:
        if not hasattr(plugin, "firmware_reboot"):
            raise JobError(f"Redémarrage non pris en charge par le plug-in {device.get('plugin')}")
        st = plugin.firmware_status()
        expected = pending.get("release") or next(
            (r for r in (_release(f) for f in st.get("boot", {}).get("main", [])) if r), None)
        downgrade = bool(ros and pending.get("downgrade"))
        progress.info(f"Version en service : {st['version']} — au redémarrage : {expected or '?'}"
                      + (" (rétrogradation)" if downgrade else ""))
        if ros:
            # paquets prêts : .npk déposés à la racine (méthode manuelle), ou téléchargement direct terminé, que
            # RouterOS 7 garde en interne sans fichier visible (état « Downloaded, please reboot… »)
            npk = [f for f in st["files"] if f.lower().endswith(".npk") and "/" not in f]
            downloaded = bool(re.match(r"\s*downloaded", str(st.get("update_status") or ""), re.I)) \
                and (not expected or not st.get("latest") or st["latest"] == expected)
            if expected and expected != st.get("release") and not npk and not downloaded:
                raise JobError(f"Aucun paquet prêt sur l'équipement : {expected} ne serait pas installée "
                               "(paquets perdus, racine en mémoire vive ?) — relancer la mise à jour")
            if npk:
                progress.info("Paquets installés au redémarrage : " + ", ".join(npk))
            if downloaded:
                progress.info(f"Téléchargement direct prêt : {st.get('update_status')}")
        else:
            progress.step("Sauvegarde de la configuration (save force)")
            plugin.firmware_save()
        progress.step("Rétrogradation et redémarrage" if downgrade else f"Redémarrage {_de(what)}")
        try:
            plugin.firmware_reboot(downgrade=True) if downgrade else plugin.firmware_reboot()
        except PluginError as exc:
            if ros and "refusé" in str(exc):
                raise JobError(str(exc)) from exc
            # session restée ouverte sans réponse : c'est l'arrêt de l'équipement, suivi ci-dessous, qui tranche
            progress.warn(f"Fin de la commande de redémarrage non confirmée ({exc}) : contrôle de l'arrêt")
    finally:
        _close(plugin)

    _wait_restart(ctx, device, port, what, typical)

    progress.step("Contrôle de la version en service")
    st = _status_after(ctx, device, what)
    ctx.db.run("UPDATE devices SET status='online', last_error=NULL, os_version=%s, updated_at=%s WHERE id=%s",
               (st["version"], utcnow(), device["id"]))
    if expected and st.get("release") != expected:
        ctx.db.enqueue("collect", device["id"])
        raise JobError(f"{what[0].upper() + what[1:]} a redémarré en {st.get('release') or st['version']} "
                       f"au lieu de {expected}" + (" (voir son journal : paquets refusés ?)" if ros else ""),
                       {"release": st.get("release")})
    _set_pending(ctx, device["id"], None)
    progress.info(f"Version en service : {st['version']}")

    rb = st.get("routerboot") if ros else None
    if rb and rb.get("upgrade") and rb.get("current") != rb.get("upgrade"):
        if payload.get("routerboot"):
            _routerboot(ctx, device, port, rb, what, typical)
        else:
            progress.info(f"RouterBOOT {rb['current']}, {rb['upgrade']} disponible (non demandé)")
    ctx.db.enqueue("collect", device["id"])
    return {"message": f"Redémarré en {st['version']}", "release": st.get("release"),
            "previous": pending.get("previous")}


def _routerboot(ctx: Context, device: dict, port: int, rb: dict, what: str, typical: str) -> None:
    """RouterBOOT livré avec la nouvelle version : écrit, puis actif après un second redémarrage."""
    progress.step(f"Mise à jour du RouterBOOT {rb['current']} → {rb['upgrade']} (second redémarrage)")
    plugin = open_plugin(ctx, _require(ctx.db.one("SELECT * FROM devices WHERE id=%s", (device["id"],))))
    plugin.connect()
    try:
        plugin.routerboot_upgrade()
        time.sleep(3)
        plugin.firmware_reboot()
    finally:
        _close(plugin)
    _wait_restart(ctx, device, port, what, typical)
    st = _status_after(ctx, device, what)
    now = (st.get("routerboot") or {}).get("current")
    if now != rb["upgrade"]:
        progress.warn(f"RouterBOOT toujours en {now} (attendu {rb['upgrade']})")
    else:
        progress.info(f"RouterBOOT en {now}")


def _release(filename: str) -> str | None:
    """Version d'une image système de démarrage : « 5130ei-cmw710-system-r3507p18.bin » → « R3507P18 »."""
    m = re.search(r"-system-r(\d{4}(?:p\d{2})?)\.bin$", filename, re.I)
    return f"R{m.group(1).upper()}" if m else None
