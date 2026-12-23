"""复核队列与批量审核 API：/api/reviews*。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.errors import AppError, validation_error
from ..db.models import Audit, Job, Release, Repo
from ..schemas.requests import BulkReviewRequest
from ..schemas.serializers import review_item
from ..services import audit as audit_service
from ..services import fetcher, jobs, review
from ..services.audit_failure import (
    FAILURE_MISSING_BODY,
    FAILURE_OTHER,
    FAILURE_UPSTREAM,
)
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

_STATUS_VALUES = {
    "pending",
    "draft",
    "failed",
    "failed_missing_body",
    "failed_upstream",
    "failed_other",
    "approved",
    "rejected",
    "all",
}

_FAILURE_STATUS_MAP = {
    "failed_missing_body": FAILURE_MISSING_BODY,
    "failed_upstream": FAILURE_UPSTREAM,
    "failed_other": FAILURE_OTHER,
}

_MISSING_BODY_PREFIXES = ("正文为空", "正文缺失")
_UPSTREAM_PREFIXES = (
    "LLM 请求失败",
    "LLM 请求超时",
    "LLM 网络错误",
    "LLM 上游错误",
    "LLM 响应格式异常",
    "LLM 响应内容为空",
    "LLM 输出校验失败",
    "LLM 未配置",
    "最近 24 小时 LLM token 预算已用尽",
    "LLM 每日 token 预算已用尽",
    "LLM 配置",
)


def _failure_conditions(category: str) -> list:
    """把失败分类翻译成 SQL 条件，与 services.audit_failure 的判定保持一致。"""

    from sqlalchemy import or_

    text = func.coalesce(Audit.error, "")
    blank_body = or_(
        Release.raw_body.is_(None),
        func.length(func.trim(Release.raw_body, " \t\r\n")) == 0,
    )
    missing_body = or_(
        *[text.startswith(prefix) for prefix in _MISSING_BODY_PREFIXES],
        blank_body,
    )
    upstream = or_(*[text.startswith(prefix) for prefix in _UPSTREAM_PREFIXES])
    if category == FAILURE_MISSING_BODY:
        return [Audit.status == "failed", missing_body]
    if category == FAILURE_UPSTREAM:
        return [Audit.status == "failed", ~missing_body, upstream]
    return [Audit.status == "failed", ~missing_body, ~upstream]


def _latest_audit_jobs(db: Session, release_ids: list[int]) -> dict[int, Job]:
    """一次查询当前页每个版本最新的审核任务（用于在待审卡片直接展示错误）。"""

    key_to_release = {jobs.audit_dedupe_key(rid): rid for rid in release_ids}
    if not key_to_release:
        return {}
    rows = (
        db.execute(
            select(Job)
            .where(Job.kind == jobs.JOB_AUDIT, Job.dedupe_key.in_(list(key_to_release)))
            .order_by(Job.updated_at.desc(), Job.id.desc())
        )
        .scalars()
        .all()
    )
    latest: dict[int, Job] = {}
    for job in rows:
        rid = key_to_release.get(job.dedupe_key or "")
        if rid is not None and rid not in latest:
            latest[rid] = job
    return latest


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
        raise validation_error(
            "status 只能是 pending|draft|failed|failed_missing_body|failed_upstream|failed_other"
            "|approved|rejected|all"
        )
    conditions = []
    if status == "pending":
        conditions.append(Audit.status.in_(("draft", "failed")))
    elif status in _FAILURE_STATUS_MAP:
        conditions.extend(_failure_conditions(_FAILURE_STATUS_MAP[status]))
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
    latest_jobs = _latest_audit_jobs(db, [audit.release_id for _, _, audit in rows])
    return {
        "items": [
            review_item(release, repo, audit, latest_jobs.get(audit.release_id))
            for release, repo, audit in rows
        ],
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
    refetched_repos: set[int] = set()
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
            elif payload.action == "reaudit":
                review.enqueue_reaudit(db, runtime, release, audit)
                entry["ok"] = True
                entry["status"] = audit.status if audit is not None else None
            else:  # refetch：重置该版本自动重试计数并入队仓库回填（与单条重新获取一致）
                repo = db.get(Repo, release.repo_id)
                if repo is None:
                    raise AppError(404, "NOT_FOUND", "所属仓库不存在")
                reset_attempts = fetcher.reset_refetch_attempts(db, repo.id, release_id=release.id)
                job, created = jobs.enqueue_fetch(db, repo.id, "backfill", backfill=True)
                entry["ok"] = True
                entry["status"] = job.status
                entry["job_id"] = job.id
                entry["enqueued"] = bool(created)
                entry["repo_id"] = repo.id
                entry["reset_attempts"] = reset_attempts
                refetched_repos.add(repo.id)
                audit_service.audit_event(
                    db,
                    "version.refetch",
                    result="success",
                    target=release.version,
                    detail={
                        "job_id": job.id,
                        "enqueued": bool(created),
                        "repo_id": repo.id,
                        "reset_attempts": reset_attempts,
                        "bulk": True,
                    },
                    ip=ip,
                    session_id=prefix,
                )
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
            **({"repos": sorted(refetched_repos)} if refetched_repos else {}),
        },
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    wake_scheduler(request)
    return {"results": results}
