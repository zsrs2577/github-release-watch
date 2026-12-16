"""搜索 API：/api/search。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..services import search as search_service
from .deps import get_db, require_csrf, require_session

router = APIRouter(
    prefix="/api/search",
    tags=["search"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)


@router.get("")
def search_api(
    q: str = Query(..., min_length=1, max_length=200),
    repo_id: int | None = Query(None),
    date_from: str | None = Query(None, max_length=10),
    date_to: str | None = Query(None, max_length=10),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    return search_service.search_releases(
        db,
        q,
        repo_id=repo_id,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )
