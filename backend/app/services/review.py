"""单版本审核操作（PATCH / approve / reject / reaudit），单条与批量共用。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..core.timeutil import utcnow
from ..db.models import Audit, Job, Release
from . import jobs, llm, search, settings as settings_service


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
    if created and audit is not None:
        audit.status = "draft"
        audit.error = None
        audit.reviewed_at = None
        audit.updated_at = utcnow()
        db.flush()
    return job, created
