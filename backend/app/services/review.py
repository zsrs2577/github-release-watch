"""单版本审核操作（PATCH / approve / reject / reaudit），单条与批量共用。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..core.logging import get_logger
from ..core.timeutil import utcnow
from ..db.models import Audit, Job, Release
from ..schemas.audit import body_has_substantive_changes
from . import jobs, llm, quiet_hours, search, settings as settings_service

logger = get_logger("review")

AUTO_APPROVE_SETTING_KEYS = (
    "review_auto_approve_enabled",
    "review_auto_approve_min_confidence",
)
_CONFIDENCE_RANK = {"low": 1, "medium": 2, "high": 3}


def get_audit(db: Session, release_id: int) -> Audit | None:
    return db.execute(select(Audit).where(Audit.release_id == release_id)).scalars().first()


def patch_audit(
    db: Session,
    release: Release,
    audit: Audit,
    *,
    final_md_provided: bool,
    final_md: str | None,
    draft_md_provided: bool,
    draft_md: str | None,
) -> Audit:
    changed = False
    if final_md_provided:
        audit.final_md = final_md
        changed = True
    if draft_md_provided:
        audit.draft_md = draft_md
        changed = True
    if changed:
        audit.updated_at = utcnow()
        db.flush()
        search.reindex_release(db, release.id)
    return audit


def approve_audit(db: Session, release: Release, audit: Audit, final_md: str | None = None) -> Audit:
    now = utcnow()
    if final_md is not None:
        audit.final_md = final_md
    elif audit.final_md is None:
        audit.final_md = audit.draft_md
    audit.status = "approved"
    audit.reviewed_at = now
    audit.updated_at = now
    db.flush()
    search.reindex_release(db, release.id)
    return audit


def _auto_approve_eligible(audit: Audit, values: dict[str, Any]) -> bool:
    if not bool(values.get("review_auto_approve_enabled")):
        return False
    if audit.status != "draft" or audit.error or not audit.confidence or not (audit.draft_md or "").strip():
        return False
    confidence_rank = _CONFIDENCE_RANK.get(audit.confidence)
    min_confidence = str(values.get("review_auto_approve_min_confidence") or "high")
    min_rank = _CONFIDENCE_RANK.get(min_confidence, 3)
    if confidence_rank is None or confidence_rank < min_rank:
        return False
    return True


def maybe_auto_approve_draft(
    db: Session,
    release: Release,
    audit: Audit,
    *,
    values: dict[str, Any] | None = None,
    guard_active_job: bool = False,
) -> bool:
    """按当前设置尝试自动通过一条草稿；返回是否执行了自动通过。"""

    if not (release.raw_body or "").strip():
        # 空白版本没有可核对的原文，禁止自动通过；即使历史上残留了高置信度草稿也一样。
        return False
    try:
        draft = json.loads(audit.draft_json or "{}")
    except ValueError:
        draft = {}
    if isinstance(draft, dict) and not (draft.get("items") or []):
        # 模型说「无可见变更」但原文明显有多条功能/修复描述时，禁止自动通过，
        # 避免把旧提示词或长文本导致的误判静默定性。
        if body_has_substantive_changes(release.raw_body or ""):
            return False
    effective = values if values is not None else settings_service.get_effective_values(db)
    if not _auto_approve_eligible(audit, effective):
        return False
    if guard_active_job and jobs.get_active_job(db, jobs.JOB_AUDIT, jobs.audit_dedupe_key(release.id)) is not None:
        # 重审任务活动期间旧草稿不能代表最新结果，留待任务完成后再判断。
        return False
    note = f"系统自动通过：审核置信度 {audit.confidence}"
    approve_audit(db, release, audit)
    audit.review_note = note
    audit.updated_at = utcnow()
    db.flush()
    return True


def apply_auto_approve_policy(db: Session) -> int:
    """把当前自动通过规则应用到现有待审草稿；返回本次自动通过数量。"""

    values = settings_service.get_effective_values(db)
    if not bool(values.get("review_auto_approve_enabled")):
        return 0
    drafts = db.execute(select(Audit).where(Audit.status == "draft").order_by(Audit.id.asc())).scalars().all()
    approved = 0
    for audit in drafts:
        release = db.get(Release, audit.release_id)
        if release is None:
            continue
        if maybe_auto_approve_draft(db, release, audit, values=values, guard_active_job=True):
            approved += 1
    return approved


def reject_audit(db: Session, release: Release, audit: Audit, note: str | None = None) -> Audit:
    now = utcnow()
    audit.status = "rejected"
    audit.review_note = note
    audit.reviewed_at = now
    audit.updated_at = now
    db.flush()
    search.reindex_release(db, release.id)
    return audit


def enqueue_reaudit(
    db: Session,
    runtime: Any,
    release: Release,
    audit: Audit | None,
) -> tuple[Job, bool]:
    """重新审核入队；无正文 / LLM 未配置 / 预算耗尽分别返回契约错误码。"""

    if not (release.raw_body or "").strip():
        raise AppError(409, "NO_RELEASE_BODY", "该版本没有原文，无法重新审核")
    if not settings_service.llm_configured(db):
        raise AppError(409, "LLM_NOT_CONFIGURED", "LLM 未配置完整（需要 base_url、model 与 api_key）")
    active = jobs.get_active_job(db, jobs.JOB_AUDIT, jobs.audit_dedupe_key(release.id))
    if active is not None:
        return active, False
    if llm.budget_exhausted(db):
        raise AppError(429, "LLM_BUDGET_EXHAUSTED", "最近 24 小时 LLM token 预算已用尽")
    job, created = jobs.enqueue_audit(db, release.id, "reaudit", priority=10)
    quiet_note = quiet_hours.block_note(settings_service.get_effective_values(db))
    if created and audit is not None:
        audit.status = "draft"
        audit.error = None
        audit.reviewed_at = None
        audit.auto_retry_round = 0
        audit.updated_at = utcnow()
        db.flush()
    if quiet_note and created:
        logger.info("版本 %s 重新审核已入队但处于禁止时段：%s", release.version, quiet_note)
    return job, created


def enqueue_auto_retry_audits(db: Session, *, now: datetime | None = None) -> int:
    """把已知可重试错误的失败审核自动重新入队，返回新入队数量。"""

    values = settings_service.get_effective_values(db)
    if not bool(values.get("review_auto_retry_enabled", True)):
        return 0
    max_rounds = int(values.get("review_auto_retry_max_rounds", 0) or 0)
    audits = (
        db.execute(select(Audit).where(Audit.status == "failed").order_by(Audit.id.asc()))
        .scalars()
        .all()
    )
    if not audits:
        return 0
    if not settings_service.llm_configured(db) or llm.budget_exhausted(db):
        return 0
    current = now or utcnow()
    retried = 0
    for audit in audits:
        if not llm.is_auto_retryable_audit_failure(audit.error):
            continue
        release = db.get(Release, audit.release_id)
        if release is None or not (release.raw_body or "").strip():
            continue
        if jobs.get_active_job(db, jobs.JOB_AUDIT, jobs.audit_dedupe_key(release.id)) is not None:
            continue
        round_no = int(audit.auto_retry_round or 0)
        if max_rounds > 0 and round_no >= max_rounds:
            continue
        if round_no > 0 and audit.updated_at is not None:
            delay = min(60 * (2 ** min(round_no - 1, 5)), 1800)
            if current < audit.updated_at + timedelta(seconds=delay):
                continue
        job, created = jobs.enqueue_audit(db, release.id, "auto_retry", priority=1)
        if not created:
            continue
        previous_error = audit.error or ""
        audit.status = "draft"
        audit.error = None
        audit.reviewed_at = None
        audit.auto_retry_round = round_no + 1
        audit.updated_at = current
        db.flush()
        retried += 1
        logger.info(
            "审核 #%s（%s）因已知可重试错误自动重新入队，第 %s 轮，任务 #%s：%s",
            audit.id,
            release.version,
            audit.auto_retry_round,
            job.id,
            previous_error,
        )
    return retried
