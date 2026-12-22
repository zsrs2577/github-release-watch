"""仓库分组 API：/api/repo-groups*。

「未分组」不是数据库记录，而是 ``repos.group_id IS NULL`` 的隐式默认分组，不可删除。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..core.errors import AppError, validation_error
from ..core.timeutil import to_iso, utcnow
from ..db.models import Repo, RepoGroup
from ..schemas.requests import RepoGroupCreateRequest, RepoGroupOrderRequest
from ..services import audit as audit_service
from .deps import audit_context, get_db, require_csrf, require_session

router = APIRouter(
    prefix="/api/repo-groups",
    tags=["repo-groups"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)


def _group_summary(group: RepoGroup, repo_count: int = 0) -> dict:
    return {
        "id": group.id,
        "name": group.name,
        "sort_order": int(group.sort_order or 0),
        "is_system": bool(group.is_system),
        "repo_count": int(repo_count),
        "created_at": to_iso(group.created_at),
        "updated_at": to_iso(group.updated_at),
    }


def default_group(db: Session) -> RepoGroup:
    """返回不可删除的「未分组」系统分组。"""

    group = db.execute(
        select(RepoGroup).where(RepoGroup.is_system.is_(True)).limit(1)
    ).scalars().first()
    if group is None:
        raise AppError(500, "DEFAULT_GROUP_MISSING", "未分组系统分组缺失")
    return group


@router.get("")
def list_repo_groups(
    db: Session = Depends(get_db),
) -> dict:
    rows = db.execute(
        select(RepoGroup, func.count(Repo.id))
        .outerjoin(Repo, Repo.group_id == RepoGroup.id)
        .group_by(RepoGroup.id)
        .order_by(RepoGroup.sort_order.asc(), RepoGroup.id.asc())
    ).all()
    return {"items": [_group_summary(group, count) for group, count in rows]}


@router.post("", status_code=201)
def create_repo_group(
    payload: RepoGroupCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    ip, prefix = audit_context(request)
    name = payload.name.strip()
    if not name:
        raise validation_error("分组名称不能为空")
    if name == "未分组":
        raise validation_error("「未分组」为系统保留分组，请使用其它名称")
    existing = db.execute(
        select(RepoGroup).where(func.lower(RepoGroup.name) == name.lower())
    ).scalars().first()
    if existing is not None:
        raise AppError(409, "GROUP_EXISTS", "分组已存在")
    now = utcnow()
    default = default_group(db)
    insert_order = int(default.sort_order or 0)
    db.execute(
        update(RepoGroup)
        .where(RepoGroup.sort_order >= insert_order)
        .values(sort_order=RepoGroup.sort_order + 1)
    )
    group = RepoGroup(
        name=name,
        sort_order=insert_order,
        is_system=False,
        created_at=now,
        updated_at=now,
    )
    db.add(group)
    db.flush()
    audit_service.audit_event(
        db,
        "repo_group.create",
        result="success",
        target=name,
        detail={"group_id": group.id},
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return _group_summary(group, 0)


@router.put("/order")
def reorder_repo_groups(
    payload: RepoGroupOrderRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    ip, prefix = audit_context(request)
    groups = db.execute(select(RepoGroup)).scalars().all()
    existing_ids = {group.id for group in groups}
    requested_ids = payload.group_ids
    if len(requested_ids) != len(set(requested_ids)) or set(requested_ids) != existing_ids:
        raise validation_error("分组排序列表与当前分组不一致")
    now = utcnow()
    by_id = {group.id: group for group in groups}
    for index, group_id in enumerate(requested_ids):
        group = by_id[group_id]
        group.sort_order = index
        group.updated_at = now
    audit_service.audit_event(
        db,
        "repo_group.reorder",
        result="success",
        target="repo_groups",
        detail={"group_ids": requested_ids},
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return list_repo_groups(db=db)


@router.delete("/{group_id}")
def delete_repo_group(
    group_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    ip, prefix = audit_context(request)
    group = db.get(RepoGroup, group_id)
    if group is None:
        raise AppError(404, "NOT_FOUND", "分组不存在")
    if group.is_system:
        raise AppError(409, "GROUP_PROTECTED", "「未分组」为系统分组，不能删除")
    fallback = default_group(db)
    name = group.name
    now = utcnow()
    group_repos = db.execute(
        select(Repo)
        .where(Repo.group_id == group.id)
        .order_by(Repo.sort_order.asc(), Repo.id.asc())
    ).scalars().all()
    fallback_max = db.execute(
        select(func.max(Repo.sort_order)).where(Repo.group_id == fallback.id)
    ).scalar()
    next_order = (int(fallback_max) + 1) if fallback_max is not None else 0
    for offset, item in enumerate(group_repos):
        item.group_id = fallback.id
        item.sort_order = next_order + offset
        item.updated_at = now
    moved = len(group_repos)
    db.delete(group)
    db.flush()
    audit_service.audit_event(
        db,
        "repo_group.delete",
        result="success",
        target=name,
        detail={"group_id": group_id, "moved_repos": int(moved)},
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return Response(status_code=204)
