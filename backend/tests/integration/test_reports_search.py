"""报告分组/时区/Markdown 下载与全文搜索（FTS + LIKE 回退 + 过滤分页）。"""

from __future__ import annotations

from app.services import search as search_service
from conftest import auth_headers, create_repo, login, seed_release


def _setup_reports(client, settings):
    headers = auth_headers(login(client, settings))
    repo_a = create_repo(client, headers, name="Alpha", url="https://github.com/acme/alpha")
    repo_b = create_repo(client, headers, name="Beta", url="https://github.com/acme/beta")
    ids = {}
    ids["a1"] = seed_release(
        client,
        repo_a["id"],
        "v1.0.0",
        published_at="2026-12-15T15:30:00Z",
        audit_status="approved",
        final_md="## v1.0.0 · 2026-12-15\n\n- **功能**：Alpha 首个版本",
    )
    ids["a2"] = seed_release(
        client,
        repo_a["id"],
        "v1.1.0",
        published_at="2026-12-15T16:30:00Z",
        audit_status="approved",
        final_md="## v1.1.0 · 2026-12-16\n\n- **修复**：Alpha 修复问题",
    )
    ids["b1"] = seed_release(
        client,
        repo_b["id"],
        "v2.0.0",
        published_at="2026-12-15T08:00:00Z",
        audit_status="approved",
        final_md=None,
        draft_md="## v2.0.0 · 2026-12-15\n\n- **功能**：Beta 草稿回退",
    )
    # 未通过版本不计入
    ids["draft"] = seed_release(
        client,
        repo_b["id"],
        "v2.1.0",
        published_at="2026-12-16T08:00:00Z",
        audit_status="draft",
    )
    ids["rejected"] = seed_release(
        client,
        repo_b["id"],
        "v2.2.0",
        published_at="2026-12-16T09:00:00Z",
        audit_status="rejected",
    )
    return headers, repo_a, repo_b, ids


def test_reports_list_and_detail_with_timezone(client, settings) -> None:
    headers, repo_a, repo_b, ids = _setup_reports(client, settings)
    listing = client.get("/api/reports")
    assert listing.status_code == 200
    assert listing.json() == {
        "items": [
            {"date": "2026-12-16", "count": 1, "repo_count": 1},
            {"date": "2026-12-15", "count": 2, "repo_count": 2},
        ]
    }
    detail = client.get("/api/reports/2026-12-16")
    assert detail.status_code == 200
    body = detail.json()
    assert body["date"] == "2026-12-16"
    assert len(body["entries"]) == 1
    entry = body["entries"][0]
    assert entry["version_id"] == ids["a2"]
    assert entry["repo_name"] == "Alpha"
    assert entry["version"] == "v1.1.0"
    assert entry["published_at"] == "2026-12-15T16:30:00Z"
    assert "Alpha 修复问题" in entry["final_md"]
    assert entry["source_url"].endswith("/v1.1.0")
    md = body["markdown"]
    assert md.startswith("# 发布报告 · 2026-12-16")
    assert "## Alpha" in md
    assert "### v1.1.0 · 2026-12-16" in md  # final_md 标题降级
    assert "\n## v1.1.0" not in md
    # 12-15 包含两个仓库（Beta 使用 draft_md 回退）
    detail15 = client.get("/api/reports/2026-12-15").json()
    assert {e["repo_name"] for e in detail15["entries"]} == {"Alpha", "Beta"}
    beta = next(e for e in detail15["entries"] if e["repo_name"] == "Beta")
    assert "Beta 草稿回退" in beta["final_md"]
    assert "Beta 草稿回退" in detail15["markdown"]
    assert detail15["markdown"].index("## Alpha") < detail15["markdown"].index("## Beta")
    assert "### v2.0.0 · 2026-12-15" in detail15["markdown"]
    # 404 / 422
    missing = client.get("/api/reports/2020-01-01")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "REPORT_NOT_FOUND"
    bad = client.get("/api/reports/not-a-date")
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "VALIDATION_ERROR"
    # 时区变更后重新分组
    client.put("/api/settings", headers=headers, json={"timezone": "UTC"})
    listing_utc = client.get("/api/reports").json()
    assert listing_utc["items"] == [{"date": "2026-12-15", "count": 3, "repo_count": 2}]
    assert client.get("/api/reports/2026-12-16").status_code == 404
    assert client.get("/api/reports/2026-12-15").status_code == 200
    # 非法时区无法保存
    assert client.put("/api/settings", headers=headers, json={"timezone": "Bad/Zone"}).status_code == 422


def test_report_download_and_auth(client, settings) -> None:
    headers, repo_a, repo_b, ids = _setup_reports(client, settings)
    response = client.get("/api/reports/2026-12-16/download")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.headers["content-disposition"] == 'attachment; filename="report-2026-12-16.md"'
    assert response.text == client.get("/api/reports/2026-12-16").json()["markdown"]
    assert client.get("/api/reports/2020-01-01/download").status_code == 404
    client.post("/api/auth/logout", headers=headers)
    assert client.get("/api/reports").status_code == 401
    assert client.get("/api/reports/2026-12-16").status_code == 401
    assert client.get("/api/search", params={"q": "alpha"}).status_code == 401


def test_approve_updates_report(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers, name="FlowRepo", url="https://github.com/acme/flow")
    vid = seed_release(
        client,
        repo["id"],
        "v3.0.0",
        published_at="2026-12-10T04:00:00Z",
        audit_status="draft",
        draft_md="## v3.0.0 · 2026-12-10\n\n- **功能**：待审核",
    )
    assert client.get("/api/reports").json()["items"] == []
    assert client.post(f"/api/versions/{vid}/approve", headers=headers).status_code == 200
    items = client.get("/api/reports").json()["items"]
    assert items == [{"date": "2026-12-10", "count": 1, "repo_count": 1}]
    # 拒绝后日报移除
    assert client.post(f"/api/versions/{vid}/reject", headers=headers).status_code == 200
    assert client.get("/api/reports").json()["items"] == []


def _setup_search(client, settings):
    headers = auth_headers(login(client, settings))
    repo_a = create_repo(client, headers, name="SearchRepo", url="https://github.com/acme/search")
    repo_b = create_repo(client, headers, name="OtherRepo", url="https://github.com/acme/other")
    ids = {}
    ids["a1"] = seed_release(
        client,
        repo_a["id"],
        "v1.0.0",
        published_at="2026-12-01T02:00:00Z",
        raw_body="Added offline cache support with <b>HTML</b> tagmarker",
        audit_status="approved",
        final_md="## v1.0.0 · 2026-12-01\n\n- **功能**：支持离线缓存与搜索索引",
    )
    ids["a2"] = seed_release(
        client,
        repo_a["id"],
        "v1.1.0",
        published_at="2026-12-05T02:00:00Z",
        raw_body="Fixed login timeout",
        audit_status="approved",
        final_md="## v1.1.0 · 2026-12-05\n\n- **修复**：修复登录超时问题",
    )
    ids["a3"] = seed_release(
        client,
        repo_a["id"],
        "v1.2.0",
        published_at="2026-12-06T02:00:00Z",
        raw_body="Export feature",
        audit_status="draft",
        draft_md="## v1.2.0 · 2026-12-06\n\n- **功能**：新增导出功能",
    )
    ids["b1"] = seed_release(
        client,
        repo_b["id"],
        "v9.0.0",
        published_at="2026-12-03T02:00:00Z",
        raw_body="Offline cache improvements",
        audit_status="approved",
        final_md="## v9.0.0 · 2026-12-03\n\n- **性能**：离线缓存优化",
    )
    ids["repo_a"] = repo_a["id"]
    ids["repo_b"] = repo_b["id"]
    return headers, ids


def test_search_fts_and_short_query_fallback(client, settings) -> None:
    headers, ids = _setup_search(client, settings)
    # 英文词（>=3）走 FTS trigram
    body = client.get("/api/search", params={"q": "offline"}).json()
    assert body["total"] == 2
    assert {item["version"] for item in body["items"]} == {"v1.0.0", "v9.0.0"}
    item = body["items"][0]
    assert set(item.keys()) == {
        "release_id",
        "version",
        "repo_id",
        "repo_name",
        "published_at",
        "audit_status",
        "snippet",
        "source_url",
    }
    assert "offline" in item["snippet"].lower()
    # 中文 4 字
    cn = client.get("/api/search", params={"q": "离线缓存"}).json()
    assert {item["version"] for item in cn["items"]} == {"v1.0.0", "v9.0.0"}
    # 中文 2 字（LIKE 回退）
    short = client.get("/api/search", params={"q": "导出"}).json()
    assert short["total"] == 1
    assert short["items"][0]["version"] == "v1.2.0"
    assert short["items"][0]["audit_status"] == "draft"
    # 多词（全部 >=3 走 FTS AND）
    multi = client.get("/api/search", params={"q": "offline cache"}).json()
    assert multi["total"] == 2
    none = client.get("/api/search", params={"q": "offline login"}).json()
    assert none["total"] == 0
    # 混合短词走 LIKE AND
    mixed = client.get("/api/search", params={"q": "导出 功能"}).json()
    assert mixed["total"] == 1
    # 纯 2 字中文 功能（4 个版本的草稿或最终文本都含「功能」）
    feature = client.get("/api/search", params={"q": "功能"}).json()
    assert feature["total"] == 4
    # 数字版本号
    version = client.get("/api/search", params={"q": "v1.1.0"}).json()
    assert version["total"] == 1
    assert version["items"][0]["release_id"] == ids["a2"]


def test_search_filters_pagination_and_html_snippet(client, settings) -> None:
    headers, ids = _setup_search(client, settings)
    # repo 过滤
    one_repo = client.get("/api/search", params={"q": "离线缓存", "repo_id": ids["repo_b"]}).json()
    assert one_repo["total"] == 1
    assert one_repo["items"][0]["repo_name"] == "OtherRepo"
    # 日期过滤（Asia/Shanghai）：a1=12-01, b1=12-03, a2=12-05, a3=12-06
    assert client.get("/api/search", params={"q": "离线缓存", "date_from": "2026-12-02"}).json()["total"] == 1
    assert client.get("/api/search", params={"q": "离线缓存", "date_to": "2026-12-02"}).json()["total"] == 1
    in_range = client.get(
        "/api/search", params={"q": "离线缓存", "date_from": "2026-12-01", "date_to": "2026-12-03"}
    ).json()
    assert in_range["total"] == 2
    assert client.get("/api/search", params={"q": "offline", "date_from": "bad"}).status_code == 422
    assert client.get("/api/search", params={"q": "offline", "date_to": "2026-13-40"}).status_code == 422
    assert (
        client.get(
            "/api/search", params={"q": "offline", "date_from": "2026-12-10", "date_to": "2026-12-01"}
        ).json()["total"]
        == 0
    )
    # 分页
    page1 = client.get("/api/search", params={"q": "离线缓存", "page": 1, "page_size": 1}).json()
    page2 = client.get("/api/search", params={"q": "离线缓存", "page": 2, "page_size": 1}).json()
    assert page1["total"] == 2 and len(page1["items"]) == 1
    assert page2["total"] == 2 and len(page2["items"]) == 1
    assert page1["items"][0]["release_id"] != page2["items"][0]["release_id"]
    # snippet 纯文本（HTML 标签去除）
    html_res = client.get("/api/search", params={"q": "tagmarker"}).json()
    assert html_res["total"] == 1
    snippet = html_res["items"][0]["snippet"]
    assert "tagmarker" in snippet
    assert "<b>" not in snippet and "</b>" not in snippet
    # q 必填/空白/超长
    assert client.get("/api/search").status_code == 422
    assert client.get("/api/search", params={"q": "   "}).status_code == 422
    assert client.get("/api/search", params={"q": "x" * 201}).status_code == 422
    # 分页参数
    assert client.get("/api/search", params={"q": "offline", "page": 0}).status_code == 422
    assert client.get("/api/search", params={"q": "offline", "page_size": 101}).status_code == 422


def test_search_special_inputs_are_safe(client, settings) -> None:
    headers, ids = _setup_search(client, settings)
    for q in (
        '" OR 1=1 --',
        "offline' OR '1'='1",
        "NEAR(offline cache)",
        "offline AND cache",
        "offline OR login",
        "v1.0.*",
        "100%",
        "a_b",
        "(); DROP TABLE releases; --",
        "离线\"缓存",
    ):
        response = client.get("/api/search", params={"q": q})
        assert response.status_code == 200, (q, response.text)
        body = response.json()
        assert "items" in body and "total" in body
        assert isinstance(body["items"], list)
    # 确认表仍在
    assert client.get("/api/search", params={"q": "offline"}).json()["total"] == 2


def test_search_reindex_after_edit_and_delete(client, settings) -> None:
    headers, ids = _setup_search(client, settings)
    # 修改 final_md 后立即可搜
    patched = client.patch(
        f"/api/versions/{ids['a2']}",
        headers=headers,
        json={"final_md": "## v1.1.0\n\n- **修复**：新增 zzuniquezz 修复说明"},
    )
    assert patched.status_code == 200
    assert client.get("/api/search", params={"q": "zzuniquezz"}).json()["total"] == 1
    # 编辑 draft_md 也可搜
    client.patch(
        f"/api/versions/{ids['a3']}",
        headers=headers,
        json={"draft_md": "## v1.2.0\n\n- **功能**：yyuniqueyy 草稿文本"},
    )
    assert client.get("/api/search", params={"q": "yyuniqueyy"}).json()["total"] == 1
    # 重建索引后仍可搜
    runtime = client.app.state.runtime
    with runtime.session() as db:
        count = search_service.rebuild_index(db)
        assert count == 4
    assert client.get("/api/search", params={"q": "zzuniquezz"}).json()["total"] == 1
    assert client.get("/api/search", params={"q": "offline"}).json()["total"] == 2
    # 删除版本所属仓库后索引清除
    assert client.delete(f"/api/repos/{ids['repo_b']}", headers=headers).status_code == 204
    assert client.get("/api/search", params={"q": "offline"}).json()["total"] == 1
    assert client.get("/api/search", params={"q": "离线缓存"}).json()["total"] == 1
