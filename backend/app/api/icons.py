"""项目图标辅助 API：/api/icons*（官网/链接解析、Iconify 图标库搜索与预览）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from ..schemas.requests import IconResolveRequest
from ..services import icons as icons_service
from ..services import settings as settings_service
from ..services.runtime import AppRuntime
from .deps import get_db, get_runtime, require_csrf, require_session

router = APIRouter(
    prefix="/api/icons",
    tags=["icons"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)


@router.post("/resolve")
def resolve_icon(
    payload: IconResolveRequest,
    runtime: AppRuntime = Depends(get_runtime),
    db: Session = Depends(get_db),
) -> dict:
    values = settings_service.get_effective_values(db)
    result = icons_service.resolve_icon_source(
        runtime,
        values,
        method=payload.method,
        raw_url=payload.url,
    )
    return {
        "icon_data": result.data_url(),
        "mime": result.mime,
        "width": result.width,
        "height": result.height,
        "source_type": result.source_type,
        "source_url": result.source_url,
    }


@router.get("/search")
def search_icons(
    q: str = Query(default="", max_length=80),
    limit: int = Query(default=24, ge=1, le=48),
    runtime: AppRuntime = Depends(get_runtime),
    db: Session = Depends(get_db),
) -> dict:
    values = settings_service.get_effective_values(db)
    return icons_service.search_library(runtime, values, query=q, limit=limit)


@router.get("/library-preview")
def library_preview(
    prefix: str = Query(min_length=1, max_length=64),
    name: str = Query(min_length=1, max_length=128),
    runtime: AppRuntime = Depends(get_runtime),
    db: Session = Depends(get_db),
) -> Response:
    values = settings_service.get_effective_values(db)
    content, mime = icons_service.fetch_library_preview(
        runtime,
        values,
        prefix=prefix,
        name=name,
    )
    return Response(
        content=content,
        media_type=mime,
        headers={
            "Cache-Control": "private, max-age=86400",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
        },
    )
