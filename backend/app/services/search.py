"""FTS5 全文索引维护与搜索（安全转义用户输入）。"""

from __future__ import annotations

import html
import re
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..core.errors import validation_error
from ..core.timeutil import date_to_utc_bounds, is_date_str, to_iso
from ..db.models import Audit, Release, Repo
from . import settings as settings_service

_WS_RE = re.compile(r"\s+")
_HTML_TAG_RE = re.compile(r"<[^>]{1,300}>")


def _to_plain_text(value: str | None) -> str:
    raw = (value or "").replace("\x00", " ")
    raw = _HTML_TAG_RE.sub(" ", raw)
    raw = html.unescape(raw)
    return _WS_RE.sub(" ", raw).strip()


def build_index_text(
    repo_name: str,
    version: str,
    raw_body: str | None,
    draft_md: str | None,
    final_md: str | None,
) -> str:
    parts = [
        repo_name or "",
        version or "",
        raw_body or "",
        draft_md or "",
        final_md or "",
    ]
    return "\n".join(part for part in parts if part)


def _index_row(db: Session, release_id: int) -> bool:
    release = db.get(Release, release_id)
    if release is None:
        db.execute(text("DELETE FROM search_fts WHERE rowid = :rowid"), {"rowid": release_id})
        return False
    repo = db.get(Repo, release.repo_id)
    audit = db.query(Audit).filter(Audit.release_id == release_id).first()
    repo_name = repo.name if repo else ""
    body = build_index_text(
        repo_name,
        release.version,
        release.raw_body,
        audit.draft_md if audit else None,
        audit.final_md if audit else None,
    )
    db.execute(text("DELETE FROM search_fts WHERE rowid = :rowid"), {"rowid": release_id})
    db.execute(
        text(
            "INSERT INTO search_fts (rowid, release_id, repo_id, repo, version, text) "
            "VALUES (:rowid, :release_id, :repo_id, :repo, :version, :text)"
        ),
        {
            "rowid": release_id,
            "release_id": release_id,
            "repo_id": release.repo_id,
            "repo": repo_name,
            "version": release.version,
            "text": body,
        },
    )
    return True


def reindex_release(db: Session, release_id: int) -> None:
    _index_row(db, release_id)


def delete_release_index(db: Session, release_id: int) -> None:
    db.execute(text("DELETE FROM search_fts WHERE rowid = :rowid"), {"rowid": release_id})


def reindex_repo(db: Session, repo_id: int) -> None:
    release_ids = [row[0] for row in db.execute(text("SELECT id FROM releases WHERE repo_id = :rid"), {"rid": repo_id}).all()]
    for release_id in release_ids:
        _index_row(db, int(release_id))


def rebuild_index(db: Session) -> int:
    db.execute(text("DELETE FROM search_fts"))
    release_ids = [int(row[0]) for row in db.execute(text("SELECT id FROM releases ORDER BY id")).all()]
    count = 0
    for release_id in release_ids:
        if _index_row(db, release_id):
            count += 1
    return count


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _make_plain_snippet(text_value: str | None, terms: list[str], width: int = 160) -> str:
    collapsed = _to_plain_text(text_value)
    if not collapsed:
        return ""
    lowered = collapsed.casefold()
    positions = [lowered.find(term.casefold()) for term in terms if term]
    positions = [p for p in positions if p >= 0]
    if not positions:
        return collapsed[:width] + ("……" if len(collapsed) > width else "")
    first = min(positions)
    start = max(0, first - width // 3)
    end = min(len(collapsed), start + width)
    snippet = collapsed[start:end]
    if start > 0:
        snippet = "……" + snippet
    if end < len(collapsed):
        snippet = snippet + "……"
    return snippet


def _clean_snippet(value: str | None, terms: list[str], full_text: str | None) -> str:
    if value is None:
        return _make_plain_snippet(full_text, terms)
    # 去掉 FTS snippet 可能返回的换行/控制符/HTML，保持纯文本
    cleaned = _to_plain_text(str(value))
    if not any(term.casefold() in cleaned.casefold() for term in terms if term):
        return _make_plain_snippet(full_text if full_text else cleaned, terms)
    return cleaned


def _validate_query(q: Any) -> str:
    if not isinstance(q, str):
        raise validation_error("q 必填（1–200 字符）")
    cleaned = q.strip()
    if not cleaned or len(cleaned) > 200:
        raise validation_error("q 必填（1–200 字符）")
    return cleaned


def search_releases(
    db: Session,
    q: str,
    *,
    repo_id: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """全文搜索；q 按用户输入安全转义，不暴露 FTS MATCH 语法。"""

    query = _validate_query(q)
    tz_name = str(settings_service.get_setting(db, "timezone"))
    if date_from is not None and date_from != "":
        if not is_date_str(date_from):
            raise validation_error("date_from 必须是 YYYY-MM-DD")
        start_utc, _ = date_to_utc_bounds(date_from, tz_name)
    else:
        start_utc = None
    if date_to is not None and date_to != "":
        if not is_date_str(date_to):
            raise validation_error("date_to 必须是 YYYY-MM-DD")
        _, end_utc = date_to_utc_bounds(date_to, tz_name)
    else:
        end_utc = None
    if start_utc is not None and end_utc is not None and start_utc >= end_utc:
        return {"items": [], "total": 0, "page": page, "page_size": page_size}

    terms = [t for t in query.split() if t]
    if not terms:
        terms = [query]
    use_fts = all(len(term) >= 3 for term in terms)
    params: dict[str, Any] = {}
    filters: list[str] = []
    if repo_id is not None:
        filters.append("search_fts.repo_id = :repo_id")
        params["repo_id"] = repo_id
    if start_utc is not None:
        filters.append("COALESCE(rl.published_at, rl.fetched_at) >= :start_utc")
        params["start_utc"] = start_utc.strftime("%Y-%m-%d %H:%M:%S.%f")
    if end_utc is not None:
        filters.append("COALESCE(rl.published_at, rl.fetched_at) < :end_utc")
        params["end_utc"] = end_utc.strftime("%Y-%m-%d %H:%M:%S.%f")
    filter_sql = (" AND " + " AND ".join(filters)) if filters else ""

    if use_fts:
        match = " AND ".join('"' + term.replace('"', '""') + '"' for term in terms)
        params["match"] = match
        where = "search_fts MATCH :match" + filter_sql
        count_sql = (
            "SELECT COUNT(*) FROM search_fts JOIN releases rl ON rl.id = search_fts.release_id "
            "WHERE " + where
        )
        total = int(db.execute(text(count_sql), params).scalar() or 0)
        page_params = dict(params)
        page_params["limit"] = page_size
        page_params["offset"] = (page - 1) * page_size
        select_sql = (
            "SELECT search_fts.release_id AS release_id, search_fts.version AS version, "
            "search_fts.repo_id AS repo_id, r.name AS repo_name, rl.published_at AS published_at, "
            "rl.fetched_at AS fetched_at, rl.source_url AS source_url, a.status AS audit_status, "
            "snippet(search_fts, 4, '', '', '……', 16) AS snippet, search_fts.text AS full_text "
            "FROM search_fts JOIN releases rl ON rl.id = search_fts.release_id "
            "JOIN repos r ON r.id = rl.repo_id LEFT JOIN audits a ON a.release_id = rl.id "
            "WHERE " + where + " ORDER BY rank, rl.id DESC LIMIT :limit OFFSET :offset"
        )
        rows = db.execute(text(select_sql), page_params).mappings().all()
    else:
        like_filters = []
        for index, term in enumerate(terms):
            key = f"term{index}"
            params[key] = f"%{_escape_like(term)}%"
            like_filters.append(
                "(search_fts.repo LIKE :{0} ESCAPE '\\' OR search_fts.version LIKE :{0} ESCAPE '\\' "
                "OR search_fts.text LIKE :{0} ESCAPE '\\')".format(key)
            )
        where = " AND ".join(like_filters) + filter_sql
        count_sql = (
            "SELECT COUNT(*) FROM search_fts JOIN releases rl ON rl.id = search_fts.release_id "
            "WHERE " + where
        )
        total = int(db.execute(text(count_sql), params).scalar() or 0)
        page_params = dict(params)
        page_params["limit"] = page_size
        page_params["offset"] = (page - 1) * page_size
        select_sql = (
            "SELECT search_fts.release_id AS release_id, search_fts.version AS version, "
            "search_fts.repo_id AS repo_id, r.name AS repo_name, rl.published_at AS published_at, "
            "rl.fetched_at AS fetched_at, rl.source_url AS source_url, a.status AS audit_status, "
            "search_fts.text AS full_text "
            "FROM search_fts JOIN releases rl ON rl.id = search_fts.release_id "
            "JOIN repos r ON r.id = rl.repo_id LEFT JOIN audits a ON a.release_id = rl.id "
            "WHERE " + where + " ORDER BY COALESCE(rl.published_at, rl.fetched_at) DESC, rl.id DESC "
            "LIMIT :limit OFFSET :offset"
        )
        rows = db.execute(text(select_sql), page_params).mappings().all()

    items: list[dict[str, Any]] = []
    for row in rows:
        if use_fts:
            snippet = _clean_snippet(row.get("snippet"), terms, row.get("full_text"))
        else:
            snippet = _make_plain_snippet(row.get("full_text"), terms)
        items.append(
            {
                "release_id": int(row["release_id"]),
                "version": row["version"],
                "repo_id": int(row["repo_id"]),
                "repo_name": row["repo_name"],
                "published_at": to_iso(row["published_at"]),
                "audit_status": row["audit_status"],
                "snippet": snippet,
                "source_url": row["source_url"],
            }
        )
    return {"items": items, "total": total, "page": page, "page_size": page_size}
