"""Accès MariaDB (le schéma est géré par les migrations Laravel)."""
from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

import pymysql
import pymysql.cursors

from .config import Settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def jdump(value: Any) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False, default=str)


def jload(value: Any, default: Any = None) -> Any:
    if value is None or value == "":
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.conn: pymysql.connections.Connection | None = None

    def connect(self) -> None:
        s = self.settings
        self.conn = pymysql.connect(
            host=s.db_host,
            port=s.db_port,
            user=s.db_user,
            password=s.db_password,
            database=s.db_name,
            charset="utf8mb4",
            autocommit=True,
            cursorclass=pymysql.cursors.DictCursor,
            init_command="SET time_zone = '+00:00'",
        )

    def _ensure(self) -> pymysql.connections.Connection:
        if self.conn is None:
            self.connect()
        else:
            self.conn.ping(reconnect=True)
        assert self.conn is not None
        return self.conn

    def all(self, sql: str, args: Any = None) -> list[dict[str, Any]]:
        with self._ensure().cursor() as cur:
            cur.execute(sql, args)
            return list(cur.fetchall())

    def one(self, sql: str, args: Any = None) -> dict[str, Any] | None:
        with self._ensure().cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchone()

    def run(self, sql: str, args: Any = None) -> int:
        with self._ensure().cursor() as cur:
            cur.execute(sql, args)
            return cur.lastrowid or cur.rowcount

    @contextmanager
    def transaction(self) -> Iterator[pymysql.cursors.DictCursor]:
        conn = self._ensure()
        conn.begin()
        cur = conn.cursor()
        try:
            yield cur
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()

    # -- helpers ------------------------------------------------------
    def setting(self, key: str, default: Any = None) -> Any:
        row = self.one("SELECT `value` FROM settings WHERE `key` = %s", (key,))
        if not row:
            return default
        value = jload(row["value"], default)
        return default if value is None else value

    def enqueue(self, job_type: str, device_id: int | None = None, payload: dict | None = None,
                user_id: int | None = None) -> int:
        return self.run(
            "INSERT INTO net_jobs (type, device_id, user_id, payload, status, created_at) "
            "VALUES (%s, %s, %s, %s, 'queued', %s)",
            (job_type, device_id, user_id, jdump(payload or {}), utcnow()),
        )

    def has_pending_job(self, job_type: str, device_id: int | None, payload_like: str | None = None) -> bool:
        sql = "SELECT id FROM net_jobs WHERE type=%s AND status IN ('queued','running')"
        args: list[Any] = [job_type]
        if device_id is not None:
            sql += " AND device_id=%s"
            args.append(device_id)
        if payload_like:
            sql += " AND payload LIKE %s"
            args.append(f"%{payload_like}%")
        return self.one(sql + " LIMIT 1", args) is not None
