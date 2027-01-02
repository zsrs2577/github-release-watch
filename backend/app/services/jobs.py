"""jobs 表入队、去重与查询辅助（业务语义在 scheduler 中执行）。"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.timeutil import utcnow
from ..db.models import Job

JOB_FETCH = "fetch_repo"
JOB_AUDIT = "audit_release"
JOB_PACKAGES = "release_packages"
JOB_ABOUT = "repo_about"
JOB_ABOUT_REFRESH = "repo_about_refresh"
ACTIVE_STATUSES = ("queued", "running")


def fetch_dedupe_key(repo_id: int) -> str:
    return f"fetch_repo:{repo_id}"


def audit_dedupe_key(release_id: int) -> str:
    return f"audit_release:{release_id}"


def packages_dedupe_key(release_id: int) -> str:
    return f"release_packages:{release_id}"


def about_dedupe_key(repo_id: int) -> str:
    return f"repo_about:{repo_id}"


def about_refresh_dedupe_key(repo_id: int) -> str:
    return f"repo_about_refresh:{repo_id}"


def get_active_job(db: Session, kind: str, dedupe_key: str) -> Job | None:
    return (
        db.execute(
            select(Job)
            .where(Job.kind == kind, Job.dedupe_key == dedupe_key, Job.status.in_(ACTIVE_STATUSES))
            .order_by(Job.id.asc())
        )
        .scalars()
        .first()
    )


def get_job_payload(job: Job) -> dict[str, Any]:
    try:
        data = json.loads(job.payload_json or "{}")
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def enqueue_job(
    db: Session,
    kind: str,
    payload: dict[str, Any],
    *,
    dedupe_key: str | None = None,
    priority: int = 0,
) -> tuple[Job, bool]:
    """入队；存在 queued/running 的同 dedupe 任务时复用（返回 ``(job, False)``）。"""

    now = utcnow()
    if dedupe_key:
        existing = get_active_job(db, kind, dedupe_key)
        if existing is not None:
            return existing, False
    job = Job(
        kind=kind,
        payload_json=json.dumps(payload, ensure_ascii=False),
        status="queued",
        priority=priority,
        dedupe_key=dedupe_key,
        attempts=0,
        available_at=now,
        leased_until=None,
        last_error=None,
        created_at=now,
        updated_at=now,
    )
    try:
        with db.begin_nested():
            db.add(job)
            db.flush()
    except IntegrityError:
        existing = get_active_job(db, kind, dedupe_key or "") if dedupe_key else None
        if existing is None:
            raise
        return existing, False
    return job, True


def enqueue_fetch(
    db: Session,
    repo_id: int,
    trigger: str,
    *,
    backfill: bool = False,
    priority: int | None = None,
) -> tuple[Job, bool]:
    """入队抓取任务；单仓库活动任务最多一个，手动/回填复用已有任务。"""

    if priority is None:
        priority = {"schedule": 0, "manual": 10, "backfill": 20}.get(trigger, 0)
    key = fetch_dedupe_key(repo_id)
    existing = get_active_job(db, JOB_FETCH, key)
    payload = {"repo_id": repo_id, "trigger": trigger, "backfill": bool(backfill or trigger == "backfill")}
    if existing is not None:
        if existing.status == "queued":
            current = get_job_payload(existing)
            upgraded = False
            if trigger == "backfill":
                current["trigger"] = "backfill"
                current["backfill"] = True
                upgraded = True
            elif trigger == "manual" and current.get("trigger") != "manual":
                current["trigger"] = "manual"
                upgraded = True
            if upgraded:
                existing.payload_json = json.dumps(current, ensure_ascii=False)
                existing.priority = max(int(existing.priority or 0), int(priority))
                existing.updated_at = utcnow()
                db.flush()
        return existing, False
    return enqueue_job(db, JOB_FETCH, payload, dedupe_key=key, priority=priority)


def enqueue_audit(
    db: Session,
    release_id: int,
    trigger: str = "auto",
    *,
    priority: int | None = None,
) -> tuple[Job, bool]:
    """入队审核任务；同一 release 活动任务最多一个。"""

    if priority is None:
        priority = {"auto": 0, "backfill": 5, "reaudit": 10}.get(trigger, 0)
    key = audit_dedupe_key(release_id)
    payload = {"release_id": release_id, "trigger": trigger}
    existing = get_active_job(db, JOB_AUDIT, key)
    if existing is not None:
        return existing, False
    return enqueue_job(db, JOB_AUDIT, payload, dedupe_key=key, priority=priority)


def enqueue_packages(
    db: Session,
    release_id: int,
    trigger: str = "auto",
    *,
    priority: int | None = None,
) -> tuple[Job, bool]:
    """入队安装包分类任务；同一 release 活动任务最多一个。"""

    if priority is None:
        priority = {"auto": 0, "backfill": 5}.get(trigger, 0)
    key = packages_dedupe_key(release_id)
    payload = {"release_id": release_id, "trigger": trigger}
    existing = get_active_job(db, JOB_PACKAGES, key)
    if existing is not None:
        return existing, False
    return enqueue_job(db, JOB_PACKAGES, payload, dedupe_key=key, priority=priority)


def enqueue_about(
    db: Session,
    repo_id: int,
    trigger: str = "auto",
    *,
    priority: int | None = None,
) -> tuple[Job, bool]:
    """入队仓库简介翻译任务；同一仓库活动任务最多一个。"""

    if priority is None:
        priority = {"auto": 0, "backfill": 5}.get(trigger, 0)
    key = about_dedupe_key(repo_id)
    payload = {"repo_id": repo_id, "trigger": trigger}
    existing = get_active_job(db, JOB_ABOUT, key)
    if existing is not None:
        return existing, False
    return enqueue_job(db, JOB_ABOUT, payload, dedupe_key=key, priority=priority)


def enqueue_about_refresh(
    db: Session,
    repo_id: int,
    trigger: str = "schedule",
    *,
    priority: int | None = None,
) -> tuple[Job, bool]:
    """入队仓库 About 刷新任务；同一仓库活动任务最多一个。"""

    if priority is None:
        priority = {"schedule": 0, "manual": 10, "backfill": 20}.get(trigger, 0)
    key = about_refresh_dedupe_key(repo_id)
    payload = {"repo_id": repo_id, "trigger": trigger}
    existing = get_active_job(db, JOB_ABOUT_REFRESH, key)
    if existing is not None:
        return existing, False
    return enqueue_job(db, JOB_ABOUT_REFRESH, payload, dedupe_key=key, priority=priority)


def count_jobs(db: Session, *, kind: str | None = None, status: str | None = None) -> int:
    from sqlalchemy import func

    statement = select(func.count()).select_from(Job)
    if kind is not None:
        statement = statement.where(Job.kind == kind)
    if status is not None:
        statement = statement.where(Job.status == status)
    return int(db.execute(statement).scalar() or 0)


def count_failed_since(db: Session, since: datetime) -> int:
    from sqlalchemy import func

    statement = select(func.count()).select_from(Job).where(Job.status == "failed", Job.updated_at >= since)
    return int(db.execute(statement).scalar() or 0)


def delete_jobs_for_repo(db: Session, repo_id: int, release_ids: list[int] | None = None) -> int:
    """删除仓库相关抓取任务及 release 审核任务（含历史任务）。"""

    jobs = db.execute(
        select(Job).where(
            Job.kind.in_((JOB_FETCH, JOB_AUDIT, JOB_PACKAGES, JOB_ABOUT, JOB_ABOUT_REFRESH))
        )
    ).scalars().all()
    removed = 0
    release_set = set(release_ids or [])
    for job in jobs:
        payload = get_job_payload(job)
        if job.kind == JOB_FETCH and payload.get("repo_id") == repo_id:
            db.delete(job)
            removed += 1
        elif job.kind in (JOB_ABOUT, JOB_ABOUT_REFRESH) and payload.get("repo_id") == repo_id:
            db.delete(job)
            removed += 1
        elif job.kind in (JOB_AUDIT, JOB_PACKAGES) and payload.get("release_id") in release_set:
            db.delete(job)
            removed += 1
    return removed


def delete_jobs_for_release(db: Session, release_id: int) -> int:
    """删除单个版本相关的审核/安装包任务（含历史任务），不影响仓库抓取任务。"""

    jobs = db.execute(
        select(Job).where(Job.kind.in_((JOB_AUDIT, JOB_PACKAGES)))
    ).scalars().all()
    removed = 0
    for job in jobs:
        payload = get_job_payload(job)
        if payload.get("release_id") == release_id:
            db.delete(job)
            removed += 1
    return removed
