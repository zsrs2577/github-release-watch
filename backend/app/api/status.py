"""全局状态 API：/api/status。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.timeutil import to_iso, utcnow
from ..db.models import Audit, Release, Repo, Run
from ..schemas.serializers import recent_runs
from ..services import github_oauth, secrets as secrets_service, settings as settings_service
from ..services.runtime import AppRuntime
from .deps import get_db, get_runtime, require_csrf, require_session

router = APIRouter(
    prefix="/api/status",
    tags=["status"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)


@router.get("")
def get_status(
    request: Request,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> dict:
    values = settings_service.get_effective_values(db)
    scheduler = request.app.state.scheduler
    scheduler_status = scheduler.status(db)
    repos_total = int(db.execute(select(func.count()).select_from(Repo)).scalar() or 0)
    enabled_repos = int(
        db.execute(select(func.count()).select_from(Repo).where(Repo.enabled.is_(True))).scalar() or 0
    )
    releases_total = int(db.execute(select(func.count()).select_from(Release)).scalar() or 0)
    audit_counts = {
        status: int(count)
        for status, count in db.execute(select(Audit.status, func.count()).group_by(Audit.status)).all()
    }
    next_check = db.execute(
        select(func.min(Repo.next_check_at))
        .where(Repo.enabled.is_(True), Repo.next_check_at.is_not(None))
    ).scalar()
    github_configured = settings_service.github_oauth_configured(db)
    connected = secrets_service.has_secret(db, github_oauth.TOKEN_SECRET_NAME)
    github_meta = secrets_service.get_secret_meta(db, github_oauth.TOKEN_SECRET_NAME) if connected else {}
    return {
        "version": runtime.version,
        "server_time": to_iso(utcnow()),
        "scheduler": scheduler_status,
        "counts": {
            "repos": repos_total,
            "enabled_repos": enabled_repos,
            "releases": releases_total,
            "pending_reviews": audit_counts.get("draft", 0) + audit_counts.get("failed", 0),
            "draft_audits": audit_counts.get("draft", 0),
            "failed_audits": audit_counts.get("failed", 0),
            "approved": audit_counts.get("approved", 0),
            "next_check_at": to_iso(next_check),
        },
        "github": {
            "configured": bool(github_configured),
            "connected": bool(connected),
            "login": github_meta.get("login") if connected else None,
        },
        "llm": {
            "configured": settings_service.llm_configured(db),
            "model": str(values.get("llm_model") or ""),
        },
        "recent_runs": recent_runs(db, 5),
    }
