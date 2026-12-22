"""发布资产、LLM 选包结果与 GitHub 仓库简介。"""

from __future__ import annotations

from sqlalchemy.engine import Connection

VERSION = 8
NAME = "release_assets_packages_and_repo_about"

_STATEMENTS = [
    "ALTER TABLE releases ADD COLUMN assets_json TEXT",
    "ALTER TABLE releases ADD COLUMN packages_json TEXT",
    "ALTER TABLE repos ADD COLUMN about_json TEXT",
    "ALTER TABLE repos ADD COLUMN about_fetched_at DATETIME",
]


def upgrade(conn: Connection) -> None:
    for statement in _STATEMENTS:
        conn.exec_driver_sql(statement)
