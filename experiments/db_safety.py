"""Disposable PostgreSQL database verification for experiment benchmarks (Section 3.4).

Refuses persistent development (`55432` / `matchmaker`), default postgres (`5432` /
`postgres`), production databases, or non-PostgreSQL backends, and verifies the
actual active psycopg connection (`info` + server session `current_database()`,
`current_user`) before any fixture write or reset runs.
"""
from __future__ import annotations

import os
from typing import Any

_FORBIDDEN_PORTS = frozenset({"", "5432", "55432"})
_FORBIDDEN_DB_NAMES = frozenset({"", "matchmaker", "postgres", "template0", "template1", "prod", "production"})
_FORBIDDEN_USERS = frozenset({"", "matchmaker", "postgres", "root", "admin"})


def assert_disposable_test_database(
    *,
    expected_host: str = "127.0.0.1",
    expected_port: str = "55444",
    expected_db: str = "matchmaker_test",
    expected_user: str = "matchmaker_test",
) -> dict[str, Any]:
    """Validate Django DB settings and verify live connection identity."""
    from django.conf import settings
    from django.db import connection

    # Reject explicit dev/prod environment overrides before touching connections.
    env_port = os.environ.get("POSTGRES_PORT", "").strip()
    env_db = os.environ.get("POSTGRES_DB", "").strip()
    env_user = os.environ.get("POSTGRES_USER", "").strip()
    if env_port in _FORBIDDEN_PORTS or (expected_port and env_port and env_port != str(expected_port)):
        raise RuntimeError(
            f"Refusing benchmark run against disallowed/unexpected POSTGRES_PORT={env_port!r} "
            f"(expected {expected_port!r})."
        )
    if env_db in _FORBIDDEN_DB_NAMES or "prod" in env_db.lower():
        raise RuntimeError(f"Refusing benchmark run against protected POSTGRES_DB={env_db!r}.")
    if env_user in _FORBIDDEN_USERS:
        raise RuntimeError(f"Refusing benchmark run against protected POSTGRES_USER={env_user!r}.")

    db_cfg = settings.DATABASES.get("default", {})
    engine = str(db_cfg.get("ENGINE", ""))
    cfg_host = str(db_cfg.get("HOST", "")).strip()
    cfg_port = str(db_cfg.get("PORT", "")).strip()
    cfg_name = str(db_cfg.get("NAME", "")).strip()
    cfg_user = str(db_cfg.get("USER", "")).strip()

    if "postgresql" not in engine:
        raise RuntimeError(f"Refusing benchmark run on non-PostgreSQL engine {engine!r}.")
    if cfg_host not in {"127.0.0.1", "localhost", expected_host}:
        raise RuntimeError(f"Refusing benchmark run on non-local host {cfg_host!r}.")
    if cfg_port in _FORBIDDEN_PORTS or cfg_port != str(expected_port):
        raise RuntimeError(f"Refusing benchmark run on port {cfg_port!r} (expected {expected_port!r}).")
    if cfg_name != expected_db or cfg_name in _FORBIDDEN_DB_NAMES or "prod" in cfg_name.lower():
        raise RuntimeError(f"Refusing benchmark run on database {cfg_name!r} (expected {expected_db!r}).")
    if cfg_user != expected_user or cfg_user in _FORBIDDEN_USERS:
        raise RuntimeError(f"Refusing benchmark run on user {cfg_user!r} (expected {expected_user!r}).")

    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_user, inet_server_port(), version();")
        row = cursor.fetchone()
        if not row:
            raise RuntimeError("Unable to verify active PostgreSQL session identity.")
        actual_db, actual_user, container_port, pg_version = row

        # Verify actual client connection info reported by psycopg (reflects host TCP port).
        conn_info = getattr(getattr(cursor, "connection", None), "info", None)
        info_host = str(getattr(conn_info, "host", "") or "").strip() if conn_info else ""
        info_port = str(getattr(conn_info, "port", "") or "").strip() if conn_info else ""
        info_db = str(getattr(conn_info, "dbname", "") or "").strip() if conn_info else ""
        info_user = str(getattr(conn_info, "user", "") or "").strip() if conn_info else ""

    if actual_db != expected_db or actual_user != expected_user:
        raise RuntimeError(
            f"Connected PostgreSQL identity mismatch: db={actual_db!r}, user={actual_user!r} "
            f"(expected {expected_db!r}/{expected_user!r})."
        )
    if conn_info is not None:
        if info_db != expected_db or info_user != expected_user or info_port != str(expected_port):
            raise RuntimeError(
                f"Active psycopg connection mismatch: host={info_host!r}, port={info_port!r}, "
                f"db={info_db!r}, user={info_user!r}."
            )
        if info_host and info_host not in {"127.0.0.1", "localhost", expected_host}:
            raise RuntimeError(f"Active psycopg host is non-local: {info_host!r}.")

    return {
        "host": info_host or cfg_host,
        "port": info_port or cfg_port,
        "database": actual_db,
        "user": actual_user,
        "container_port": int(container_port) if container_port is not None else None,
        "server_version": str(pg_version),
    }
