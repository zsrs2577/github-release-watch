"""日报 API：/api/reports*。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from ..services import reports, settings as settings_service
from .deps import get_db, require_csrf, require_session

router = APIRouter(
    prefix="/api/reports",
    tags=["reports"],
    dependencies=[Depends(require_session), Depends(require_csrf)],
)


@router.get("")
def list_reports(db: Session = Depends(get_db)) -> dict:
    tz_name = str(settings_service.get_setting(db, "timezone"))
    return {"items": reports.list_report_dates(db, tz_name)}


@router.get("/{date_str}")
def get_report(date_str: str, db: Session = Depends(get_db)) -> dict:
    tz_name = str(settings_service.get_setting(db, "timezone"))
    return reports.report_detail(db, date_str, tz_name)


@router.get("/{date_str}/download")
def download_report(date_str: str, db: Session = Depends(get_db)) -> Response:
    tz_name = str(settings_service.get_setting(db, "timezone"))
    detail = reports.report_detail(db, date_str, tz_name)
    return Response(
        content=detail["markdown"],
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="report-{date_str}.md"'},
    )
