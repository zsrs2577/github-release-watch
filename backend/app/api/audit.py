"""审计日志 API：/api/audit-log。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db.models import AuditLog
from ..schemas.serializers import audit_log_item
from .deps import get_db, require_csrf, require_session

router = APIRouter(
    prefix="/api/audit-log",
    tags=["audit-log"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)


@router.get("")
def list_audit_log(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    action: str | None = Query(None, max_length=64),
    result: str | None = Query(None),
    db: Session = Depends(get_db),
) -> dict:
    conditions = []
    if action:
        conditions.append(AuditLog.action == action)
    if result:
        conditions.append(AuditLog.result == result)
    total = int(
        db.execute(select(func.count()).select_from(AuditLog).where(*conditions)).scalar() or 0
    )
    rows = db.execute(
        select(AuditLog)
        .where(*conditions)
        .order_by(AuditLog.ts.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).scalars().all()
    return {
        "items": [audit_log_item(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }
