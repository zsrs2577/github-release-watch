"""仓库 API：/api/repos*。"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.errors import AppError, validation_error
from ..core.timeutil import utcnow
from ..core.settings_specs import SENSITIVE_KEYS  # noqa: F401  (保留给未来设置联动)
from ..db.models import Audit, Release, Repo, RepoGroup, Run
from ..schemas.requests import RepoCreateRequest, RepoMoveRequest, RepoUpdateRequest
from ..schemas.serializers import (
    repo_detail,
    repo_summary,
    version_list_item,
)
from ..services import audit as audit_service
from ..services.icons import normalize_http_url, normalize_uploaded_data_url
from ..services import fetcher, jobs, reports, search, settings as settings_service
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
from .repo_groups import default_group

router = APIRouter(
    prefix="/api/repos",
    tags=["repos"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)

_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_STATUS_VALUES = {"all", "no_audit", "draft", "approved", "rejected", "failed"}

def _prepare_icon(
    data_url: str | None,
    source_type: str | None,
    source_url: str | None,
) -> tuple[bytes, str, str, str | None] | None:
    prepared = normalize_uploaded_data_url(data_url)
    if prepared is None:
        return None
    data, mime = prepared
    final_type = source_type or "upload"
    final_url: str | None = None
    if final_type != "upload":
        if not source_url or not source_url.strip():
            raise validation_error("图标来源地址不能为空")
        final_url = normalize_http_url(source_url, field="图标来源地址")
    return data, mime, final_type, final_url


def _normalize_homepage(raw: str | None) -> str | None:
    if raw is None or not raw.strip():
        return None
    return normalize_http_url(raw, field="官网地址")


def _resolve_group(db: Session, group_id: int | None) -> RepoGroup:
    if group_id is None:
        return default_group(db)
    group = db.get(RepoGroup, group_id)
    if group is None:
        raise validation_error("分组不存在")
    return group


def _next_repo_sort_order(db: Session, group_id: int) -> int:
    current = db.execute(
        select(func.max(Repo.sort_order)).where(Repo.group_id == group_id)
    ).scalar()
    return (int(current) + 1) if current is not None else 0


def _next_free_sort_order(db: Session) -> int:
    """新仓库追加到自由排序末尾（全局，与分组无关）。"""

    current = db.execute(select(func.max(Repo.free_sort_order))).scalar()
    return (int(current) + 1) if current is not None else 0


def _compact_free_sort_order(db: Session, *, exclude_id: int | None = None) -> None:
    """按当前顺序重排为 0..n-1，避免删除后留下空洞导致位置漂移。"""

    rows = db.execute(
        select(Repo).order_by(Repo.free_sort_order.asc(), Repo.id.asc())
    ).scalars().all()
    now = utcnow()
    for order, item in enumerate(rows):
        if item.id == exclude_id:
            continue
        if item.free_sort_order != order:
            item.free_sort_order = order
            item.updated_at = now
    db.flush()


def parse_github_url(url: Any) -> tuple[str, str, str]:
    """只接受 ``https://github.com/<owner>/<repo>``（可带尾部 / 或 .git）。"""

    if not isinstance(url, str) or not url.strip():
        raise validation_error("url 必填，必须为 https://github.com/<owner>/<repo>")
    text = url.strip()
    while text.endswith("/"):
        text = text[:-1]
    if text.lower().endswith(".git"):
        text = text[:-4]
    try:
        parts = urlsplit(text)
    except ValueError:
        raise validation_error("仓库 URL 非法，必须为 https://github.com/<owner>/<repo>") from None
    if (
        parts.scheme.lower() != "https"
        or parts.netloc.lower() != "github.com"
        or parts.query
        or parts.fragment
        or parts.username
        or parts.password
    ):
        raise validation_error("仓库 URL 仅接受 https://github.com/<owner>/<repo>")
    path = parts.path.strip("/")
    segments = [seg for seg in path.split("/") if seg]
    if len(segments) != 2:
        raise validation_error("仓库 URL 仅接受 https://github.com/<owner>/<repo>")
    owner, repo = segments
    if not _OWNER_RE.match(owner):
        raise validation_error("GitHub owner 格式非法")
    if not _REPO_RE.match(repo) or repo in (".", ".."):
        raise validation_error("GitHub 仓库名格式非法")
    return owner, repo, f"https://github.com/{owner}/{repo}"


def _get_repo(db: Session, repo_id: int) -> Repo:
    repo = db.get(Repo, repo_id)
    if repo is None:
        raise AppError(404, "NOT_FOUND", "仓库不存在")
    return repo


def _like_pattern(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped.lower()}%"


@router.get("")
def list_repos(
    db: Session = Depends(get_db),
) -> dict:
    values = settings_service.get_effective_values(db)
    # 列表按组内顺序返回：「分组视角」直接用该顺序；「自由排序」由前端按
    # free_sort_order 重排，两种视角互不干扰。
    repos = db.execute(
        select(Repo).order_by(Repo.sort_order.asc(), Repo.id.asc())
    ).scalars().all()
    return {"items": [repo_summary(db, repo, values) for repo in repos]}


@router.post("", status_code=201)
def create_repo(
    payload: RepoCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    ip, prefix = audit_context(request)
    owner, repo_name, canonical = parse_github_url(payload.url)
    existing = db.execute(select(Repo).where(func.lower(Repo.url) == canonical.lower())).scalars().first()
    if existing is not None:
        raise AppError(409, "REPO_EXISTS", "仓库已存在")
    group = _resolve_group(db, payload.group_id)
    icon = _prepare_icon(payload.icon_data, payload.icon_source_type, payload.icon_source_url)
    homepage = _normalize_homepage(payload.homepage_url)
    values = settings_service.get_effective_values(db)
    now = utcnow()
    name = (payload.name or "").strip() or repo_name
    repo = Repo(
        name=name,
        url=canonical,
        owner=owner,
        repo=repo_name,
        group_id=group.id,
        sort_order=_next_repo_sort_order(db, group.id),
        free_sort_order=_next_free_sort_order(db),
        channel=payload.channel or str(values.get("default_channel", "stable")),
        source_strategy=payload.source_strategy or str(values.get("default_source_strategy", "auto")),
        interval_minutes=payload.interval_minutes,
        baseline_entries=payload.baseline_entries,
        proxy_mode=payload.proxy_mode or "inherit",
        enabled=bool(payload.enabled) if payload.enabled is not None else True,
        icon_mime=icon[1] if icon is not None else None,
        icon_data=icon[0] if icon is not None else None,
        icon_source_type=icon[2] if icon is not None else None,
        icon_source_url=icon[3] if icon is not None else None,
        homepage_url=homepage,
        last_version=None,
        last_checked_at=None,
        last_success_at=None,
        next_check_at=now,
        last_error=None,
        created_at=now,
        updated_at=now,
    )
    try:
        db.add(repo)
        db.flush()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "REPO_EXISTS", "仓库已存在") from None
    audit_service.audit_event(
        db,
        "repo.create",
        result="success",
        target=canonical,
        detail={
            "name": repo.name,
            "channel": repo.channel,
            "source_strategy": repo.source_strategy,
            "group_id": repo.group_id,
        },
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    wake_scheduler(request)
    return repo_summary(db, repo, values)


@router.get("/{repo_id}")
def get_repo(
    repo_id: int,
    db: Session = Depends(get_db),
) -> dict:
    repo = _get_repo(db, repo_id)
    return repo_detail(db, repo)


@router.get("/{repo_id}/icon")
def get_repo_icon(
    repo_id: int,
    db: Session = Depends(get_db),
) -> Response:
    repo = _get_repo(db, repo_id)
    if not repo.icon_data or not repo.icon_mime:
        raise AppError(404, "ICON_NOT_FOUND", "仓库没有项目图标")
    headers = {
        "Cache-Control": "private, max-age=31536000, immutable",
        "X-Content-Type-Options": "nosniff",
    }
    if repo.icon_mime == "image/svg+xml":
        headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
    return Response(
        content=repo.icon_data,
        media_type=repo.icon_mime,
        headers=headers,
    )


@router.post("/{repo_id}/move")
def move_repo(
    repo_id: int,
    payload: RepoMoveRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    ip, prefix = audit_context(request)
    repo = _get_repo(db, repo_id)
    siblings = db.execute(
        select(Repo)
        .where(Repo.group_id == repo.group_id)
        .order_by(Repo.sort_order.asc(), Repo.id.asc())
    ).scalars().all()
    current_index = next((index for index, item in enumerate(siblings) if item.id == repo.id), None)
    if current_index is None:
        raise AppError(404, "NOT_FOUND", "仓库不存在")
    delta = -1 if payload.direction == "up" else 1
    steps = max(1, int(payload.steps or 1))
    if steps == 1:
        # 单步：到边界即不动，保持原有体验。
        target_index = current_index + delta
        if target_index < 0 or target_index >= len(siblings):
            return {"moved": False, "repo_id": repo.id, "position": current_index + 1}
    else:
        # 多步：收敛到首/尾，越界时贴边。
        target_index = min(max(current_index + delta * steps, 0), len(siblings) - 1)
        if target_index == current_index:
            return {"moved": False, "repo_id": repo.id, "position": current_index + 1}
    siblings.insert(target_index, siblings.pop(current_index))
    now = utcnow()
    for order, item in enumerate(siblings):
        if item.sort_order != order:
            item.sort_order = order
            item.updated_at = now
    audit_service.audit_event(
        db,
        "repo.move",
        result="success",
        target=repo.url,
        detail={
            "direction": payload.direction,
            "steps": steps,
            "group_id": repo.group_id,
            "position": target_index + 1,
        },
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return {"moved": True, "repo_id": repo.id, "position": target_index + 1}


@router.post("/{repo_id}/free-move")
def free_move_repo(
    repo_id: int,
    payload: RepoMoveRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """自由排序视角下的上移/下移：忽略分组，按全局顺序调整。"""

    ip, prefix = audit_context(request)
    repo = _get_repo(db, repo_id)
    siblings = db.execute(
        select(Repo).order_by(Repo.free_sort_order.asc(), Repo.id.asc())
    ).scalars().all()
    current_index = next((index for index, item in enumerate(siblings) if item.id == repo.id), None)
    if current_index is None:
        raise AppError(404, "NOT_FOUND", "仓库不存在")
    delta = -1 if payload.direction == "up" else 1
    steps = max(1, int(payload.steps or 1))
    if steps == 1:
        # 单步：到边界即不动，保持原有体验。
        target_index = current_index + delta
        if target_index < 0 or target_index >= len(siblings):
            return {"moved": False, "repo_id": repo.id, "position": current_index + 1}
    else:
        # 多步：收敛到首/尾，越界时贴边。
        target_index = min(max(current_index + delta * steps, 0), len(siblings) - 1)
        if target_index == current_index:
            return {"moved": False, "repo_id": repo.id, "position": current_index + 1}
    siblings.insert(target_index, siblings.pop(current_index))
    now = utcnow()
    for order, item in enumerate(siblings):
        if item.free_sort_order != order:
            item.free_sort_order = order
            item.updated_at = now
    audit_service.audit_event(
        db,
        "repo.free_move",
        result="success",
        target=repo.url,
        detail={"direction": payload.direction, "steps": steps, "position": target_index + 1},
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return {"moved": True, "repo_id": repo.id, "position": target_index + 1}


@router.patch("/{repo_id}")
def update_repo(
    repo_id: int,
    payload: RepoUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    ip, prefix = audit_context(request)
    repo = _get_repo(db, repo_id)
    provided = payload.model_fields_set
    changed: list[str] = []
    if "url" in provided and payload.url is not None:
        try:
            _, _, canonical = parse_github_url(payload.url)
        except AppError as exc:
            raise validation_error(exc.message) from None
        if canonical.lower() != repo.url.lower():
            raise validation_error("仓库 URL 不可修改")
    if "name" in provided:
        if payload.name is None:
            raise validation_error("name 不能为 null")
        new_name = payload.name.strip()
        if not new_name:
            raise validation_error("name 不能为空")
        if new_name != repo.name:
            repo.name = new_name
            changed.append("name")
    if "channel" in provided:
        if payload.channel is None:
            raise validation_error("channel 不能为 null")
        if payload.channel != repo.channel:
            repo.channel = payload.channel
            changed.append("channel")
    if "source_strategy" in provided:
        if payload.source_strategy is None:
            raise validation_error("source_strategy 不能为 null")
        if payload.source_strategy != repo.source_strategy:
            repo.source_strategy = payload.source_strategy
            changed.append("source_strategy")
    if "interval_minutes" in provided:
        if payload.interval_minutes != repo.interval_minutes:
            repo.interval_minutes = payload.interval_minutes
            changed.append("interval_minutes")
    if "baseline_entries" in provided:
        if payload.baseline_entries != repo.baseline_entries:
            repo.baseline_entries = payload.baseline_entries
            changed.append("baseline_entries")
    if "proxy_mode" in provided:
        if payload.proxy_mode is None:
            raise validation_error("proxy_mode 不能为 null")
        if payload.proxy_mode != repo.proxy_mode:
            repo.proxy_mode = payload.proxy_mode
            changed.append("proxy_mode")
    if "enabled" in provided:
        if payload.enabled is None:
            raise validation_error("enabled 不能为 null")
        if bool(payload.enabled) != bool(repo.enabled):
            repo.enabled = bool(payload.enabled)
            changed.append("enabled")
    if "homepage_url" in provided:
        new_homepage = _normalize_homepage(payload.homepage_url)
        if new_homepage != repo.homepage_url:
            repo.homepage_url = new_homepage
            changed.append("homepage_url")
    if "group_id" in provided:
        group = _resolve_group(db, payload.group_id)
        new_group_id = group.id
        if new_group_id != repo.group_id:
            repo.sort_order = _next_repo_sort_order(db, new_group_id)
            repo.group_id = new_group_id
            changed.append("group_id")
    if "icon_data" in provided and payload.icon_data is not None:
        icon = _prepare_icon(payload.icon_data, payload.icon_source_type, payload.icon_source_url)
        if icon is not None and (
            repo.icon_mime != icon[1]
            or repo.icon_data != icon[0]
            or repo.icon_source_type != icon[2]
            or repo.icon_source_url != icon[3]
        ):
            repo.icon_mime = icon[1]
            repo.icon_data = icon[0]
            repo.icon_source_type = icon[2]
            repo.icon_source_url = icon[3]
            changed.append("icon")
    elif payload.clear_icon and (
        repo.icon_mime is not None
        or repo.icon_data is not None
        or repo.icon_source_type is not None
        or repo.icon_source_url is not None
    ):
        repo.icon_mime = None
        repo.icon_data = None
        repo.icon_source_type = None
        repo.icon_source_url = None
        changed.append("icon")
    if changed:
        now = utcnow()
        repo.updated_at = now
        if "name" in changed:
            db.flush()
            search.reindex_repo(db, repo.id)
        if "enabled" in changed and repo.enabled and (repo.next_check_at is None or repo.next_check_at > now):
            repo.next_check_at = now
        db.flush()
        audit_service.audit_event(
            db,
            "repo.update",
            result="success",
            target=repo.url,
            detail={"keys": changed},
            ip=ip,
            session_id=prefix,
        )
        db.commit()
        wake_scheduler(request)
    return repo_summary(db, repo)


@router.delete("/{repo_id}", dependencies=[Depends(require_elevate)])
def delete_repo(
    repo_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    ip, prefix = audit_context(request)
    repo = _get_repo(db, repo_id)
    release_ids = [int(row[0]) for row in db.execute(select(Release.id).where(Release.repo_id == repo.id)).all()]
    jobs.delete_jobs_for_repo(db, repo.id, release_ids)
    for release_id in release_ids:
        search.delete_release_index(db, release_id)
    if release_ids:
        db.execute(delete(Audit).where(Audit.release_id.in_(release_ids)))
    db.execute(delete(Run).where(Run.repo_id == repo.id))
    db.execute(delete(Release).where(Release.repo_id == repo.id))
    target = repo.url
    db.delete(repo)
    db.flush()
    # 删除后压缩自由排序，避免后续上移/下移出现跳位。
    _compact_free_sort_order(db)
    audit_service.audit_event(
        db,
        "repo.delete",
        result="success",
        target=target,
        detail={"releases": len(release_ids)},
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return Response(status_code=204)


@router.post("/{repo_id}/check")
def check_repo(
    repo_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    ip, prefix = audit_context(request)
    repo = _get_repo(db, repo_id)
    job, created = jobs.enqueue_fetch(db, repo.id, "manual")
    audit_service.audit_event(
        db,
        "repo.check",
        result="success",
        target=repo.url,
        detail={"job_id": job.id, "enqueued": created},
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    wake_scheduler(request)
    return {"job_id": job.id, "enqueued": bool(created), "status": job.status}


@router.post("/{repo_id}/backfill", dependencies=[Depends(require_elevate)])
def backfill_repo(
    repo_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    ip, prefix = audit_context(request)
    repo = _get_repo(db, repo_id)
    reset_attempts = fetcher.reset_refetch_attempts(db, repo.id)
    job, created = jobs.enqueue_fetch(db, repo.id, "backfill", backfill=True)
    audit_service.audit_event(
        db,
        "repo.backfill",
        result="success",
        target=repo.url,
        detail={"job_id": job.id, "enqueued": created, "reset_attempts": reset_attempts},
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    wake_scheduler(request)
    return {"job_id": job.id, "enqueued": bool(created), "status": job.status}


@router.get("/{repo_id}/versions")
def list_repo_versions(
    repo_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str = Query("all"),
    q: str | None = Query(None, max_length=200),
    db: Session = Depends(get_db),
) -> dict:
    repo = _get_repo(db, repo_id)
    if status not in _STATUS_VALUES:
        raise validation_error("status 只能是 all|no_audit|draft|approved|rejected|failed")
    conditions = [Release.repo_id == repo.id]
    if status == "no_audit":
        conditions.append(Audit.id.is_(None))
    elif status != "all":
        conditions.append(Audit.status == status)
    if q and q.strip():
        pattern = _like_pattern(q.strip())
        conditions.append(
            or_(
                func.lower(Release.version).like(pattern, escape="\\"),
                func.lower(func.coalesce(Release.raw_body, "")).like(pattern, escape="\\"),
                func.lower(func.coalesce(Release.source_url, "")).like(pattern, escape="\\"),
            )
        )
    base = select(Release, Audit).outerjoin(Audit, Audit.release_id == Release.id).where(*conditions)
    total = int(
        db.execute(
            select(func.count()).select_from(Release).outerjoin(Audit, Audit.release_id == Release.id).where(*conditions)
        ).scalar()
        or 0
    )
    rows = db.execute(
        base.order_by(
            Release.published_at.is_(None).asc(),
            Release.published_at.desc(),
            Release.id.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [version_list_item(release, audit) for release, audit in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/{repo_id}/changelog")
def repo_changelog_download(
    repo_id: int,
    db: Session = Depends(get_db),
) -> Response:
    repo = _get_repo(db, repo_id)
    markdown = reports.repo_changelog(db, repo)
    filename = f"{repo.repo}.md"
    return Response(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
