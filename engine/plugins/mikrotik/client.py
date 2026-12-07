"""Transport API RouterOS (ports 8728 / 8729), compatible v6 et v7."""
from __future__ import annotations

import ssl
from typing import Any, Protocol

from netmanager_engine.sdk import ConnectionInfo, DeviceUnreachable, PluginError


class RosClient(Protocol):
    def connect(self) -> None: ...
    def close(self) -> None: ...
    def print(self, path: str, **where: Any) -> list[dict[str, Any]]: ...
    def add(self, path: str, **params: Any) -> str: ...
    def set(self, path: str, item_id: str | None, **params: Any) -> None: ...
    def remove(self, path: str, item_id: str) -> None: ...
    def call(self, path: str, command: str, **params: Any) -> list[dict[str, Any]]: ...


def _filter(rows: list[dict[str, Any]], where: dict[str, Any]) -> list[dict[str, Any]]:
    if not where:
        return rows
    return [r for r in rows if all(str(r.get(k)) == str(v) for k, v in where.items())]


class LibrouterosClient:
    def __init__(self, conn: ConnectionInfo):
        self.conn = conn
        self.api: Any = None

    def connect(self) -> None:
        try:
            import librouteros
        except ImportError as exc:  # pragma: no cover
            raise PluginError("Le paquet Python 'librouteros' est requis") from exc

        port = self.conn.port or (8729 if self.conn.use_tls else 8728)
        kwargs: dict[str, Any] = {
            "host": self.conn.host,
            "username": self.conn.username,
            "password": self.conn.password,
            "port": port,
            "timeout": self.conn.timeout,
        }
        if self.conn.use_tls:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            try:  # api-ssl sans certificat : RouterOS n'accepte que l'ADH
                ctx.set_ciphers("DEFAULT:ADH:@SECLEVEL=0")
            except ssl.SSLError:
                pass
            kwargs["ssl_wrapper"] = ctx.wrap_socket
        try:
            self.api = librouteros.connect(**kwargs)
        except Exception as exc:  # noqa: BLE001
            raise DeviceUnreachable(f"Connexion API RouterOS impossible ({self.conn.host}:{port}) : {exc}") from exc

    def close(self) -> None:
        if self.api is not None:
            try:
                self.api.close()
            finally:
                self.api = None

    def _path(self, path: str) -> Any:
        if self.api is None:
            raise PluginError("Client RouterOS non connecté")
        return self.api.path(*[p for p in path.split("/") if p])

    def print(self, path: str, **where: Any) -> list[dict[str, Any]]:
        return _filter([dict(r) for r in self._path(path)], where)

    def add(self, path: str, **params: Any) -> str:
        return str(self._path(path).add(**params))

    def set(self, path: str, item_id: str | None, **params: Any) -> None:
        if item_id:
            params = {".id": item_id, **params}
        self._path(path).update(**params)

    def remove(self, path: str, item_id: str) -> None:
        self._path(path).remove(item_id)

    def call(self, path: str, command: str, **params: Any) -> list[dict[str, Any]]:
        if not path.strip("/"):  # commande de premier niveau, ex. /execute
            if self.api is None:
                raise PluginError("Client RouterOS non connecté")
            return [dict(r) for r in self.api(f"/{command}", **params)]
        return [dict(r) for r in self._path(path)(command, **params)]
