"""LLM 审核：成功/高风险/无变更、校验重试、缓存、预算、截断、重试与失败标记。"""

from __future__ import annotations

import json
import sqlite3
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from app.core.timeutil import utcnow
from app.db.models import Audit, Job, LlmCache, LlmCall, Release, Repo, Setting
from app.services import jobs as jobs_service
from app.services import llm as llm_service
from conftest import auth_headers, create_repo, login, seed_release


def _result(
    *,
    items: list[dict] | None = None,
    risk: dict | None = None,
    confidence: str = "high",
    no_changes: bool = False,
    notes: str = "",
    summary: str = "本版本新增了实用功能。",
) -> dict:
    return {
        "summary": summary,
        "no_user_visible_changes": no_changes,
        "confidence": confidence,
        "risk": risk or {"breaking": False, "security": False, "major": False},
        "items": items if items is not None else [{"category": "功能", "text_zh": "新增了实用功能"}],
        "notes": notes,
    }


def _ok_response(result: dict, *, prompt=120, completion=30) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": "mock-model",
            "choices": [{"message": {"role": "assistant", "content": json.dumps(result, ensure_ascii=False)}}],
            "usage": {
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "total_tokens": prompt + completion,
            },
        },
    )


class LlmMock:
    def __init__(self, responses=None, default=None, request_assert=None):
        self.calls: list[dict] = []
        self.requests: list[httpx.Request] = []
        self.responses = list(responses or [])
        self.default = default
        self.request_assert = request_assert

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.calls.append(body)
        self.requests.append(request)
        if self.request_assert is not None:
            self.request_assert(request, body)
        if self.responses:
            item = self.responses.pop(0)
        else:
            item = self.default
        if callable(item):
            return item(request, body)
        if isinstance(item, httpx.Response):
            return item
        return _ok_response(item if isinstance(item, dict) else _result())


def _setup(client, settings, *, raw_body="release notes body", version="v1.0.0", audit_status=None, final_md=None):
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    vid = seed_release(
        client,
        repo["id"],
        version,
        raw_body=raw_body,
        audit_status=audit_status,
        final_md=final_md,
        published_at="2026-12-15T10:00:00Z",
    )
    response = client.put(
        "/api/settings",
        headers=headers,
        json={
            "llm_base_url": "https://llm.test/v1",
            "llm_model": "mock-model",
            "llm_api_key": "sk-llm-uvdfo-8812",
            "llm_temperature": 0.2,
            "llm_max_output_tokens": 2048,
            "llm_retries": 1,
            # 本文件只测试审核任务，关闭 scheduler 自动抓取，避免访问真实 GitHub
            "scheduler_enabled": False,
        },
    )
    assert response.status_code == 200, response.text
    return headers, repo["id"], vid


def _enqueue_and_tick(client, release_id, *, trigger="manual"):
    runtime = client.app.state.runtime
    with runtime.session() as db:
        job, _ = jobs_service.enqueue_audit(db, release_id, trigger)
        job_id = job.id
        db.flush()
    client.app.state.scheduler.tick(wait=True)
    return job_id


def test_llm_call_releases_sqlite_write_lock_before_network(app_factory) -> None:
    """LLM 网络请求期间不得占用 SQLite 写事务，否则会话更新/调度器写入会超时失败。"""

    state: dict[str, object] = {}
    probe: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        settings = state["settings"]
        rid = state["repo_id"]
        assert isinstance(rid, int)
        db_path = Path(settings.data_dir) / "data.sq"  # type: ignore[attr-defined]
        con = sqlite3.connect(db_path, timeout=0.25)
        try:
            con.execute("UPDATE repos SET updated_at = updated_at WHERE id = ?", (rid,))
            con.commit()
            probe["write"] = "ok"
        except sqlite3.OperationalError as exc:
            probe["write"] = f"locked: {exc}"
        finally:
            con.close()
        return _ok_response(_result())

    client, settings = app_factory(llm_transport=httpx.MockTransport(handler))
    headers, rid, vid = _setup(client, settings)
    state["settings"] = settings
    state["repo_id"] = rid
    job_id = _enqueue_and_tick(client, vid)

    assert probe.get("write") == "ok"
    with client.app.state.runtime.session() as db:
        job = db.get(Job, job_id)
        assert job is not None and job.status == "done"
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit is not None and audit.status == "draft" and audit.draft_md


def test_audit_success_draft_md_and_request_shape(app_factory) -> None:
    mock = LlmMock()

    def request_assert(request: httpx.Request, body: dict) -> None:
        assert str(request.url) == "https://llm.test/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer sk-llm-uvdfo-8812"
        assert body["model"] == "mock-model"
        assert body["temperature"] == 0.2
        assert body["max_tokens"] == 2048
        assert body["messages"][0]["role"] == "system"
        assert "不可信" in body["messages"][0]["content"]
        assert "summary" in body["messages"][0]["content"]
        assert body["messages"][1]["role"] == "user"
        user = body["messages"][1]["content"]
        assert "acme/app" in user
        assert "v1.0.0" in user
        assert "<<<RELEASE_NOTES_BEGIN>>>" in user
        assert "release notes body" in user
        assert "<<<RELEASE_NOTES_END>>>" in user

    mock.request_assert = request_assert
    mock.default = _result(items=[{"category": "功能", "text_zh": "新增组件功能"}, {"category": "修复", "text_zh": "修复登录问题"}])
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, vid = _setup(client, settings)
    job_id = _enqueue_and_tick(client, vid)
    assert len(mock.calls) == 1
    with client.app.state.runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit.status == "draft"
        assert audit.prompt_version == "audit_v4"
        assert audit.model == "mock-model"
        assert audit.confidence == "high"
        assert audit.high_risk is False
        assert audit.tokens_in == 120 and audit.tokens_out == 30
        assert audit.error is None
        draft_json = json.loads(audit.draft_json)
        assert draft_json["summary"] == "本版本新增了实用功能。"
        assert draft_json["items"][0]["text_zh"] == "新增组件功能"
        assert audit.draft_md == (
            "## v1.0.0 · 2026-12-15\n\n"
            "- **功能**：新增组件功能\n"
            "- **修复**：修复登录问题\n\n"
            "发布页：https://github.com/acme/app/releases/tag/v1.0.0\n"
        )
        job = db.get(Job, job_id)
        assert job.status == "done"
        assert job.attempts == 1
        assert job.leased_until is None
        calls = db.query(LlmCall).all()
        assert len(calls) == 1
        assert calls[0].purpose == "audit"
        assert calls[0].release_id == vid
        assert calls[0].prompt_version == "audit_v4"
        assert calls[0].status == "success"
        assert calls[0].prompt_tokens == 120
        assert calls[0].completion_tokens == 30
        assert calls[0].cost_usd == 0.0
    detail = client.get(f"/api/versions/{vid}").json()
    assert detail["audit"]["draft_md"].startswith("## v1.0.0 · 2026-12-15")
    assert detail["audit"]["draft_json"]["summary"] == "本版本新增了实用功能。"
    assert detail["audit"]["draft_json"]["items"][0]["category"] == "功能"


def test_audit_uses_commit_context_when_release_notes_are_full_changelog_only(app_factory) -> None:
    github_calls: list[str] = []

    def github_handler(request: httpx.Request) -> httpx.Response:
        github_calls.append(str(request.url))
        return httpx.Response(
            200,
            json=[
                {
                    "sha": "abcdef1234567890",
                    "commit": {
                        "message": "Fix login retry\n\nRetry failed login once.",
                        "author": {"date": "2026-12-15T09:00:00Z"},
                    },
                    "html_url": "https://github.com/acme/app/commit/abcdef1234567890",
                }
            ],
        )

    mock = LlmMock(
        default=_result(
            items=[{"category": "修复", "text_zh": "修复登录重试"}],
            summary="本版本修复登录重试问题。",
        )
    )
    client, settings = app_factory(
        llm_transport=httpx.MockTransport(mock.handler),
        github_transport=httpx.MockTransport(github_handler),
    )
    headers, rid, vid = _setup(
        client,
        settings,
        raw_body="Full Changelog: https://github.com/acme/app/commits/v1.0.0",
    )
    _enqueue_and_tick(client, vid)

    assert github_calls and "/repos/acme/app/commits" in github_calls[0]
    user = mock.calls[0]["messages"][1]["content"]
    assert "Fix login retry" in user
    assert "### 提交记录" in user
    with client.app.state.runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit is not None and audit.status == "draft"
        assert "修复登录重试" in (audit.draft_md or "")


def test_packages_job_selects_assets_and_keeps_original_download_url(app_factory) -> None:
    mock = LlmMock(
        default={
            "packages": [
                {
                    "asset_id": 101,
                    "label": "Windows x64 安装包",
                    "platform": "windows",
                    "arch": "x64",
                    "kind": "installer",
                }
            ]
        }
    )
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, vid = _setup(client, settings)
    runtime = client.app.state.runtime
    with runtime.session() as db:
        release = db.get(Release, vid)
        assert release is not None
        release.assets_json = json.dumps(
            [
                {
                    "id": 101,
                    "name": "App-Setup.exe",
                    "url": "https://github.com/acme/app/releases/download/v1.0.0/App-Setup.exe",
                    "size": 123456,
                    "content_type": "application/octet-stream",
                    "label": "",
                },
                {
                    "id": 102,
                    "name": "App-Setup.exe.sha256",
                    "url": "https://github.com/acme/app/releases/download/v1.0.0/App-Setup.exe.sha256",
                    "size": 64,
                    "content_type": "text/plain",
                    "label": "",
                },
            ],
            ensure_ascii=False,
        )
        job, created = jobs_service.enqueue_packages(db, vid)
        assert created
        job_id = job.id
        db.flush()
    client.app.state.scheduler.tick(wait=True)

    assert len(mock.calls) == 1
    user = mock.calls[0]["messages"][1]["content"]
    assert "App-Setup.exe" in user
    assert "App-Setup.exe.sha256" in user
    assert "TARGETS" in user
    assert "Ubuntu/Debian x86_64" in user
    with runtime.session() as db:
        release = db.get(Release, vid)
        assert release is not None
        packages = json.loads(release.packages_json or "[]")
        assert packages == [
            {
                "asset_id": 101,
                "name": "App-Setup.exe",
                "url": "https://github.com/acme/app/releases/download/v1.0.0/App-Setup.exe",
                "size": 123456,
                "label": "Windows x64 安装包",
                "platform": "windows",
                "arch": "x64",
                "kind": "installer",
            }
        ]
        job = db.get(Job, job_id)
        assert job is not None and job.status == "done"
        calls = db.query(LlmCall).filter(LlmCall.purpose == "packages").all()
        assert len(calls) == 1
        assert calls[0].prompt_version == "packages_v1"


def test_audit_high_risk_and_no_visible_changes(app_factory) -> None:
    mock = LlmMock(
        responses=[
            _result(
                risk={"breaking": True, "security": True, "major": False},
                items=[{"category": "安全", "text_zh": "修复严重安全问题"}],
            ),
            _result(no_changes=True, items=[]),
        ]
    )
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, v1 = _setup(client, settings, raw_body="body one", version="v1.0.0")
    v2 = seed_release(client, rid, "v2.0.0", raw_body="body two", published_at="2026-12-16T10:00:00Z")
    _enqueue_and_tick(client, v1)
    with client.app.state.runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == v1).first()
        assert audit.high_risk is True
        flags = json.loads(audit.risk_flags_json)
        assert flags == {"breaking": True, "security": True, "major": False}
        assert "- **安全**：修复严重安全问题" in audit.draft_md
    # 第二个版本：无用户可见变更
    _enqueue_and_tick(client, v2)
    with client.app.state.runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == v2).first()
        assert audit.high_risk is False
        assert "无明显用户可见变更" in audit.draft_md
        assert "发布页：https://github.com/acme/app/releases/tag/v2.0.0" in audit.draft_md
    # 复核队列中高风险标记
    reviews = client.get("/api/reviews").json()
    high = next(item for item in reviews["items"] if item["release_id"] == v1)
    assert high["audit"]["high_risk"] is True
    assert high["audit"]["risk_flags"]["breaking"] is True
    # 单条 approve 允许人工确认高风险
    approved = client.post(f"/api/versions/{v1}/approve", headers=headers)
    assert approved.status_code == 200
    assert approved.json()["audit"]["status"] == "approved"


def test_generate_summary_for_existing_audit_keeps_status(app_factory) -> None:
    mock = LlmMock(default={"summary": "这个版本主要改进了界面，并修复了登录问题。"})
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, _rid, vid = _setup(client, settings, audit_status="approved")
    runtime = client.app.state.runtime
    with runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        release = db.get(Release, vid)
        payload = json.loads(audit.draft_json)
        payload.pop("summary", None)
        audit.draft_json = json.dumps(payload, ensure_ascii=False)
        audit.prompt_version = "audit_v1"
        audit.status = "approved"
        before_draft = audit.draft_md
        db.flush()
        summary = llm_service.generate_summary_for_audit(db, runtime, release, audit)
        assert summary == "这个版本主要改进了界面，并修复了登录问题。"
        db.flush()
        updated = json.loads(audit.draft_json)
        assert updated["summary"] == summary
        assert updated["items"] == payload["items"]
        assert audit.status == "approved"
        assert audit.draft_md == before_draft
        assert audit.prompt_version == "audit_v1"
        call = db.query(LlmCall).order_by(LlmCall.id.desc()).first()
        assert call.purpose == "summary"
        assert call.prompt_version == "summary_v1"
    assert len(mock.calls) == 1
    assert "版本概要" in mock.calls[0]["messages"][0]["content"]
    assert "结构化审核结果" in mock.calls[0]["messages"][1]["content"]


def test_audit_job_auto_approves_eligible_result(app_factory) -> None:
    mock = LlmMock(
        responses=[
            _result(risk={"breaking": True, "security": False, "major": False}),
            _result(),
        ]
    )
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, v1 = _setup(client, settings, version="v1.0.0")
    v2 = seed_release(client, rid, "v1.1.0", raw_body="body two", published_at="2026-12-16T10:00:00Z")
    response = client.put(
        "/api/settings",
        headers=headers,
        json={
            "review_auto_approve_enabled": True,
            "review_auto_approve_min_confidence": "high",
            "review_auto_approve_skip_high_risk": True,
        },
    )
    assert response.status_code == 200, response.text

    # 项目风险标记不参与自动通过：high 置信度的高风险版本也应通过。
    _enqueue_and_tick(client, v1)
    with client.app.state.runtime.session() as db:
        risky_audit = db.query(Audit).filter(Audit.release_id == v1).first()
        assert risky_audit is not None and risky_audit.status == "approved"
        assert risky_audit.final_md == risky_audit.draft_md

    # 无高风险的高置信度版本在任务完成时自动通过
    _enqueue_and_tick(client, v2)
    with client.app.state.runtime.session() as db:
        clean_audit = db.query(Audit).filter(Audit.release_id == v2).first()
        assert clean_audit is not None and clean_audit.status == "approved"
        assert clean_audit.final_md == clean_audit.draft_md
        assert clean_audit.reviewed_at is not None
        assert (clean_audit.review_note or "").startswith("系统自动通过")


def test_audit_validation_retry_then_success(app_factory) -> None:
    invalid = {"summary": "无效输出", "no_user_visible_changes": False, "confidence": "high", "risk": {}, "items": [{"category": "未知分类", "text_zh": "x"}], "notes": ""}
    mock = LlmMock(
        responses=[
            _ok_response(invalid, prompt=100, completion=10),
            _ok_response(_result(), prompt=150, completion=20),
        ]
    )
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, vid = _setup(client, settings)
    _enqueue_and_tick(client, vid)
    assert len(mock.calls) == 2
    second = mock.calls[1]["messages"]
    assert second[-2]["role"] == "assistant"
    assert second[-1]["role"] == "user"
    assert "校验" in second[-1]["content"]
    with client.app.state.runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit.status == "draft"
        assert audit.tokens_in == 250
        assert audit.tokens_out == 30
        assert audit.error is None
        calls = db.query(LlmCall).order_by(LlmCall.id).all()
        assert [c.status for c in calls] == ["success", "success"]
        assert [c.prompt_tokens for c in calls] == [100, 150]


def test_audit_validation_auto_retries_then_fails_at_max_attempts(app_factory) -> None:
    bad = httpx.Response(200, json={"choices": [{"message": {"content": "这不是 JSON"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 1}})
    mock = LlmMock(responses=[bad, bad, bad, bad])
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, vid = _setup(client, settings)
    client.put("/api/settings", headers=headers, json={"job_max_attempts": 2})
    job_id = _enqueue_and_tick(client, vid)
    runtime = client.app.state.runtime
    # 校验在单次任务内重试一次后仍失败：现在属于可重试错误，任务自动排队重试
    assert len(mock.calls) == 2
    with runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit.status == "draft"
        assert audit.error is None
        assert audit.draft_md is None
        job = db.get(Job, job_id)
        assert job.status == "queued"
        assert job.attempts == 1
        assert job.last_error and "校验失败" in job.last_error
        calls = db.query(LlmCall).all()
        assert len(calls) == 2
        assert all(c.status == "success" for c in calls)
    # 使任务重试立即可用，第二次仍失败 → 达到最大尝试次数，标记失败
    with runtime.session() as db:
        job = db.get(Job, job_id)
        job.available_at = utcnow() - timedelta(seconds=1)
        db.flush()
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit.status == "failed"
        assert audit.error and "校验失败" in audit.error
        assert audit.draft_md is None
        job = db.get(Job, job_id)
        assert job.status == "failed"
        assert job.attempts == 2
        assert job.last_error
        assert len(db.query(LlmCall).all()) == 4
    # failed 进入复核队列
    reviews = client.get("/api/reviews", params={"status": "failed"}).json()
    assert reviews["total"] == 1
    assert reviews["items"][0]["error"]


def test_audit_validation_failure_auto_requeues_without_manual_action(app_factory) -> None:
    bad = httpx.Response(200, json={"choices": [{"message": {"content": "这不是 JSON"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 1}})
    mock = LlmMock(responses=[bad, bad], default=_ok_response(_result()))
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, vid = _setup(client, settings)
    client.put(
        "/api/settings",
        headers=headers,
        json={"job_max_attempts": 1, "scheduler_enabled": True},
    )
    runtime = client.app.state.runtime
    with runtime.session() as db:
        repo = db.get(Repo, rid)
        repo.next_check_at = utcnow() + timedelta(days=1)
        db.flush()
    _enqueue_and_tick(client, vid)
    # tick 内自动重入队的任务 available_at 略晚于本轮 now，下一次调度领取执行
    client.app.state.scheduler.tick(wait=True)
    assert len(mock.calls) == 3  # 失败一次（2 次校验调用）后，自动重试任务成功
    with runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit.status == "draft"
        assert audit.error is None
        assert audit.auto_retry_round == 0  # 成功后重置自动重试计数
        jobs = db.query(Job).order_by(Job.id.asc()).all()
        assert [job.status for job in jobs] == ["failed", "done"]
        assert jobs_service.get_job_payload(jobs[0]).get("trigger") == "manual"
        assert jobs_service.get_job_payload(jobs[1]).get("trigger") == "auto_retry"
        assert jobs[1].attempts == 1


def test_audit_auto_retry_respects_max_rounds(app_factory) -> None:
    bad = httpx.Response(200, json={"choices": [{"message": {"content": "这不是 JSON"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 1}})
    mock = LlmMock(responses=[bad, bad, bad, bad])
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, vid = _setup(client, settings)
    client.put(
        "/api/settings",
        headers=headers,
        json={"job_max_attempts": 1, "scheduler_enabled": True, "review_auto_retry_max_rounds": 1},
    )
    runtime = client.app.state.runtime
    with runtime.session() as db:
        repo = db.get(Repo, rid)
        repo.next_check_at = utcnow() + timedelta(days=1)
        db.flush()
    _enqueue_and_tick(client, vid)
    client.app.state.scheduler.tick(wait=True)
    assert len(mock.calls) == 4
    with runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit.status == "failed"
        assert audit.error and "校验失败" in audit.error
        assert audit.auto_retry_round == 1
        jobs = db.query(Job).order_by(Job.id.asc()).all()
        assert [job.status for job in jobs] == ["failed", "failed"]
        assert [jobs_service.get_job_payload(job).get("trigger") for job in jobs] == ["manual", "auto_retry"]
        assert jobs_service.get_active_job(db, jobs_service.JOB_AUDIT, jobs_service.audit_dedupe_key(vid)) is None


def test_audit_auto_retry_can_be_disabled(app_factory) -> None:
    bad = httpx.Response(200, json={"choices": [{"message": {"content": "这不是 JSON"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 1}})
    mock = LlmMock(responses=[bad, bad])
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, vid = _setup(client, settings)
    client.put(
        "/api/settings",
        headers=headers,
        json={
            "job_max_attempts": 1,
            "scheduler_enabled": True,
            "review_auto_retry_enabled": False,
        },
    )
    runtime = client.app.state.runtime
    with runtime.session() as db:
        repo = db.get(Repo, rid)
        repo.next_check_at = utcnow() + timedelta(days=1)
        db.flush()
    _enqueue_and_tick(client, vid)
    assert len(mock.calls) == 2
    with runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit.status == "failed"
        assert audit.auto_retry_round == 0
        jobs = db.query(Job).order_by(Job.id.asc()).all()
        assert [job.status for job in jobs] == ["failed"]


def test_auto_retryable_audit_failure_classification() -> None:
    assert llm_service.is_auto_retryable_audit_failure("LLM 输出校验失败：模型输出 JSON 解析失败")
    assert llm_service.is_auto_retryable_audit_failure("LLM 请求超时: timeout")
    assert llm_service.is_auto_retryable_audit_failure("LLM 上游错误 HTTP 502: bad gateway")
    assert not llm_service.is_auto_retryable_audit_failure("LLM 未配置完整（需要 base_url、model 与 api_key）")
    assert not llm_service.is_auto_retryable_audit_failure("LLM 每日 token 预算已用尽")
    assert not llm_service.is_auto_retryable_audit_failure(None)


def test_audit_upstream_retry_within_call(app_factory) -> None:
    mock = LlmMock(
        responses=[
            httpx.Response(500, text="temporary"),
            _ok_response(_result(), prompt=10, completion=5),
        ]
    )
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, vid = _setup(client, settings)
    _enqueue_and_tick(client, vid)
    assert len(mock.calls) == 2
    with client.app.state.runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit.status == "draft"
        calls = db.query(LlmCall).order_by(LlmCall.id).all()
        assert [c.status for c in calls] == ["error", "success"]
        assert calls[0].error and "500" in calls[0].error


def test_audit_job_retry_then_fail(app_factory) -> None:
    mock = LlmMock(default=httpx.Response(500, text="always down"))
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, vid = _setup(client, settings)
    client.put("/api/settings", headers=headers, json={"llm_retries": 0, "job_max_attempts": 2})
    runtime = client.app.state.runtime
    with runtime.session() as db:
        job, _ = jobs_service.enqueue_audit(db, vid, "manual")
        job_id = job.id
        db.flush()
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        job = db.get(Job, job_id)
        assert job.status == "queued"
        assert job.attempts == 1
        assert job.available_at > utcnow()
        assert "500" in job.last_error
        # 首次上游失败前 audit 行已随 llm_calls 记录提交，保持 draft 且无错误
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit is not None and audit.status == "draft" and audit.error is None
    # 让重试立即可用，第二次失败后达到 max_attempts → failed
    with runtime.session() as db:
        job = db.get(Job, job_id)
        job.available_at = utcnow() - timedelta(seconds=1)
        db.flush()
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        job = db.get(Job, job_id)
        assert job.status == "failed"
        assert job.attempts == 2
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit.status == "failed"
        assert audit.error and "500" in audit.error


def test_audit_cache_hit(app_factory) -> None:
    mock = LlmMock(default=_result(items=[{"category": "功能", "text_zh": "缓存命中测试"}]), )
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, v1 = _setup(client, settings, raw_body="same body content", version="v1.0.0")
    client.put("/api/settings", headers=headers, json={"llm_concurrency": 1})
    v2 = seed_release(client, rid, "v1.1.0", raw_body="same body content", published_at="2026-12-16T10:00:00Z")
    runtime = client.app.state.runtime
    with runtime.session() as db:
        jobs_service.enqueue_audit(db, v1, "manual")
        jobs_service.enqueue_audit(db, v2, "manual")
        db.flush()
    client.app.state.scheduler.tick(wait=True)
    assert len(mock.calls) == 1
    with runtime.session() as db:
        calls = db.query(LlmCall).order_by(LlmCall.id).all()
        assert [c.status for c in calls] == ["success", "cached"]
        assert calls[1].prompt_tokens == 0 and calls[1].completion_tokens == 0
        assert calls[1].cost_usd == 0.0
        a1 = db.query(Audit).filter(Audit.release_id == v1).first()
        a2 = db.query(Audit).filter(Audit.release_id == v2).first()
        assert a1.status == "draft" and a2.status == "draft"
        assert a1.tokens_in == 120 and a2.tokens_in == 0
        assert a1.tokens_out == 30 and a2.tokens_out == 0
        assert a2.draft_md and "缓存命中测试" in a2.draft_md
        assert a2.model == "mock-model"
    # 修改 body 后缓存失效
    v3 = seed_release(client, rid, "v1.2.0", raw_body="different body content", published_at="2026-12-17T10:00:00Z")
    _enqueue_and_tick(client, v3)
    assert len(mock.calls) == 2


def test_audit_budget_exhausted_marks_failed(app_factory) -> None:
    mock = LlmMock()
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, vid = _setup(client, settings)
    client.put("/api/settings", headers=headers, json={"llm_daily_token_budget": 500})
    runtime = client.app.state.runtime
    with runtime.session() as db:
        db.add(
            LlmCall(
                ts=utcnow(),
                purpose="audit",
                release_id=None,
                model="mock-model",
                prompt_version=None,
                prompt_tokens=400,
                completion_tokens=200,
                cost_usd=0.0,
                duration_ms=1,
                status="success",
                error=None,
            )
        )
        db.flush()
    job_id = _enqueue_and_tick(client, vid)
    assert mock.calls == []
    with runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit.status == "failed"
        assert audit.error and "预算" in audit.error
        job = db.get(Job, job_id)
        assert job.status == "failed"


def test_audit_truncates_long_body(app_factory) -> None:
    mock = LlmMock()
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, vid = _setup(
        client,
        settings,
        raw_body="BEGIN-MARKER-" + ("x" * 2000) + "-END-MARKER",
    )
    client.put("/api/settings", headers=headers, json={"llm_max_input_chars": 1000})
    _enqueue_and_tick(client, vid)
    assert len(mock.calls) == 1
    user_prompt = mock.calls[0]["messages"][1]["content"]
    assert "BEGIN-MARKER-" in user_prompt
    assert "END-MARKER" not in user_prompt
    assert "原文过长，已截断" in user_prompt
    # 截断时明确告知模型不得据此判定「无可见变更」
    assert "不得因为“内容可能不完整”" in user_prompt
    # 原始 raw_body 不被裁剪
    detail = client.get(f"/api/versions/{vid}").json()
    assert "END-MARKER" in detail["raw_body"]


def test_audit_cost_and_pricing(app_factory) -> None:
    mock = LlmMock(
        responses=[
            _ok_response(_result(), prompt=200, completion=50),
        ]
    )
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, vid = _setup(client, settings)
    client.put(
        "/api/settings",
        headers=headers,
        json={"llm_price_input_per_million": 2.0, "llm_price_output_per_million": 4.0},
    )
    _enqueue_and_tick(client, vid)
    with client.app.state.runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        expected = (200 / 1_000_000) * 2.0 + (50 / 1_000_000) * 4.0
        assert audit.cost_usd == pytest.approx(expected, rel=1e-9)
        call = db.query(LlmCall).first()
        assert call.cost_usd == pytest.approx(expected, rel=1e-9)


def test_audit_invalid_private_base_url_marks_failed(app_factory) -> None:
    mock = LlmMock()
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, vid = _setup(client, settings)
    runtime = client.app.state.runtime
    # 绕过设置校验直接写入私网地址（模拟旧数据/手工修改 DB）
    with runtime.session() as db:
        row = db.get(Setting, "llm_base_url")
        row.value_json = json.dumps("http://127.0.0.1:9999/v1")
        db.flush()
    job_id = _enqueue_and_tick(client, vid)
    assert mock.calls == []
    with runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit.status == "failed"
        assert audit.error
        job = db.get(Job, job_id)
        assert job.status == "failed"


def test_audit_reexisting_audit_reset_on_success(app_factory) -> None:
    mock = LlmMock(default=_result(items=[{"category": "修复", "text_zh": "重新生成结果"}]))
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, rid, vid = _setup(client, settings, audit_status="approved", final_md="旧最终文本")
    response = client.post(f"/api/versions/{vid}/reaudit", headers=headers)
    assert response.status_code == 200
    assert response.json()["enqueued"] is True
    client.app.state.scheduler.tick(wait=True)
    with client.app.state.runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        assert audit.status == "draft"
        assert audit.final_md is None
        assert audit.reviewed_at is None
        assert "- **修复**：重新生成结果" in audit.draft_md


def _changelog_body(count: int = 8) -> str:
    lines = ["<h3 id=\"cn\">新增功能</h3>", ""]
    for index in range(count):
        lines.append(
            f"- 支持第 {index + 1} 项用户可见功能，改善相关操作行为并修复边界问题。 @user{index}"
        )
    return "\n".join(lines)


def test_audit_no_visible_changes_misjudgment_retries(app_factory) -> None:
    mock = LlmMock(
        responses=[
            _result(no_changes=True, items=[]),
            _result(items=[{"category": "功能", "text_zh": "支持新的用户可见功能"}]),
        ]
    )
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, _rid, vid = _setup(client, settings, raw_body=_changelog_body())
    _enqueue_and_tick(client, vid)
    assert len(mock.calls) == 2
    correction = mock.calls[1]["messages"][-1]["content"]
    assert "@用户名" in correction and "no_user_visible_changes" in correction
    with client.app.state.runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        payload = json.loads(audit.draft_json)
        assert payload["no_user_visible_changes"] is False
        assert payload["items"][0]["text_zh"] == "支持新的用户可见功能"
        assert audit.prompt_version == "audit_v4"
        assert audit.confidence == "high"


def test_audit_no_visible_changes_persistent_downgrades_and_blocks_auto_approve(app_factory) -> None:
    mock = LlmMock(
        responses=[
            _result(no_changes=True, items=[]),
            _result(no_changes=True, items=[]),
        ]
    )
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, _rid, vid = _setup(client, settings, raw_body=_changelog_body())
    client.put(
        "/api/settings",
        headers=headers,
        json={"review_auto_approve_enabled": True, "review_auto_approve_min_confidence": "high"},
    )
    _enqueue_and_tick(client, vid)
    assert len(mock.calls) == 2
    with client.app.state.runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        payload = json.loads(audit.draft_json)
        assert payload["no_user_visible_changes"] is True
        assert audit.confidence == "low"
        assert audit.status == "draft"
        assert "禁止自动通过" in payload["notes"]
        assert db.query(LlmCache).count() == 0


def test_audit_truncated_output_retries_with_condensed_instruction(app_factory) -> None:
    truncated = httpx.Response(
        200,
        json={
            "model": "mock-model",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": '{"summary":"很长","items":[{"category":"功能","text_zh":"未闭合',
                    },
                    "finish_reason": "length",
                }
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 4096, "total_tokens": 4196},
        },
    )
    mock = LlmMock(
        responses=[
            truncated,
            _ok_response(_result(items=[{"category": "功能", "text_zh": "精简后的核心变更"}])),
        ]
    )
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    _headers, _rid, vid = _setup(client, settings, raw_body=_changelog_body(count=30))
    _enqueue_and_tick(client, vid)
    assert len(mock.calls) == 2
    hint = mock.calls[1]["messages"][-1]["content"]
    assert "max_tokens" in hint and "items 最多 12 条" in hint
    with client.app.state.runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == vid).first()
        payload = json.loads(audit.draft_json)
        assert payload["items"][0]["text_zh"] == "精简后的核心变更"
        assert audit.status == "draft"
        assert audit.error is None


def _quiet_hours_all_day_for_today() -> dict:
    """把「今天」（按 Asia/Shanghai）设为 00:00:00–24:00:00 全天禁止。"""

    from datetime import timezone as _tz

    from app.core.timeutil import get_zone

    local = utcnow().replace(tzinfo=_tz.utc).astimezone(get_zone("Asia/Shanghai"))
    weekday = str(local.weekday())
    days = {
        key: {"enabled": False, "windows": []}
        for key in ("0", "1", "2", "3", "4", "5", "6")
    }
    days[weekday] = {"enabled": True, "windows": [{"start": "00:00:00", "end": "24:00:00"}]}
    return {"days": days}


def test_quiet_hours_block_llm_jobs_but_not_fetch(app_factory) -> None:
    mock = LlmMock()
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, _rid, vid = _setup(client, settings)
    client.put(
        "/api/settings",
        headers=headers,
        json={
            "timezone": "Asia/Shanghai",
            "llm_quiet_hours_enabled": True,
            "llm_quiet_hours": _quiet_hours_all_day_for_today(),
        },
    )
    job_id = _enqueue_and_tick(client, vid)
    # 禁止时段内：审核任务保持排队，LLM 未被调用
    assert mock.calls == []
    with client.app.state.runtime.session() as db:
        job = db.get(Job, job_id)
        assert job.status == "queued"
        assert job.attempts == 0

    status = client.get("/api/status").json()
    quiet = status["scheduler"]["llm_quiet_hours"]
    assert quiet["enabled"] is True
    assert quiet["blocked"] is True
    assert quiet["timezone"] == "Asia/Shanghai"
    assert quiet["blocked_until"]

    # 关闭开关后立即恢复审核，且时段配置仍完整保留
    saved = client.get("/api/settings").json()
    assert saved["values"]["llm_quiet_hours"]["days"]
    client.put("/api/settings", headers=headers, json={"llm_quiet_hours_enabled": False})
    after = client.get("/api/settings").json()
    assert after["values"]["llm_quiet_hours_enabled"] is False
    assert after["values"]["llm_quiet_hours"] == saved["values"]["llm_quiet_hours"]
    client.app.state.scheduler.tick(wait=True)
    assert len(mock.calls) == 1
    with client.app.state.runtime.session() as db:
        assert db.get(Job, job_id).status == "done"


def test_quiet_hours_window_outside_does_not_block(app_factory) -> None:
    mock = LlmMock()
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, _rid, vid = _setup(client, settings)
    # 每天 00:00:00–00:00:01 的极小窗口：正常不会命中，审核应立即执行
    days = {key: {"enabled": True, "windows": [{"start": "00:00:00", "end": "00:00:01"}]}
            for key in ("0", "1", "2", "3", "4", "5", "6")}
    client.put(
        "/api/settings",
        headers=headers,
        json={"llm_quiet_hours_enabled": True, "llm_quiet_hours": {"days": days}},
    )
    _enqueue_and_tick(client, vid)
    assert len(mock.calls) == 1


def test_reaudit_response_reports_quiet_hours_block(app_factory) -> None:
    mock = LlmMock()
    client, settings = app_factory(llm_transport=httpx.MockTransport(mock.handler))
    headers, _rid, vid = _setup(client, settings)
    client.put(
        "/api/settings",
        headers=headers,
        json={
            "timezone": "Asia/Shanghai",
            "llm_quiet_hours_enabled": True,
            "llm_quiet_hours": _quiet_hours_all_day_for_today(),
        },
    )
    response = client.post(f"/api/versions/{vid}/reaudit", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["enqueued"] is True
    assert body["quiet_hours_blocked"] is True
    assert "禁止审核时段" in body["quiet_hours_note"]
