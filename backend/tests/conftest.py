"""pytest 公共夹具：隔离 data dir、禁用调度器线程、离线 mock 注入。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import pyotp
import pytest
from fastapi.testclient import TestClient

from app.core.config import AppSettings
from app.core.timeutil import parse_iso, utcnow
from app.db.models import Audit, AuthState, Release, SessionRecord
from app.main import create_app
from app.services import search

ADMIN_PW = "test-admin-pw-9472"


def _prepare_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><head><title>GRW</title></head>"
        "<body><div id=\"app\">SPA</div><script type=\"module\" src=\"/assets/app.js\"></script></body></html>",
        encoding="utf-8",
    )
    (assets / "app.js").write_text("console.log('grw');\n", encoding="utf-8")
    return dist


def build_settings(tmp_path: Path, **overrides: Any) -> AppSettings:
    dist = overrides.pop("frontend_dist", _prepare_dist(tmp_path))
    data_dir = overrides.pop("data_dir", tmp_path / "data")
    defaults: dict[str, Any] = {
        "data_dir": data_dir,
        "admin_password": ADMIN_PW,
        "start_scheduler": False,
        "log_to_file": False,
        "frontend_dist": dist,
        # 测试不访问真实 GitHub，置 0 避免每两次请求之间 sleep；生产默认 1 秒。
        "seed_settings": {"github_request_interval_seconds": "0"},
    }
    defaults.update(overrides)
    return AppSettings(**defaults)


@pytest.fixture
def app_factory(tmp_path: Path):
    """返回 ``open_app(**overrides) -> (TestClient, AppSettings)``，测试结束自动退出。"""

    clients: list[TestClient] = []

    def _open(**overrides: Any) -> tuple[TestClient, AppSettings]:
        settings = build_settings(tmp_path, **overrides)
        client = TestClient(create_app(settings))
        client.__enter__()
        client.settings = settings  # type: ignore[attr-defined]
        clients.append(client)
        return client, settings

    yield _open
    for client in reversed(clients):
        try:
            client.__exit__(None, None, None)
        except Exception:  # pragma: no cover
            pass


@pytest.fixture
def open_app(app_factory):
    return app_factory


@pytest.fixture
def client_settings(app_factory):
    return app_factory()


@pytest.fixture
def client(client_settings):
    return client_settings[0]


@pytest.fixture
def settings(client_settings):
    return client_settings[1]


# ---------------------------------------------------------------------------
# 认证辅助
# ---------------------------------------------------------------------------


def read_totp_secret(settings: AppSettings) -> str:
    return Path(settings.totp_file).read_text(encoding="utf-8").strip()


def totp_now(settings: AppSettings) -> str:
    return pyotp.TOTP(read_totp_secret(settings)).now()


def reset_totp_replay(client: TestClient) -> None:
    runtime = client.app.state.runtime
    with runtime.session() as db:
        state = db.get(AuthState, 1)
        if state is not None:
            state.totp_last_used_step = None
        else:
            db.add(AuthState(id=1, totp_last_used_step=None, updated_at=utcnow()))


def fresh_totp(client: TestClient, settings: AppSettings) -> str:
    reset_totp_replay(client)
    return totp_now(settings)


def read_admin_password(settings: AppSettings) -> str:
    return Path(settings.admin_password_file).read_text(encoding="utf-8").strip()


def login(
    client: TestClient,
    settings: AppSettings,
    *,
    password: str | None = None,
    totp: str | None = None,
    reset_replay: bool = True,
) -> str:
    """登录并返回 csrf_token。"""

    if reset_replay:
        reset_totp_replay(client)
    if password is None:
        password = settings.admin_password or read_admin_password(settings)
    if totp is None:
        totp = totp_now(settings)
    response = client.post(
        "/api/auth/login",
        json={"password": password, "totp": totp},
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def auth_headers(csrf: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf}


def expire_elevation(client: TestClient) -> None:
    runtime = client.app.state.runtime
    with runtime.session() as db:
        for record in db.query(SessionRecord).all():
            record.elevated_until = None
        db.flush()


def login_headers(client: TestClient, settings: AppSettings) -> dict[str, str]:
    return auth_headers(login(client, settings))


# ---------------------------------------------------------------------------
# 数据种子辅助
# ---------------------------------------------------------------------------


def create_repo(
    client: TestClient,
    headers: dict[str, str],
    *,
    url: str = "https://github.com/acme/app",
    **payload: Any,
) -> dict:
    body = {"url": url, **payload}
    response = client.post("/api/repos", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def seed_release(
    client: TestClient,
    repo_id: int,
    version: str,
    *,
    published_at: str | None = None,
    raw_body: str = "release notes body",
    is_prerelease: bool = False,
    audit_status: str | None = None,
    high_risk: bool = False,
    confidence: str | None = "high",
    draft_md: str | None = None,
    final_md: str | None = None,
    risk_flags: dict[str, bool] | None = None,
    review_note: str | None = None,
    body_source: str = "api",
    is_baseline: bool = False,
) -> int:
    """直接向数据库写入 release + 可选 audit 并同步 FTS；返回 release id。"""

    runtime = client.app.state.runtime
    now = utcnow()
    with runtime.session() as db:
        release = Release(
            repo_id=repo_id,
            version=version,
            published_at=parse_iso(published_at) if isinstance(published_at, str) else published_at,
            is_prerelease=is_prerelease,
            source_url=f"https://github.com/acme/app/releases/tag/{version}",
            raw_body=raw_body,
            raw_hash=None,
            body_source=body_source,
            is_baseline=is_baseline,
            fetched_at=now,
        )
        db.add(release)
        db.flush()
        if audit_status is not None:
            flags = risk_flags or {"breaking": False, "security": False, "major": False}
            if high_risk and not any(flags.values()):
                flags = {"breaking": True, "security": False, "major": False}
            audit = Audit(
                release_id=release.id,
                prompt_version="audit_v3",
                model="mock-model",
                draft_json=json.dumps(
                    {
                        "summary": f"{version} 的核心版本概要",
                        "no_user_visible_changes": False,
                        "confidence": confidence or "high",
                        "risk": flags,
                        "items": [{"category": "功能", "text_zh": f"{version} 新增功能"}],
                        "notes": "",
                    },
                    ensure_ascii=False,
                ),
                draft_md=draft_md if draft_md is not None else f"## {version} · 2026-12-16\n\n- **功能**：{version} 新增功能\n",
                final_md=final_md,
                status=audit_status,
                confidence=confidence,
                high_risk=high_risk or any(flags.values()),
                risk_flags_json=json.dumps(flags, ensure_ascii=False),
                tokens_in=10,
                tokens_out=5,
                cost_usd=0.0,
                error=None,
                review_note=review_note,
                reviewed_at=now if audit_status in ("approved", "rejected") else None,
                created_at=now,
                updated_at=now,
            )
            db.add(audit)
            db.flush()
        search.reindex_release(db, release.id)
        return release.id
