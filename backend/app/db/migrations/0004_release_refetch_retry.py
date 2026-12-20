"""版本正文缺失自动重新获取计数与冷却时间。"""

from __future__ import annotations

from sqlalchemy.engine import Connection

VERSION = 4
NAME = "release_refetch_retry"

_STATEMENTS = [
    "ALTER TABLE releases ADD COLUMN refetch_attempts INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE releases ADD COLUMN refetch_attempted_at DATETIME",
]


def upgrade(conn: Connection) -> None:
    for statement in _STATEMENTS:
        conn.exec_driver_sql(statement)
