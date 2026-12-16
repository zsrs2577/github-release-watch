"""静态 SPA 托管、健康检查、错误格式、安全响应头与路径穿越防护。"""

from __future__ import annotations

import json
from pathlib import Path

from app.version import get_version
from conftest import auth_headers, login

EXPECTED_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "media-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)


def test_healthz_and_security_headers(client) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": get_version()}
    headers = response.headers
    assert headers["content-security-policy"] == EXPECTED_CSP
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["x-frame-options"] == "DENY"
    assert headers["permissions-policy"] == "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
    assert "cross-origin-opener-policy" not in headers
    # API 响应也带安全头且 no-store
    api = client.get("/api/auth/me")
    assert api.headers["content-security-policy"] == EXPECTED_CSP
    assert api.headers["cache-control"] == "no-store"
    assert api.headers["x-content-type-options"] == "nosniff"


def test_spa_routes_and_static_assets(client) -> None:
    index = client.get("/")
    assert index.status_code == 200
    assert "SPA" in index.text
    assert index.headers["content-type"].startswith("text/html")
    assert index.headers["x-frame-options"] == "DENY"
    # 前端路由回退 index
    for path in ("/repos/1", "/reviews", "/settings", "/oauth/github?github=ok", "/search?q=x"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert "SPA" in response.text
    # 静态资源
    js = client.get("/assets/app.js")
    assert js.status_code == 200
    assert "console.log" in js.text
    assert "javascript" in js.headers["content-type"]
    # 路径穿越
    traversal = client.get("/..%2F..%2Fetc%2Fpasswd")
    assert traversal.status_code == 404
    assert traversal.json()["error"]["code"] == "NOT_FOUND"


def test_no_frontend_dist_returns_api_style_404(app_factory, monkeypatch) -> None:
    from app.core.config import AppSettings

    monkeypatch.setattr(AppSettings, "resolve_frontend_dist", lambda self: None)
    client, settings = app_factory(frontend_dist=Path(__file__).resolve().parent / "no-such-dist")
    assert client.get("/healthz").status_code == 200
    response = client.get("/")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    assert response.headers["content-security-policy"] == EXPECTED_CSP


def test_unknown_api_routes_return_json_404(client, settings) -> None:
    for method, path in (
        ("get", "/api/nope"),
        ("post", "/api/nope"),
        ("get", "/api"),
    ):
        response = getattr(client, method)(path)
        assert response.status_code == 404, (method, path, response.text)
        body = response.json()
        assert body["error"]["code"] == "NOT_FOUND"
        assert body["error"]["message"]
        assert response.headers["cache-control"] == "no-store"
    # 非 GET 的未知 API 也返回 JSON
    post = client.post("/api/nope", json={})
    assert post.status_code == 404
    assert post.json()["error"]["code"] == "NOT_FOUND"
    # 路径参数校验失败 → 422 而不是静态回退（需已登录，否则先 401）
    assert client.get("/api/repos/abc/versions").status_code == 401
    login(client, settings)
    bad_param = client.get("/api/repos/abc/versions")
    assert bad_param.status_code == 422
    assert bad_param.json()["error"]["code"] == "VALIDATION_ERROR"
    # 已知 API 路径的方法不匹配也按 404 返回（不吞成 SPA）
    wrong_method = client.get("/api/auth/login")
    assert wrong_method.status_code == 404
    assert wrong_method.json()["error"]["code"] == "NOT_FOUND"
    # 未登录访问未知的受保护路径前缀仍返回 404（而非 401）
    assert client.get("/api/repos/999/unknown").status_code == 404


def test_error_response_shapes(client, settings) -> None:
    # 401 未登录
    unauth = client.get("/api/repos")
    assert unauth.status_code == 401
    assert unauth.json() == {"error": {"code": "UNAUTHENTICATED", "message": "未登录或会话已失效"}}
    headers = auth_headers(login(client, settings))
    # 404 资源
    missing = client.get("/api/repos/9999")
    assert missing.status_code == 404
    assert missing.json() == {"error": {"code": "NOT_FOUND", "message": "仓库不存在"}}
    # 422 校验错误带 details
    invalid = client.post("/api/repos", headers=headers, json={"url": ""})
    assert invalid.status_code == 422
    body = invalid.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert isinstance(body["error"]["details"], list)
    assert all("loc" in item and "message" in item for item in body["error"]["details"])
    # 409 冲突
    ok = client.post("/api/repos", headers=headers, json={"url": "https://github.com/acme/dup"})
    assert ok.status_code == 201
    conflict = client.post("/api/repos", headers=headers, json={"url": "https://github.com/acme/dup"})
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "REPO_EXISTS"
    # JSON 解析失败
    bad_json = client.post("/api/auth/login", content="{not json", headers={"Content-Type": "application/json"})
    assert bad_json.status_code == 422
    assert bad_json.json()["error"]["code"] == "VALIDATION_ERROR"
    # 所有 API 错误均为 JSON 且 no-store
    for response in (unauth, missing, invalid, conflict, bad_json):
        assert response.headers["content-type"].startswith("application/json")
        assert response.headers["cache-control"] == "no-store"


def test_static_does_not_shadow_api(client) -> None:
    # 未登录的未知 API 不会返回 index.html
    response = client.get("/api/definitely-not-an-endpoint")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    assert "SPA" not in response.text
