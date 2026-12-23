"""运行记录 API：/api/runs*。"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..core.timeutil import utcnow
from ..db.models import Job, Repo, Run
from ..schemas.serializers import run_serializer
from ..services import jobs
from .deps import get_db, require_csrf, require_session

router = APIRouter(
    prefix="/api/runs",
    tags=["runs"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)


@router.get("")
def list_runs(
    repo_id: int | None = Query(None),
    status: str | None = Query(None),
    trigger: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    if status is not None and status not in {"success", "partial", "error", "unchanged"}:
        from ..core.errors import validation_error

        raise validation_error("status 只能是 success|partial|error|unchanged")
    if trigger is not None and trigger not in {"schedule", "manual", "backfill"}:
        from ..core.errors import validation_error

        raise validation_error("trigger 只能是 schedule|manual|backfill")
    conditions = []
    if repo_id is not None:
        conditions.append(Run.repo_id == repo_id)
    if status is not None:
        conditions.append(Run.status == status)
    if trigger is not None:
        conditions.append(Run.trigger == trigger)
    total = int(
        db.execute(select(func.count()).select_from(Run).where(*conditions)).scalar() or 0
    )
    rows = db.execute(
        select(Run, Repo.name)
        .join(Repo, Repo.id == Run.repo_id)
        .where(*conditions)
        .order_by(Run.started_at.desc(), Run.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [run_serializer(run, name) for run, name in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/summary")
def runs_summary(db: Session = Depends(get_db)) -> dict:
    """运行记录与审核任务的状态统计，供运行记录页顶部统计块使用。"""

    since = utcnow() - timedelta(hours=24)
    run_counts = {
        str(status): int(count)
        for status, count in db.execute(
            select(Run.status, func.count()).group_by(Run.status)
        ).all()
    }
    runs_last_24h = int(
        db.execute(
            select(func.count()).select_from(Run).where(Run.started_at >= since)
        ).scalar()
        or 0
    )
    audit_counts = {
        str(status): int(count)
        for status, count in db.execute(
            select(Job.status, func.count())
            .where(Job.kind == jobs.JOB_AUDIT)
            .group_by(Job.status)
        ).all()
    }
    job_counts = {
        str(status): int(count)
        for status, count in db.execute(
            select(Job.status, func.count()).group_by(Job.status)
        ).all()
    }
    job_kind_counts = {
        str(kind): int(count)
        for kind, count in db.execute(
            select(Job.kind, func.count()).group_by(Job.kind)
        ).all()
    }
    audit_failed_last_24h = int(
        db.execute(
            select(func.count())
            .select_from(Job)
            .where(
                Job.kind == jobs.JOB_AUDIT,
                Job.status == "failed",
                Job.updated_at >= since,
            )
        ).scalar()
        or 0
    )
    jobs_failed_last_24h = int(
        db.execute(
            select(func.count())
            .select_from(Job)
            .where(Job.status == "failed", Job.updated_at >= since)
        ).scalar()
        or 0
    )
    return {
        "runs": {
            "total": sum(run_counts.values()),
            "success": run_counts.get("success", 0),
            "partial": run_counts.get("partial", 0),
            "error": run_counts.get("error", 0),
            "unchanged": run_counts.get("unchanged", 0),
            "last_24h": runs_last_24h,
        },
        "audit_jobs": {
            "total": sum(audit_counts.values()),
            "queued": audit_counts.get("queued", 0),
            "running": audit_counts.get("running", 0),
            "done": audit_counts.get("done", 0),
            "failed": audit_counts.get("failed", 0),
            "failed_last_24h": audit_failed_last_24h,
        },
        "jobs": {
            "total": sum(job_counts.values()),
            "queued": job_counts.get("queued", 0),
            "running": job_counts.get("running", 0),
            "done": job_counts.get("done", 0),
            "failed": job_counts.get("failed", 0),
            "failed_last_24h": jobs_failed_last_24h,
            "by_kind": job_kind_counts,
        },
    }


@router.get("/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_db)) -> dict:
    row = db.execute(select(Run, Repo.name).join(Repo, Repo.id == Run.repo_id).where(Run.id == run_id)).first()
    if row is None:
        raise AppError(404, "NOT_FOUND", "运行记录不存在")
    run, repo_name = row
    return run_serializer(run, repo_name)
