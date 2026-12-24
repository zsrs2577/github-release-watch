"""仓库全局自由排序（忽略分组的自定义顺序）。"""

from __future__ import annotations

from sqlalchemy.engine import Connection

VERSION = 9
NAME = "repo_free_sort_order"

_STATEMENTS = [
    "ALTER TABLE repos ADD COLUMN free_sort_order INTEGER NOT NULL DEFAULT 0",
    """
    UPDATE repos
    SET free_sort_order = (
        SELECT COUNT(*)
        FROM repos AS other
        WHERE other.id < repos.id
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_repos_free_order ON repos (free_sort_order, id)",
]


def upgrade(conn: Connection) -> None:
    for statement in _STATEMENTS:
        conn.exec_driver_sql(statement)
