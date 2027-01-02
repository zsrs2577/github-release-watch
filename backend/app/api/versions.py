"""版本与单条审核 API：/api/versions/*。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..core.timeutil import utcnow
from ..db.models import Audit, Release, Repo, SessionRecord
from ..schemas.requests import ApproveRequest, RejectRequest, VersionPatchRequest
from ..schemas.serializers import release_detail
from ..services import audit as audit_service
from ..services import fetcher, jobs, quiet_hours, review, search, settings as settings_service
from ..services.runtime import AppRuntime
from .deps import (
    audit_context,
    get_db,
    get_runtime,
    require_csrf,
    require_elevate,
    require_session,
    wake_scheduler,
)

router = APIRouter(
    prefix="/api/versions",
    tags=["versions"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)


def _get_release(db: Session, release_id: int) -> Release:
    release = db.get(Release, release_id)
    if release is None:
        raise AppError(404, "NOT_FOUND", "版本不存在")
    return release


def _get_audit_or_409(db: Session, release: Release) -> Audit:
    audit = review.get_audit(db, release.id)
    if audit is None:
        raise AppError(409, "AUDIT_NOT_FOUND", "该版本尚未生成审核结果")
    return audit


def _detail(db: Session, release: Release) -> dict:
    repo = db.get(Repo, release.repo_id)
    assert repo is not None
    audit = review.get_audit(db, release.id)
    return release_detail(release, repo, audit, db)


@router.get("/{release_id}")
def get_version(
    release_id: int,
    db: Session = Depends(get_db),
) -> dict:
    release = _get_release(db, release_id)
    return _detail(db, release)


@router.patch("/{release_id}")
def patch_version(
    release_id: int,
    payload: VersionPatchRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    ip, prefix = audit_context(request)
    release = _get_release(db, release_id)
    audit = _get_audit_or_409(db, release)
    provided = payload.model_fields_set
    review.patch_audit(
        db,
        release,
        audit,
        final_md_provided="final_md" in provided,
        final_md=payload.final_md,
        draft_md_provided="draft_md" in provided,
        draft_md=payload.draft_md,
    )
    audit_service.audit_event(
        db,
        "version.update",
        result="success",
        target=release.version,
        detail={"keys": sorted(k for k in provided if k in ("final_md", "draft_md"))},
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return _detail(db, release)


@router.post("/{release_id}/approve")
def approve_version(
    release_id: int,
    request: Request,
    payload: ApproveRequest | None = None,
    db: Session = Depends(get_db),
) -> dict:
    ip, prefix = audit_context(request)
    release = _get_release(db, release_id)
    audit = _get_audit_or_409(db, release)
    review.approve_audit(db, release, audit, payload.final_md if payload is not None else None)
    audit_service.audit_event(
        db,
        "version.approve",
        result="success",
        target=release.version,
        detail={"high_risk": bool(audit.high_risk)},
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return _detail(db, release)


@router.post("/{release_id}/reject")
def reject_version(
    release_id: int,
    request: Request,
    payload: RejectRequest | None = None,
    db: Session = Depends(get_db),
) -> dict:
    ip, prefix = audit_context(request)
    release = _get_release(db, release_id)
    audit = _get_audit_or_409(db, release)
    review.reject_audit(db, release, audit, payload.note if payload is not None else None)
    audit_service.audit_event(
        db,
        "version.reject",
        result="success",
        target=release.version,
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return _detail(db, release)


@router.post("/{release_id}/reaudit")
def reaudit_version(
    release_id: int,
    request: Request,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> dict:
    ip, prefix = audit_context(request)
    release = _get_release(db, release_id)
    audit = review.get_audit(db, release.id)
    job, created = review.enqueue_reaudit(db, runtime, release, audit)
    audit_service.audit_event(
        db,
        "version.reaudit",
        result="success",
        target=release.version,
        detail={"job_id": job.id, "enqueued": created},
        ip=ip,
        session_id=prefix,
    )
    quiet_note = quiet_hours.block_note(settings_service.get_effective_values(db))
    db.commit()
    wake_scheduler(request)
    return {
        "job_id": job.id,
        "enqueued": bool(created),
        "quiet_hours_blocked": bool(quiet_note),
        "quiet_hours_note": quiet_note,
    }


@router.post("/{release_id}/refetch", dependencies=[Depends(require_elevate)])
def refetch_version(
    release_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """人工彻底重新获取：重置该版本自动重试计数并入队仓库回填。"""

    ip, prefix = audit_context(request)
    release = _get_release(db, release_id)
    repo = db.get(Repo, release.repo_id)
    if repo is None:
        raise AppError(404, "NOT_FOUND", "所属仓库不存在")
    reset_attempts = fetcher.reset_refetch_attempts(db, repo.id, release_id=release.id)
    job, created = jobs.enqueue_fetch(db, repo.id, "backfill", backfill=True)
    audit_service.audit_event(
        db,
        "version.refetch",
        result="success",
        target=release.version,
        detail={
            "job_id": job.id,
            "enqueued": created,
            "repo_id": repo.id,
            "reset_attempts": reset_attempts,
        },
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    wake_scheduler(request)
    return {
        "job_id": job.id,
        "enqueued": bool(created),
        "status": job.status,
        "repo_id": repo.id,
        "release_id": release.id,
    }


@router.delete("/{release_id}", dependencies=[Depends(require_elevate)])
def delete_version(
    release_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    """删除单个版本（含审核记录、相关任务与搜索索引），并重算仓库最近版本。

    用于清理被上游删除/回滚的条目：这类条目若继续留在库里，会被当作「已记录版本」
    参与抓取比对，触发「版本回归」永久错误，阻塞仓库后续抓取。
    """

    ip, prefix = audit_context(request)
    release = _get_release(db, release_id)
    repo = db.get(Repo, release.repo_id)
    version = release.version
    audit = review.get_audit(db, release.id)
    audit_status = audit.status if audit is not None else None
    removed_jobs = jobs.delete_jobs_for_release(db, release.id)
    search.delete_release_index(db, release.id)
    db.execute(delete(Audit).where(Audit.release_id == release.id))
    db.delete(release)
    db.flush()
    cleared_regression = False
    repo_id: int | None = None
    if repo is not None:
        repo_id = repo.id
        remaining = db.execute(select(Release).where(Release.repo_id == repo.id)).scalars().all()
        repo.last_version = fetcher.latest_version_name(remaining)
        if (repo.last_error or "").startswith("版本回归"):
            # 被上游删除的版本曾作为「已记录最大版本」导致版本回归永久失败；
            # 删除后清除该错误并立即安排下一轮检查，解除阻塞。
            repo.last_error = None
            repo.next_check_at = utcnow()
            cleared_regression = True
        repo.updated_at = utcnow()
    audit_service.audit_event(
        db,
        "version.delete",
        result="success",
        target=f"{repo.owner}/{repo.repo}@{version}" if repo is not None else version,
        detail={
            "release_id": release_id,
            "repo_id": repo_id,
            "version": version,
            "audit_status": audit_status,
            "removed_jobs": removed_jobs,
            "cleared_regression": cleared_regression,
        },
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    wake_scheduler(request)
    return Response(status_code=204)
