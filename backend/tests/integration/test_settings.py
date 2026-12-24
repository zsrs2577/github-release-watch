"""设置读写、校验、敏感键 elevate、密钥只写、环境变量种子与 LLM 测试接口。"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from app.core.config import AppSettings
from app.db.models import LlmCall, Secret, Setting
from app.services import settings as settings_service
from app.version import get_version
from conftest import ADMIN_PW, auth_headers, expire_elevation, fresh_totp, login

EXPECTED_VALUE_KEYS = {
    "repo_check_interval_minutes",
    "repo_check_jitter_percent",
    "baseline_entries",
    "max_new_versions_per_run",
    "default_channel",
    "default_source_strategy",
    "scheduler_enabled",
    "scheduler_poll_seconds",
    "fetch_concurrency",
    "llm_concurrency",
    "job_lease_seconds",
    "job_max_attempts",
    "version_refetch_max_attempts",
    "repo_move_long_press_ms",
    "github_oauth_client_id",
    "github_oauth_scopes",
    "github_request_timeout_seconds",
    "github_request_retries",
    "github_request_interval_seconds",
    "github_proxy",
    "llm_base_url",
    "llm_model",
    "llm_temperature",
    "llm_timeout_seconds",
    "llm_max_output_tokens",
    "llm_max_input_chars",
    "llm_retries",
    "llm_auto_audit",
    "llm_daily_token_budget",
    "llm_quiet_hours_enabled",
    "llm_quiet_hours",
    "llm_price_input_per_million",
    "llm_price_output_per_million",
    "llm_proxy",
    "package_targets",
    "review_auto_approve_enabled",
    "review_auto_approve_min_confidence",
    "review_auto_approve_skip_high_risk",
    "review_auto_retry_enabled",
    "review_auto_retry_max_rounds",
    "session_days",
    "session_max_days",
    "elevate_minutes",
    "login_max_attempts",
    "login_window_seconds",
    "public_base_url",
    "trust_proxy_headers",
    "cookie_secure",
    "timezone",
}


def test_settings_response_structure(client, settings) -> None:
    csrf = login(client, settings)
    response = client.get("/api/settings")
    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {"values", "secrets", "defaults", "sensitive_keys", "meta"}
    assert set(body["values"].keys()) == EXPECTED_VALUE_KEYS
    assert set(body["defaults"].keys()) == EXPECTED_VALUE_KEYS
    assert body["values"]["repo_check_interval_minutes"] == 60
    assert body["values"]["repo_move_long_press_ms"] == 300
    assert body["defaults"]["repo_move_long_press_ms"] == 300
    assert body["values"]["baseline_entries"] == 10
    assert body["values"]["max_new_versions_per_run"] == 300
    assert body["values"]["default_channel"] == "stable"
    assert body["values"]["default_source_strategy"] == "auto"
    assert body["values"]["scheduler_enabled"] is True
    assert body["values"]["scheduler_poll_seconds"] == 5
    assert body["values"]["fetch_concurrency"] == 2
    assert body["values"]["llm_concurrency"] == 3
    assert body["values"]["job_lease_seconds"] == 600
    assert body["values"]["job_max_attempts"] == 3
    assert body["values"]["github_oauth_scopes"] == "read:user"
    assert body["values"]["github_request_timeout_seconds"] == 20
    assert body["values"]["github_request_retries"] == 2
    # 测试夹具把请求间隔种子设为 0，避免调度/抓取测试变慢；默认值仍为 1 秒。
    assert body["values"]["github_request_interval_seconds"] == 0
    assert body["defaults"]["github_request_interval_seconds"] == 1.0
    assert body["values"]["llm_temperature"] == 0.2
    assert body["values"]["llm_timeout_seconds"] == 120
    assert body["values"]["llm_max_output_tokens"] == 4096
    assert body["values"]["llm_max_input_chars"] == 80000
    assert body["values"]["package_targets"] == [
        {"label": "Windows x64", "platform": "windows", "arch": "x64"},
        {"label": "Ubuntu/Debian x86_64", "platform": "linux", "arch": "x64"},
    ]
    assert body["values"]["llm_retries"] == 3
    assert body["values"]["llm_auto_audit"] is True
    assert body["values"]["llm_daily_token_budget"] == 0
    assert body["values"]["review_auto_approve_enabled"] is False
    assert body["values"]["review_auto_approve_min_confidence"] == "high"
    assert body["values"]["review_auto_approve_skip_high_risk"] is True
    assert body["values"]["review_auto_retry_enabled"] is True
    assert body["values"]["review_auto_retry_max_rounds"] == 0
    assert body["values"]["version_refetch_max_attempts"] == 2
    assert body["values"]["session_days"] == 30
    assert body["values"]["session_max_days"] == 90
    assert body["values"]["elevate_minutes"] == 5
    assert body["values"]["login_max_attempts"] == 5
    assert body["values"]["login_window_seconds"] == 300
    assert body["values"]["cookie_secure"] == "auto"
    assert body["values"]["timezone"] == "Asia/Shanghai"
    assert body["defaults"]["repo_check_interval_minutes"] == 60
    assert body["secrets"] == {"llm_api_key": False, "github_oauth_client_secret": False}
    assert body["sensitive_keys"] == [
        "llm_api_key",
        "llm_base_url",
        "llm_proxy",
        "github_proxy",
        "github_oauth_client_secret",
        "public_base_url",
        "trust_proxy_headers",
        "cookie_secure",
    ]
    meta = body["meta"]
    for key in (
        "version",
        "password_source",
        "password_env_override",
        "password_rotate_allowed",
        "password_file_exists",
        "totp_configured",
        "llm_configured",
        "github_oauth",
        "data_dir",
        "listening",
    ):
        assert key in meta
    assert meta["version"] == get_version()
    assert meta["password_source"] == "env_plain"
    assert meta["llm_configured"] is False
    assert meta["totp_configured"] is True
    assert meta["data_dir"] == str(settings.data_dir)
    assert meta["listening"] == {"host": "0.0.0.0", "port": 8000}
    oauth = meta["github_oauth"]
    assert set(oauth.keys()) == {
        "configured",
        "connected",
        "login",
        "avatar_url",
        "scopes",
        "connected_at",
        "expires_at",
        "refresh_supported",
        "callback_url",
    }
    assert oauth["callback_url"].endswith("/api/github/oauth/callback")
    # 不泄漏密钥/密码
    dumped = response.text
    assert ADMIN_PW not in dumped
    assert Path(settings.totp_file).read_text().strip() not in dumped


def test_update_non_sensitive_and_persist(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    payload = {
        "repo_check_interval_minutes": 30,
        "repo_check_jitter_percent": 10,
        "baseline_entries": 5,
        "max_new_versions_per_run": 50,
        "default_channel": "any",
        "default_source_strategy": "tags",
        "scheduler_enabled": False,
        "scheduler_poll_seconds": 9,
        "fetch_concurrency": 3,
        "llm_concurrency": 4,
        "job_lease_seconds": 120,
        "job_max_attempts": 2,
        "version_refetch_max_attempts": 3,
        "github_oauth_client_id": "cid",
        "github_oauth_scopes": "read:user repo",
        "github_request_timeout_seconds": 30,
        "github_request_retries": 1,
        "github_request_interval_seconds": 2.5,
        "llm_model": "m1",
        "llm_temperature": 0.7,
        "llm_timeout_seconds": 60,
        "llm_max_output_tokens": 1024,
        "llm_max_input_chars": 5000,
        "llm_retries": 1,
        "llm_auto_audit": False,
        "llm_daily_token_budget": 1000,
        "llm_price_input_per_million": 1.5,
        "llm_price_output_per_million": 2.5,
        "review_auto_approve_enabled": True,
        "review_auto_approve_min_confidence": "medium",
        "review_auto_approve_skip_high_risk": False,
        "review_auto_retry_enabled": False,
        "review_auto_retry_max_rounds": 5,
        "session_days": 7,
        "session_max_days": 14,
        "elevate_minutes": 3,
        "login_max_attempts": 8,
        "login_window_seconds": 120,
        "package_targets": [
            {"label": "Windows x64", "platform": "windows", "arch": "x64"},
            {"label": "Ubuntu/Debian ARM64", "platform": "linux", "arch": "arm64"},
        ],
        "timezone": "UTC",
    }
    response = client.put("/api/settings", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    values = response.json()["values"]
    for key, value in payload.items():
        assert values[key] == value, key
    assert response.json()["defaults"]["repo_check_interval_minutes"] == 60
    again = client.get("/api/settings").json()
    for key, value in payload.items():
        assert again["values"][key] == value
    assert again["meta"]["version"] == get_version()


def test_update_partial_keeps_other_values(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"repo_check_interval_minutes": 45})
    response = client.put("/api/settings", headers=headers, json={"default_channel": "any"})
    assert response.status_code == 200
    values = response.json()["values"]
    assert values["repo_check_interval_minutes"] == 45
    assert values["default_channel"] == "any"


@pytest.mark.parametrize(
    "payload",
    [
        {"unknown_key": 1},
        {"repo_check_interval_minutes": 1},
        {"repo_check_interval_minutes": 999999},
        {"repo_check_interval_minutes": "60"},
        {"repo_check_interval_minutes": True},
        {"repo_check_interval_minutes": None},
        {"default_channel": "beta"},
        {"default_source_strategy": "rss"},
        {"repo_check_jitter_percent": 31},
        {"llm_temperature": 3},
        {"review_auto_retry_max_rounds": -1},
        {"review_auto_retry_max_rounds": 101},
        {"version_refetch_max_attempts": -1},
        {"version_refetch_max_attempts": 11},
        {"timezone": "Mars/Olympus"},
        {"llm_base_url": "ftp://llm"},
        {"llm_base_url": "http://example.com/v1"},
        {"llm_base_url": "https://192.168.1.20/v1"},
        {"llm_base_url": "http://user:pass@example.com/v1"},
        {"public_base_url": "not-a-url"},
        {"github_proxy": "socks5://127.0.0.1:1080"},
        {"trust_proxy_headers": "yes"},
        {"llm_api_key": ""},
        {"llm_api_key": 123},
        {"repo_check_interval_minutes": 60.5},
        {"repo_move_long_press_ms": 50},
        {"repo_move_long_press_ms": 2001},
        {"repo_move_long_press_ms": 300.5},
        {"package_targets": []},
        {"package_targets": [{"label": "Bad", "platform": "linux", "arch": "mips"}]},
        {"package_targets": [{"label": "", "platform": "linux", "arch": "x64"}]},
    ],
)
def test_update_validation_errors(client, settings, payload) -> None:
    headers = auth_headers(login(client, settings))
    if any(k in settings_service.sensitive_keys() for k in payload):
        # 敏感键会先触发 elevate（除 llm_api_key 为空字符串场景，见下）
        response = client.put("/api/settings", headers=headers, json=payload)
        if "llm_api_key" in payload or "llm_base_url" in payload or "public_base_url" in payload or "github_proxy" in payload or "trust_proxy_headers" in payload:
            # 会话登录后处于 elevate 窗口内
            assert response.status_code == 422, response.text
        else:
            assert response.status_code == 422
    else:
        response = client.put("/api/settings", headers=headers, json=payload)
        assert response.status_code == 422, response.text
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    if "unknown_key" in payload:
        assert body["error"]["details"][0]["key"] == "unknown_key"


def test_update_invalid_body_type(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    response = client.put("/api/settings", headers=headers, json=[1, 2])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_sensitive_requires_elevate(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    expire_elevation(client)
    for payload in (
        {"llm_base_url": "https://api.openai.com/v1"},
        {"llm_api_key": "sk-test-khva-123456"},
        {"llm_proxy": "http://127.0.0.1:7890"},
        {"github_proxy": "http://127.0.0.1:7890"},
        {"github_oauth_client_secret": "sec"},
        {"public_base_url": "https://monitor.example.com"},
        {"trust_proxy_headers": True},
        {"cookie_secure": "always"},
    ):
        response = client.put("/api/settings", headers=headers, json=payload)
        assert response.status_code == 403, (payload, response.text)
        assert response.json()["error"]["code"] == "ELEVATE_REQUIRED"


def test_secret_write_only_lifecycle(app_factory, tmp_path) -> None:
    client, settings = app_factory()
    headers = auth_headers(login(client, settings))
    plain = "sk-secret-khva-000111222"
    response = client.put("/api/settings", headers=headers, json={"llm_api_key": plain})
    assert response.status_code == 200
    body = response.json()
    assert body["secrets"]["llm_api_key"] is True
    assert "llm_api_key" not in body["values"]
    assert plain not in response.text
    with client.app.state.runtime.session() as db:
        row = db.get(Secret, "llm_api_key")
        assert row is not None
        assert plain not in row.ciphertext
        assert plain not in (row.nonce or "")
        from app.services import secrets as secrets_service

        assert secrets_service.get_secret_value(db, client.app.state.runtime, "llm_api_key") == plain
    # 省略密钥不变
    r2 = client.put("/api/settings", headers=headers, json={"llm_model": "gpt-test"})
    assert r2.status_code == 200
    assert r2.json()["secrets"]["llm_api_key"] is True
    # null 清除
    r3 = client.put("/api/settings", headers=headers, json={"llm_api_key": None})
    assert r3.status_code == 200
    assert r3.json()["secrets"]["llm_api_key"] is False
    with client.app.state.runtime.session() as db:
        assert db.get(Secret, "llm_api_key") is None
    assert plain not in r3.text


def test_llm_configured_meta(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    assert client.get("/api/settings").json()["meta"]["llm_configured"] is False
    client.put("/api/settings", headers=headers, json={"llm_base_url": "https://api.openai.com/v1", "llm_model": "gpt"})
    assert client.get("/api/settings").json()["meta"]["llm_configured"] is False
    client.put("/api/settings", headers=headers, json={"llm_api_key": "sk-test-111"})
    assert client.get("/api/settings").json()["meta"]["llm_configured"] is True
    client.put("/api/settings", headers=headers, json={"llm_model": ""})
    assert client.get("/api/settings").json()["meta"]["llm_configured"] is False
    client.put("/api/settings", headers=headers, json={"llm_model": "gpt", "llm_api_key": None})
    assert client.get("/api/settings").json()["meta"]["llm_configured"] is False


def test_llm_base_url_private_allowed_when_configured(app_factory) -> None:
    client, settings = app_factory(allow_private_llm=True)
    headers = auth_headers(login(client, settings))
    response = client.put("/api/settings", headers=headers, json={"llm_base_url": "http://127.0.0.1:9000/v1"})
    assert response.status_code == 200
    assert response.json()["values"]["llm_base_url"] == "http://127.0.0.1:9000/v1"


def test_github_oauth_meta_and_callback_url(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"public_base_url": "https://monitor.example.com"})
    meta = client.get("/api/settings").json()["meta"]["github_oauth"]
    assert meta["callback_url"] == "https://monitor.example.com/api/github/oauth/callback"
    assert meta["configured"] is False
    client.put(
        "/api/settings",
        headers=headers,
        json={"github_oauth_client_id": "cid", "github_oauth_client_secret": "csecret"},
    )
    meta = client.get("/api/settings").json()["meta"]["github_oauth"]
    assert meta["configured"] is True
    assert meta["connected"] is False
    dumped = client.get("/api/settings").text
    assert "csecret" not in dumped


def test_env_seed_only_when_missing(app_factory, tmp_path) -> None:
    shared = tmp_path / "seeded"
    c1, s1 = app_factory(
        data_dir=shared,
        seed_settings={"repo_check_interval_minutes": "35", "default_channel": "any", "bad": "x"},
    )
    headers = auth_headers(login(c1, s1))
    values = c1.get("/api/settings").json()["values"]
    assert values["repo_check_interval_minutes"] == 35
    assert values["default_channel"] == "any"
    # 保存后不再被环境种子覆盖
    assert c1.put("/api/settings", headers=headers, json={"repo_check_interval_minutes": 45}).status_code == 200
    c2, s2 = app_factory(
        data_dir=shared,
        seed_settings={"repo_check_interval_minutes": "99", "baseline_entries": "4"},
    )
    headers2 = auth_headers(login(c2, s2))
    values2 = c2.get("/api/settings").json()["values"]
    assert values2["repo_check_interval_minutes"] == 45
    assert values2["baseline_entries"] == 4
    assert values2["default_channel"] == "any"


def test_env_seed_invalid_value_ignored(app_factory) -> None:
    client, settings = app_factory(seed_settings={"repo_check_interval_minutes": "abc"})
    headers = auth_headers(login(client, settings))
    assert client.get("/api/settings").json()["values"]["repo_check_interval_minutes"] == 60


def test_settings_from_env(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path / "envdata"))
    monkeypatch.setenv("APP_HOST", "127.0.0.1")
    monkeypatch.setenv("APP_PORT", "9090")
    monkeypatch.setenv("APP_TZ", "UTC")
    monkeypatch.setenv("APP_PASSWORD", "env-admin-pw-21")
    monkeypatch.setenv("APP_SESSION_DAYS", "12")
    monkeypatch.setenv("APP_REPO_CHECK_INTERVAL_MINUTES", "15")
    monkeypatch.setenv("APP_LOG_LEVEL", "debug")
    monkeypatch.setenv("APP_MASTER_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    settings = AppSettings.from_env()
    assert settings.host == "127.0.0.1"
    assert settings.port == 9090
    assert settings.timezone == "UTC"
    assert settings.admin_password == "env-admin-pw-21"
    assert settings.seed_settings["session_days"] == "12"
    assert settings.seed_settings["repo_check_interval_minutes"] == "15"
    assert settings.seed_settings["timezone"] == "UTC"
    assert "llm_api_key" not in settings.seed_settings
    assert settings.log_level == "DEBUG"
    assert settings.master_key
    assert settings.admin_password_file == tmp_path / "envdata" / "admin_password"
    assert settings.totp_file == tmp_path / "envdata" / "totp_secret"


def test_live_effect_scheduler_settings(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"scheduler_poll_seconds": 9, "scheduler_enabled": False})
    status = client.get("/api/status").json()
    assert status["scheduler"]["poll_seconds"] == 9
    assert status["scheduler"]["enabled"] is False
    client.put("/api/settings", headers=headers, json={"scheduler_enabled": True, "scheduler_poll_seconds": 2})
    status = client.get("/api/status").json()
    assert status["scheduler"]["enabled"] is True
    assert status["scheduler"]["poll_seconds"] == 2


def test_llm_test_endpoint_requires_elevate(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    expire_elevation(client)
    response = client.post("/api/settings/llm/test", headers=headers, json={})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ELEVATE_REQUIRED"


def test_llm_test_endpoint_unconfigured(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    response = client.post("/api/settings/llm/test", headers=headers, json={})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "LLM_NOT_CONFIGURED"


def test_llm_test_endpoint_override_and_success(app_factory) -> None:
    calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body)
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "choices": [{"message": {"role": "assistant", "content": "OK"}}],
                "usage": {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9},
            },
        )

    client, settings = app_factory(llm_transport=httpx.MockTransport(handler))
    headers = auth_headers(login(client, settings))
    response = client.post(
        "/api/settings/llm/test",
        headers=headers,
        json={
            "base_url": "https://llm.test/v1",
            "model": "override-model",
            "api_key": "sk-override-khva-1",
            "temperature": 0.1,
            "timeout_seconds": 30,
            "max_output_tokens": 256,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["model"] == "override-model"
    assert body["reply"] == "OK"
    assert body["usage"] == {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9}
    assert isinstance(body["latency_ms"], int)
    assert len(calls) == 1
    sent = calls[0]
    assert sent["model"] == "override-model"
    assert sent["temperature"] == 0.1
    assert sent["max_tokens"] == 256
    # 覆盖项不落库
    saved = client.get("/api/settings").json()
    assert saved["values"]["llm_base_url"] == ""
    assert saved["values"]["llm_model"] == ""
    assert saved["secrets"]["llm_api_key"] is False
    with client.app.state.runtime.session() as db:
        rows = db.query(LlmCall).all()
        assert len(rows) == 1
        assert rows[0].purpose == "test"
        assert rows[0].status == "success"
        assert rows[0].prompt_tokens == 7
    logs = client.get("/api/audit-log", params={"action": "llm.test"}).json()
    assert logs["total"] == 1
    assert logs["items"][0]["result"] == "success"
    assert "sk-override-khva-1" not in json.dumps(logs, ensure_ascii=False)


def test_llm_test_endpoint_upstream_error(app_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="upstream boom")

    client, settings = app_factory(llm_transport=httpx.MockTransport(handler))
    headers = auth_headers(login(client, settings))
    response = client.post(
        "/api/settings/llm/test",
        headers=headers,
        json={"base_url": "https://llm.test/v1", "model": "m", "api_key": "sk-khva-0001"},
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "UPSTREAM_ERROR"
    logs = client.get("/api/audit-log", params={"action": "llm.test"}).json()
    assert logs["total"] == 1
    assert logs["items"][0]["result"] == "failure"


def test_llm_test_endpoint_invalid_override(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    response = client.post(
        "/api/settings/llm/test",
        headers=headers,
        json={"base_url": "https://llm.test/v1", "model": "m", "api_key": "k", "temperature": 5},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_github_test_endpoint_requires_elevate(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    expire_elevation(client)
    response = client.post("/api/settings/github/test", headers=headers, json={})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ELEVATE_REQUIRED"


def test_github_test_endpoint_reports_each_site(app_factory) -> None:
    seen: list[str] = []
    git_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        host = request.url.host
        if host == "api.github.com":
            return httpx.Response(200, json={"rate": {"remaining": 4900}})
        if host == "github.com" and request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *")
        if host == "raw.githubusercontent.com":
            return httpx.Response(200, text="# readme")
        return httpx.Response(404, text="not found")

    def git(owner: str, repo: str, proxy: str | None, timeout: float):
        git_seen.append(f"{owner}/{repo}")
        return ["HEAD"], "1 tags"

    client, settings = app_factory(
        github_transport=httpx.MockTransport(handler),
        git_ls_remote_hook=git,
    )
    headers = auth_headers(login(client, settings))
    response = client.post("/api/settings/github/test", headers=headers, json={})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["proxy"] is None and body["proxy_from_form"] is False
    assert body["checked_at"]
    checks = {item["key"]: item for item in body["checks"]}
    assert set(checks) == {"api", "web", "raw", "git"}
    assert all(item["ok"] for item in checks.values())
    assert checks["api"]["status_code"] == 200
    assert checks["git"]["ok"] is True
    assert git_seen == ["octocat/Hello-World"]
    assert any(url.endswith("/rate_limit") for url in seen)
    assert any(url.endswith("/robots.txt") for url in seen)
    # 不落库设置、不泄漏任何表单/密钥值
    saved = client.get("/api/settings").json()
    assert saved["values"]["github_proxy"] == ""
    logs = client.get("/api/audit-log", params={"action": "github.test"}).json()
    assert logs["total"] == 1
    assert logs["items"][0]["result"] == "success"


def test_github_test_endpoint_uses_form_proxy_and_reports_failures(app_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com":
            return httpx.Response(500, text="upstream boom")
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="ok")
        return httpx.Response(200, text="# readme")

    client, settings = app_factory(
        github_transport=httpx.MockTransport(handler),
        git_ls_remote_hook=lambda *args: (None, "fatal: unable to access repository"),
    )
    headers = auth_headers(login(client, settings))
    response = client.post(
        "/api/settings/github/test",
        headers=headers,
        json={"proxy": "http://user:pass@127.0.0.1:7890", "timeout_seconds": 15},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is False
    assert body["proxy"] == "http://***:***@127.0.0.1:7890"
    assert body["proxy_from_form"] is True
    assert body["timeout_seconds"] == 15
    checks = {item["key"]: item for item in body["checks"]}
    assert checks["api"]["ok"] is False
    assert checks["api"]["error"]
    assert checks["web"]["ok"] is True
    assert checks["git"]["ok"] is False
    assert "unable to access" in (checks["git"]["error"] or "")
    assert "pass" not in json.dumps(body, ensure_ascii=False)
    logs = client.get("/api/audit-log", params={"action": "github.test"}).json()
    assert logs["items"][0]["result"] == "failure"
    saved = client.get("/api/settings").json()
    assert saved["values"]["github_proxy"] == ""


def test_github_test_endpoint_invalid_proxy(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    response = client.post(
        "/api/settings/github/test",
        headers=headers,
        json={"proxy": "socks5://127.0.0.1:1080"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
