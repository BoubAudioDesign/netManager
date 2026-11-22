"""Chargement des plug-ins depuis un répertoire (un sous-dossier = un plug-in)."""
from __future__ import annotations

import importlib
import importlib.util
import logging
import sys
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .sdk import SDK_API_VERSION, DevicePlugin

log = logging.getLogger(__name__)

PACKAGE_ROOT = "nm_plugins"


@dataclass
class PluginInfo:
    name: str
    version: str
    description: str
    path: Path
    manifest: dict[str, Any]
    cls: type[DevicePlugin]
    capabilities: list[str] = field(default_factory=list)

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "capabilities": self.capabilities,
            "transports": self.manifest.get("transports", []),
            "vendors": self.manifest.get("vendors", []),
            "match": self.manifest.get("match", {}),
        }


class Registry:
    def __init__(self, directory: str | Path):
        self.directory = Path(directory)
        self.plugins: dict[str, PluginInfo] = {}
        self.errors: dict[str, str] = {}

    def load(self) -> "Registry":
        self.plugins.clear()
        self.errors.clear()
        if PACKAGE_ROOT not in sys.modules:
            root = types.ModuleType(PACKAGE_ROOT)
            root.__path__ = []  # type: ignore[attr-defined]
            sys.modules[PACKAGE_ROOT] = root
        if not self.directory.is_dir():
            log.warning("Répertoire de plug-ins introuvable : %s", self.directory)
            return self
        for sub in sorted(self.directory.iterdir()):
            if (sub / "manifest.yaml").is_file():
                try:
                    info = self._load_one(sub)
                    self.plugins[info.name] = info
                except Exception as exc:  # noqa: BLE001
                    log.exception("Échec du chargement du plug-in %s", sub.name)
                    self.errors[sub.name] = str(exc)
        return self

    def _load_one(self, path: Path) -> PluginInfo:
        manifest = yaml.safe_load((path / "manifest.yaml").read_text(encoding="utf-8")) or {}
        name = manifest["name"]
        api = int(manifest.get("api_version", 1))
        if api > SDK_API_VERSION:
            raise RuntimeError(f"API plug-in {api} non supportée (moteur : {SDK_API_VERSION})")
        module_name, _, class_name = manifest.get("entrypoint", "plugin:Plugin").partition(":")

        pkg_name = f"{PACKAGE_ROOT}.{name}"
        for key in [k for k in sys.modules if k == pkg_name or k.startswith(pkg_name + ".")]:
            del sys.modules[key]
        spec = importlib.util.spec_from_file_location(
            pkg_name, path / "__init__.py", submodule_search_locations=[str(path)]
        )
        if spec is None or spec.loader is None:
            raise RuntimeError("Paquet Python invalide (__init__.py manquant ?)")
        module = importlib.util.module_from_spec(spec)
        sys.modules[pkg_name] = module
        spec.loader.exec_module(module)
        sub = importlib.import_module(f"{pkg_name}.{module_name}")
        cls = getattr(sub, class_name)
        if not issubclass(cls, DevicePlugin):
            raise RuntimeError(f"{class_name} n'hérite pas de DevicePlugin")
        return PluginInfo(
            name=name,
            version=str(manifest.get("version", "0")),
            description=manifest.get("description", ""),
            path=path,
            manifest=manifest,
            cls=cls,
            capabilities=list(manifest.get("capabilities", [])),
        )

    def get(self, name: str) -> PluginInfo | None:
        return self.plugins.get(name)

    def describe(self) -> dict[str, Any]:
        return {
            "plugins": [p.describe() for p in self.plugins.values()],
            "errors": self.errors,
        }
