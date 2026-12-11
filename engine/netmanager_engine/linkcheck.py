"""Contrôle de liaison : un port connecté dont un seul sens de trafic avance.

Sur une fenêtre d'observation (30 secondes par défaut, réglage `link_check_seconds`, Paramètres → Temps réel), on compare les compteurs
d'octets d'un port physique connecté :
- `no_rx` : le port émet (diffusions, au minimum) mais ne reçoit **rien** de l'appareil branché — câble
  défectueux (paire de réception coupée), appareil figé, en veille ou bloqué ;
- `no_tx` : l'inverse, plus rare (port bloqué côté switch, câble).

Seul un sens **strictement à zéro** déclenche l'alerte : un trafic déséquilibré mais présent (téléphone IP,
caméra, imprimante, qui envoient peu et reçoivent beaucoup ou l'inverse) n'est jamais signalé. Indépendant des
plug-ins : appelé après chaque enregistrement de compteurs (collecte et sondage SNMP), à partir de la base.

Une anomalie n'est confirmée qu'après **deux fenêtres consécutives** (`link_issue` vaut `?no_rx` / `?no_tx` entre
les deux, non affiché) : un appareil peu bavard, comme un téléphone qui ne s'annonce que toutes les 30 à 60 s, n'est
pas signalé. Une fenêtre où l'autre sens a trop peu de trafic pour conclure est prolongée.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from .db import Database

log = logging.getLogger(__name__)

DEFAULT_SECONDS = 30
MIN_SECONDS = 10
MIN_OTHER_BYTES = 2048  # trafic minimal dans l'autre sens pour conclure (évite un port simplement inactif)


def assess(row: dict[str, Any], now: datetime, window_s: float, mac_learned: bool = False) -> dict[str, Any] | None:
    """Colonnes à mettre à jour pour ce port (None : rien à changer). mac_learned : une adresse MAC est encore
    apprise sur le port (client filaire en ligne) — le switch a donc reçu des trames récemment : pas d'alerte « rien reçu »."""
    rx, tx = row.get("rx_bytes"), row.get("tx_bytes")
    watched = row.get("physical") and row.get("oper_up") and isinstance(rx, int) and isinstance(tx, int)
    if not watched:
        if row.get("link_base_at") or row.get("link_issue"):
            return {"link_base_rx": None, "link_base_tx": None, "link_base_at": None,
                    "link_issue": None, "link_issue_since": None}
        return None
    base_at, brx, btx = row.get("link_base_at"), row.get("link_base_rx"), row.get("link_base_tx")
    if base_at is None or brx is None or btx is None or rx < brx or tx < btx:
        # début d'observation, ou compteurs remis à zéro (redémarrage)
        return {"link_base_rx": rx, "link_base_tx": tx, "link_base_at": now}
    if (now - base_at).total_seconds() < window_s:
        return None
    drx, dtx = rx - brx, tx - btx
    if drx > 0 and dtx > 0:
        found = None
    elif drx == 0 and dtx >= MIN_OTHER_BYTES:
        found = "no_rx"
    elif dtx == 0 and drx >= MIN_OTHER_BYTES:
        found = "no_tx"
    elif (now - base_at).total_seconds() >= window_s * 10:
        found = None  # toujours trop peu de trafic pour conclure : on repart de zéro
    else:
        return None  # trop peu de trafic pour conclure : la fenêtre s'allonge
    if found == "no_rx" and mac_learned:
        found = None  # appareil peu bavard mais vu récemment dans la table MAC
    current = row.get("link_issue")
    out: dict[str, Any] = {"link_base_rx": rx, "link_base_tx": tx, "link_base_at": now}
    if found is None:
        if current:
            out.update(link_issue=None, link_issue_since=None)
    elif current == found:
        pass  # anomalie confirmée qui dure
    elif current == f"?{found}":
        out["link_issue"] = found  # deuxième fenêtre consécutive : confirmée (début gardé dans link_issue_since)
    else:
        # première fenêtre suspecte : à confirmer (un téléphone peut se taire 30 s entre deux annonces LLDP)
        out.update(link_issue=f"?{found}", link_issue_since=base_at)
    return out


def evaluate(db: Database, device_id: int, now: datetime) -> int:
    """Met à jour le contrôle de liaison des ports d'un équipement ; renvoie le nombre de ports en anomalie."""
    # la fenêtre ne peut pas être plus courte que le rafraîchissement des compteurs : elle se clôt à la première
    # mise à jour qui suit son terme (sondage SNMP, ≈ 10 s, ou collecte)
    window = max(MIN_SECONDS, int(db.setting("link_check_seconds", DEFAULT_SECONDS) or DEFAULT_SECONDS))
    learned = {r["interface_name"] for r in db.all(
        "SELECT DISTINCT interface_name FROM clients WHERE device_id=%s AND online=1 AND connection='wired'", (device_id,))}
    issues = 0
    for row in db.all(
            "SELECT id, name, physical, oper_up, rx_bytes, tx_bytes, link_base_rx, link_base_tx, link_base_at, "
            "link_issue FROM interfaces WHERE device_id=%s", (device_id,)):
        upd = assess(row, now, window, row["name"] in learned)
        if upd:
            if upd.get("link_issue") in ("no_rx", "no_tx") and upd["link_issue"] != row.get("link_issue"):
                log.warning("Port %s (équipement %s) : %s", row["name"], device_id,
                            "rien reçu de l'appareil branché" if upd["link_issue"] == "no_rx" else "rien émis vers l'appareil")
            db.run(f"UPDATE interfaces SET {', '.join(f'{k}=%s' for k in upd)} WHERE id=%s", (*upd.values(), row["id"]))
        if (upd or {}).get("link_issue", row.get("link_issue")) in ("no_rx", "no_tx"):
            issues += 1
    return issues
