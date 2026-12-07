"""Moteur réseau de netManager : plug-ins, collecte, exécution des tâches."""
from pathlib import Path


def _read_version() -> str:
    """Version unique du projet : fichier VERSION à la racine (partagé avec l'interface web)."""
    for parent in Path(__file__).resolve().parents:
        f = parent / "VERSION"
        if f.is_file():
            return f.read_text(encoding="utf-8").strip()
    return "0.2.1207"


__version__ = _read_version()
