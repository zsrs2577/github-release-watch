"""分组排序/系统分组，以及仓库官网与图标来源元数据。"""

from __future__ import annotations

from sqlalchemy.engine import Connection

VERSION = 6
NAME = "group_order_and_icon_sources"

_STATEMENTS = [
    "ALTER TABLE repo_groups ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE repo_groups ADD COLUMN is_system BOOLEAN NOT NULL DEFAULT 0",
    "UPDATE repo_groups SET sort_order = id WHERE is_system = 0",
    """
    INSERT INTO repo_groups (name, sort_order, is_system, created_at, updated_at)
    SELECT '未分组',
           (SELECT COALESCE(MAX(sort_order), 0) + 1 FROM repo_groups),
           1,
           CURRENT_TIMESTAMP,
           CURRENT_TIMESTAMP
    WHERE NOT EXISTS (SELECT 1 FROM repo_groups WHERE is_system = 1)
    """,
    """
    UPDATE repos
    SET group_id = (SELECT id FROM repo_groups WHERE is_system = 1 LIMIT 1)
    WHERE group_id IS NULL
    """,
    "ALTER TABLE repos ADD COLUMN icon_source_type VARCHAR(16)",
    "ALTER TABLE repos ADD COLUMN icon_source_url VARCHAR(2048)",
    "ALTER TABLE repos ADD COLUMN homepage_url VARCHAR(512)",
    "CREATE INDEX IF NOT EXISTS ix_repo_groups_sort_order ON repo_groups (sort_order, id)",
]


def upgrade(conn: Connection) -> None:
    for statement in _STATEMENTS:
        conn.exec_driver_sql(statement)
