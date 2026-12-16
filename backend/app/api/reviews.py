"""复核队列与批量审核 API：/api/reviews*。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.errors import AppError, validation_error
from ..db.models import Audit, Release, Repo
from ..schemas.requests import BulkReviewRequest
from ..schemas.serializers import review_item
from ..services import audit as audit_service
from ..services import review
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
    prefix="/api/reviews",
    tags=["reviews"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)

_STATUS_VALUES = {"pending", "draft", "failed", "approved", "rejected", "all"}


def _like_pattern(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped.lower()}%"


@router.get("")
def list_reviews(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str = Query("pending"),
    repo_id: int | None = Query(None),
    q: str | None = Query(None, max_length=200),
    db: Session = Depends(get_db),
) -> dict:
    if status not in _STATUS_VALUES:
        raise validation_error("status 只能是 pending|draft|failed|approved|rejected|all")
    conditions = []
    if status == "pending":
        conditions.append(Audit.status.in_(("draft", "failed")))
    elif status != "all":
        conditions.append(Audit.status == status)
    if repo_id is not None:
        conditions.append(Release.repo_id == repo_id)
    if q and q.strip():
        pattern = _like_pattern(q.strip())
        conditions.append(
            or_(
                func.lower(Repo.name).like(pattern, escape="\\"),
                func.lower(Release.version).like(pattern, escape="\\"),
                func.lower(func.coalesce(Audit.draft_md, "")).like(pattern, escape="\\"),
                func.lower(func.coalesce(Audit.final_md, "")).like(pattern, escape="\\"),
                func.lower(func.coalesce(Release.raw_body, "")).like(pattern, escape="\\"),
            )
        )
    base_from = (
        select(Release, Repo, Audit)
        .join(Audit, Audit.release_id == Release.id)
        .join(Repo, Repo.id == Release.repo_id)
        .where(*conditions)
    )
    total = int(
        db.execute(
            select(func.count())
            .select_from(Audit)
            .join(Release, Release.id == Audit.release_id)
            .join(Repo, Repo.id == Release.repo_id)
            .where(*conditions)
        ).scalar()
        or 0
    )
    rows = db.execute(
        base_from.order_by(Audit.updated_at.desc(), Audit.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [review_item(release, repo, audit) for release, repo, audit in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/bulk", dependencies=[Depends(require_elevate)])
def bulk_review(
    payload: BulkReviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> dict:
    ip, prefix = audit_context(request)
    results: list[dict] = []
    for version_id in payload.version_ids:
        entry = {"version_id": version_id, "ok": False, "status": None, "error": None}
        release = db.get(Release, version_id)
        if release is None:
            entry["error"] = "NOT_FOUND"
            results.append(entry)
            continue
        audit = review.get_audit(db, release.id)
        try:
            if payload.action == "approve":
                if audit is None:
                    raise AppError(409, "AUDIT_NOT_FOUND", "该版本尚未生成审核结果")
                if audit.high_risk:
                    entry["error"] = "HIGH_RISK_MANUAL"
                    results.append(entry)
                    continue
                review.approve_audit(db, release, audit)
                entry["ok"] = True
                entry["status"] = "approved"
            elif payload.action == "reject":
                if audit is None:
                    raise AppError(409, "AUDIT_NOT_FOUND", "该版本尚未生成审核结果")
                review.reject_audit(db, release, audit, payload.note)
                entry["ok"] = True
                entry["status"] = "rejected"
            else:  # reaudit
                review.enqueue_reaudit(db, runtime, release, audit)
                entry["ok"] = True
                entry["status"] = audit.status if audit is not None else None
        except AppError as exc:
            entry["error"] = exc.code
        results.append(entry)
    ok_count = sum(1 for item in results if item["ok"])
    audit_service.audit_event(
        db,
        "reviews.bulk",
        result="success",
        target=payload.action,
        detail={
            "action": payload.action,
            "version_ids": payload.version_ids,
            "ok_count": ok_count,
            "error_count": len(results) - ok_count,
        },
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    wake_scheduler(request)
    return {"results": results}
