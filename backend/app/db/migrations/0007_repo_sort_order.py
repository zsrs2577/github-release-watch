"""仓库在分组内的自定义排序。"""

from __future__ import annotations

from sqlalchemy.engine import Connection

VERSION = 7
NAME = "repo_sort_order"

_STATEMENTS = [
    "ALTER TABLE repos ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0",
    """
    UPDATE repos
    SET sort_order = (
        SELECT COUNT(*)
        FROM repos AS sibling
        WHERE COALESCE(sibling.group_id, 0) = COALESCE(repos.group_id, 0)
          AND sibling.id < repos.id
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_repos_group_order ON repos (group_id, sort_order, id)",
]


def upgrade(conn: Connection) -> None:
    for statement in _STATEMENTS:
        conn.exec_driver_sql(statement)
