"""报告（日报）、仓库 changelog 与 Markdown 渲染。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import validation_error
from ..core.timeutil import date_to_utc_bounds, is_date_str, local_date_str, to_iso, utcnow
from ..db.models import Audit, Release, Repo


def _entry_final_md(audit: Audit) -> str | None:
    if audit.final_md is not None:
        return audit.final_md
    return audit.draft_md


def approved_entries(db: Session) -> list[dict[str, Any]]:
    """所有已通过版本（含排序字段），未格式化。"""

    rows = db.execute(
        select(Release, Repo, Audit)
        .join(Repo, Repo.id == Release.repo_id)
        .join(Audit, Audit.release_id == Release.id)
        .where(Audit.status == "approved")
    ).all()
    entries: list[dict[str, Any]] = []
    for release, repo, audit in rows:
        stamp = release.published_at or release.fetched_at
        entries.append(
            {
                "release": release,
                "repo": repo,
                "audit": audit,
                "stamp": stamp,
            }
        )
    return entries


def _date_of(entry: dict[str, Any], tz_name: str) -> str:
    stamp = entry["stamp"]
    return local_date_str(stamp, tz_name) or ""


def list_report_dates(db: Session, tz_name: str) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for entry in approved_entries(db):
        date_str = _date_of(entry, tz_name)
        if not date_str:
            continue
        group = groups.setdefault(date_str, {"date": date_str, "count": 0, "repos": set()})
        group["count"] += 1
        group["repos"].add(entry["repo"].id)
    items = [
        {"date": group["date"], "count": group["count"], "repo_count": len(group["repos"])}
        for group in groups.values()
    ]
    items.sort(key=lambda item: item["date"], reverse=True)
    return items


def build_report_entries(db: Session, date_str: str, tz_name: str) -> list[dict[str, Any]]:
    selected = [entry for entry in approved_entries(db) if _date_of(entry, tz_name) == date_str]
    selected.sort(
        key=lambda e: (
            e["repo"].name.lower(),
            e["stamp"] or utcnow(),
            e["release"].id,
        )
    )
    result: list[dict[str, Any]] = []
    for entry in selected:
        release: Release = entry["release"]
        repo: Repo = entry["repo"]
        audit: Audit = entry["audit"]
        result.append(
            {
                "version_id": release.id,
                "repo_id": repo.id,
                "repo_name": repo.name,
                "version": release.version,
                "published_at": to_iso(release.published_at),
                "final_md": _entry_final_md(audit),
                "source_url": release.source_url,
            }
        )
    return result


def _demote_first_heading(markdown: str) -> str:
    lines = markdown.strip("\n").split("\n")
    if not lines:
        return ""
    if lines[0].startswith("### "):
        return "\n".join(lines).strip()
    if lines[0].startswith("## "):
        lines[0] = "### " + lines[0][3:].strip()
        return "\n".join(lines).strip()
    if lines[0].startswith("# "):
        lines[0] = "## " + lines[0][2:].strip()
        return "\n".join(lines).strip()
    return "\n".join(lines).strip()


def render_report_markdown(date_str: str, entries: list[dict[str, Any]]) -> str:
    lines: list[str] = [f"# 发布报告 · {date_str}", ""]
    current_repo: str | None = None
    for entry in entries:
        if entry["repo_name"] != current_repo:
            current_repo = entry["repo_name"]
            lines += [f"## {current_repo}", ""]
        body = _demote_first_heading(entry.get("final_md") or "")
        if body:
            lines += [body, ""]
        else:
            lines += [f"### {entry['version']}", "", "- 无明显用户可见变更", ""]
    return "\n".join(lines).rstrip() + "\n"


def report_detail(db: Session, date_str: str, tz_name: str) -> dict[str, Any]:
    if not is_date_str(date_str):
        raise validation_error("date 必须是 YYYY-MM-DD")
    entries = build_report_entries(db, date_str, tz_name)
    if not entries:
        from ..core.errors import AppError

        raise AppError(404, "REPORT_NOT_FOUND", "该日期没有已通过的发布报告")
    return {
        "date": date_str,
        "markdown": render_report_markdown(date_str, entries),
        "entries": entries,
    }


def changelog_entries(db: Session, repo_id: int) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Release, Audit)
        .join(Audit, Audit.release_id == Release.id)
        .where(Release.repo_id == repo_id, Audit.status == "approved")
    ).all()
    rows = sorted(
        rows,
        key=lambda pair: (
            pair[0].published_at or pair[0].fetched_at or utcnow(),
            pair[0].id,
        ),
        reverse=True,
    )
    entries: list[dict[str, Any]] = []
    for release, audit in rows:
        entries.append(
            {
                "release": release,
                "audit": audit,
                "final_md": _entry_final_md(audit),
            }
        )
    return entries


def render_changelog_markdown(repo: Repo, entries: list[dict[str, Any]]) -> str:
    lines: list[str] = [f"# {repo.name} 更新日志", ""]
    for entry in entries:
        body = (entry.get("final_md") or "").strip()
        if body:
            lines += [body, ""]
        else:
            release: Release = entry["release"]
            lines += [f"## {release.version}", "", "- 无明显用户可见变更", ""]
    return "\n".join(lines).rstrip() + "\n"


def repo_changelog(db: Session, repo: Repo) -> str:
    return render_changelog_markdown(repo, changelog_entries(db, repo.id))
