"""FastAPI 依赖：数据库会话、认证、CSRF、elevate、Cookie 与客户端 IP。"""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from ..core.errors import csrf_invalid, unauthenticated
from ..db.models import SessionRecord
from ..services import auth, settings as settings_service
from ..services.runtime import AppRuntime


def get_runtime(request: Request) -> AppRuntime:
    return request.app.state.runtime


def get_db(runtime: AppRuntime = Depends(get_runtime)) -> Iterator[Session]:
    session = runtime.new_session()
    try:
        yield session
    finally:
        session.close()


def optional_session(request: Request, db: Session, runtime: AppRuntime) -> SessionRecord | None:
    token = request.cookies.get(auth.COOKIE_NAME)
    return auth.get_session_by_token(db, runtime, token)


def request_ip(request: Request, db: Session) -> str:
    trust = bool(settings_service.get_setting(db, "trust_proxy_headers"))
    return auth.client_ip(request, trust)


def require_session(
    request: Request,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> SessionRecord:
    record = optional_session(request, db, runtime)
    if record is None:
        raise unauthenticated()
    request.state.session = record
    request.state.session_prefix = record.id[:16]
    request.state.client_ip = request_ip(request, db)
    # 持久化滑动续期
    db.commit()
    return record


def require_csrf(
    request: Request,
    session: SessionRecord = Depends(require_session),
) -> None:
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if not auth.check_csrf(session, request.headers.get("x-csrf-token")):
            raise csrf_invalid()


def require_elevate(session: SessionRecord = Depends(require_session)) -> SessionRecord:
    auth.require_elevated(session)
    return session


def set_session_cookie(response, request: Request, db: Session, token: str) -> None:
    secure = auth.cookie_secure(db, request)
    max_age = int(settings_service.get_setting(db, "session_max_days")) * 86400
    response.set_cookie(
        key=auth.COOKIE_NAME,
        value=token,
        max_age=max_age,
        path="/",
        httponly=True,
        samesite="lax",
        secure=secure,
    )


def clear_session_cookie(response, request: Request, db: Session) -> None:
    secure = auth.cookie_secure(db, request)
    response.delete_cookie(
        key=auth.COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=secure,
    )


def wake_scheduler(request: Request) -> None:
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler is not None:
        try:
            scheduler.wake()
        except Exception:  # pragma: no cover
            pass


def audit_context(request: Request) -> tuple[str | None, str | None]:
    return getattr(request.state, "client_ip", None), getattr(request.state, "session_prefix", None)
