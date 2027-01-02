"""仓库/版本/复核队列/批量审核 API 集成测试。"""

from __future__ import annotations

import base64
import json
from datetime import timedelta
from io import BytesIO

import httpx
import pytest
from PIL import Image

from app.core.timeutil import utcnow
from app.db.models import Audit, Job, LlmCall, Release, Repo, Run, SessionRecord
from app.services import jobs as jobs_service
from conftest import (
    auth_headers,
    create_repo,
    expire_elevation,
    fresh_totp,
    login,
    reset_totp_replay,
    seed_release,
)


def _elevate(client, settings, headers) -> None:
    reset_totp_replay(client)
    response = client.post("/api/auth/elevate", headers=headers, json={"totp": fresh_totp(client, settings)})
    assert response.status_code == 200, response.text


# ---------------------------------------------------------------------------
# 仓库 CRUD
# ---------------------------------------------------------------------------


def test_create_repo_validation_and_defaults(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    for bad in (
        "http://github.com/acme/app",
        "https://gitlab.com/acme/app",
        "https://github.com/acme",
        "https://github.com/acme/app/extra",
        "https://github.com/acme/app?x=1",
        "https://user:pass@github.com/acme/app",
        "https://github.com/-bad/app",
        "https://github.com/acme/..",
        "not a url",
        "",
    ):
        response = client.post("/api/repos", headers=headers, json={"url": bad})
        assert response.status_code == 422, (bad, response.text)
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    # 默认取全局设置
    client.put(
        "/api/settings",
        headers=headers,
        json={"default_channel": "any", "default_source_strategy": "tags"},
    )
    created = create_repo(client, headers, url="https://github.com/Acme/App.git/", name="Acme")
    assert created["url"] == "https://github.com/Acme/App"
    assert created["owner"] == "Acme" and created["repo"] == "App"
    assert created["name"] == "Acme"
    assert created["channel"] == "any"
    assert created["source_strategy"] == "tags"
    assert created["proxy_mode"] == "inherit"
    assert created["enabled"] is True
    assert created["interval_minutes"] is None
    assert created["effective_interval_minutes"] == 60
    assert created["baseline_entries"] is None
    assert created["effective_baseline_entries"] == 10
    assert created["last_version"] is None
    assert created["latest_release"] is None
    assert created["pending_reviews"] == 0
    assert created["next_check_at"]
    # 显式覆盖
    second = create_repo(
        client,
        headers,
        url="https://github.com/other/tool",
        channel="stable",
        source_strategy="releases",
        interval_minutes=15,
        baseline_entries=0,
        proxy_mode="direct",
        enabled=False,
    )
    assert second["channel"] == "stable"
    assert second["effective_interval_minutes"] == 15
    assert second["effective_baseline_entries"] == 0
    assert second["proxy_mode"] == "direct"
    assert second["enabled"] is False
    # 重复
    duplicate = client.post("/api/repos", headers=headers, json={"url": "https://github.com/acme/app"})
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "REPO_EXISTS"
    items = client.get("/api/repos").json()["items"]
    assert [item["id"] for item in items] == [created["id"], second["id"]]
    logs = client.get("/api/audit-log", params={"action": "repo.create"}).json()
    assert logs["total"] == 2


def _png_bytes(size: tuple[int, int] = (64, 64), color: tuple[int, int, int, int] = (220, 40, 40, 255)) -> bytes:
    buffer = BytesIO()
    Image.new("RGBA", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _data_url(mime: str, data: bytes) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def test_repo_groups_crud_order_and_ungrouped_fallback(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    initial = client.get("/api/repo-groups").json()["items"]
    assert len(initial) == 1
    default = initial[0]
    assert default["name"] == "未分组" and default["is_system"] is True
    assert default["repo_count"] == 0
    repo = create_repo(client, headers, url="https://github.com/acme/app")
    assert repo["group_id"] == default["id"]
    bad = client.post(
        "/api/repos",
        headers=headers,
        json={"url": "https://github.com/acme/badgroup", "group_id": 9999},
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "VALIDATION_ERROR"

    created = client.post("/api/repo-groups", headers=headers, json={"name": "核心项目"})
    assert created.status_code == 201, created.text
    group = created.json()
    assert group["name"] == "核心项目"
    assert group["is_system"] is False
    assert group["repo_count"] == 0
    second = client.post("/api/repo-groups", headers=headers, json={"name": "其他"}).json()
    names = [item["name"] for item in client.get("/api/repo-groups").json()["items"]]
    assert names == ["核心项目", "其他", "未分组"]
    duplicate = client.post("/api/repo-groups", headers=headers, json={"name": "核心项目"})
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "GROUP_EXISTS"
    for bad_name in ("未分组", "", "   ", "x" * 51):
        response = client.post("/api/repo-groups", headers=headers, json={"name": bad_name})
        assert response.status_code == 422, (bad_name, response.text)

    grouped = create_repo(
        client,
        headers,
        url="https://github.com/acme/grouped",
        group_id=group["id"],
    )
    assert grouped["group_id"] == group["id"]
    third = create_repo(
        client,
        headers,
        url="https://github.com/acme/third",
        group_id=second["id"],
    )
    assert third["group_id"] == second["id"]
    patched = client.patch(
        f"/api/repos/{repo['id']}", headers=headers, json={"group_id": group["id"]}
    )
    assert patched.status_code == 200
    assert patched.json()["group_id"] == group["id"]
    items = client.get("/api/repo-groups").json()["items"]
    assert [(item["name"], item["repo_count"]) for item in items] == [
        ("核心项目", 2),
        ("其他", 1),
        ("未分组", 0),
    ]
    invalid_patch = client.patch(
        f"/api/repos/{repo['id']}", headers=headers, json={"group_id": 9999}
    )
    assert invalid_patch.status_code == 422
    ungroup = client.patch(
        f"/api/repos/{repo['id']}", headers=headers, json={"group_id": None}
    )
    assert ungroup.status_code == 200
    assert ungroup.json()["group_id"] == default["id"]

    # 分组排序：未分组也可移动，且前后端共用同一排序
    reordered = client.put(
        "/api/repo-groups/order",
        headers=headers,
        json={"group_ids": [default["id"], second["id"], group["id"]]},
    )
    assert reordered.status_code == 200, reordered.text
    ordered_items = reordered.json()["items"]
    assert [item["name"] for item in ordered_items] == ["未分组", "其他", "核心项目"]
    assert [item["sort_order"] for item in ordered_items] == [0, 1, 2]
    for bad_order in (
        {"group_ids": [default["id"], second["id"]]},
        {"group_ids": [default["id"], default["id"], second["id"], group["id"]]},
        {"group_ids": [default["id"], second["id"], group["id"], 9999]},
        {"group_ids": []},
    ):
        response = client.put("/api/repo-groups/order", headers=headers, json=bad_order)
        assert response.status_code == 422, (bad_order, response.text)

    protected = client.delete(f"/api/repo-groups/{default['id']}", headers=headers)
    assert protected.status_code == 409
    assert protected.json()["error"]["code"] == "GROUP_PROTECTED"

    deleted = client.delete(f"/api/repo-groups/{group['id']}", headers=headers)
    assert deleted.status_code == 204
    detail = client.get(f"/api/repos/{grouped['id']}").json()
    assert detail["group_id"] == default["id"]
    remaining = client.get("/api/repo-groups").json()["items"]
    assert [item["name"] for item in remaining] == ["未分组", "其他"]
    assert next(item for item in remaining if item["id"] == default["id"])["repo_count"] == 2
    assert client.delete("/api/repo-groups/9999", headers=headers).status_code == 404
    assert client.get("/api/audit-log", params={"action": "repo_group.create"}).json()["total"] == 2
    assert client.get("/api/audit-log", params={"action": "repo_group.delete"}).json()["total"] == 1
    assert client.get("/api/audit-log", params={"action": "repo_group.reorder"}).json()["total"] == 1


def test_repo_icon_import_serve_and_clear(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    png_bytes = _png_bytes()
    png_data = _data_url("image/png", png_bytes)
    created = create_repo(
        client,
        headers,
        url="https://github.com/acme/icon",
        icon_data=png_data,
    )
    assert created["icon_url"]
    assert created["icon_url"].startswith(f"/api/repos/{created['id']}/icon?v=")
    assert created["icon_source_type"] == "upload"
    assert created["icon_source_url"] is None
    icon = client.get(created["icon_url"])
    assert icon.status_code == 200
    assert icon.headers["content-type"].startswith("image/png")
    with Image.open(BytesIO(icon.content)) as normalized:
        assert normalized.size == (128, 128)
        assert normalized.format == "PNG"

    svg_source = (
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        b'<script>alert(1)</script><path fill="currentColor" d="M0 0h24v24H0z" onclick="x()"/>'
        b"</svg>"
    )
    svg_data = _data_url("image/svg+xml", svg_source)
    svg_repo = create_repo(
        client,
        headers,
        url="https://github.com/acme/svgicon",
        icon_data=svg_data,
    )
    svg_icon = client.get(svg_repo["icon_url"])
    assert svg_icon.status_code == 200
    assert svg_icon.headers["content-type"].startswith("image/svg+xml")
    assert b"<script" not in svg_icon.content and b"onclick" not in svg_icon.content
    assert b"<path" in svg_icon.content
    assert "default-src 'none'" in svg_icon.headers["content-security-policy"]

    bad_type = client.post(
        "/api/repos",
        headers=headers,
        json={"url": "https://github.com/acme/badicon", "icon_data": "data:image/gif;base64,bm90IGFuIGltYWdl"},
    )
    assert bad_type.status_code == 422
    bad_source = client.post(
        "/api/repos",
        headers=headers,
        json={
            "url": "https://github.com/acme/badsource",
            "icon_data": png_data,
            "icon_source_type": "url",
        },
    )
    assert bad_source.status_code == 422
    repo_items = client.get("/api/repos").json()["items"]
    assert [item["id"] for item in repo_items] == [created["id"], svg_repo["id"]]

    jpeg_buffer = BytesIO()
    Image.new("RGB", (100, 50), (40, 80, 200)).save(jpeg_buffer, format="JPEG")
    jpeg_data = _data_url("image/jpeg", jpeg_buffer.getvalue())
    updated = client.patch(
        f"/api/repos/{created['id']}",
        headers=headers,
        json={"icon_data": jpeg_data},
    )
    assert updated.status_code == 200, updated.text
    new_url = updated.json()["icon_url"]
    assert new_url and new_url != created["icon_url"]
    new_icon = client.get(new_url)
    assert new_icon.status_code == 200
    assert new_icon.headers["content-type"].startswith("image/png")
    with Image.open(BytesIO(new_icon.content)) as normalized:
        assert normalized.size == (128, 128)

    cleared = client.patch(
        f"/api/repos/{created['id']}", headers=headers, json={"clear_icon": True}
    )
    assert cleared.status_code == 200
    assert cleared.json()["icon_url"] is None
    assert cleared.json()["icon_source_type"] is None
    assert cleared.json()["icon_source_url"] is None
    assert client.get(new_url).status_code == 404
    assert client.get("/api/repos/9999/icon").status_code == 404


def test_svg_icon_preserves_css_colors(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    svg_source = (
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        b"<style>.st1{fill:#1c9bcd}.bad{fill:url(javascript:alert(1));stroke:#fff}</style>"
        b'<path style="fill:#f7f8f8" d="M0 0h24v24H0z"/>'
        b'<path class="st1" d="M1 1h2v2H1z"/>'
        b'<path class="bad" d="M2 2h2v2H2z"/>'
        b"</svg>"
    )
    repo = create_repo(
        client,
        headers,
        url="https://github.com/acme/svgcolors",
        icon_data=_data_url("image/svg+xml", svg_source),
    )
    icon = client.get(repo["icon_url"])
    assert icon.status_code == 200
    content = icon.content
    assert b'fill="#1c9bcd"' in content
    assert b'fill="#f7f8f8"' in content
    assert b'stroke="#fff"' in content
    assert b"<style" not in content
    assert b"class=" not in content
    assert b"style=" not in content
    assert b"javascript:" not in content.lower()
    assert b"url(" not in content.lower()


def test_repo_move_order_within_group(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    default_group = client.get("/api/repo-groups").json()["items"][0]
    assert default_group["is_system"] is True
    group = client.post("/api/repo-groups", headers=headers, json={"name": "排序测试"}).json()
    gid = group["id"]
    a = create_repo(client, headers, url="https://github.com/acme/order-a", group_id=gid)
    b = create_repo(client, headers, url="https://github.com/acme/order-b", group_id=gid)
    c = create_repo(client, headers, url="https://github.com/acme/order-c", group_id=gid)

    def group_ids(group_id: int) -> list[int]:
        items = client.get("/api/repos").json()["items"]
        return [item["id"] for item in items if item["group_id"] == group_id]

    assert group_ids(gid) == [a["id"], b["id"], c["id"]]
    moved = client.post(
        f"/api/repos/{c['id']}/move", headers=headers, json={"direction": "up"}
    )
    assert moved.status_code == 200 and moved.json()["moved"] is True
    assert moved.json()["position"] == 2
    assert group_ids(gid) == [a["id"], c["id"], b["id"]]
    client.post(f"/api/repos/{c['id']}/move", headers=headers, json={"direction": "up"})
    assert group_ids(gid) == [c["id"], a["id"], b["id"]]
    blocked = client.post(
        f"/api/repos/{c['id']}/move", headers=headers, json={"direction": "up"}
    )
    assert blocked.status_code == 200 and blocked.json()["moved"] is False
    assert group_ids(gid) == [c["id"], a["id"], b["id"]]
    for expected in ([a["id"], c["id"], b["id"]], [a["id"], b["id"], c["id"]]):
        client.post(f"/api/repos/{c['id']}/move", headers=headers, json={"direction": "down"})
        assert group_ids(gid) == expected
    bottom = client.post(
        f"/api/repos/{c['id']}/move", headers=headers, json={"direction": "down"}
    )
    assert bottom.status_code == 200 and bottom.json()["moved"] is False
    assert client.post(
        f"/api/repos/{a['id']}/move", headers=headers, json={"direction": "left"}
    ).status_code == 422

    d = create_repo(client, headers, url="https://github.com/acme/order-d")
    assert group_ids(default_group["id"]) == [d["id"]]
    assert client.post(
        f"/api/repos/{d['id']}/move", headers=headers, json={"direction": "up"}
    ).json()["moved"] is False
    # 编辑仓库换分组时追加到目标分组末尾
    patched = client.patch(
        f"/api/repos/{a['id']}", headers=headers, json={"group_id": default_group["id"]}
    )
    assert patched.status_code == 200
    assert group_ids(default_group["id"]) == [d["id"], a["id"]]
    assert group_ids(gid) == [b["id"], c["id"]]
    client.post(f"/api/repos/{a['id']}/move", headers=headers, json={"direction": "up"})
    assert group_ids(default_group["id"]) == [a["id"], d["id"]]

    # 删除分组：组内仓库按原顺序追加到未分组末尾
    assert client.delete(f"/api/repo-groups/{gid}", headers=headers).status_code == 204
    assert group_ids(default_group["id"]) == [a["id"], d["id"], b["id"], c["id"]]
    logs = client.get("/api/audit-log", params={"action": "repo.move"}).json()
    assert logs["total"] >= 5
    assert client.post(
        "/api/repos/9999/move", headers=headers, json={"direction": "up"}
    ).status_code == 404


def test_icon_resolve_sources_library_and_homepage(app_factory) -> None:
    png = _png_bytes()
    png_blue = _png_bytes(color=(30, 80, 220, 255))
    svg = (
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        b'<script>alert(1)</script><path fill="currentColor" d="M0 0h24v24H0z"/>'
        b"</svg>"
    )
    html = (
        b'<html><head><link rel="apple-touch-icon" sizes="180x180" href="/apple.png">'
        b'<link rel="icon" href="/favicon.ico"></head><body>site</body></html>'
    )
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        path = request.url.path
        requested.append(f"{host}{path}")
        if host == "www.example.com" and path == "/":
            return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=html)
        if host == "www.example.com" and path == "/apple.png":
            return httpx.Response(200, headers={"content-type": "image/png"}, content=png)
        if host == "icons.example" and path == "/logo.png":
            return httpx.Response(200, headers={"content-type": "image/png"}, content=png)
        if host == "icons.example" and path == "/new-logo.png":
            return httpx.Response(200, headers={"content-type": "image/png"}, content=png_blue)
        if host == "api.iconify.design" and path == "/search":
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                json={"icons": ["mdi:github", "logos:github-icon"]},
            )
        if host == "api.iconify.design" and path == "/mdi/github.svg":
            return httpx.Response(
                200,
                headers={"content-type": "image/svg+xml"},
                content=svg,
            )
        return httpx.Response(404, headers={"content-type": "text/plain"}, content=b"not found")

    client, settings = app_factory(icon_transport=httpx.MockTransport(handler))
    headers = auth_headers(login(client, settings))

    website_icon = client.post(
        "/api/icons/resolve",
        headers=headers,
        json={"method": "website", "url": "www.example.com"},
    )
    assert website_icon.status_code == 200, website_icon.text
    website_body = website_icon.json()
    assert website_body["source_type"] == "website"
    assert website_body["source_url"] == "https://www.example.com/"
    assert website_body["mime"] == "image/png"
    assert website_body["icon_data"].startswith("data:image/png;base64,")
    assert "www.example.com/" in requested and "www.example.com/apple.png" in requested

    url_icon = client.post(
        "/api/icons/resolve",
        headers=headers,
        json={"method": "url", "url": "icons.example/logo.png"},
    )
    assert url_icon.status_code == 200, url_icon.text
    url_body = url_icon.json()
    assert url_body["source_type"] == "url"
    assert url_body["source_url"] == "https://icons.example/logo.png"

    search = client.get("/api/icons/search", headers=headers, params={"q": "github", "limit": 5})
    assert search.status_code == 200, search.text
    items = search.json()["items"]
    assert [item["id"] for item in items] == ["mdi:github", "logos:github-icon"]
    assert items[0]["preview_url"].startswith("/api/icons/library-preview?")
    assert items[0]["source_url"] == "https://api.iconify.design/mdi/github.svg?height=128"
    preview = client.get(items[0]["preview_url"])
    assert preview.status_code == 200
    assert preview.headers["content-type"].startswith("image/svg+xml")
    assert b"<script" not in preview.content and b"<path" in preview.content
    assert "default-src 'none'" in preview.headers["content-security-policy"]

    library_icon = client.post(
        "/api/icons/resolve",
        headers=headers,
        json={"method": "library", "url": items[0]["source_url"]},
    )
    assert library_icon.status_code == 200, library_icon.text
    library_body = library_icon.json()
    assert library_body["source_type"] == "library"
    assert library_body["mime"] == "image/svg+xml"
    assert library_body["icon_data"].startswith("data:image/svg+xml;base64,")
    invalid_library = client.post(
        "/api/icons/resolve",
        headers=headers,
        json={"method": "library", "url": "https://icons.example/logo.png"},
    )
    assert invalid_library.status_code == 422

    created = client.post(
        "/api/repos",
        headers=headers,
        json={
            "url": "https://github.com/acme/iconurl",
            "homepage_url": "www.example.com",
            "icon_data": website_body["icon_data"],
            "icon_source_type": "website",
            "icon_source_url": website_body["source_url"],
        },
    )
    assert created.status_code == 201, created.text
    repo = created.json()
    repo_id = repo["id"]
    assert repo["homepage_url"] == "https://www.example.com/"
    assert repo["icon_source_type"] == "website"
    assert repo["icon_source_url"] == "https://www.example.com/"
    assert repo["icon_url"]
    first_icon_url = repo["icon_url"]

    new_icon = client.post(
        "/api/icons/resolve",
        headers=headers,
        json={"method": "url", "url": "https://icons.example/new-logo.png"},
    )
    assert new_icon.status_code == 200, new_icon.text
    new_body = new_icon.json()
    patched = client.patch(
        f"/api/repos/{repo_id}",
        headers=headers,
        json={
            "icon_data": new_body["icon_data"],
            "icon_source_type": "url",
            "icon_source_url": new_body["source_url"],
        },
    )
    assert patched.status_code == 200, patched.text
    patched_body = patched.json()
    assert patched_body["icon_source_type"] == "url"
    assert patched_body["icon_source_url"] == "https://icons.example/new-logo.png"
    assert patched_body["icon_url"] != first_icon_url
    icon_response = client.get(patched_body["icon_url"])
    assert icon_response.status_code == 200
    with Image.open(BytesIO(icon_response.content)) as normalized:
        assert normalized.size == (128, 128)

    library_patch = client.patch(
        f"/api/repos/{repo_id}",
        headers=headers,
        json={
            "icon_data": library_body["icon_data"],
            "icon_source_type": "library",
            "icon_source_url": library_body["source_url"],
        },
    )
    assert library_patch.status_code == 200, library_patch.text
    assert library_patch.json()["icon_source_type"] == "library"
    assert client.get(library_patch.json()["icon_url"]).headers["content-type"].startswith(
        "image/svg+xml"
    )

    invalid_home = client.patch(
        f"/api/repos/{repo_id}", headers=headers, json={"homepage_url": "ftp://example.com"}
    )
    assert invalid_home.status_code == 422
    for bad in ("javascript:alert(1)", "https://user:pass@example.com"):
        response = client.patch(f"/api/repos/{repo_id}", headers=headers, json={"homepage_url": bad})
        assert response.status_code == 422, (bad, response.text)
    cleared_home = client.patch(
        f"/api/repos/{repo_id}", headers=headers, json={"homepage_url": None}
    )
    assert cleared_home.status_code == 200
    assert cleared_home.json()["homepage_url"] is None
    cleared_icon = client.patch(
        f"/api/repos/{repo_id}", headers=headers, json={"clear_icon": True}
    )
    assert cleared_icon.status_code == 200
    assert cleared_icon.json()["icon_url"] is None
    assert cleared_icon.json()["icon_source_type"] is None
    assert cleared_icon.json()["icon_source_url"] is None


def test_icon_resolve_rejects_private_targets(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    for target in (
        {"method": "url", "url": "http://127.0.0.1/icon.png"},
        {"method": "website", "url": "http://localhost/"},
        {"method": "url", "url": "http://[::1]/icon.png"},
    ):
        response = client.post("/api/icons/resolve", headers=headers, json=target)
        assert response.status_code == 422, (target, response.text)
    empty_search = client.get("/api/icons/search", headers=headers, params={"q": "   "})
    assert empty_search.status_code == 422


def test_repo_detail_and_stats(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    seed_release(client, rid, "v1.0.0", published_at="2026-12-01T10:00:00Z", audit_status="approved")
    seed_release(client, rid, "v1.1.0", published_at="2026-12-05T10:00:00Z", audit_status="draft")
    seed_release(client, rid, "v1.2.0", published_at="2026-12-06T10:00:00Z", audit_status="failed")
    seed_release(client, rid, "v1.3.0", published_at="2026-12-07T10:00:00Z", audit_status="rejected")
    seed_release(client, rid, "v1.4.0", published_at="2026-12-08T10:00:00Z", audit_status=None)
    seed_release(client, rid, "v1.5.0-rc.1", published_at=None, audit_status=None, is_prerelease=True)
    runtime = client.app.state.runtime
    with runtime.session() as db:
        db.add(
            Run(
                repo_id=rid,
                trigger="manual",
                status="success",
                started_at=utcnow() - timedelta(minutes=5),
                finished_at=utcnow() - timedelta(minutes=4),
                route="api+git",
                fetched_count=6,
                new_count=6,
                deferred_count=0,
                error=None,
                meta_json=json.dumps({"llm_auto_audit": False}),
            )
        )
        db.flush()
    response = client.get(f"/api/repos/{rid}")
    assert response.status_code == 200
    body = response.json()
    assert body["stats"] == {
        "releases": 6,
        "approved": 1,
        "draft": 1,
        "rejected": 1,
        "failed": 1,
        "no_audit": 2,
    }
    assert body["pending_reviews"] == 2
    # 无发布时间的 tag 排在带发布时间的版本之后，避免旧 tag 抢占“最近版本”
    assert body["latest_release"]["version"] == "v1.4.0"
    assert body["latest_release"]["is_prerelease"] is False
    assert len(body["recent_runs"]) == 1
    assert body["recent_runs"][0]["route"] == "api+git"
    assert body["recent_runs"][0]["meta"] == {"llm_auto_audit": False}
    assert client.get("/api/repos/9999").status_code == 404


def test_repo_and_version_expose_packages_and_about(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    old_id = seed_release(client, rid, "v1.0.0", published_at="2026-12-01T10:00:00Z", audit_status="approved")
    latest_with_packages = seed_release(
        client, rid, "v1.1.0", published_at="2026-12-02T10:00:00Z", audit_status="approved"
    )
    no_packages = seed_release(client, rid, "v1.2.0", published_at="2026-12-03T10:00:00Z", audit_status="approved")
    package = {
        "asset_id": 101,
        "name": "App-Setup.exe",
        "url": "https://github.com/acme/app/releases/download/v1.1.0/App-Setup.exe",
        "size": 123456,
        "label": "Windows x64 安装包",
        "platform": "windows",
        "arch": "x64",
        "kind": "installer",
    }
    legacy_linux = {
        "asset_id": 102,
        "name": "app-linux-amd64.tar.gz",
        "url": "https://github.com/acme/app/releases/download/v1.1.0/app-linux-amd64.tar.gz",
        "size": 234567,
        "label": "Linux x86_64 便携包",
        "platform": "linux",
        "arch": "x64",
        "kind": "portable",
    }
    package_macos = {
        "asset_id": 103,
        "name": "app-macos-arm64.dmg",
        "url": "https://github.com/acme/app/releases/download/v1.1.0/app-macos-arm64.dmg",
        "size": 345678,
        "label": "macOS ARM64 安装包",
        "platform": "macos",
        "arch": "arm64",
        "kind": "installer",
    }
    expected_packages = [package, {**legacy_linux, "label": "Ubuntu/Debian x86_64 便携包"}]
    runtime = client.app.state.runtime
    with runtime.session() as db:
        for release_id, packages in (
            (old_id, [package, legacy_linux, package_macos]),
            (latest_with_packages, [package, legacy_linux, package_macos]),
            (no_packages, []),
        ):
            release = db.get(Release, release_id)
            assert release is not None
            release.packages_json = json.dumps(packages, ensure_ascii=False)
        repo_row = db.get(Repo, rid)
        assert repo_row is not None
        repo_row.about_json = json.dumps(
            {"description": "A useful app", "homepage": "https://example.com", "topics": ["tool"]},
            ensure_ascii=False,
        )
        db.flush()

    detail = client.get(f"/api/repos/{rid}").json()
    assert detail["about"]["description"] == "A useful app"
    assert detail["latest_packages"]["version"] == "v1.1.0"
    latest_packages = detail["latest_packages"]["packages"]
    assert [item["asset_id"] for item in latest_packages] == [101, 102]
    assert all(item["version"] == "v1.1.0" for item in latest_packages)
    assert all(item["release_id"] == latest_with_packages for item in latest_packages)
    assert [item["label"] for item in latest_packages] == [
        item["label"] for item in expected_packages
    ]
    version = client.get(f"/api/versions/{latest_with_packages}").json()
    assert version["packages"] == expected_packages
    no_package_version = client.get(f"/api/versions/{no_packages}").json()
    assert no_package_version["packages"] == []


def test_latest_packages_takes_newest_package_per_platform(client, settings) -> None:
    """不同平台的最新安装包可以来自不同版本，各自取已获取记录中的最新一条。"""

    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    windows_old = seed_release(
        client, rid, "v1.0.0", published_at="2026-12-01T10:00:00Z", audit_status="approved"
    )
    linux_new = seed_release(
        client, rid, "v1.1.0", published_at="2026-12-02T10:00:00Z", audit_status="approved"
    )
    empty_newest = seed_release(
        client, rid, "v1.2.0", published_at="2026-12-03T10:00:00Z", audit_status="approved"
    )
    windows_package = {
        "asset_id": 201,
        "name": "App-Setup.exe",
        "url": "https://github.com/acme/app/releases/download/v1.0.0/App-Setup.exe",
        "size": 100,
        "label": "Windows x64 安装包",
        "platform": "windows",
        "arch": "x64",
        "kind": "installer",
    }
    linux_package = {
        "asset_id": 202,
        "name": "app-linux-amd64.tar.gz",
        "url": "https://github.com/acme/app/releases/download/v1.1.0/app-linux-amd64.tar.gz",
        "size": 200,
        "label": "Ubuntu/Debian x86_64 便携包",
        "platform": "linux",
        "arch": "x64",
        "kind": "portable",
    }
    runtime = client.app.state.runtime
    with runtime.session() as db:
        db.get(Release, windows_old).packages_json = json.dumps([windows_package], ensure_ascii=False)
        db.get(Release, linux_new).packages_json = json.dumps([linux_package], ensure_ascii=False)
        db.get(Release, empty_newest).packages_json = "[]"
        db.flush()

    detail = client.get(f"/api/repos/{rid}").json()
    latest = detail["latest_packages"]
    assert latest is not None
    assert latest["version"] == "v1.1.0"  # 最新贡献包的版本
    assert [(item["asset_id"], item["version"]) for item in latest["packages"]] == [
        (201, "v1.0.0"),
        (202, "v1.1.0"),
    ]
    # 每个平台只保留最新一条：即使 v1.0.0 还有 Linux 包，也应取 v1.1.0 的。
    with runtime.session() as db:
        db.get(Release, windows_old).packages_json = json.dumps(
            [windows_package, {**linux_package, "asset_id": 203}], ensure_ascii=False
        )
        db.flush()
    detail = client.get(f"/api/repos/{rid}").json()
    assert [(item["asset_id"], item["version"]) for item in detail["latest_packages"]["packages"]] == [
        (201, "v1.0.0"),
        (202, "v1.1.0"),
    ]


def test_patch_repo(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers, name="Old")
    rid = repo["id"]
    seed_release(client, rid, "v9.9.9", raw_body="旧名字搜索文本 OldToken", audit_status="approved")
    response = client.patch(
        f"/api/repos/{rid}",
        headers=headers,
        json={
            "name": "NewName",
            "channel": "any",
            "source_strategy": "changelog",
            "interval_minutes": 20,
            "baseline_entries": 3,
            "proxy_mode": "proxy",
            "enabled": False,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "NewName"
    assert body["channel"] == "any"
    assert body["source_strategy"] == "changelog"
    assert body["interval_minutes"] == 20
    assert body["effective_interval_minutes"] == 20
    assert body["baseline_entries"] == 3
    assert body["proxy_mode"] == "proxy"
    assert body["enabled"] is False
    # 名称变更后搜索索引更新
    search = client.get("/api/search", params={"q": "NewName"}).json()
    assert search["total"] == 1
    assert search["items"][0]["repo_name"] == "NewName"
    assert client.get("/api/search", params={"q": "OldToken"}).json()["total"] == 1
    # 置回 null 跟随全局
    back = client.patch(
        f"/api/repos/{rid}", headers=headers, json={"interval_minutes": None, "baseline_entries": None}
    ).json()
    assert back["interval_minutes"] is None
    assert back["effective_interval_minutes"] == 60
    assert back["effective_baseline_entries"] == 10
    # URL 不可修改（相同 URL 允许）
    same = client.patch(f"/api/repos/{rid}", headers=headers, json={"url": "https://github.com/acme/app/"})
    assert same.status_code == 200
    changed = client.patch(f"/api/repos/{rid}", headers=headers, json={"url": "https://github.com/other/repo"})
    assert changed.status_code == 422
    assert changed.json()["error"]["code"] == "VALIDATION_ERROR"
    # 非法值
    for payload in (
        {"name": ""},
        {"name": None},
        {"channel": None},
        {"channel": "beta"},
        {"source_strategy": "rss"},
        {"interval_minutes": 1},
        {"baseline_entries": -1},
        {"proxy_mode": None},
        {"enabled": None},
    ):
        r = client.patch(f"/api/repos/{rid}", headers=headers, json=payload)
        assert r.status_code == 422, (payload, r.text)
    # 空 body 不改变
    empty = client.patch(f"/api/repos/{rid}", headers=headers, json={})
    assert empty.status_code == 200
    assert empty.json()["name"] == "NewName"
    logs = client.get("/api/audit-log", params={"action": "repo.update"}).json()
    assert logs["total"] >= 2
    assert client.patch("/api/repos/9999", headers=headers, json={"name": "x"}).status_code == 404


def test_delete_repo_requires_elevate_and_cascades(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers, name="ToDelete", url="https://github.com/acme/del")
    rid = repo["id"]
    release_id = seed_release(client, rid, "v1.0.0", raw_body="delete-me-unique-token", audit_status="approved")
    runtime = client.app.state.runtime
    with runtime.session() as db:
        db.add(
            Run(
                repo_id=rid,
                trigger="manual",
                status="success",
                started_at=utcnow(),
                finished_at=utcnow(),
                route="api",
                fetched_count=1,
                new_count=1,
                deferred_count=0,
                meta_json="{}",
            )
        )
        jobs_service.enqueue_fetch(db, rid, "manual")
        jobs_service.enqueue_audit(db, release_id, "manual")
        db.flush()
    assert client.get("/api/search", params={"q": "delete-me-unique-token"}).json()["total"] == 1
    expire_elevation(client)
    denied = client.delete(f"/api/repos/{rid}", headers=headers)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "ELEVATE_REQUIRED"
    _elevate(client, settings, headers)
    removed = client.delete(f"/api/repos/{rid}", headers=headers)
    assert removed.status_code == 204
    assert client.get(f"/api/repos/{rid}").status_code == 404
    assert client.get("/api/search", params={"q": "delete-me-unique-token"}).json()["total"] == 0
    with runtime.session() as db:
        assert db.query(Release).filter(Release.repo_id == rid).count() == 0
        assert db.query(Audit).filter(Audit.release_id == release_id).count() == 0
        assert db.query(Run).filter(Run.repo_id == rid).count() == 0
        assert db.query(Job).count() == 0
        assert db.query(Repo).filter(Repo.id == rid).count() == 0
    logs = client.get("/api/audit-log", params={"action": "repo.delete"}).json()
    assert logs["total"] == 1
    assert logs["items"][0]["target"] == "https://github.com/acme/del"


def test_check_and_backfill_enqueue(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    first = client.post(f"/api/repos/{rid}/check", headers=headers)
    assert first.status_code == 200
    assert first.json()["enqueued"] is True
    assert first.json()["status"] == "queued"
    job_id = first.json()["job_id"]
    second = client.post(f"/api/repos/{rid}/check", headers=headers)
    assert second.status_code == 200
    assert second.json()["job_id"] == job_id
    assert second.json()["enqueued"] is False
    runtime = client.app.state.runtime
    with runtime.session() as db:
        job = db.get(Job, job_id)
        assert job.kind == "fetch_repo"
        payload = json.loads(job.payload_json)
        assert payload["trigger"] == "manual"
        assert payload["backfill"] is False
    expire_elevation(client)
    denied = client.post(f"/api/repos/{rid}/backfill", headers=headers)
    assert denied.status_code == 403
    _elevate(client, settings, headers)
    backfill = client.post(f"/api/repos/{rid}/backfill", headers=headers)
    assert backfill.status_code == 200
    assert backfill.json()["enqueued"] is False
    assert backfill.json()["job_id"] == job_id  # 活动任务复用并升级为 backfill
    with runtime.session() as db:
        job = db.get(Job, job_id)
        payload = json.loads(job.payload_json)
        assert payload["backfill"] is True
        assert payload["trigger"] == "backfill"
    assert client.post("/api/repos/9999/check", headers=headers).status_code == 404
    assert client.post("/api/repos/9999/backfill", headers=headers).status_code == 404


def test_version_refetch_requires_elevate_and_resets_attempts(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    release_id = seed_release(client, rid, "v1.0.0", raw_body="", body_source="tags")
    runtime = client.app.state.runtime
    with runtime.session() as db:
        release = db.get(Release, release_id)
        release.refetch_attempts = 2
        release.refetch_attempted_at = utcnow()
        db.flush()
    expire_elevation(client)
    denied = client.post(f"/api/versions/{release_id}/refetch", headers=headers)
    assert denied.status_code == 403
    _elevate(client, settings, headers)
    response = client.post(f"/api/versions/{release_id}/refetch", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["enqueued"] is True
    assert body["repo_id"] == rid
    with runtime.session() as db:
        job = db.get(Job, body["job_id"])
        payload = json.loads(job.payload_json)
        assert payload["trigger"] == "backfill"
        assert payload["backfill"] is True
        release = db.get(Release, release_id)
        assert release.refetch_attempts == 0
        assert release.refetch_attempted_at is None
    logs = client.get("/api/audit-log", params={"action": "version.refetch"}).json()
    assert logs["total"] >= 1


def test_delete_version_requires_elevate_cleans_relations_and_recomputes_last_version(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers, name="DeleteVersionRepo", url="https://github.com/acme/delver")
    rid = repo["id"]
    keep_id = seed_release(client, rid, "v1.0.0", raw_body="keep-this-body", audit_status="approved", published_at="2026-11-01T00:00:00Z")
    remove_id = seed_release(client, rid, "v2.0.0", raw_body="delete-this-version-body", audit_status="rejected", published_at="2026-12-01T00:00:00Z")
    runtime = client.app.state.runtime
    with runtime.session() as db:
        row = db.get(Repo, rid)
        row.last_version = "v2.0.0"
        row.last_error = "版本回归：最新版本 v1.5.0 小于已记录版本 v2.0.0（可能回滚或版本号规则变化），请人工确认"
        row.next_check_at = utcnow() + timedelta(hours=6)
        jobs_service.enqueue_audit(db, remove_id, "manual")
        jobs_service.enqueue_fetch(db, rid, "manual")
        db.flush()
    assert client.get("/api/search", params={"q": "delete-this-version-body"}).json()["total"] == 1
    expire_elevation(client)
    denied = client.delete(f"/api/versions/{remove_id}", headers=headers)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "ELEVATE_REQUIRED"
    _elevate(client, settings, headers)
    removed = client.delete(f"/api/versions/{remove_id}", headers=headers)
    assert removed.status_code == 204
    assert client.get(f"/api/versions/{remove_id}").status_code == 404
    assert client.get(f"/api/versions/{keep_id}").status_code == 200
    assert client.get("/api/search", params={"q": "delete-this-version-body"}).json()["total"] == 0
    assert client.get("/api/search", params={"q": "keep-this-body"}).json()["total"] == 1
    with runtime.session() as db:
        assert db.get(Release, remove_id) is None
        assert db.query(Audit).filter(Audit.release_id == remove_id).count() == 0
        assert db.query(Audit).filter(Audit.release_id == keep_id).count() == 1
        # 只删该版本的审核任务，仓库抓取任务保留
        remaining_jobs = db.query(Job).all()
        assert all(job.kind != jobs_service.JOB_AUDIT for job in remaining_jobs)
        assert any(job.kind == jobs_service.JOB_FETCH for job in remaining_jobs)
        row = db.get(Repo, rid)
        assert row.last_version == "v1.0.0"
        assert row.last_error is None
        assert row.next_check_at is not None and row.next_check_at <= utcnow()
    logs = client.get("/api/audit-log", params={"action": "version.delete"}).json()
    assert logs["total"] == 1
    assert logs["items"][0]["target"] == "acme/delver@v2.0.0"
    assert logs["items"][0]["detail"]["cleared_regression"] is True


def test_delete_missing_version_returns_404(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    _elevate(client, settings, headers)
    response = client.delete("/api/versions/9999", headers=headers)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_reviews_bulk_refetch_resets_attempts_and_enqueues_backfill(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers, name="RefetchRepo", url="https://github.com/acme/refetch")
    rid = repo["id"]
    first = seed_release(client, rid, "v1.0.0", raw_body="", body_source="tags", audit_status="failed")
    second = seed_release(client, rid, "v1.1.0", raw_body="", body_source="tags", audit_status="failed")
    runtime = client.app.state.runtime
    with runtime.session() as db:
        for release_id in (first, second):
            release = db.get(Release, release_id)
            release.refetch_attempts = 2
            release.refetch_attempted_at = utcnow()
        db.flush()
    # 需要 elevate
    expire_elevation(client)
    denied = client.post(
        "/api/reviews/bulk",
        headers=headers,
        json={"version_ids": [first], "action": "refetch"},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "ELEVATE_REQUIRED"
    _elevate(client, settings, headers)
    response = client.post(
        "/api/reviews/bulk",
        headers=headers,
        json={"version_ids": [first, second, 9999], "action": "refetch"},
    )
    assert response.status_code == 200, response.text
    results = {item["version_id"]: item for item in response.json()["results"]}
    # 同仓库多个版本复用同一个回填任务，不计为错误
    assert results[first]["ok"] is True
    assert results[second]["ok"] is True
    assert results[first]["repo_id"] == rid
    assert results[first]["enqueued"] is True
    assert results[first]["reset_attempts"] >= 1
    assert results[9999]["error"] == "NOT_FOUND"
    with runtime.session() as db:
        job = db.get(Job, results[first]["job_id"])
        payload = json.loads(job.payload_json)
        assert payload["trigger"] == "backfill"
        assert payload["backfill"] is True
        assert job.kind == "fetch_repo"
        for release_id in (first, second):
            release = db.get(Release, release_id)
            assert release.refetch_attempts == 0
            assert release.refetch_attempted_at is None
    logs = client.get("/api/audit-log", params={"action": "version.refetch"}).json()
    assert logs["total"] >= 2
    bulk_logs = client.get("/api/audit-log", params={"action": "reviews.bulk"}).json()
    detail = bulk_logs["items"][0]["detail"]
    assert detail["action"] == "refetch"
    assert rid in detail["repos"]


# ---------------------------------------------------------------------------
# 版本列表 / 详情 / 编辑
# ---------------------------------------------------------------------------


def test_versions_list_filters_and_pagination(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    a = seed_release(client, rid, "v1.0.0", published_at="2026-12-01T00:00:00Z", audit_status="approved")
    b = seed_release(client, rid, "v1.1.0", published_at="2026-12-02T00:00:00Z", audit_status="draft")
    c = seed_release(client, rid, "v1.2.0", published_at="2026-12-03T00:00:00Z", audit_status="failed")
    d = seed_release(client, rid, "v1.3.0", published_at="2026-12-04T00:00:00Z", audit_status="rejected")
    e = seed_release(client, rid, "v1.4.0", published_at="2026-12-05T00:00:00Z", audit_status=None, raw_body="needle-text")
    all_items = client.get(f"/api/repos/{rid}/versions").json()
    assert all_items["total"] == 5
    assert all_items["page"] == 1 and all_items["page_size"] == 20
    assert [item["id"] for item in all_items["items"]] == [e, d, c, b, a]
    assert all_items["items"][0]["audit"] is None
    assert all_items["items"][0]["summary"] is None
    assert all_items["items"][1]["audit"]["status"] == "rejected"
    assert all_items["items"][1]["summary"] == "v1.3.0 的核心版本概要"
    for status, expected_total, expected_statuses in (
        ("no_audit", 1, {None}),
        ("draft", 1, {"draft"}),
        ("approved", 1, {"approved"}),
        ("rejected", 1, {"rejected"}),
        ("failed", 1, {"failed"}),
        ("all", 5, {None, "draft", "approved", "rejected", "failed"}),
    ):
        body = client.get(f"/api/repos/{rid}/versions", params={"status": status}).json()
        assert body["total"] == expected_total, status
        for item in body["items"]:
            assert (item["audit"]["status"] if item["audit"] else None) in expected_statuses
    # q 过滤
    assert client.get(f"/api/repos/{rid}/versions", params={"q": "needle"}).json()["total"] == 1
    assert client.get(f"/api/repos/{rid}/versions", params={"q": "v1.2"}).json()["items"][0]["id"] == c
    assert client.get(f"/api/repos/{rid}/versions", params={"q": "zzz"}).json()["total"] == 0
    # 分页
    page1 = client.get(f"/api/repos/{rid}/versions", params={"page": 1, "page_size": 2}).json()
    page3 = client.get(f"/api/repos/{rid}/versions", params={"page": 3, "page_size": 2}).json()
    assert page1["total"] == 5 and page1["page_size"] == 2
    assert [item["id"] for item in page1["items"]] == [e, d]
    assert [item["id"] for item in page3["items"]] == [a]
    # 参数校验
    assert client.get(f"/api/repos/{rid}/versions", params={"status": "bogus"}).status_code == 422
    assert client.get(f"/api/repos/{rid}/versions", params={"page": 0}).status_code == 422
    assert client.get(f"/api/repos/{rid}/versions", params={"page_size": 101}).status_code == 422
    assert client.get("/api/repos/9999/versions").status_code == 404


def test_version_detail_patch_and_approve_reject(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    no_audit_id = seed_release(client, rid, "v0.1.0", audit_status=None)
    vid = seed_release(client, rid, "v1.0.0", audit_status="draft", raw_body="body text")
    assert client.get("/api/versions/9999").status_code == 404
    no_audit = client.get(f"/api/versions/{no_audit_id}").json()
    assert no_audit["audit"] is None
    assert no_audit["repo"]["owner"] == "acme" and no_audit["version"] == "v0.1.0"
    # 无 audit 的 PATCH/approve/reject → 409 AUDIT_NOT_FOUND
    for method, path, payload in (
        ("patch", f"/api/versions/{no_audit_id}", {"final_md": "x"}),
        ("post", f"/api/versions/{no_audit_id}/approve", {}),
        ("post", f"/api/versions/{no_audit_id}/reject", {}),
    ):
        response = getattr(client, method)(path, headers=headers, json=payload)
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "AUDIT_NOT_FOUND"
    detail = client.get(f"/api/versions/{vid}").json()
    assert detail["audit"]["status"] == "draft"
    assert detail["audit"]["draft_json"]["items"][0]["category"] == "功能"
    assert detail["raw_body"] == "body text"
    # PATCH
    patched = client.patch(
        f"/api/versions/{vid}",
        headers=headers,
        json={"final_md": "## v1.0.0\n\n- **功能**：最终文本 patch-unique-word", "draft_md": "## v1.0.0\n\n- **功能**：草稿"},
    )
    assert patched.status_code == 200
    assert patched.json()["audit"]["final_md"].endswith("patch-unique-word")
    assert patched.json()["audit"]["draft_md"].endswith("草稿")
    assert client.get("/api/search", params={"q": "patch-unique-word"}).json()["total"] == 1
    # approve 使用已有 final_md
    approved = client.post(f"/api/versions/{vid}/approve", headers=headers)
    assert approved.status_code == 200
    audit = approved.json()["audit"]
    assert audit["status"] == "approved"
    assert audit["reviewed_at"]
    assert audit["final_md"].endswith("patch-unique-word")
    assert audit["error"] is None
    # reject + note
    rejected = client.post(f"/api/versions/{vid}/reject", headers=headers, json={"note": "翻译不准确"})
    assert rejected.status_code == 200
    audit = rejected.json()["audit"]
    assert audit["status"] == "rejected"
    assert audit["review_note"] == "翻译不准确"
    # reject 无 body 清空 note
    rejected2 = client.post(f"/api/versions/{vid}/reject", headers=headers)
    assert rejected2.json()["audit"]["review_note"] is None
    # approve 带 final_md 覆盖
    approved2 = client.post(
        f"/api/versions/{vid}/approve", headers=headers, json={"final_md": "## v1.0.0\n\n- **功能**：覆盖文本"}
    ).json()
    assert approved2["audit"]["final_md"].endswith("覆盖文本")
    assert approved2["audit"]["status"] == "approved"
    logs = client.get("/api/audit-log").json()["items"]
    actions = [item["action"] for item in logs]
    assert "version.update" in actions
    assert actions.count("version.approve") == 2
    assert actions.count("version.reject") == 2


def test_approve_falls_back_to_draft_md(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    vid = seed_release(client, repo["id"], "v2.0.0", audit_status="draft", draft_md="## v2.0.0\n\n- **功能**：草稿即最终")
    response = client.post(f"/api/versions/{vid}/approve", headers=headers)
    assert response.status_code == 200
    assert response.json()["audit"]["final_md"].endswith("草稿即最终")


# ---------------------------------------------------------------------------
# reaudit
# ---------------------------------------------------------------------------


def _configure_llm(client, headers) -> None:
    response = client.put(
        "/api/settings",
        headers=headers,
        json={"llm_base_url": "https://llm.test/v1", "llm_model": "mock-model", "llm_api_key": "sk-uqjkb-2140"},
    )
    assert response.status_code == 200, response.text


def test_reaudit_error_paths_and_enqueue(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    no_body = seed_release(client, rid, "v1.0.0", raw_body="", audit_status="draft")
    body_id = seed_release(client, rid, "v1.1.0", raw_body="release body", audit_status="approved", final_md="old final")
    no_audit = seed_release(client, rid, "v1.2.0", raw_body="another body", audit_status=None)
    assert client.post("/api/versions/9999/reaudit", headers=headers).status_code == 404
    # 无正文
    response = client.post(f"/api/versions/{no_body}/reaudit", headers=headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NO_RELEASE_BODY"
    # LLM 未配置
    response = client.post(f"/api/versions/{body_id}/reaudit", headers=headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "LLM_NOT_CONFIGURED"
    _configure_llm(client, headers)
    first = client.post(f"/api/versions/{body_id}/reaudit", headers=headers)
    assert first.status_code == 200
    body = first.json()
    assert body["enqueued"] is True
    assert body["job_id"]
    with client.app.state.runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == body_id).first()
        assert audit.status == "draft"
        assert audit.error is None
        assert audit.reviewed_at is None
        job = db.get(Job, body["job_id"])
        assert job.kind == "audit_release"
        payload = json.loads(job.payload_json)
        assert payload["release_id"] == body_id
        assert payload["trigger"] == "reaudit"
    # 活动任务复用
    second = client.post(f"/api/versions/{body_id}/reaudit", headers=headers).json()
    assert second["enqueued"] is False
    assert second["job_id"] == body["job_id"]
    # 没有 audit 行的版本也可入队
    third = client.post(f"/api/versions/{no_audit}/reaudit", headers=headers).json()
    assert third["enqueued"] is True
    # 预算耗尽 → 429
    client.put("/api/settings", headers=headers, json={"llm_daily_token_budget": 1})
    with client.app.state.runtime.session() as db:
        db.add(
            LlmCall(
                ts=utcnow(),
                purpose="audit",
                release_id=None,
                model="mock-model",
                prompt_version=None,
                prompt_tokens=1,
                completion_tokens=0,
                cost_usd=0,
                duration_ms=1,
                status="success",
                error=None,
            )
        )
        db.flush()
    another = seed_release(client, rid, "v1.3.0", raw_body="budget body", audit_status="approved")
    response = client.post(f"/api/versions/{another}/reaudit", headers=headers)
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "LLM_BUDGET_EXHAUSTED"


# ---------------------------------------------------------------------------
# 复核队列与批量
# ---------------------------------------------------------------------------


def _seed_review_mix(client) -> tuple[int, dict[str, int]]:
    headers = auth_headers(login(client, client.settings))
    repo = create_repo(client, headers, name="ReviewRepo", url="https://github.com/acme/review")
    rid = repo["id"]
    ids: dict[str, int] = {"repo": rid}
    ids["draft1"] = seed_release(client, rid, "v1.0.0", published_at="2026-12-01T00:00:00Z", audit_status="draft")
    ids["failed1"] = seed_release(client, rid, "v1.1.0", published_at="2026-12-02T00:00:00Z", audit_status="failed")
    ids["approved1"] = seed_release(client, rid, "v1.2.0", published_at="2026-12-03T00:00:00Z", audit_status="approved")
    ids["rejected1"] = seed_release(client, rid, "v1.3.0", published_at="2026-12-04T00:00:00Z", audit_status="rejected")
    ids["highrisky"] = seed_release(
        client, rid, "v1.4.0", published_at="2026-12-05T00:00:00Z", audit_status="draft", high_risk=True
    )
    ids["noaudit"] = seed_release(client, rid, "v1.5.0", published_at="2026-12-06T00:00:00Z", audit_status=None)
    return rid, ids


def test_reviews_list_filters(client, settings) -> None:
    client.settings = settings
    rid, ids = _seed_review_mix(client)
    pending = client.get("/api/reviews").json()
    assert pending["total"] == 3  # draft + failed + high-risk draft
    versions = {item["version"] for item in pending["items"]}
    assert versions == {"v1.0.0", "v1.1.0", "v1.4.0"}
    # 排序按 audit.updated_at desc, id desc → 后插入的优先
    assert pending["items"][0]["version"] == "v1.4.0"
    item = pending["items"][0]
    assert item["repo_name"] == "ReviewRepo"
    assert item["audit"]["high_risk"] is True
    assert item["audit"]["risk_flags"]["breaking"] is True
    assert item["draft_md"]
    for status, expected in (
        ("draft", {"v1.0.0", "v1.4.0"}),
        ("failed", {"v1.1.0"}),
        ("approved", {"v1.2.0"}),
        ("rejected", {"v1.3.0"}),
    ):
        body = client.get("/api/reviews", params={"status": status}).json()
        assert {i["version"] for i in body["items"]} == expected, status
    assert client.get("/api/reviews", params={"status": "all"}).json()["total"] == 5
    assert client.get("/api/reviews", params={"status": "all", "repo_id": rid}).json()["total"] == 5
    assert client.get("/api/reviews", params={"status": "all", "repo_id": 9999}).json()["total"] == 0
    assert client.get("/api/reviews", params={"q": "v1.2", "status": "all"}).json()["total"] == 1
    assert client.get("/api/reviews", params={"q": "ReviewRepo", "status": "all"}).json()["total"] == 5
    paged = client.get("/api/reviews", params={"status": "all", "page": 2, "page_size": 2}).json()
    assert paged["total"] == 5 and paged["page"] == 2 and len(paged["items"]) == 2
    assert client.get("/api/reviews", params={"status": "bogus"}).status_code == 422


def test_reviews_include_latest_audit_job_error(client, settings) -> None:
    client.settings = settings
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers, name="ErrRepo", url="https://github.com/acme/errrepo")
    rid = repo["id"]
    vid = seed_release(client, rid, "v1.0.0", audit_status="draft", draft_md=None)
    failed_vid = seed_release(client, rid, "v1.1.0", audit_status="failed")
    runtime = client.app.state.runtime
    with runtime.session() as db:
        old_job, _ = jobs_service.enqueue_audit(db, vid, "auto")
        old_job.status = "failed"
        old_job.attempts = 1
        old_job.last_error = "旧错误"
        old_job.updated_at = utcnow() - timedelta(minutes=5)
        db.flush()
        latest_job, created = jobs_service.enqueue_audit(db, vid, "auto")
        assert created is True
        latest_job.status = "running"
        latest_job.attempts = 2
        latest_job.last_error = "LLM 上游错误 HTTP 502: Bad Gateway"
        latest_job.leased_until = utcnow() + timedelta(minutes=10)
        latest_job.updated_at = utcnow()
        db.flush()
        latest_id = latest_job.id
    body = client.get("/api/reviews", params={"status": "pending"}).json()
    item = next(row for row in body["items"] if row["release_id"] == vid)
    job = item["audit_job"]
    assert job["id"] == latest_id
    assert job["status"] == "running"
    assert job["attempts"] == 2
    assert "HTTP 502" in job["last_error"]
    assert job["updated_at"] and job["leased_until"]
    failed_item = next(row for row in body["items"] if row["release_id"] == failed_vid)
    assert failed_item["audit_job"] is None


def test_reviews_bulk_actions(client, settings) -> None:
    client.settings = settings
    rid, ids = _seed_review_mix(client)
    headers = auth_headers(login(client, settings))
    expire_elevation(client)
    denied = client.post(
        "/api/reviews/bulk",
        headers=headers,
        json={"version_ids": [ids["draft1"]], "action": "approve"},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "ELEVATE_REQUIRED"
    _elevate(client, settings, headers)
    response = client.post(
        "/api/reviews/bulk",
        headers=headers,
        json={"version_ids": [ids["draft1"], ids["highrisky"], ids["noaudit"], 9999], "action": "approve"},
    )
    assert response.status_code == 200, response.text
    results = {item["version_id"]: item for item in response.json()["results"]}
    assert results[ids["draft1"]]["ok"] is True
    assert results[ids["draft1"]]["status"] == "approved"
    assert results[ids["highrisky"]] == {
        "version_id": ids["highrisky"],
        "ok": False,
        "status": None,
        "error": "HIGH_RISK_MANUAL",
    }
    assert results[ids["noaudit"]]["error"] == "AUDIT_NOT_FOUND"
    assert results[9999]["error"] == "NOT_FOUND"
    # 高风险版本仍为 draft
    assert client.get(f"/api/versions/{ids['highrisky']}").json()["audit"]["status"] == "draft"
    # 批量 reject + note
    response = client.post(
        "/api/reviews/bulk",
        headers=headers,
        json={"version_ids": [ids["draft1"], ids["rejected1"]], "action": "reject", "note": "批量拒绝"},
    )
    results = response.json()["results"]
    assert all(item["ok"] and item["status"] == "rejected" for item in results)
    assert client.get(f"/api/versions/{ids['draft1']}").json()["audit"]["review_note"] == "批量拒绝"
    # 批量 reaudit
    _configure_llm(client, headers)
    response = client.post(
        "/api/reviews/bulk",
        headers=headers,
        json={"version_ids": [ids["failed1"], ids["noaudit"]], "action": "reaudit"},
    )
    results = {item["version_id"]: item for item in response.json()["results"]}
    assert results[ids["failed1"]]["ok"] is True
    assert results[ids["failed1"]]["status"] == "draft"
    assert set(results[ids["failed1"]].keys()) == {"version_id", "ok", "status", "error"}
    assert results[ids["noaudit"]]["ok"] is True
    # 批量 reaudit：无正文版本失败
    no_body = seed_release(client, rid, "v1.6.0", raw_body="", audit_status="failed")
    response = client.post(
        "/api/reviews/bulk",
        headers=headers,
        json={"version_ids": [no_body], "action": "reaudit"},
    )
    assert response.json()["results"][0]["error"] == "NO_RELEASE_BODY"
    logs = client.get("/api/audit-log", params={"action": "reviews.bulk"}).json()
    assert logs["total"] == 4
    for item in logs["items"]:
        assert item["detail"]["action"] in {"approve", "reject", "reaudit"}
    # 空列表校验
    assert client.post(
        "/api/reviews/bulk", headers=headers, json={"version_ids": [], "action": "approve"}
    ).status_code == 422


def test_repo_changelog_download(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers, name="ChangelogRepo")
    rid = repo["id"]
    seed_release(
        client,
        rid,
        "v1.0.0",
        published_at="2026-12-01T00:00:00Z",
        audit_status="approved",
        final_md="## v1.0.0 · 2026-12-01\n\n- **功能**：旧版本",
    )
    seed_release(
        client,
        rid,
        "v1.1.0",
        published_at="2026-12-05T00:00:00Z",
        audit_status="approved",
        final_md="## v1.1.0 · 2026-12-05\n\n- **修复**：新版本",
    )
    seed_release(client, rid, "v1.2.0", published_at="2026-12-06T00:00:00Z", audit_status="draft")
    response = client.get(f"/api/repos/{rid}/changelog")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert 'filename="app.md"' in response.headers["content-disposition"]
    text = response.text
    assert text.startswith("# ChangelogRepo 更新日志")
    assert text.index("v1.1.0") < text.index("v1.0.0")
    assert "v1.2.0" not in text  # 只含已通过
    assert client.get("/api/repos/9999/changelog").status_code == 404
    empty = create_repo(client, headers, name="EmptyRepo", url="https://github.com/acme/empty")
    empty_text = client.get(f"/api/repos/{empty['id']}/changelog").text
    assert empty_text.startswith("# EmptyRepo 更新日志")


def test_audit_jobs_list_shows_task_status_and_error(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    release_id = seed_release(client, rid, "v1.0.0", audit_status="failed")
    runtime = client.app.state.runtime
    with runtime.session() as db:
        job, created = jobs_service.enqueue_audit(db, release_id, "auto_retry")
        assert created is True
        job.status = "running"
        job.attempts = 2
        job.last_error = "LLM 输出校验失败：JSON 解析失败"
        job.leased_until = utcnow() + timedelta(minutes=10)
        job.updated_at = utcnow()
        job_id = job.id
        db.flush()
    response = client.get("/api/audit-jobs", params={"release_id": release_id}, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["id"] == job_id
    assert item["release_id"] == release_id
    assert item["version"] == "v1.0.0"
    assert item["repo_id"] == rid
    assert item["repo_name"] == repo["name"]
    assert item["trigger"] == "auto_retry"
    assert item["status"] == "running"
    assert item["attempts"] == 2
    assert item["last_error"] == "LLM 输出校验失败：JSON 解析失败"
    assert item["updated_at"] is not None
    # 单条详情包含完整字段与 payload，供运行记录详情路由展示
    detail_resp = client.get(f"/api/audit-jobs/{job_id}", headers=headers)
    assert detail_resp.status_code == 200, detail_resp.text
    detail = detail_resp.json()
    assert detail["id"] == job_id
    assert detail["kind"] == "audit_release"
    assert detail["release_id"] == release_id
    assert detail["version"] == "v1.0.0"
    assert detail["repo_id"] == rid
    assert detail["repo_name"] == repo["name"]
    assert detail["trigger"] == "auto_retry"
    assert detail["status"] == "running"
    assert detail["attempts"] == 2
    assert detail["last_error"] == "LLM 输出校验失败：JSON 解析失败"
    assert detail["payload"] == {"release_id": release_id, "trigger": "auto_retry"}
    assert detail["priority"] == 0
    assert detail["available_at"] and detail["created_at"] and detail["updated_at"]
    assert detail["leased_until"] is not None
    missing_detail = client.get("/api/audit-jobs/999999", headers=headers)
    assert missing_detail.status_code == 404
    assert missing_detail.json()["error"]["code"] == "NOT_FOUND"
    # 仓库筛选与状态筛选
    by_repo = client.get("/api/audit-jobs", params={"repo_id": rid}, headers=headers).json()
    assert by_repo["total"] == 1 and by_repo["items"][0]["id"] == job_id
    done = client.get(
        "/api/audit-jobs", params={"release_id": release_id, "status": "done"}, headers=headers
    ).json()
    assert done["total"] == 0
    invalid = client.get("/api/audit-jobs", params={"status": "bad"}, headers=headers)
    assert invalid.status_code in (400, 422)

def test_jobs_list_all_kinds_filters_and_detail(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers, name="JobRepo", url="https://github.com/acme/jobrepo")
    rid = repo["id"]
    release_id = seed_release(client, rid, "v2.0.0", audit_status="draft")
    runtime = client.app.state.runtime
    with runtime.session() as db:
        fetch_job, _ = jobs_service.enqueue_fetch(db, rid, "manual")
        audit_job, _ = jobs_service.enqueue_audit(db, release_id, "auto")
        pkg_job, _ = jobs_service.enqueue_packages(db, release_id, "auto")
        about_job, _ = jobs_service.enqueue_about(db, rid, "auto")
        db.flush()
        ids = {
            "fetch": fetch_job.id,
            "audit": audit_job.id,
            "packages": pkg_job.id,
            "about": about_job.id,
        }
    listing = client.get("/api/jobs", params={"page_size": 100}, headers=headers)
    assert listing.status_code == 200, listing.text
    body = listing.json()
    assert body["total"] == 4
    assert {item["kind"] for item in body["items"]} == {
        "fetch_repo",
        "audit_release",
        "release_packages",
        "repo_about",
    }
    audits = client.get(
        "/api/jobs", params={"kind": "audit_release", "status": "queued"}, headers=headers
    ).json()
    assert audits["total"] == 1 and audits["items"][0]["id"] == ids["audit"]
    by_repo = client.get("/api/jobs", params={"repo_id": rid}, headers=headers).json()
    assert by_repo["total"] == 4
    assert client.get("/api/jobs", params={"kind": "bad"}, headers=headers).status_code == 422
    assert client.get("/api/jobs", params={"status": "bad"}, headers=headers).status_code == 422

    fetch_detail = client.get(f"/api/jobs/{ids['fetch']}", headers=headers)
    assert fetch_detail.status_code == 200, fetch_detail.text
    detail = fetch_detail.json()
    assert detail["kind"] == "fetch_repo"
    assert detail["repo_id"] == rid and detail["repo_name"] == repo["name"]
    assert detail["release_id"] is None and detail["version"] is None
    assert detail["trigger"] == "manual"
    assert detail["payload"]["repo_id"] == rid
    assert detail["priority"] == 10

    pkg_detail = client.get(f"/api/jobs/{ids['packages']}", headers=headers).json()
    assert pkg_detail["kind"] == "release_packages"
    assert pkg_detail["release_id"] == release_id
    assert pkg_detail["version"] == "v2.0.0"
    assert pkg_detail["repo_name"] == repo["name"]
    assert pkg_detail["payload"] == {"release_id": release_id, "trigger": "auto"}
    assert client.get("/api/jobs/999999", headers=headers).status_code == 404


def test_review_failure_categories_filter_and_serialize(app_factory) -> None:
    from app.db.models import Audit as AuditModel

    client, settings = app_factory()
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]

    missing = seed_release(client, rid, "v1.0.0", raw_body="", audit_status="failed", body_source="none")
    upstream = seed_release(client, rid, "v1.1.0", audit_status="failed")
    other = seed_release(client, rid, "v1.2.0", audit_status="failed")
    bodyless_upstream = seed_release(
        client, rid, "v1.3.0", raw_body="", audit_status="failed", body_source="none"
    )

    runtime = client.app.state.runtime
    with runtime.session() as db:
        for video, error in (
            (missing, "正文为空：自动重新获取 2 次后仍无正文，请人工处理"),
            (upstream, "LLM 上游错误 HTTP 502: DeepSeek: an empty reply"),
            (other, "审核输出不符合内部规范，请人工确认"),
            (bodyless_upstream, "LLM 请求超时: timed out"),
        ):
            audit = db.query(AuditModel).filter(AuditModel.release_id == video).first()
            audit.error = error
        db.flush()

    def statuses(status: str) -> set[str]:
        body = client.get("/api/reviews", headers=headers, params={"status": status, "page_size": 100}).json()
        return {item["version"] for item in body["items"]}

    assert statuses("failed_missing_body") == {"v1.0.0", "v1.3.0"}
    assert statuses("failed_upstream") == {"v1.1.0"}
    assert statuses("failed_other") == {"v1.2.0"}
    assert statuses("failed") == {"v1.0.0", "v1.1.0", "v1.2.0", "v1.3.0"}

    body = client.get("/api/reviews", headers=headers, params={"status": "failed", "page_size": 100}).json()
    by_version = {item["version"]: item for item in body["items"]}
    assert by_version["v1.0.0"]["audit"]["failure_category"] == "missing_body"
    assert by_version["v1.1.0"]["audit"]["failure_category"] == "upstream"
    assert by_version["v1.2.0"]["audit"]["failure_category"] == "other"
    assert by_version["v1.3.0"]["audit"]["failure_category"] == "missing_body"

    detail = client.get(f"/api/versions/{upstream}", headers=headers).json()
    assert detail["audit"]["failure_category"] == "upstream"

    rejected = client.get("/api/reviews", headers=headers, params={"status": "bogus"})
    assert rejected.status_code == 422


def test_repo_free_move_ignores_groups(client, settings) -> None:
    """自由排序忽略分组：跨分组也能相邻移动，且不影响组内顺序。"""

    headers = auth_headers(login(client, settings))
    group = client.post("/api/repo-groups", headers=headers, json={"name": "自由排序测试"}).json()
    gid = group["id"]
    default_group = next(
        item for item in client.get("/api/repo-groups").json()["items"] if item["is_system"]
    )
    a = create_repo(client, headers, url="https://github.com/acme/free-a")
    b = create_repo(client, headers, url="https://github.com/acme/free-b", group_id=gid)
    c = create_repo(client, headers, url="https://github.com/acme/free-c", group_id=default_group["id"])

    def free_order() -> list[int]:
        items = client.get("/api/repos").json()["items"]
        return [item["id"] for item in sorted(items, key=lambda item: item["free_sort_order"])]

    assert free_order() == [a["id"], b["id"], c["id"]]
    assert [item["free_sort_order"] for item in client.get("/api/repos").json()["items"]] == [0, 1, 2]

    # c 跨分组上移到 b 之前
    moved = client.post(f"/api/repos/{c['id']}/free-move", headers=headers, json={"direction": "up"})
    assert moved.status_code == 200, moved.text
    assert moved.json()["moved"] is True
    assert moved.json()["position"] == 2
    assert free_order() == [a["id"], c["id"], b["id"]]

    # 组内顺序未受影响
    items = client.get("/api/repos").json()["items"]
    in_group = [item["id"] for item in items if item["group_id"] == gid]
    assert in_group == [b["id"]]

    # 已在最前再上移：不移动且不报错
    top = client.post(f"/api/repos/{a['id']}/free-move", headers=headers, json={"direction": "up"})
    assert top.status_code == 200
    assert top.json()["moved"] is False
    assert free_order() == [a["id"], c["id"], b["id"]]

    # 删除后自由排序压缩，不出现跳位
    assert client.delete(f"/api/repos/{a['id']}", headers=headers).status_code == 204
    remaining = client.get("/api/repos").json()["items"]
    assert sorted(item["free_sort_order"] for item in remaining) == [0, 1]
    assert [item["id"] for item in sorted(remaining, key=lambda item: item["free_sort_order"])] == [
        c["id"],
        b["id"],
    ]


def test_repo_move_steps_and_clamping(client, settings) -> None:
    """一次移动多位：正常按 steps 移动，越界贴边，单步仍保持到边界不动。"""

    headers = auth_headers(login(client, settings))
    group = client.post("/api/repo-groups", headers=headers, json={"name": "多步排序"}).json()
    gid = group["id"]
    repos = [
        create_repo(client, headers, url=f"https://github.com/acme/steps-{name}", group_id=gid)
        for name in ("a", "b", "c", "d", "e")
    ]
    ids = [item["id"] for item in repos]

    def group_order() -> list[int]:
        items = client.get("/api/repos").json()["items"]
        return [item["id"] for item in items if item["group_id"] == gid]

    assert group_order() == ids

    # e 上移 3 位 -> 第 2 位
    moved = client.post(
        f"/api/repos/{ids[4]}/move", headers=headers, json={"direction": "up", "steps": 3}
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["moved"] is True
    assert moved.json()["position"] == 2
    assert group_order() == [ids[0], ids[4], ids[1], ids[2], ids[3]]

    # a 下移 2 位
    moved = client.post(
        f"/api/repos/{ids[0]}/move", headers=headers, json={"direction": "down", "steps": 2}
    )
    assert moved.json()["position"] == 3
    assert group_order() == [ids[4], ids[1], ids[0], ids[2], ids[3]]

    # 越界贴边：a 上移 99 位 -> 第 1 位
    moved = client.post(
        f"/api/repos/{ids[0]}/move", headers=headers, json={"direction": "up", "steps": 99}
    )
    assert moved.json()["position"] == 1
    assert group_order()[0] == ids[0]

    # 单步到边界仍返回 moved:false
    top = client.post(
        f"/api/repos/{ids[0]}/move", headers=headers, json={"direction": "up"}
    )
    assert top.json()["moved"] is False

    # 自由排序同样支持多步并跨分组
    other = create_repo(client, headers, url="https://github.com/acme/steps-other")
    free_before = [
        item["id"]
        for item in sorted(
            client.get("/api/repos").json()["items"], key=lambda item: item["free_sort_order"]
        )
    ]
    assert free_before[-1] == other["id"]
    moved = client.post(
        f"/api/repos/{other['id']}/free-move",
        headers=headers,
        json={"direction": "up", "steps": 2},
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["position"] == len(free_before) - 2
    free_after = [
        item["id"]
        for item in sorted(
            client.get("/api/repos").json()["items"], key=lambda item: item["free_sort_order"]
        )
    ]
    assert free_after == [*free_before[:-3], other["id"], *free_before[-3:-1]]

    # steps 非法值被 schema 拒绝
    bad = client.post(
        f"/api/repos/{ids[0]}/move", headers=headers, json={"direction": "up", "steps": 0}
    )
    assert bad.status_code == 422
