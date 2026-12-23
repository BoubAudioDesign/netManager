"""Signalement des erreurs internes du moteur à BugTrack.

Ne transmet ni message, ni équipement, ni configuration : un message d'erreur peut contenir une commande ou un secret.
Seuls partent le type de l'erreur, l'endroit du code et le type de la tâche.
"""
from __future__ import annotations

import os
import threading

from . import __version__
from .bugtrack import BugTrack

# pannes de liaison avec un équipement : l'état du réseau, pas un défaut de netManager
_NETWORK_PACKAGES = {"paramiko", "netmiko", "librouteros", "pysnmp"}


def report(error: BaseException, job_type: str) -> None:
    """Envoi en arrière-plan ; sans effet si BugTrack n'est pas configuré (/etc/netmanager/secrets)."""
    url, secret = os.environ.get("BUGTRACK_URL"), os.environ.get("BUGTRACK_SECRET")
    if not url or not secret or isinstance(error, (OSError, EOFError)) \
            or type(error).__module__.partition(".")[0] in _NETWORK_PACKAGES:
        return
    client = BugTrack(url, os.environ.get("BUGTRACK_APP", "netmanager"), secret)
    threading.Thread(target=client.report, args=(error, __version__, {"job": job_type}), kwargs={"details": False},
                     name="bugreport", daemon=True).start()
