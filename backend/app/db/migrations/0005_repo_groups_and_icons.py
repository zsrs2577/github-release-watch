"""仓库分组与项目图标。"""

from __future__ import annotations

from sqlalchemy.engine import Connection

VERSION = 5
NAME = "repo_groups_and_icons"

_STATEMENTS = [
    """
    CREATE TABLE repo_groups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name VARCHAR(100) NOT NULL UNIQUE,
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL
    )
    """,
    "ALTER TABLE repos ADD COLUMN group_id INTEGER REFERENCES repo_groups(id) ON DELETE SET NULL",
    "ALTER TABLE repos ADD COLUMN icon_mime VARCHAR(64)",
    "ALTER TABLE repos ADD COLUMN icon_data BLOB",
    "CREATE INDEX IF NOT EXISTS ix_repos_group_id ON repos (group_id)",
]


def upgrade(conn: Connection) -> None:
    for statement in _STATEMENTS:
        conn.exec_driver_sql(statement)
