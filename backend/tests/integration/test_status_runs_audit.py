"""全局状态、运行记录与审计日志 API。"""

from __future__ import annotations

import json
from datetime import timedelta

from app.core.timeutil import to_iso, utcnow
from app.db.models import AuditLog, Job, Repo, Run
from app.services import secrets as secrets_service
from app.version import get_version
from conftest import auth_headers, create_repo, login, seed_release


def _add_run(client, repo_id, *, trigger="manual", status="success", started_delta_minutes=0, **extra):
    runtime = client.app.state.runtime
    with runtime.session() as db:
        run = Run(
            repo_id=repo_id,
            trigger=trigger,
            status=status,
            started_at=utcnow() - timedelta(minutes=started_delta_minutes),
            finished_at=utcnow() - timedelta(minutes=started_delta_minutes) + timedelta(seconds=5),
            route=extra.pop("route", "api+git"),
            fetched_count=extra.pop("fetched_count", 5),
            new_count=extra.pop("new_count", 2),
            deferred_count=extra.pop("deferred_count", 0),
            error=extra.pop("error", None),
            meta_json=extra.pop("meta_json", json.dumps({"audit": {"enqueued": 1}})),
        )
        db.add(run)
        db.flush()
        return run.id


def test_status_aggregates(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    seed_release(client, rid, "v1.0.0", published_at="2026-12-01T00:00:00Z", audit_status="approved")
    seed_release(client, rid, "v1.1.0", published_at="2026-12-02T00:00:00Z", audit_status="draft")
    seed_release(client, rid, "v1.2.0", published_at="2026-12-03T00:00:00Z", audit_status="failed")
    seed_release(client, rid, "v1.3.0", published_at="2026-12-04T00:00:00Z", audit_status="rejected")
    seed_release(client, rid, "v1.4.0", published_at="2026-12-05T00:00:00Z", audit_status=None)
    next_check = utcnow().replace(microsecond=0) + timedelta(hours=3)
    runtime = client.app.state.runtime
    with runtime.session() as db:
        row = db.get(Repo, rid)
        row.next_check_at = next_check
        db.flush()
    for index in range(6):
        _add_run(client, rid, started_delta_minutes=index * 10, trigger="manual" if index % 2 == 0 else "schedule")
    # GitHub 已配置并连接
    client.put(
        "/api/settings",
        headers=headers,
        json={"github_oauth_client_id": "cid", "github_oauth_client_secret": "csecret", "llm_base_url": "https://llm.test/v1", "llm_model": "status-model", "llm_api_key": "sk-status-1"},
    )
    with runtime.session() as db:
        secrets_service.set_secret(
            db, runtime, "github_oauth_token", "gho-status-token", meta={"login": "octocat", "scopes": "read:user"}
        )
        db.flush()
    response = client.get("/api/status")
    assert response.status_code == 200
    body = response.json()
    assert body["version"] == get_version()
    assert body["server_time"]
    scheduler = body["scheduler"]
    assert set(scheduler.keys()) == {
        "enabled",
        "running",
        "last_tick_at",
        "poll_seconds",
        "active_fetch",
        "active_llm",
        "queue",
        "llm_quiet_hours",
        "last_error",
    }
    assert scheduler["llm_quiet_hours"]["enabled"] is False
    assert scheduler["llm_quiet_hours"]["blocked"] is False
    assert scheduler["llm_quiet_hours"]["timezone"] == "Asia/Shanghai"
    assert scheduler["enabled"] is True
    assert scheduler["running"] is False
    assert scheduler["poll_seconds"] == 5
    assert scheduler["active_fetch"] == 0 and scheduler["active_llm"] == 0
    assert set(scheduler["queue"].keys()) == {"queued", "running", "queued_fetch", "queued_llm", "failed_last_24h"}
    assert scheduler["queue"]["queued"] == 0
    assert body["counts"] == {
        "repos": 1,
        "enabled_repos": 1,
        "releases": 5,
        "pending_reviews": 2,
        "draft_audits": 1,
        "failed_audits": 1,
        "approved": 1,
        "next_check_at": to_iso(next_check),
    }
    assert body["github"] == {"configured": True, "connected": True, "login": "octocat"}
    assert body["llm"] == {"configured": True, "model": "status-model"}
    assert len(body["recent_runs"]) == 5
    assert [run["trigger"] for run in body["recent_runs"][:2]] == ["manual", "schedule"]
    first_run = body["recent_runs"][0]
    assert set(first_run.keys()) == {
        "id",
        "repo_id",
        "repo_name",
        "trigger",
        "status",
        "started_at",
        "finished_at",
        "route",
        "fetched_count",
        "new_count",
        "deferred_count",
        "error",
        "meta",
    }
    assert first_run["repo_name"] == "app"
    assert first_run["meta"] == {"audit": {"enqueued": 1}}
    # 禁用后 enabled 状态实时变化；未连接 GitHub
    client.put("/api/settings", headers=headers, json={"scheduler_enabled": False})
    client.post("/api/github/oauth/disconnect", headers=headers)
    status2 = client.get("/api/status").json()
    assert status2["scheduler"]["enabled"] is False
    assert status2["github"]["connected"] is False
    assert status2["github"]["login"] is None
    assert status2["llm"]["configured"] is True


def test_status_requires_auth(client) -> None:
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/runs").status_code == 401
    assert client.get("/api/audit-log").status_code == 401


def test_runs_filters_detail_and_pagination(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo_a = create_repo(client, headers, name="A", url="https://github.com/acme/a")
    repo_b = create_repo(client, headers, name="B", url="https://github.com/acme/b")
    r_ok = _add_run(client, repo_a["id"], trigger="manual", status="success", started_delta_minutes=1, new_count=2)
    r_partial = _add_run(
        client, repo_a["id"], trigger="backfill", status="partial", started_delta_minutes=2, deferred_count=1
    )
    r_error = _add_run(
        client,
        repo_a["id"],
        trigger="schedule",
        status="error",
        started_delta_minutes=3,
        route=None,
        fetched_count=0,
        new_count=0,
        error="boom",
    )
    r_b = _add_run(client, repo_b["id"], trigger="schedule", status="success", started_delta_minutes=4)
    listing = client.get("/api/runs").json()
    assert listing["total"] == 4
    assert listing["page"] == 1 and listing["page_size"] == 20
    assert [item["id"] for item in listing["items"]] == [r_ok, r_partial, r_error, r_b]
    assert listing["items"][2]["route"] is None
    assert listing["items"][2]["error"] == "boom"
    assert client.get("/api/runs", params={"repo_id": repo_b["id"]}).json()["total"] == 1
    assert client.get("/api/runs", params={"status": "success"}).json()["total"] == 2
    assert client.get("/api/runs", params={"trigger": "backfill"}).json()["total"] == 1
    combo = client.get("/api/runs", params={"repo_id": repo_a["id"], "status": "error", "trigger": "schedule"}).json()
    assert combo["total"] == 1 and combo["items"][0]["id"] == r_error
    assert client.get("/api/runs", params={"status": "bogus"}).status_code == 422
    assert client.get("/api/runs", params={"trigger": "bogus"}).status_code == 422
    assert client.get("/api/runs", params={"page": 0}).status_code == 422
    assert client.get("/api/runs", params={"page_size": 101}).status_code == 422
    page = client.get("/api/runs", params={"page": 2, "page_size": 2}).json()
    assert page["total"] == 4 and len(page["items"]) == 2
    assert [item["id"] for item in page["items"]] == [r_error, r_b]
    detail = client.get(f"/api/runs/{r_partial}").json()
    assert detail["id"] == r_partial
    assert detail["trigger"] == "backfill"
    assert detail["status"] == "partial"
    assert detail["deferred_count"] == 1
    assert detail["meta"] == {"audit": {"enqueued": 1}}
    missing = client.get("/api/runs/9999")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"


def test_runs_summary_counts_runs_and_audit_jobs(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers, name="Summary", url="https://github.com/acme/summary")
    rid = repo["id"]
    _add_run(client, rid, status="success")
    _add_run(client, rid, status="success")
    _add_run(client, rid, status="partial", deferred_count=1)
    _add_run(client, rid, status="error", error="boom")
    _add_run(client, rid, status="unchanged", started_delta_minutes=60 * 30)
    runtime = client.app.state.runtime
    now = utcnow()
    with runtime.session() as db:
        for status, updated_at in (
            ("queued", now),
            ("running", now),
            ("done", now),
            ("failed", now),
            ("failed", now - timedelta(hours=30)),
        ):
            db.add(
                Job(
                    kind="audit_release",
                    payload_json=json.dumps({"release_id": 1, "trigger": "auto"}),
                    status=status,
                    priority=0,
                    dedupe_key=None,
                    attempts=1,
                    available_at=now,
                    leased_until=None,
                    last_error="boom" if status == "failed" else None,
                    created_at=updated_at,
                    updated_at=updated_at,
                )
            )
        # 非审核任务不应计入审核任务统计
        db.add(
            Job(
                kind="fetch_repo",
                payload_json=json.dumps({"repo_id": rid}),
                status="queued",
                priority=0,
                dedupe_key=None,
                attempts=0,
                available_at=now,
                leased_until=None,
                last_error=None,
                created_at=now,
                updated_at=now,
            )
        )
        db.flush()
    response = client.get("/api/runs/summary", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["runs"] == {
        "total": 5,
        "success": 2,
        "partial": 1,
        "error": 1,
        "unchanged": 1,
        "last_24h": 4,
    }
    assert body["audit_jobs"] == {
        "total": 5,
        "queued": 1,
        "running": 1,
        "done": 1,
        "failed": 2,
        "failed_last_24h": 1,
    }
    assert body["jobs"] == {
        "total": 6,
        "queued": 2,
        "running": 1,
        "done": 1,
        "failed": 2,
        "failed_last_24h": 1,
        "by_kind": {"audit_release": 5, "fetch_repo": 1},
    }


def test_audit_log_filters_pagination_and_detail(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    client.put("/api/settings", headers=headers, json={"repo_check_interval_minutes": 50})
    client.post(f"/api/repos/{repo['id']}/check", headers=headers)
    response = client.get("/api/audit-log")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 4
    actions = [item["action"] for item in body["items"]]
    assert "auth.login" in actions
    assert "repo.create" in actions
    assert "settings.update" in actions
    assert "repo.check" in actions
    first = body["items"][0]
    assert set(first.keys()) == {"id", "ts", "session_id", "ip", "action", "target", "detail", "result"}
    assert first["action"] == "repo.check"
    assert isinstance(first["detail"], dict)
    assert first["detail"]["job_id"]
    assert first["result"] == "success"
    assert first["session_id"] and len(first["session_id"]) <= 16
    # action / result 过滤
    only_create = client.get("/api/audit-log", params={"action": "repo.create"}).json()
    assert only_create["total"] == 1
    assert only_create["items"][0]["target"] == "https://github.com/acme/app"
    assert only_create["items"][0]["detail"]["channel"] in ("stable", "any")
    # 制造一次失败登录
    client.post("/api/auth/logout", headers=headers)
    client.post("/api/auth/login", json={"password": "wrong-password-000", "totp": "000000"})
    headers = auth_headers(login(client, settings))
    failures = client.get("/api/audit-log", params={"result": "failure"}).json()
    assert failures["total"] == 1
    assert failures["items"][0]["action"] == "auth.login"
    assert failures["items"][0]["detail"]["reason"] == "invalid_credentials"
    sessions = client.get("/api/audit-log", params={"action": "auth.logout"}).json()
    assert sessions["total"] == 1
    # 分页
    page = client.get("/api/audit-log", params={"page": 1, "page_size": 2}).json()
    assert page["total"] == body["total"] + 3
    assert len(page["items"]) == 2
    assert page["page"] == 1 and page["page_size"] == 2
    page2 = client.get("/api/audit-log", params={"page": 2, "page_size": 2}).json()
    assert {item["id"] for item in page["items"]}.isdisjoint({item["id"] for item in page2["items"]})
    assert client.get("/api/audit-log", params={"page": 0}).status_code == 422
    assert client.get("/api/audit-log", params={"page_size": 101}).status_code == 422
    # 审计日志不包含密码/token
    dumped = json.dumps(body, ensure_ascii=False)
    assert "pass" not in dumped
    with client.app.state.runtime.session() as db:
        dl = db.query(AuditLog).filter(AuditLog.action == "repo.create").one()
        assert "pass" not in (dl.detail_json or "")
