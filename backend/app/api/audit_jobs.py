"""审核任务记录 API：/api/audit-jobs*。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import AppError, validation_error
from ..core.timeutil import to_iso
from ..db.models import Job, Release, Repo
from ..services import jobs
from .deps import get_db, require_csrf, require_session

router = APIRouter(
    prefix="/api/audit-jobs",
    tags=["audit-jobs"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)

_AUDIT_JOB_STATUSES = {"queued", "running", "done", "failed"}


def _audit_job_item(
    job: Job,
    payload: dict,
    release: Release | None,
    repo: Repo | None,
    *,
    detail: bool = False,
) -> dict:
    item = {
        "id": job.id,
        "release_id": release.id if release is not None else payload.get("release_id"),
        "version": release.version if release is not None else None,
        "repo_id": repo.id if repo is not None else None,
        "repo_name": repo.name if repo is not None else None,
        "trigger": payload.get("trigger"),
        "status": job.status,
        "attempts": int(job.attempts or 0),
        "last_error": job.last_error,
        "available_at": to_iso(job.available_at),
        "leased_until": to_iso(job.leased_until),
        "created_at": to_iso(job.created_at),
        "updated_at": to_iso(job.updated_at),
    }
    if detail:
        item.update(
            {
                "kind": job.kind,
                "priority": int(job.priority or 0),
                "payload": payload,
            }
        )
    return item


@router.get("")
def list_audit_jobs(
    release_id: int | None = Query(None),
    repo_id: int | None = Query(None),
    status: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    if status is not None and status not in _AUDIT_JOB_STATUSES:
        raise validation_error("status 只能是 queued|running|done|failed")
    conditions = [Job.kind == jobs.JOB_AUDIT]
    if release_id is not None:
        conditions.append(Job.dedupe_key == jobs.audit_dedupe_key(release_id))
    if repo_id is not None:
        release_ids = (
            db.execute(select(Release.id).where(Release.repo_id == repo_id)).scalars().all()
        )
        conditions.append(
            Job.dedupe_key.in_(
                [jobs.audit_dedupe_key(value) for value in release_ids]
            )
        )
    if status is not None:
        conditions.append(Job.status == status)
    total = int(
        db.execute(select(func.count()).select_from(Job).where(*conditions)).scalar() or 0
    )
    rows = (
        db.execute(
            select(Job)
            .where(*conditions)
            .order_by(Job.updated_at.desc(), Job.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    payloads = {job.id: jobs.get_job_payload(job) for job in rows}
    release_ids = {
        int(payload["release_id"])
        for payload in payloads.values()
        if payload.get("release_id") is not None
    }
    releases = (
        {
            release.id: release
            for release in db.execute(
                select(Release).where(Release.id.in_(release_ids))
            )
            .scalars()
            .all()
        }
        if release_ids
        else {}
    )
    repo_ids = {release.repo_id for release in releases.values()}
    repos = (
        {
            repo.id: repo
            for repo in db.execute(select(Repo).where(Repo.id.in_(repo_ids)))
            .scalars()
            .all()
        }
        if repo_ids
        else {}
    )
    items: list[dict] = []
    for job in rows:
        payload = payloads[job.id]
        release = releases.get(payload.get("release_id"))
        repo = repos.get(release.repo_id) if release is not None else None
        items.append(_audit_job_item(job, payload, release, repo))
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/{job_id}")
def get_audit_job(job_id: int, db: Session = Depends(get_db)) -> dict:
    job = db.get(Job, job_id)
    if job is None or job.kind != jobs.JOB_AUDIT:
        raise AppError(404, "NOT_FOUND", "审核任务不存在")
    payload = jobs.get_job_payload(job)
    release = (
        db.get(Release, int(payload["release_id"]))
        if payload.get("release_id") is not None
        else None
    )
    repo = db.get(Repo, release.repo_id) if release is not None else None
    return _audit_job_item(job, payload, release, repo, detail=True)
