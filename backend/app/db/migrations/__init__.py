"""版本化数据库迁移。

每个迁移模块暴露 ``VERSION`` 与 ``upgrade(conn)``（接收 SQLAlchemy ``Connection``）。
启动时由 ``apply_migrations`` 按版本号顺序执行未应用项并写入 ``schema_migrations``。
"""

from __future__ import annotations

import importlib
import pkgutil
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.engine import Connection, Engine

from ..engine import sqlite_url  # noqa: F401  (便于测试引用)


def _migration_modules() -> list:
    package_path = Path(__file__).resolve().parent
    modules = []
    for info in sorted(pkgutil.iter_modules([str(package_path)]), key=lambda i: i.name):
        if not info.name[:1].isdigit():
            continue
        module = importlib.import_module(f"{__name__}.{info.name}")
        if hasattr(module, "VERSION") and hasattr(module, "upgrade"):
            modules.append(module)
    modules.sort(key=lambda m: m.VERSION)
    return modules


def _ensure_table(conn: Connection) -> None:
    conn.exec_driver_sql(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )


def applied_versions(conn: Connection) -> list[int]:
    _ensure_table(conn)
    rows = conn.exec_driver_sql("SELECT version FROM schema_migrations ORDER BY version").fetchall()
    return [int(row[0]) for row in rows]


def apply_migrations(engine: Engine) -> list[int]:
    """执行所有未应用迁移，返回本次应用的版本号列表。"""

    applied_now: list[int] = []
    with engine.begin() as conn:
        _ensure_table(conn)
        done = set(applied_versions(conn))
        for module in _migration_modules():
            version = int(module.VERSION)
            if version in done:
                continue
            module.upgrade(conn)
            conn.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (version, module.__name__.rsplit(".", 1)[-1], datetime.now(timezone.utc).isoformat()),
            )
            applied_now.append(version)
    return applied_now


def current_version(engine: Engine) -> int:
    with engine.connect() as conn:
        versions = applied_versions(conn)
    return max(versions) if versions else 0


def latest_version() -> int:
    modules = _migration_modules()
    return max((int(m.VERSION) for m in modules), default=0)
