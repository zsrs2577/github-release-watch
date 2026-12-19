"""GitHub OAuth：state 绑定会话/过期、回调、token 加密存储、断开与审计。"""

from __future__ import annotations

import json
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.core.timeutil import to_iso, utcnow
from app.db.models import AuditLog, Secret, SessionRecord
from app.services import github_oauth, secrets as secrets_service
from conftest import auth_headers, expire_elevation, login, reset_totp_replay, totp_now


def _configure(client, headers, *, base="https://monitor.example.com"):
    response = client.put(
        "/api/settings",
        headers=headers,
        json={
            "github_oauth_client_id": "cid-123",
            "github_oauth_client_secret": "csecret-xyz-999",
            "github_oauth_scopes": "read:user",
            "public_base_url": base,
        },
    )
    assert response.status_code == 200, response.text
    return response


def _start(client, headers) -> tuple[dict, str]:
    response = client.post("/api/github/oauth/start", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    query = parse_qs(urlparse(body["authorize_url"]).query)
    return body, query["state"][0]


def _session_id(client) -> str:
    with client.app.state.runtime.session() as db:
        return db.query(SessionRecord).first().id


def test_oauth_not_configured_start(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    response = client.post("/api/github/oauth/start", headers=headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "GITHUB_OAUTH_NOT_CONFIGURED"
    status = client.get("/api/github/oauth/status").json()
    assert status["configured"] is False
    assert status["connected"] is False


def test_oauth_start_requires_elevate(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    _configure(client, headers)
    expire_elevation(client)
    response = client.post("/api/github/oauth/start", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ELEVATE_REQUIRED"


def test_oauth_start_builds_authorize_url(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    _configure(client, headers)
    body, state = _start(client, headers)
    parsed = urlparse(body["authorize_url"])
    assert parsed.scheme == "https"
    assert parsed.netloc == "github.com"
    assert parsed.path == "/login/oauth/authorize"
    query = parse_qs(parsed.query)
    assert query["client_id"] == ["cid-123"]
    assert query["redirect_uri"] == ["https://monitor.example.com/api/github/oauth/callback"]
    assert query["scope"] == ["read:user"]
    assert query["allow_signup"] == ["false"]
    assert state
    assert body["state_expires_at"]
    runtime = client.app.state.runtime
    github_oauth.verify_oauth_state(runtime, state, _session_id(client))
    with pytest.raises(github_oauth.OAuthError):
        github_oauth.verify_oauth_state(runtime, state + "x", _session_id(client))


def test_oauth_callback_success_and_encrypted_token(app_factory) -> None:
    calls: list[tuple[str, str]] = []
    token_value = "gho_FAKEtoken4bwhs8qvt"

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        if str(request.url).endswith("/login/oauth/access_token"):
            assert b"client_secret=csecret-xyz-999" in request.content
            assert b"code=CODE-1" in request.content
            return httpx.Response(
                200,
                json={"access_token": token_value, "token_type": "bearer", "scope": "read:user"},
            )
        if str(request.url).endswith("/user"):
            assert request.headers.get("authorization") == f"Bearer {token_value}"
            return httpx.Response(
                200, json={"login": "octocat", "avatar_url": "https://avatars.example/u/8"}
            )
        return httpx.Response(404, json={"message": "nf"})

    client, settings = app_factory(github_transport=httpx.MockTransport(handler))
    headers = auth_headers(login(client, settings))
    _configure(client, headers)
    _, state = _start(client, headers)
    callback = client.get(
        "/api/github/oauth/callback",
        params={"code": "CODE-1", "state": state},
        follow_redirects=False,
    )
    assert callback.status_code == 302
    assert callback.headers["location"] == "/oauth/github?github=ok"
    status = client.get("/api/github/oauth/status").json()
    assert status["configured"] is True
    assert status["connected"] is True
    assert status["login"] == "octocat"
    assert status["avatar_url"] == "https://avatars.example/u/8"
    assert status["scopes"] == "read:user"
    assert status["connected_at"]
    assert status["callback_url"] == "https://monitor.example.com/api/github/oauth/callback"
    with client.app.state.runtime.session() as db:
        row = db.get(Secret, "github_oauth_token")
        assert row is not None
        assert token_value not in row.ciphertext
        meta = json.loads(row.meta_json)
        assert meta["login"] == "octocat"
        assert "connected_at" in meta
        assert secrets_service.get_secret_value(db, client.app.state.runtime, "github_oauth_token") == token_value
    assert calls == [
        ("POST", "https://github.com/login/oauth/access_token"),
        ("GET", "https://api.github.com/user"),
    ]
    # 响应中不泄漏 token/client secret
    for path in ("/api/settings", "/api/github/oauth/status", "/api/status"):
        text = client.get(path).text
        assert token_value not in text
        assert "csecret-xyz-999" not in text
    logs = client.get("/api/audit-log", params={"action": "github.oauth.callback"}).json()
    assert logs["total"] == 1
    assert logs["items"][0]["result"] == "success"
    assert logs["items"][0]["target"] == "octocat"


def test_oauth_callback_invalid_and_expired_state(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    _configure(client, headers)
    bad = client.get(
        "/api/github/oauth/callback",
        params={"code": "x", "state": "not-a-valid-state"},
        follow_redirects=False,
    )
    assert bad.status_code == 302
    location = bad.headers["location"]
    assert location.startswith("/oauth/github?github=error&message=")
    # 绑定其他会话的 state
    runtime = client.app.state.runtime
    other_state, _ = github_oauth.build_oauth_state(runtime, "other-session-id")
    mismatch = client.get(
        "/api/github/oauth/callback",
        params={"code": "x", "state": other_state},
        follow_redirects=False,
    )
    assert mismatch.status_code == 302
    assert mismatch.headers["location"].startswith("/oauth/github?github=error&message=")
    # 过期 state
    expired_state, _ = github_oauth.build_oauth_state(
        runtime, _session_id(client), ttl_seconds=-10
    )
    expired = client.get(
        "/api/github/oauth/callback",
        params={"code": "x", "state": expired_state},
        follow_redirects=False,
    )
    assert expired.status_code == 302
    assert expired.headers["location"].startswith("/oauth/github?github=error&message=")
    assert "state" in expired.headers["location"]
    # 没有会话 cookie：手工发送空 cookie
    client.cookies.clear()
    no_session = client.get(
        "/api/github/oauth/callback",
        params={"code": "x", "state": expired_state},
        follow_redirects=False,
    )
    assert no_session.status_code == 302
    assert no_session.headers["location"].startswith("/oauth/github?github=error&message=")
    with client.app.state.runtime.session() as db:
        logs = db.query(AuditLog).filter(AuditLog.action == "github.oauth.callback").all()
        assert len(logs) == 4
        assert all(row.result == "failure" for row in logs)


def test_oauth_callback_error_param_and_upstream_failure(app_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/login/oauth/access_token"):
            return httpx.Response(500, text="nope")
        return httpx.Response(404)

    client, settings = app_factory(github_transport=httpx.MockTransport(handler))
    headers = auth_headers(login(client, settings))
    _configure(client, headers)
    _, state = _start(client, headers)
    denied = client.get(
        "/api/github/oauth/callback",
        params={"error": "access_denied", "state": state},
        follow_redirects=False,
    )
    assert denied.status_code == 302
    assert denied.headers["location"].startswith("/oauth/github?github=error&message=")
    # state 已被使用？state 是一次性的但未落库；同一 state 仍有效（无额外表）
    failed = client.get(
        "/api/github/oauth/callback",
        params={"code": "CODE", "state": state},
        follow_redirects=False,
    )
    assert failed.status_code == 302
    assert failed.headers["location"].startswith("/oauth/github?github=error&message=")
    assert client.get("/api/github/oauth/status").json()["connected"] is False
    with client.app.state.runtime.session() as db:
        assert db.get(Secret, "github_oauth_token") is None


def test_oauth_callback_token_error_payload(app_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"error": "bad_verification_code", "error_description": "The code passed is incorrect"}
        )

    client, settings = app_factory(github_transport=httpx.MockTransport(handler))
    headers = auth_headers(login(client, settings))
    _configure(client, headers)
    _, state = _start(client, headers)
    response = client.get(
        "/api/github/oauth/callback",
        params={"code": "BAD", "state": state},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["location"].startswith("/oauth/github?github=error&message=")
    assert client.get("/api/github/oauth/status").json()["connected"] is False


def test_oauth_disconnect_requires_elevate(app_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/login/oauth/access_token"):
            return httpx.Response(200, json={"access_token": "gho_abcd1234", "scope": "read:user"})
        return httpx.Response(200, json={"login": "hubot", "avatar_url": None})

    client, settings = app_factory(github_transport=httpx.MockTransport(handler))
    headers = auth_headers(login(client, settings))
    _configure(client, headers)
    _, state = _start(client, headers)
    assert (
        client.get(
            "/api/github/oauth/callback",
            params={"code": "C", "state": state},
            follow_redirects=False,
        ).headers["location"]
        == "/oauth/github?github=ok"
    )
    assert client.get("/api/github/oauth/status").json()["connected"] is True
    expire_elevation(client)
    denied = client.post("/api/github/oauth/disconnect", headers=headers)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "ELEVATE_REQUIRED"
    reset_totp_replay(client)
    elevated = client.post("/api/auth/elevate", headers=headers, json={"totp": totp_now(settings)})
    assert elevated.status_code == 200
    removed = client.post("/api/github/oauth/disconnect", headers=headers)
    assert removed.status_code == 204
    status = client.get("/api/github/oauth/status").json()
    assert status["connected"] is False
    assert status["login"] is None
    assert status["configured"] is True
    with client.app.state.runtime.session() as db:
        assert db.get(Secret, "github_oauth_token") is None
    logs = client.get("/api/audit-log", params={"action": "github.oauth.disconnect"}).json()
    assert logs["total"] == 1
    assert logs["items"][0]["result"] == "success"


def test_oauth_callback_stores_refresh_token_and_expiry(app_factory) -> None:
    token_value = "gho_expiring_access_token"
    refresh_value = "ghr_refresh_token_1"

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/login/oauth/access_token"):
            return httpx.Response(
                200,
                json={
                    "access_token": token_value,
                    "token_type": "bearer",
                    "scope": "read:user",
                    "expires_in": 28800,
                    "refresh_token": refresh_value,
                    "refresh_token_expires_in": 15897600,
                },
            )
        if str(request.url).endswith("/user"):
            return httpx.Response(200, json={"login": "octocat", "avatar_url": None})
        return httpx.Response(404, json={"message": "nf"})

    client, settings = app_factory(github_transport=httpx.MockTransport(handler))
    headers = auth_headers(login(client, settings))
    _configure(client, headers)
    _, state = _start(client, headers)
    callback = client.get(
        "/api/github/oauth/callback",
        params={"code": "CODE-1", "state": state},
        follow_redirects=False,
    )
    assert callback.status_code == 302
    assert callback.headers["location"] == "/oauth/github?github=ok"
    status = client.get("/api/github/oauth/status").json()
    assert status["connected"] is True
    assert status["refresh_supported"] is True
    assert status["expires_at"]
    for path in ("/api/github/oauth/status", "/api/settings"):
        text = client.get(path).text
        assert token_value not in text
        assert refresh_value not in text
    runtime = client.app.state.runtime
    with runtime.session() as db:
        meta = secrets_service.get_secret_meta(db, "github_oauth_token")
        assert meta["expires_at"] and meta["refresh_token_expires_at"]
        assert secrets_service.get_secret_value(db, runtime, "github_oauth_refresh_token") == refresh_value


def test_oauth_refresh_token_rotates_access_token(app_factory) -> None:
    seen: list[dict[str, list[str]]] = []
    old_refresh = "ghr_old_refresh"
    new_access = "gho_refreshed_access"
    new_refresh = "ghr_new_refresh"

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/login/oauth/access_token"):
            body = parse_qs(request.content.decode())
            seen.append(body)
            assert body["grant_type"] == ["refresh_token"]
            assert body["refresh_token"] == [old_refresh]
            return httpx.Response(
                200,
                json={
                    "access_token": new_access,
                    "token_type": "bearer",
                    "scope": "read:user",
                    "expires_in": 28800,
                    "refresh_token": new_refresh,
                    "refresh_token_expires_in": 15897600,
                },
            )
        return httpx.Response(404, json={"message": "nf"})

    client, settings = app_factory(github_transport=httpx.MockTransport(handler))
    headers = auth_headers(login(client, settings))
    _configure(client, headers)
    runtime = client.app.state.runtime
    past = to_iso(utcnow() - timedelta(minutes=5))
    with runtime.session() as db:
        secrets_service.set_secret(
            db,
            runtime,
            "github_oauth_token",
            "gho_expiring_access",
            meta={
                "login": "octocat",
                "scopes": "read:user",
                "connected_at": "2026-12-17T11:21:41Z",
                "expires_at": past,
            },
        )
        secrets_service.set_secret(db, runtime, "github_oauth_refresh_token", old_refresh, meta={})
        db.flush()
    refreshed = github_oauth.ensure_valid_access_token(runtime)
    assert refreshed == new_access
    assert len(seen) == 1
    with runtime.session() as db:
        meta = secrets_service.get_secret_meta(db, "github_oauth_token")
        assert secrets_service.get_secret_value(db, runtime, "github_oauth_token") == new_access
        assert secrets_service.get_secret_value(db, runtime, "github_oauth_refresh_token") == new_refresh
        assert meta["login"] == "octocat"
        assert meta["scopes"] == "read:user"
        assert meta["expires_at"] and meta["expires_at"] != past
        assert meta["token_refreshed_at"]
    status = client.get("/api/github/oauth/status").json()
    assert status["connected"] is True
    assert status["refresh_supported"] is True


def test_oauth_refresh_rejected_clears_credentials(app_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/login/oauth/access_token"):
            return httpx.Response(
                400,
                json={
                    "error": "bad_refresh_token",
                    "error_description": "The refresh token passed is incorrect or expired.",
                },
            )
        return httpx.Response(404, json={"message": "nf"})

    client, settings = app_factory(github_transport=httpx.MockTransport(handler))
    headers = auth_headers(login(client, settings))
    _configure(client, headers)
    runtime = client.app.state.runtime
    with runtime.session() as db:
        secrets_service.set_secret(
            db,
            runtime,
            "github_oauth_token",
            "gho_expired_access",
            meta={
                "login": "octocat",
                "expires_at": to_iso(utcnow() - timedelta(minutes=5)),
            },
        )
        secrets_service.set_secret(db, runtime, "github_oauth_refresh_token", "ghr_bad", meta={})
        db.flush()
    assert github_oauth.ensure_valid_access_token(runtime) is None
    with runtime.session() as db:
        assert db.get(Secret, "github_oauth_token") is None
        assert db.get(Secret, "github_oauth_refresh_token") is None
    status = client.get("/api/github/oauth/status").json()
    assert status["connected"] is False
