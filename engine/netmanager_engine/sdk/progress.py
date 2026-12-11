"""Avancement des tâches, affiché en direct dans l'interface (fenêtre de suivi).

Le worker installe un « rapporteur » pour le fil d'exécution de la tâche ; le moteur, le SDK et les plug-ins
appellent simplement ``progress.step(...)`` / ``progress.detail(...)``, sans connaître la tâche en cours.
Hors tâche (tests, API, sondeur), les appels ne font rien.

Niveaux :
- ``step``   : étape principale (vue synthétique) ;
- ``info``   : résultat ou changement notable (vue synthétique) ;
- ``detail`` : lecture, commande envoyée… (vue détaillée seulement) ;
- ``warn`` / ``error`` : toujours affichés.
"""
from __future__ import annotations

import threading
from typing import Callable

Reporter = Callable[[str, str], None]
LEVELS = ("step", "info", "detail", "warn", "error")
_local = threading.local()


def set_reporter(fn: Reporter | None) -> None:
    _local.fn = fn


def report(message: object, level: str = "info") -> None:
    fn = getattr(_local, "fn", None)
    if fn is None:
        return
    try:
        fn(level if level in LEVELS else "info", str(message)[:2000])
    except Exception:  # noqa: BLE001 - le suivi ne doit jamais faire échouer une tâche
        pass


def step(message: object) -> None:
    report(message, "step")


def info(message: object) -> None:
    report(message, "info")


def detail(message: object) -> None:
    report(message, "detail")


def warn(message: object) -> None:
    report(message, "warn")


def error(message: object) -> None:
    report(message, "error")
