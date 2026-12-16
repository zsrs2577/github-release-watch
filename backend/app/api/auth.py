"""认证 API：/api/auth/*。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..core.timeutil import to_iso
from ..db.models import SessionRecord
from ..schemas.requests import ElevateRequest, LoginRequest
from ..services import audit as audit_service
from ..services import auth, settings as settings_service
from ..services.runtime import AppRuntime
from .deps import (
    audit_context,
    clear_session_cookie,
    get_db,
    get_runtime,
    optional_session,
    request_ip,
    require_csrf,
    require_elevate,
    require_session,
    set_session_cookie,
)

public_router = APIRouter(prefix="/api/auth", tags=["auth"])
protected_router = APIRouter(
    prefix="/api/auth",
    tags=["auth"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)


@public_router.get("/me")
def auth_me(
    request: Request,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> dict:
    record = optional_session(request, db, runtime)
    if record is None:
        return {"authenticated": False}
    db.commit()
    return auth.session_info(db, runtime, record)


@public_router.post("/login")
def auth_login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> JSONResponse:
    ip = request_ip(request, db)
    try:
        auth.check_rate_limit(db, runtime, ip, "login")
    except AppError as exc:
        audit_service.audit_event(
            db,
            "auth.login",
            result="failure",
            ip=ip,
            detail={"reason": "rate_limited"},
        )
        db.commit()
        raise exc
    password_ok = auth.verify_admin_password(db, runtime, payload.password)
    totp_ok = auth.verify_totp(db, runtime, payload.totp) if password_ok else False
    if not (password_ok and totp_ok):
        auth.record_rate_limit_failure(db, runtime, ip, "login")
        audit_service.audit_event(
            db,
            "auth.login",
            result="failure",
            ip=ip,
            detail={"reason": "invalid_credentials"},
        )
        db.commit()
        raise AppError(401, "INVALID_CREDENTIALS", "登录失败")
    auth.reset_rate_limit(runtime, ip, "login")
    record, token = auth.create_session(
        db,
        runtime,
        ip=ip,
        user_agent=request.headers.get("user-agent"),
    )
    audit_service.audit_event(
        db,
        "auth.login",
        result="success",
        ip=ip,
        session_id=record.id,
    )
    db.commit()
    info = auth.session_info(db, runtime, record)
    response = JSONResponse(content=info)
    set_session_cookie(response, request, db, token)
    return response


@protected_router.post("/logout")
def auth_logout(
    request: Request,
    db: Session = Depends(get_db),
    session: SessionRecord = Depends(require_session),
) -> Response:
    ip, prefix = audit_context(request)
    auth.revoke_session(db, session)
    audit_service.audit_event(
        db, "auth.logout", result="success", ip=ip, session_id=prefix
    )
    db.commit()
    response = Response(status_code=204)
    clear_session_cookie(response, request, db)
    return response


@protected_router.post("/logout-all", dependencies=[Depends(require_elevate)])
def auth_logout_all(
    request: Request,
    db: Session = Depends(get_db),
    session: SessionRecord = Depends(require_session),
) -> Response:
    ip, prefix = audit_context(request)
    revoked = auth.revoke_all_sessions(db)
    audit_service.audit_event(
        db,
        "auth.logout_all",
        result="success",
        ip=ip,
        session_id=prefix,
        detail={"revoked": revoked},
    )
    db.commit()
    response = Response(status_code=204)
    clear_session_cookie(response, request, db)
    return response


@protected_router.post("/elevate")
def auth_elevate(
    payload: ElevateRequest,
    request: Request,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
    session: SessionRecord = Depends(require_session),
) -> dict:
    ip, prefix = audit_context(request)
    try:
        auth.check_rate_limit(db, runtime, ip, "elevate")
    except AppError as exc:
        audit_service.audit_event(
            db,
            "auth.elevate",
            result="failure",
            ip=ip,
            session_id=prefix,
            detail={"reason": "rate_limited"},
        )
        db.commit()
        raise exc
    try:
        until = auth.elevate(db, session, payload.totp, runtime)
    except auth.InvalidCredentials:
        auth.record_rate_limit_failure(db, runtime, ip, "elevate")
        audit_service.audit_event(
            db,
            "auth.elevate",
            result="failure",
            ip=ip,
            session_id=prefix,
            detail={"reason": "invalid_credentials"},
        )
        db.commit()
        raise AppError(401, "INVALID_CREDENTIALS", "验证失败")
    auth.reset_rate_limit(runtime, ip, "elevate")
    audit_service.audit_event(
        db, "auth.elevate", result="success", ip=ip, session_id=prefix
    )
    db.commit()
    return {"elevated_until": to_iso(until)}


@protected_router.post("/password/rotate", dependencies=[Depends(require_elevate)])
def auth_password_rotate(
    request: Request,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
    session: SessionRecord = Depends(require_session),
) -> JSONResponse:
    ip, prefix = audit_context(request)
    try:
        new_password = auth.rotate_admin_password(db, runtime)
    except AppError as exc:
        audit_service.audit_event(
            db,
            "auth.password.rotate",
            result="failure",
            ip=ip,
            session_id=prefix,
            detail={"reason": exc.code},
        )
        db.commit()
        raise
    audit_service.audit_event(
        db,
        "auth.password.rotate",
        result="success",
        ip=ip,
        session_id=prefix,
        detail={"file": str(runtime.config.admin_password_file)},
    )
    db.commit()
    response = JSONResponse(content={"password": new_password})
    clear_session_cookie(response, request, db)
    return response
