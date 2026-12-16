"""补充索引（搜索/清理/运行查询）。"""

from __future__ import annotations

from sqlalchemy.engine import Connection

VERSION = 2
NAME = "search_and_jobs_indexes"

_STATEMENTS = [
    "CREATE INDEX IF NOT EXISTS ix_jobs_kind_status ON jobs (kind, status)",
    "CREATE INDEX IF NOT EXISTS ix_jobs_updated_at ON jobs (updated_at)",
    "CREATE INDEX IF NOT EXISTS ix_releases_fetched_at ON releases (repo_id, fetched_at)",
    "CREATE INDEX IF NOT EXISTS ix_sessions_expires ON sessions (expires_at)",
]


def upgrade(conn: Connection) -> None:
    for statement in _STATEMENTS:
        conn.exec_driver_sql(statement)
