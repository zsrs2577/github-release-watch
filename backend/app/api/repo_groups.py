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
from ..schemas.requests import RepoGroupCreateRequest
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
        "repo_count": int(repo_count),
        "created_at": to_iso(group.created_at),
        "updated_at": to_iso(group.updated_at),
    }


@router.get("")
def list_repo_groups(
    db: Session = Depends(get_db),
) -> dict:
    rows = db.execute(
        select(RepoGroup, func.count(Repo.id))
        .outerjoin(Repo, Repo.group_id == RepoGroup.id)
        .group_by(RepoGroup.id)
        .order_by(RepoGroup.id.asc())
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
    group = RepoGroup(name=name, created_at=now, updated_at=now)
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
    name = group.name
    now = utcnow()
    moved = db.execute(
        update(Repo)
        .where(Repo.group_id == group.id)
        .values(group_id=None, updated_at=now)
    ).rowcount or 0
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
