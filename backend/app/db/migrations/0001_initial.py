"""初始 schema：13 张表 + jobs 活跃去重部分唯一索引。"""

from __future__ import annotations

from sqlalchemy.engine import Connection

VERSION = 1
NAME = "initial_schema"

_STATEMENTS: list[str] = [
    """
    CREATE TABLE repos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name VARCHAR(255) NOT NULL,
        url VARCHAR(512) NOT NULL UNIQUE,
        owner VARCHAR(255) NOT NULL,
        repo VARCHAR(255) NOT NULL,
        channel VARCHAR(16) NOT NULL DEFAULT 'stable',
        source_strategy VARCHAR(16) NOT NULL DEFAULT 'auto',
        interval_minutes INTEGER,
        baseline_entries INTEGER,
        proxy_mode VARCHAR(16) NOT NULL DEFAULT 'inherit',
        enabled BOOLEAN NOT NULL DEFAULT 1,
        last_version VARCHAR(255),
        last_checked_at DATETIME,
        last_success_at DATETIME,
        next_check_at DATETIME,
        last_error TEXT,
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL
    )
    """,
    """
    CREATE TABLE releases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        repo_id INTEGER NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
        version VARCHAR(255) NOT NULL,
        published_at DATETIME,
        is_prerelease BOOLEAN NOT NULL DEFAULT 0,
        source_url VARCHAR(1024),
        raw_body TEXT,
        raw_hash VARCHAR(64),
        body_source VARCHAR(16) NOT NULL DEFAULT 'none',
        is_baseline BOOLEAN NOT NULL DEFAULT 0,
        fetched_at DATETIME NOT NULL,
        CONSTRAINT uq_releases_repo_version UNIQUE (repo_id, version)
    )
    """,
    "CREATE INDEX ix_releases_repo_published ON releases (repo_id, published_at DESC)",
    "CREATE INDEX ix_releases_repo_id ON releases (repo_id)",
    """
    CREATE TABLE audits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        release_id INTEGER NOT NULL UNIQUE REFERENCES releases(id) ON DELETE CASCADE,
        prompt_version VARCHAR(32),
        model VARCHAR(128),
        draft_json TEXT,
        draft_md TEXT,
        final_md TEXT,
        status VARCHAR(16) NOT NULL DEFAULT 'draft',
        confidence VARCHAR(16),
        high_risk BOOLEAN NOT NULL DEFAULT 0,
        risk_flags_json TEXT,
        tokens_in INTEGER NOT NULL DEFAULT 0,
        tokens_out INTEGER NOT NULL DEFAULT 0,
        cost_usd FLOAT NOT NULL DEFAULT 0,
        error TEXT,
        review_note TEXT,
        reviewed_at DATETIME,
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL
    )
    """,
    "CREATE INDEX ix_audits_status_updated ON audits (status, updated_at DESC)",
    "CREATE INDEX ix_audits_release_id ON audits (release_id)",
    "CREATE INDEX ix_audits_updated_at ON audits (updated_at DESC)",
    """
    CREATE TABLE runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        repo_id INTEGER NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
        trigger VARCHAR(16) NOT NULL,
        started_at DATETIME NOT NULL,
        finished_at DATETIME,
        status VARCHAR(16) NOT NULL,
        route VARCHAR(32),
        fetched_count INTEGER NOT NULL DEFAULT 0,
        new_count INTEGER NOT NULL DEFAULT 0,
        deferred_count INTEGER NOT NULL DEFAULT 0,
        error TEXT,
        meta_json TEXT
    )
    """,
    "CREATE INDEX ix_runs_repo_started ON runs (repo_id, started_at DESC)",
    "CREATE INDEX ix_runs_started_at ON runs (started_at DESC)",
    """
    CREATE TABLE jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind VARCHAR(32) NOT NULL,
        payload_json TEXT NOT NULL,
        status VARCHAR(16) NOT NULL DEFAULT 'queued',
        priority INTEGER NOT NULL DEFAULT 0,
        dedupe_key VARCHAR(255),
        attempts INTEGER NOT NULL DEFAULT 0,
        available_at DATETIME NOT NULL,
        leased_until DATETIME,
        last_error TEXT,
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL
    )
    """,
    "CREATE INDEX ix_jobs_status_available ON jobs (status, available_at)",
    "CREATE INDEX ix_jobs_status_kind ON jobs (status, kind)",
    (
        "CREATE UNIQUE INDEX uq_jobs_active_dedupe ON jobs (kind, dedupe_key) "
        "WHERE status IN ('queued', 'running') AND dedupe_key IS NOT NULL"
    ),
    """
    CREATE TABLE sessions (
        id VARCHAR(64) PRIMARY KEY,
        created_at DATETIME NOT NULL,
        last_seen_at DATETIME NOT NULL,
        expires_at DATETIME NOT NULL,
        absolute_expires_at DATETIME NOT NULL,
        elevated_until DATETIME,
        csrf_token VARCHAR(128) NOT NULL,
        ip VARCHAR(64),
        user_agent TEXT,
        revoked_at DATETIME
    )
    """,
    """
    CREATE TABLE auth_state (
        id INTEGER PRIMARY KEY,
        totp_last_used_step INTEGER,
        password_hash TEXT,
        password_fingerprint VARCHAR(128),
        updated_at DATETIME NOT NULL
    )
    """,
    """
    CREATE TABLE secrets (
        name VARCHAR(64) PRIMARY KEY,
        ciphertext TEXT NOT NULL,
        nonce VARCHAR(64) NOT NULL,
        meta_json TEXT,
        updated_at DATETIME NOT NULL,
        last_used_at DATETIME
    )
    """,
    """
    CREATE TABLE settings (
        key VARCHAR(64) PRIMARY KEY,
        value_json TEXT NOT NULL,
        updated_at DATETIME NOT NULL
    )
    """,
    """
    CREATE TABLE audit_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts DATETIME NOT NULL,
        session_id VARCHAR(32),
        ip VARCHAR(64),
        action VARCHAR(64) NOT NULL,
        target VARCHAR(255),
        detail_json TEXT,
        result VARCHAR(16) NOT NULL DEFAULT 'success'
    )
    """,
    "CREATE INDEX ix_audit_log_ts ON audit_log (ts DESC)",
    "CREATE INDEX ix_audit_log_action ON audit_log (action)",
    """
    CREATE TABLE llm_calls (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts DATETIME NOT NULL,
        purpose VARCHAR(32) NOT NULL,
        release_id INTEGER,
        model VARCHAR(128),
        prompt_version VARCHAR(32),
        prompt_tokens INTEGER NOT NULL DEFAULT 0,
        completion_tokens INTEGER NOT NULL DEFAULT 0,
        cost_usd FLOAT NOT NULL DEFAULT 0,
        duration_ms INTEGER NOT NULL DEFAULT 0,
        status VARCHAR(16) NOT NULL,
        error TEXT
    )
    """,
    "CREATE INDEX ix_llm_calls_ts ON llm_calls (ts)",
    """
    CREATE TABLE llm_cache (
        key VARCHAR(64) PRIMARY KEY,
        response_json TEXT NOT NULL,
        created_at DATETIME NOT NULL
    )
    """,
    (
        "CREATE VIRTUAL TABLE search_fts USING fts5("
        "release_id UNINDEXED, repo_id UNINDEXED, repo, version, text, tokenize='trigram')"
    ),
]


def upgrade(conn: Connection) -> None:
    for statement in _STATEMENTS:
        conn.exec_driver_sql(statement)
