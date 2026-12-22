"""设置 API：/api/settings*。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..core.settings_specs import SENSITIVE_KEYS
from ..schemas.requests import GithubTestRequest, LlmTestRequest
from ..schemas.serializers import settings_response
from ..core.errors import validation_error
from ..services import audit as audit_service
from ..services import auth, github_health, llm, review as review_service, settings as settings_service
from ..services.runtime import AppRuntime
from .deps import (
    audit_context,
    get_db,
    get_runtime,
    require_csrf,
    require_elevate,
    require_session,
)

router = APIRouter(
    prefix="/api/settings",
    tags=["settings"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)


@router.get("")
def get_settings(
    request: Request,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> dict:
    return settings_response(db, runtime, request)


@router.put("")
def put_settings(
    request: Request,
    payload: Any = Body(...),
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
    session: Any = Depends(require_session),
) -> dict:
    if not isinstance(payload, dict):
        raise validation_error("请求体必须是键值对象")
    if any(key in SENSITIVE_KEYS for key in payload):
        auth.require_elevated(session)
    ip, prefix = audit_context(request)
    changed = settings_service.update_settings(db, runtime, payload)
    auto_approved = 0
    if any(key in review_service.AUTO_APPROVE_SETTING_KEYS for key in changed):
        auto_approved = review_service.apply_auto_approve_policy(db)
    audit_service.audit_event(
        db,
        "settings.update",
        result="success",
        target=",".join(changed)[:255] if changed else None,
        detail={
            "keys": changed,
            "sensitive": [k for k in changed if k in SENSITIVE_KEYS],
            "auto_approved": auto_approved,
        },
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return settings_response(db, runtime, request)


@router.post("/llm/test", dependencies=[Depends(require_elevate)])
def test_llm(
    request: Request,
    payload: LlmTestRequest | None = None,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> dict:
    ip, prefix = audit_context(request)
    overrides = payload.model_dump(exclude_unset=True) if payload is not None else {}
    try:
        result = llm.test_connection(db, runtime, overrides)
    except AppError as exc:
        db.rollback()
        audit_service.audit_event(
            db,
            "llm.test",
            result="failure",
            target=str(overrides.get("model") or "")[:255] or None,
            detail={"code": exc.code},
            ip=ip,
            session_id=prefix,
        )
        db.commit()
        raise
    audit_service.audit_event(
        db,
        "llm.test",
        result="success",
        target=str(result.get("model") or "")[:255] or None,
        detail={"latency_ms": result.get("latency_ms")},
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return result


@router.post("/github/test", dependencies=[Depends(require_elevate)])
def test_github(
    request: Request,
    payload: GithubTestRequest | None = None,
    db: Session = Depends(get_db),
    runtime: AppRuntime = Depends(get_runtime),
) -> dict:
    """测试 GitHub API / 网页 / Raw / git 连通性；不落库任何覆盖配置。"""

    ip, prefix = audit_context(request)
    overrides = payload.model_dump(exclude_unset=True) if payload is not None else {}
    try:
        result = github_health.test_connectivity(
            db,
            runtime,
            proxy_override=overrides.get("proxy"),
            timeout_seconds=overrides.get("timeout_seconds"),
        )
    except AppError as exc:
        db.rollback()
        audit_service.audit_event(
            db,
            "github.test",
            result="failure",
            target=None,
            detail={"code": exc.code},
            ip=ip,
            session_id=prefix,
        )
        db.commit()
        raise
    audit_service.audit_event(
        db,
        "github.test",
        result="success" if result.get("ok") else "failure",
        target=result.get("proxy") or "direct",
        detail={
            "ok": bool(result.get("ok")),
            "checks": [
                {"key": item["key"], "ok": item["ok"], "latency_ms": item["latency_ms"]}
                for item in result.get("checks", [])
            ],
        },
        ip=ip,
        session_id=prefix,
    )
    db.commit()
    return result
