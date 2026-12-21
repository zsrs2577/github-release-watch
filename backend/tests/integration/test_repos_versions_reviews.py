"""仓库/版本/复核队列/批量审核 API 集成测试。"""

from __future__ import annotations

import base64
import json
from datetime import timedelta

import pytest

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


def test_repo_groups_crud_and_ungrouped_fallback(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers, url="https://github.com/acme/app")
    assert repo["group_id"] is None
    bad = client.post(
        "/api/repos",
        headers=headers,
        json={"url": "https://github.com/acme/badgroup", "group_id": 9999},
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "VALIDATION_ERROR"
    assert client.get("/api/repo-groups").json()["items"] == []

    created = client.post("/api/repo-groups", headers=headers, json={"name": "核心项目"})
    assert created.status_code == 201, created.text
    group = created.json()
    assert group["name"] == "核心项目"
    assert group["repo_count"] == 0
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
    patched = client.patch(
        f"/api/repos/{repo['id']}", headers=headers, json={"group_id": group["id"]}
    )
    assert patched.status_code == 200
    assert patched.json()["group_id"] == group["id"]
    items = client.get("/api/repo-groups").json()["items"]
    assert [(item["name"], item["repo_count"]) for item in items] == [("核心项目", 2)]
    invalid_patch = client.patch(
        f"/api/repos/{repo['id']}", headers=headers, json={"group_id": 9999}
    )
    assert invalid_patch.status_code == 422
    ungroup = client.patch(
        f"/api/repos/{repo['id']}", headers=headers, json={"group_id": None}
    )
    assert ungroup.status_code == 200
    assert ungroup.json()["group_id"] is None

    deleted = client.delete(f"/api/repo-groups/{group['id']}", headers=headers)
    assert deleted.status_code == 204
    detail = client.get(f"/api/repos/{grouped['id']}").json()
    assert detail["group_id"] is None
    assert client.get("/api/repo-groups").json()["items"] == []
    assert client.delete("/api/repo-groups/9999", headers=headers).status_code == 404
    assert client.get("/api/audit-log", params={"action": "repo_group.create"}).json()["total"] == 1
    assert client.get("/api/audit-log", params={"action": "repo_group.delete"}).json()["total"] == 1


def test_repo_icon_import_serve_and_clear(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    png_bytes = b"\x89PNG\r\n\x1a\nfake-icon-bytes"
    png_data = "data:image/png;base64," + base64.b64encode(png_bytes).decode()
    created = create_repo(
        client,
        headers,
        url="https://github.com/acme/icon",
        icon_data=png_data,
    )
    assert created["icon_url"]
    assert created["icon_url"].startswith(f"/api/repos/{created['id']}/icon?v=")
    icon = client.get(created["icon_url"])
    assert icon.status_code == 200
    assert icon.headers["content-type"].startswith("image/png")
    assert icon.content == png_bytes

    svg = "data:image/svg+xml;base64,PHN2Zy8+"
    bad_type = client.post(
        "/api/repos",
        headers=headers,
        json={"url": "https://github.com/acme/badicon", "icon_data": svg},
    )
    assert bad_type.status_code == 422
    wrong_sig = "data:image/png;base64," + base64.b64encode(b"\xff\xd8\xffjpeg").decode()
    bad_sig = client.post(
        "/api/repos",
        headers=headers,
        json={"url": "https://github.com/acme/badsig", "icon_data": wrong_sig},
    )
    assert bad_sig.status_code == 422
    assert client.get("/api/repos").json()["items"][-1]["id"] == created["id"]

    jpeg_bytes = b"\xff\xd8\xffnew-jpeg-icon"
    jpeg_data = "data:image/jpeg;base64," + base64.b64encode(jpeg_bytes).decode()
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
    assert new_icon.headers["content-type"].startswith("image/jpeg")
    assert new_icon.content == jpeg_bytes

    cleared = client.patch(
        f"/api/repos/{created['id']}", headers=headers, json={"clear_icon": True}
    )
    assert cleared.status_code == 200
    assert cleared.json()["icon_url"] is None
    assert client.get(new_url).status_code == 404
    assert client.get("/api/repos/9999/icon").status_code == 404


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
    assert body["latest_release"]["version"] == "v1.5.0-rc.1"  # published_at 为空时按 fetched_at
    assert body["latest_release"]["is_prerelease"] is True
    assert len(body["recent_runs"]) == 1
    assert body["recent_runs"][0]["route"] == "api+git"
    assert body["recent_runs"][0]["meta"] == {"llm_auto_audit": False}
    assert client.get("/api/repos/9999").status_code == 404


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
    # 仓库筛选与状态筛选
    by_repo = client.get("/api/audit-jobs", params={"repo_id": rid}, headers=headers).json()
    assert by_repo["total"] == 1 and by_repo["items"][0]["id"] == job_id
    done = client.get(
        "/api/audit-jobs", params={"release_id": release_id, "status": "done"}, headers=headers
    ).json()
    assert done["total"] == 0
    invalid = client.get("/api/audit-jobs", params={"status": "bad"}, headers=headers)
    assert invalid.status_code in (400, 422)
