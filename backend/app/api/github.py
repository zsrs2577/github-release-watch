"""GitHub OAuth API：/api/github/oauth/*。"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..services import audit as audit_service
from ..services import github_oauth
from ..services.runtime import AppRuntime
from .deps import (
    audit_context,
    get_db,
    get_runtime,
    optional_session,
    request_ip,
    require_csrf,
    require_elevate,
    require_session,
)

public_router = APIRouter(prefix="/api/github/oauth", tags=["github-oauth"])
protected_router = APIRouter(
    prefix="/api/github/oauth",
    tags=["github-oauth"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)


def _error_redirect(message: str) -> RedirectResponse:
    target = f"/oauth/github?github=error&message={quote(message, safe='')}"
    return RedirectResponse(url=target, status_code=302)


def _ok_redirect() -> RedirectResponse:
    return RedirectResponse(url="/oauth/github?github=ok", status_code=302)


@public_router.get("/callback")
def oauth_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> RedirectResponse:
    session = optional_session(request, db, runtime)
    ip = request_ip(request, db)
    prefix = session.id[:16] if session is not None else None
    try:
        meta = github_oauth.handle_callback(
            db,
            runtime,
            request,
            code=code,
            state=state,
            error=error,
            session=session,
        )
    except github_oauth.OAuthError as exc:
        db.rollback()
        message = str(exc) or "GitHub 授权失败"
        audit_service.audit_event(
            db,
            "github.oauth.callback",
            result="failure",
            detail={"message": message[:200]},
            ip=ip,
            session_id=prefix,
        )
        db.commit()
        return _error_redirect(message)
    audit_service.audit_event(
        db,
        "github.oauth.callback",
        result="success",
        target=str(meta.get("login") or "")[:255] or None,
        detail={"login": meta.get("login")},
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return _ok_redirect()


@protected_router.get("/status")
def oauth_status(
    request: Request,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> dict:
    callback = github_oauth.callback_url(db, request)
    return github_oauth.oauth_status(db, runtime, callback)


@protected_router.post("/start", dependencies=[Depends(require_elevate)])
def oauth_start(
    request: Request,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
    session=Depends(require_session),
) -> dict:
    ip, prefix = audit_context(request)
    result = github_oauth.start_authorization(db, runtime, request, session)
    audit_service.audit_event(
        db,
        "github.oauth.start",
        result="success",
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return result


@protected_router.post("/disconnect", dependencies=[Depends(require_elevate)])
def oauth_disconnect(
    request: Request,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> Response:
    ip, prefix = audit_context(request)
    removed = github_oauth.disconnect(db, runtime)
    audit_service.audit_event(
        db,
        "github.oauth.disconnect",
        result="success",
        detail={"removed": bool(removed)},
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return Response(status_code=204)
