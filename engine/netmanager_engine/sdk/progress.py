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


# ------------------------------------------------------------------ jauge
# Avancement chiffré de l'étape en cours (transfert de fichier, attente…), affiché en barre dans l'interface
# (colonne net_jobs.progress). total=None : durée inconnue (barre animée sans pourcentage).
GaugeWriter = Callable[[dict | None], None]


def set_gauge_writer(fn: GaugeWriter | None) -> None:
    _local.gauge = fn
    _local.gauge_at = 0.0


def gauge(label: str | None, done: float | None = None, total: float | None = None, text: str | None = None,
          force: bool = False) -> None:
    """Met à jour la jauge (au plus une écriture par seconde, sauf `force` ou fin) ; label=None l'efface."""
    import time
    fn = getattr(_local, "gauge", None)
    if fn is None:
        return
    now = time.monotonic()
    finished = label is None or (total is not None and done is not None and done >= total)
    if not (force or finished) and now - getattr(_local, "gauge_at", 0.0) < 1.0:
        return
    _local.gauge_at = now
    value = None if label is None else {
        "label": label, "done": done, "total": total, "text": text,
        "percent": round(100 * done / total, 1) if total and done is not None else None,
    }
    try:
        fn(value)
    except Exception:  # noqa: BLE001
        pass
