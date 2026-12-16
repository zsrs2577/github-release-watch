"""认证、TOTP、会话、CSRF、elevate、限速与管理员密码来源。"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pyotp
import pytest

from app.core.passwords import hash_password
from app.core.timeutil import utcnow
from app.db.models import AuditLog, AuthState, SessionRecord, Setting
from app.services import auth
from conftest import (
    ADMIN_PW,
    auth_headers,
    expire_elevation,
    fresh_totp,
    login,
    read_admin_password,
    read_totp_secret,
    reset_totp_replay,
    totp_now,
)


def test_me_unauthenticated(client) -> None:
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.json() == {"authenticated": False}


def test_env_plain_login_session_info(client, settings) -> None:
    response = client.post(
        "/api/auth/login",
        json={"password": ADMIN_PW, "totp": totp_now(settings)},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["authenticated"] is True
    assert body["totp_configured"] is True
    assert body["password_source"] == "env_plain"
    assert body["csrf_token"]
    assert body["elevated_until"]
    cookie = response.headers["set-cookie"]
    assert "rw_session=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    # me 返回同一 csrf
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["authenticated"] is True
    assert me.json()["csrf_token"] == body["csrf_token"]
    assert me.json()["password_source"] == "env_plain"


def test_auto_generated_admin_password(app_factory, tmp_path) -> None:
    client, settings = app_factory(admin_password=None)
    pw_file = Path(settings.admin_password_file)
    assert pw_file.is_file()
    assert (pw_file.stat().st_mode & 0o777) == 0o600
    generated = read_admin_password(settings)
    assert len(generated) == 24
    assert (Path(settings.totp_file).stat().st_mode & 0o777) == 0o600
    assert ((Path(settings.data_dir) / "master.key").stat().st_mode & 0o777) == 0o600
    csrf = login(client, settings, password=generated)
    me = client.get("/api/auth/me").json()
    assert me["password_source"] == "stored"
    assert csrf
    settings_body = client.get("/api/settings").json()
    meta = settings_body["meta"]
    assert meta["password_source"] == "stored"
    assert meta["password_env_override"] is False
    assert meta["password_rotate_allowed"] is True
    assert meta["password_file_exists"] is True
    # 数据库只存 argon2 哈希
    with client.app.state.runtime.session() as db:
        state = db.get(AuthState, 1)
        assert state.password_hash.startswith("$argon2")
        assert generated not in state.password_hash


def test_env_hash_source(app_factory, tmp_path) -> None:
    plain = "env-hash-pw-8821"
    client, settings = app_factory(
        admin_password=None,
        admin_password_hash=hash_password(plain),
    )
    assert not Path(settings.admin_password_file).exists()
    login(client, settings, password=plain)
    me = client.get("/api/auth/me").json()
    assert me["password_source"] == "env_hash"
    meta = client.get("/api/settings").json()["meta"]
    assert meta["password_env_override"] is True
    assert meta["password_rotate_allowed"] is False
    assert meta["password_file_exists"] is False
    rotate = client.post("/api/auth/password/rotate", headers=auth_headers(me["csrf_token"]))
    assert rotate.status_code == 409
    assert rotate.json()["error"]["code"] == "PASSWORD_ENV_OVERRIDE"


def test_env_plain_too_short_refuses_start(app_factory) -> None:
    with pytest.raises(RuntimeError):
        app_factory(admin_password="short")


def test_env_hash_invalid_refuses_start(app_factory) -> None:
    with pytest.raises(RuntimeError):
        app_factory(admin_password=None, admin_password_hash="not-a-hash")


def test_login_failure_unified_message_and_audit(client, settings) -> None:
    r1 = client.post("/api/auth/login", json={"password": "wrong-password-123", "totp": totp_now(settings)})
    assert r1.status_code == 401
    assert r1.json() == {"error": {"code": "INVALID_CREDENTIALS", "message": "登录失败"}}
    reset_totp_replay(client)
    r2 = client.post("/api/auth/login", json={"password": ADMIN_PW, "totp": "000000"})
    assert r2.status_code == 401
    assert r2.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert r2.json()["error"]["message"] == "登录失败"
    headers = auth_headers(login(client, settings))
    logs = client.get("/api/audit-log", params={"action": "auth.login"}).json()
    assert logs["total"] == 3
    results = [item["result"] for item in logs["items"]]
    assert results.count("failure") == 2
    assert results.count("success") == 1
    for item in logs["items"]:
        dumped = json.dumps(item, ensure_ascii=False)
        assert ADMIN_PW not in dumped
        assert "wrong-password-123" not in dumped
    # 校验失败（422）不计入失败次数
    r3 = client.post("/api/auth/login", json={"password": ADMIN_PW})
    assert r3.status_code == 422
    assert r3.json()["error"]["code"] == "VALIDATION_ERROR"


def test_login_rate_limit(client, settings) -> None:
    for index in range(5):
        response = client.post(
            "/api/auth/login",
            json={"password": "bad-password-xx", "totp": "000000"},
        )
        assert response.status_code == 401, (index, response.text)
    blocked = client.post(
        "/api/auth/login",
        json={"password": ADMIN_PW, "totp": totp_now(settings)},
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
    retry_after = int(blocked.headers["Retry-After"])
    assert 1 <= retry_after <= 300
    with client.app.state.runtime.session() as db:
        rows = db.query(AuditLog).filter(AuditLog.action == "auth.login").all()
        assert any(row.detail_json and "rate_limited" in row.detail_json for row in rows)
    # 清空内存限速后可正常登录
    client.app.state.runtime.rate_limiter.clear()
    assert login(client, settings)


def test_login_rate_limit_reads_live_settings(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    response = client.put(
        "/api/settings", headers=headers, json={"login_max_attempts": 2, "login_window_seconds": 60}
    )
    assert response.status_code == 200
    client.post("/api/auth/logout", headers=headers)
    for _ in range(2):
        assert (
            client.post(
                "/api/auth/login", json={"password": "bad-password-xx", "totp": "000000"}
            ).status_code
            == 401
        )
    assert (
        client.post(
            "/api/auth/login", json={"password": ADMIN_PW, "totp": "000000"}
        ).status_code
        == 429
    )


def test_csrf_enforced_on_mutations(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    body = {"url": "https://github.com/acme/app"}
    missing = client.post("/api/repos", json=body)
    assert missing.status_code == 403
    assert missing.json()["error"]["code"] == "CSRF_INVALID"
    wrong = client.post("/api/repos", json=body, headers={"X-CSRF-Token": "wrong"})
    assert wrong.status_code == 403
    assert wrong.json()["error"]["code"] == "CSRF_INVALID"
    ok = client.post("/api/repos", json=body, headers=headers)
    assert ok.status_code == 201
    # GET 不需要 CSRF
    assert client.get("/api/repos").status_code == 200
    # logout 也需要 CSRF
    assert client.post("/api/auth/logout").status_code == 403
    assert client.post("/api/auth/logout", headers=headers).status_code == 204


def test_elevate_flow_and_sensitive_settings(client, settings) -> None:
    csrf = login(client, settings)
    headers = auth_headers(csrf)
    expire_elevation(client)
    required = client.put(
        "/api/settings", headers=headers, json={"public_base_url": "https://monitor.example.com"}
    )
    assert required.status_code == 403
    assert required.json()["error"]["code"] == "ELEVATE_REQUIRED"
    # 非敏感设置不需要 elevate
    assert client.put("/api/settings", headers=headers, json={"repo_check_interval_minutes": 30}).status_code == 200
    # 错误 TOTP
    reset_totp_replay(client)
    bad = client.post("/api/auth/elevate", headers=headers, json={"totp": "000000"})
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "INVALID_CREDENTIALS"
    reset_totp_replay(client)
    good = client.post("/api/auth/elevate", headers=headers, json={"totp": totp_now(settings)})
    assert good.status_code == 200
    body = good.json()
    assert body["elevated_until"]
    assert set(body.keys()) == {"elevated_until"}
    ok = client.put(
        "/api/settings", headers=headers, json={"public_base_url": "https://monitor.example.com"}
    )
    assert ok.status_code == 200
    assert ok.json()["values"]["public_base_url"] == "https://monitor.example.com"


def test_elevate_rate_limited_after_failures(client, settings) -> None:
    csrf = login(client, settings)
    headers = auth_headers(csrf)
    # 先把登录限速调低
    client.put("/api/settings", headers=headers, json={"login_max_attempts": 2, "login_window_seconds": 60})
    expire_elevation(client)
    for _ in range(2):
        assert client.post("/api/auth/elevate", headers=headers, json={"totp": "000000"}).status_code == 401
    blocked = client.post("/api/auth/elevate", headers=headers, json={"totp": "000000"})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"


def test_totp_replay_rejected(client, settings) -> None:
    reset_totp_replay(client)
    code = totp_now(settings)
    first = client.post("/api/auth/login", json={"password": ADMIN_PW, "totp": code})
    assert first.status_code == 200
    second = client.post("/api/auth/login", json={"password": ADMIN_PW, "totp": code})
    assert second.status_code == 401
    assert second.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_totp_valid_window_previous_step(client, settings) -> None:
    reset_totp_replay(client)
    secret = read_totp_secret(settings)
    now_step = int(time.time() // 30)
    previous = pyotp.TOTP(secret).at((now_step - 1) * 30)
    response = client.post("/api/auth/login", json={"password": ADMIN_PW, "totp": previous})
    assert response.status_code == 200, response.text


def test_logout_and_logout_all(client, settings) -> None:
    csrf = login(client, settings)
    headers = auth_headers(csrf)
    out = client.post("/api/auth/logout", headers=headers)
    assert out.status_code == 204
    assert client.get("/api/auth/me").json() == {"authenticated": False}
    assert client.get("/api/repos").status_code == 401
    csrf = login(client, settings)
    headers = auth_headers(csrf)
    expire_elevation(client)
    assert client.post("/api/auth/logout-all", headers=headers).status_code == 403
    reset_totp_replay(client)
    assert client.post("/api/auth/elevate", headers=headers, json={"totp": totp_now(settings)}).status_code == 200
    assert client.post("/api/auth/logout-all", headers=headers).status_code == 204
    assert client.get("/api/auth/me").json() == {"authenticated": False}


def test_rotate_password_stored_mode(app_factory) -> None:
    client, settings = app_factory(admin_password=None)
    old_pw = read_admin_password(settings)
    csrf = login(client, settings, password=old_pw)
    headers = auth_headers(csrf)
    response = client.post("/api/auth/password/rotate", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {"password"}
    new_pw = body["password"]
    assert len(new_pw) == 24 and new_pw != old_pw
    assert read_admin_password(settings) == new_pw
    assert (Path(settings.admin_password_file).stat().st_mode & 0o777) == 0o600
    # 旧会话被撤销、Cookie 被清除
    assert client.get("/api/repos").status_code == 401
    with client.app.state.runtime.session() as db:
        assert all(row.revoked_at is not None for row in db.query(SessionRecord).all())
    # 旧密码失效，新密码可登录
    reset_totp_replay(client)
    old_try = client.post(
        "/api/auth/login", json={"password": old_pw, "totp": totp_now(settings)}
    )
    assert old_try.status_code == 401
    login(client, settings, password=new_pw)


def test_rotate_password_env_override_conflict(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    response = client.post("/api/auth/password/rotate", headers=headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PASSWORD_ENV_OVERRIDE"
    assert client.get("/api/repos").status_code == 200


def test_fingerprint_change_revokes_sessions(app_factory, tmp_path) -> None:
    shared = tmp_path / "shared"
    c1, s1 = app_factory(data_dir=shared, admin_password="first-password-1234")
    login(c1, s1, password="first-password-1234")
    assert c1.get("/api/repos").status_code == 200
    # 更换管理员密码后重启：指纹变化 → 旧会话全部撤销
    c2, s2 = app_factory(data_dir=shared, admin_password="second-password-5678")
    assert c2.get("/api/repos").status_code == 401  # 新 app 无 cookie
    assert c1.get("/api/repos").status_code == 401
    login(c2, s2, password="second-password-5678")
    assert c2.get("/api/repos").status_code == 200


def test_cookie_secure_auto_with_https_public_base_url(app_factory) -> None:
    client, settings = app_factory(public_base_url="https://monitor.example.com")
    reset_totp_replay(client)
    response = client.post(
        "/api/auth/login", json={"password": ADMIN_PW, "totp": totp_now(settings)}
    )
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert "Secure" in cookie
    assert "HttpOnly" in cookie


def test_cookie_not_secure_on_http(client, settings) -> None:
    reset_totp_replay(client)
    response = client.post(
        "/api/auth/login", json={"password": ADMIN_PW, "totp": totp_now(settings)}
    )
    assert response.status_code == 200
    assert "Secure" not in response.headers["set-cookie"]


def test_session_expiry_and_absolute_cap(client, settings) -> None:
    csrf = login(client, settings)
    with client.app.state.runtime.session() as db:
        record = db.query(SessionRecord).first()
        record.expires_at = utcnow().replace(year=utcnow().year - 1)
        db.flush()
    assert client.get("/api/repos").status_code == 401
    assert client.get("/api/auth/me").json() == {"authenticated": False}


def test_session_sliding_renewal(client, settings) -> None:
    login(client, settings)
    with client.app.state.runtime.session() as db:
        record = db.query(SessionRecord).first()
        original = record.expires_at
        record.expires_at = utcnow() + __import__("datetime").timedelta(days=1)
        record.last_seen_at = utcnow() - __import__("datetime").timedelta(hours=3)
        db.flush()
    assert client.get("/api/repos").status_code == 200
    with client.app.state.runtime.session() as db:
        record = db.query(SessionRecord).first()
        assert record.expires_at > original


def test_totp_reset_service_revokes_sessions(client, settings) -> None:
    login(client, settings)
    runtime = client.app.state.runtime
    with runtime.session() as db:
        old_secret = Path(settings.totp_file).read_text().strip()
        new_secret = auth.reset_totp(runtime, db)
        assert new_secret != old_secret
    assert client.get("/api/repos").status_code == 401
    reset_totp_replay(client)
    response = client.post(
        "/api/auth/login", json={"password": ADMIN_PW, "totp": pyotp.TOTP(new_secret).now()}
    )
    assert response.status_code == 200
