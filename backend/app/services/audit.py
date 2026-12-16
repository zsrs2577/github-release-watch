"""审计日志写入与查询辅助。"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from ..core.timeutil import utcnow
from ..db.models import AuditLog, SessionRecord


def audit_event(
    db: Session,
    action: str,
    *,
    result: str = "success",
    target: str | None = None,
    detail: Any = None,
    ip: str | None = None,
    session_id: str | None = None,
    ts: datetime | None = None,
) -> AuditLog:
    record = AuditLog(
        ts=ts or utcnow(),
        session_id=session_id[:32] if session_id else None,
        ip=(ip or None) and str(ip)[:64],
        action=action[:64],
        target=(str(target)[:255] if target is not None else None),
        detail_json=json.dumps(detail, ensure_ascii=False, default=str) if detail is not None else None,
        result=result,
    )
    db.add(record)
    return record


def session_prefix(session: SessionRecord | None) -> str | None:
    """审计日志只记录会话哈希前缀，不记录 token。"""

    if session is None:
        return None
    return session.id[:16]
