"""后台任务记录 API：/api/jobs*（覆盖全部任务类型）。"""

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
    prefix="/api/jobs",
    tags=["jobs"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)

JOB_KINDS = (
    jobs.JOB_FETCH,
    jobs.JOB_AUDIT,
    jobs.JOB_PACKAGES,
    jobs.JOB_ABOUT,
    jobs.JOB_ABOUT_REFRESH,
)
JOB_STATUSES = {"queued", "running", "done", "failed"}


def _job_item(
    job: Job,
    payload: dict,
    release: Release | None,
    repo: Repo | None,
    *,
    detail: bool = False,
) -> dict:
    item = {
        "id": job.id,
        "kind": job.kind,
        "repo_id": repo.id if repo is not None else payload.get("repo_id"),
        "repo_name": repo.name if repo is not None else None,
        "release_id": release.id if release is not None else payload.get("release_id"),
        "version": release.version if release is not None else None,
        "trigger": payload.get("trigger"),
        "status": job.status,
        "attempts": int(job.attempts or 0),
        "priority": int(job.priority or 0),
        "last_error": job.last_error,
        "available_at": to_iso(job.available_at),
        "leased_until": to_iso(job.leased_until),
        "created_at": to_iso(job.created_at),
        "updated_at": to_iso(job.updated_at),
    }
    if detail:
        item["payload"] = payload
    return item


def _payload_int(payload: dict, key: str) -> int | None:
    value = payload.get(key)
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _resolve_related(
    db: Session,
    payloads: dict[int, dict],
) -> tuple[dict[int, Release], dict[int, Repo]]:
    release_ids = {
        value
        for payload in payloads.values()
        if (value := _payload_int(payload, "release_id")) is not None
    }
    releases = (
        {
            release.id: release
            for release in db.execute(select(Release).where(Release.id.in_(release_ids)))
            .scalars()
            .all()
        }
        if release_ids
        else {}
    )
    repo_ids = {
        value
        for payload in payloads.values()
        if (value := _payload_int(payload, "repo_id")) is not None
    } | {release.repo_id for release in releases.values()}
    repos = (
        {
            repo.id: repo
            for repo in db.execute(select(Repo).where(Repo.id.in_(repo_ids))).scalars().all()
        }
        if repo_ids
        else {}
    )
    return releases, repos


@router.get("")
def list_jobs(
    kind: str | None = Query(None),
    status: str | None = Query(None),
    repo_id: int | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    if kind is not None and kind not in JOB_KINDS:
        raise validation_error("kind 只能是 fetch_repo|audit_release|release_packages|repo_about|repo_about_refresh")
    if status is not None and status not in JOB_STATUSES:
        raise validation_error("status 只能是 queued|running|done|failed")
    conditions = []
    if kind is not None:
        conditions.append(Job.kind == kind)
    if status is not None:
        conditions.append(Job.status == status)
    if repo_id is not None:
        release_ids = (
            db.execute(select(Release.id).where(Release.repo_id == repo_id)).scalars().all()
        )
        keys = [
            jobs.fetch_dedupe_key(repo_id),
            jobs.about_dedupe_key(repo_id),
            jobs.about_refresh_dedupe_key(repo_id),
        ]
        keys.extend(jobs.audit_dedupe_key(rid) for rid in release_ids)
        keys.extend(jobs.packages_dedupe_key(rid) for rid in release_ids)
        conditions.append(Job.dedupe_key.in_(keys))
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
    releases, repos = _resolve_related(db, payloads)
    items: list[dict] = []
    for job in rows:
        payload = payloads[job.id]
        release = releases.get(_payload_int(payload, "release_id"))
        repo_id_value = release.repo_id if release is not None else _payload_int(payload, "repo_id")
        repo = repos.get(repo_id_value)
        items.append(_job_item(job, payload, release, repo))
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/{job_id}")
def get_job(job_id: int, db: Session = Depends(get_db)) -> dict:
    job = db.get(Job, job_id)
    if job is None:
        raise AppError(404, "NOT_FOUND", "任务不存在")
    payload = jobs.get_job_payload(job)
    releases, repos = _resolve_related(db, {job.id: payload})
    release = releases.get(_payload_int(payload, "release_id"))
    repo_id_value = release.repo_id if release is not None else _payload_int(payload, "repo_id")
    repo = repos.get(repo_id_value)
    return _job_item(job, payload, release, repo, detail=True)
