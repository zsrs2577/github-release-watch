"""审核失败自动重试轮次计数。"""

from __future__ import annotations

from sqlalchemy.engine import Connection

VERSION = 3
NAME = "audit_auto_retry_round"

_STATEMENTS = [
    "ALTER TABLE audits ADD COLUMN auto_retry_round INTEGER NOT NULL DEFAULT 0",
]


def upgrade(conn: Connection) -> None:
    for statement in _STATEMENTS:
        conn.exec_driver_sql(statement)
