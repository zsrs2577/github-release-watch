"""待审自动通过：规则应用到现有队列、风险保护、置信度门槛与活动重审任务保护。"""

from __future__ import annotations

from app.db.models import Audit
from app.services import jobs as jobs_service
from conftest import auth_headers, create_repo, login, seed_release


def _audit(client, release_id: int) -> Audit:
    runtime = client.app.state.runtime
    with runtime.session() as db:
        audit = db.query(Audit).filter(Audit.release_id == release_id).first()
        assert audit is not None
        return audit


def test_auto_approve_settings_applies_to_existing_drafts(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    clean = seed_release(client, rid, "v1.0.0", audit_status="draft", confidence="high", high_risk=False)
    risky = seed_release(client, rid, "v1.1.0", audit_status="draft", confidence="high", high_risk=True)
    medium = seed_release(client, rid, "v1.2.0", audit_status="draft", confidence="medium", high_risk=False)
    failed = seed_release(client, rid, "v1.3.0", audit_status="failed", confidence="high", high_risk=False)
    already = seed_release(client, rid, "v1.4.0", audit_status="approved", confidence="high", high_risk=False)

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

    approved = _audit(client, clean)
    assert approved.status == "approved"
    assert approved.final_md == approved.draft_md
    assert approved.reviewed_at is not None
    assert (approved.review_note or "").startswith("系统自动通过")
    # 高风险保护开启、置信度门槛 high：其余草稿保持待审；failed/approved 不改写
    assert _audit(client, risky).status == "draft"
    assert _audit(client, medium).status == "draft"
    assert _audit(client, failed).status == "failed"
    assert _audit(client, already).status == "approved"
    pending = client.get("/api/reviews?status=draft").json()
    assert clean not in {item["release_id"] for item in pending["items"]}

    # 关闭高风险保护后，只新增高风险草稿通过；中置信度仍需达到门槛
    response = client.put("/api/settings", headers=headers, json={"review_auto_approve_skip_high_risk": False})
    assert response.status_code == 200, response.text
    assert _audit(client, risky).status == "approved"
    assert _audit(client, medium).status == "draft"

    # 门槛降到 medium 后，中置信度草稿通过
    response = client.put("/api/settings", headers=headers, json={"review_auto_approve_min_confidence": "medium"})
    assert response.status_code == 200, response.text
    assert _audit(client, medium).status == "approved"


def test_auto_approve_sweep_skips_active_reaudit_job(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    release_id = seed_release(client, rid, "v2.0.0", audit_status="draft", confidence="high", high_risk=False)
    runtime = client.app.state.runtime
    with runtime.session() as db:
        jobs_service.enqueue_audit(db, release_id, "reaudit")
        db.flush()

    response = client.put(
        "/api/settings",
        headers=headers,
        json={"review_auto_approve_enabled": True},
    )
    assert response.status_code == 200, response.text
    # 活动审核任务尚未完成，不应拿旧草稿自动通过
    assert _audit(client, release_id).status == "draft"


def test_auto_approve_default_keeps_drafts(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    release_id = seed_release(client, rid, "v3.0.0", audit_status="draft", confidence="high", high_risk=False)
    response = client.put("/api/settings", headers=headers, json={"repo_check_interval_minutes": 30})
    assert response.status_code == 200
    assert _audit(client, release_id).status == "draft"


def test_auto_approve_never_approves_empty_body(client, settings) -> None:
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    release_id = seed_release(
        client,
        rid,
        "v3.1.0",
        raw_body="   ",
        audit_status="draft",
        confidence="high",
        high_risk=False,
        draft_md="## v3.1.0\n\n- 残留草稿",
    )
    response = client.put(
        "/api/settings",
        headers=headers,
        json={
            "review_auto_approve_enabled": True,
            "review_auto_approve_min_confidence": "high",
            "review_auto_approve_skip_high_risk": False,
        },
    )
    assert response.status_code == 200, response.text
    # 即使已有高置信度草稿且自动通过规则全部满足，空白正文也不得自动通过。
    assert _audit(client, release_id).status == "draft"
