"""响应 DTO 白名单序列化（不得输出密钥/密码/TOTP/access token）。"""

from __future__ import annotations

import json
import hashlib
import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.timeutil import to_iso
from ..db.models import Audit, AuditLog, Job, Release, Repo, Run, SessionRecord
from datetime import timezone

from ..services import about as about_service
from ..services import quiet_hours
from ..services import auth, github_oauth, secrets as secrets_service, settings as settings_service
from ..services.audit_failure import classify_audit_failure

_DEFAULT_RISK = {"breaking": False, "security": False, "major": False}


def _repo_icon_url(repo: Repo) -> str | None:
    if not repo.icon_data or not repo.icon_mime:
        return None
    digest = hashlib.sha256(repo.icon_data).hexdigest()[:12]
    return f"/api/repos/{repo.id}/icon?v={digest}"


def _risk_flags(audit: Audit | None) -> dict[str, bool]:
    if audit is None or not audit.risk_flags_json:
        return dict(_DEFAULT_RISK)
    try:
        data = json.loads(audit.risk_flags_json)
    except (ValueError, TypeError):
        return dict(_DEFAULT_RISK)
    if not isinstance(data, dict):
        return dict(_DEFAULT_RISK)
    return {key: bool(data.get(key, False)) for key in _DEFAULT_RISK}


def _draft_json(audit: Audit | None) -> Any:
    if audit is None or not audit.draft_json:
        return None
    try:
        return json.loads(audit.draft_json)
    except (ValueError, TypeError):
        return None


def _draft_summary(audit: Audit | None) -> str | None:
    data = _draft_json(audit)
    if not isinstance(data, dict):
        return None
    summary = data.get("summary")
    if not isinstance(summary, str):
        return None
    text = summary.strip()
    return text or None


def _json_dict(raw: str | None) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return None


def _json_list(raw: str | None) -> list[Any]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return []
    return data if isinstance(data, list) else []


def _repo_about(repo: Repo) -> dict[str, Any] | None:
    data = _json_dict(repo.about_json)
    return about_service.for_display(data if isinstance(data, dict) else None)


def _latest_packages(db: Session, repo_id: int) -> dict[str, Any] | None:
    """按平台/架构聚合全部已获取版本，各取最新一条安装包。

    GitHub 项目不同平台的安装包可能分布在不同版本（例如 Windows 最新包在 v1，
    Linux 最新包只在 v2），因此不能只看“最新一个有包的版本”。每个平台/架构从新到旧
    扫描，命中即锁定；不同目标允许来自不同版本。结果按设置中的目标顺序排列。
    """

    targets = _active_package_targets(db)
    rows = (
        db.execute(
            select(Release)
            .where(Release.repo_id == repo_id, Release.packages_json.is_not(None))
            .order_by(
                Release.published_at.is_(None).asc(),
                Release.published_at.desc(),
                Release.id.desc(),
            )
        )
        .scalars()
        .all()
    )
    selected: dict[tuple[str, str], list[dict[str, Any]]] = {}
    newest: Release | None = None
    target_keys: list[tuple[str, str]] = []
    for target in targets:
        platform = str(target.get("platform") or "").strip().lower()
        arch = str(target.get("arch") or "").strip().lower()
        if platform and arch and (platform, arch) not in target_keys:
            target_keys.append((platform, arch))
    for release in rows:
        packages = _display_packages(_json_list(release.packages_json), targets)
        if not packages:
            continue
        if newest is None:
            newest = release
        grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for package in packages:
            platform = str(package.get("platform") or "").strip().lower()
            arch = str(package.get("arch") or "").strip().lower()
            grouped.setdefault((platform, arch), []).append(
                {
                    **package,
                    "release_id": release.id,
                    "version": release.version,
                    "published_at": to_iso(release.published_at),
                }
            )
        for key, items in grouped.items():
            if key in selected:
                continue
            selected[key] = items
        if target_keys and all(key in selected for key in target_keys):
            break
    if not selected or newest is None:
        return None
    ordered_keys = [key for key in target_keys if key in selected]
    for key in selected:
        if key not in ordered_keys:
            ordered_keys.append(key)
    packages = [item for key in ordered_keys for item in selected[key]]
    return {
        "release_id": newest.id,
        "version": newest.version,
        "published_at": to_iso(newest.published_at),
        "source_url": newest.source_url,
        "packages": packages,
    }


def _active_package_targets(db: Session) -> list[dict[str, Any]]:
    values = settings_service.get_effective_values(db)
    targets = values.get("package_targets")
    if not isinstance(targets, list):
        return []
    return [item for item in targets if isinstance(item, dict)]


_PACKAGE_LABEL_PREFIX = re.compile(
    r"^(Windows|Linux|Ubuntu/Debian|Ubuntu|Debian|macOS)\s+"
    r"(?:(?:x64|x86_64|x86|i386|i686|arm64|aarch64|arm)\s*)?",
    re.IGNORECASE,
)


def _display_packages(
    packages: list[Any],
    targets: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """按当前目标过滤并把旧标签补成完整的平台/架构名称。"""

    if not targets:
        return [item for item in packages if isinstance(item, dict)]
    by_target: dict[tuple[str, str], dict[str, Any]] = {}
    for target in targets:
        platform = str(target.get("platform") or "").strip().lower()
        arch = str(target.get("arch") or "").strip().lower()
        if platform and arch:
            by_target.setdefault((platform, arch), target)
    display: list[dict[str, Any]] = []
    for package in packages:
        if not isinstance(package, dict):
            continue
        platform = str(package.get("platform") or "").strip().lower()
        arch = str(package.get("arch") or "").strip().lower()
        target = by_target.get((platform, arch))
        if target is None:
            continue
        target_label = str(target.get("label") or "").strip()
        label = str(package.get("label") or package.get("name") or "").strip()
        if target_label and target_label.lower() not in label.lower():
            suffix = _PACKAGE_LABEL_PREFIX.sub("", label).strip()
            suffix = re.sub(r"^[-·:：\s]+", "", suffix)
            label = f"{target_label} {suffix}".strip()
        display.append({**package, "label": label})
    return display


def effective_interval(repo: Repo, values: dict[str, Any]) -> int:
    if repo.interval_minutes is not None:
        return int(repo.interval_minutes)
    return int(values.get("repo_check_interval_minutes", 60))


def effective_baseline(repo: Repo, values: dict[str, Any]) -> int:
    if repo.baseline_entries is not None:
        return int(repo.baseline_entries)
    return int(values.get("baseline_entries", 10))


def latest_release(db: Session, repo_id: int) -> Release | None:
    return (
        db.execute(
            select(Release)
            .where(Release.repo_id == repo_id)
            .order_by(
                Release.published_at.is_(None).asc(),
                Release.published_at.desc(),
                Release.id.desc(),
            )
            .limit(1)
        )
        .scalars()
        .first()
    )


def pending_review_count(db: Session, repo_id: int) -> int:
    total = db.execute(
        select(func.count())
        .select_from(Audit)
        .join(Release, Release.id == Audit.release_id)
        .where(Release.repo_id == repo_id, Audit.status.in_(("draft", "failed")))
    ).scalar()
    return int(total or 0)


def repo_summary(db: Session, repo: Repo, values: dict[str, Any] | None = None) -> dict[str, Any]:
    values = values or settings_service.get_effective_values(db)
    latest = latest_release(db, repo.id)
    return {
        "id": repo.id,
        "group_id": repo.group_id,
        "sort_order": int(repo.sort_order or 0),
        "free_sort_order": int(repo.free_sort_order or 0),
        "name": repo.name,
        "url": repo.url,
        "owner": repo.owner,
        "repo": repo.repo,
        "channel": repo.channel,
        "source_strategy": repo.source_strategy,
        "interval_minutes": repo.interval_minutes,
        "effective_interval_minutes": effective_interval(repo, values),
        "baseline_entries": repo.baseline_entries,
        "effective_baseline_entries": effective_baseline(repo, values),
        "proxy_mode": repo.proxy_mode,
        "enabled": bool(repo.enabled),
        "icon_url": _repo_icon_url(repo),
        "icon_source_type": repo.icon_source_type,
        "icon_source_url": repo.icon_source_url,
        "homepage_url": repo.homepage_url,
        "last_version": repo.last_version,
        "last_checked_at": to_iso(repo.last_checked_at),
        "last_success_at": to_iso(repo.last_success_at),
        "next_check_at": to_iso(repo.next_check_at),
        "last_error": repo.last_error,
        "latest_release": (
            {
                "version": latest.version,
                "published_at": to_iso(latest.published_at),
                "is_prerelease": bool(latest.is_prerelease),
                "source_url": latest.source_url,
            }
            if latest is not None
            else None
        ),
        "pending_reviews": pending_review_count(db, repo.id),
        "created_at": to_iso(repo.created_at),
        "updated_at": to_iso(repo.updated_at),
    }


def run_serializer(run: Run, repo_name: str | None) -> dict[str, Any]:
    return {
        "id": run.id,
        "repo_id": run.repo_id,
        "repo_name": repo_name,
        "trigger": run.trigger,
        "status": run.status,
        "started_at": to_iso(run.started_at),
        "finished_at": to_iso(run.finished_at),
        "route": run.route,
        "fetched_count": int(run.fetched_count or 0),
        "new_count": int(run.new_count or 0),
        "deferred_count": int(run.deferred_count or 0),
        "error": run.error,
        "meta": _json_dict(run.meta_json) or {},
    }


def recent_runs(db: Session, limit: int = 5, repo_id: int | None = None) -> list[dict[str, Any]]:
    statement = (
        select(Run, Repo.name)
        .join(Repo, Repo.id == Run.repo_id)
        .order_by(Run.started_at.desc(), Run.id.desc())
        .limit(limit)
    )
    if repo_id is not None:
        statement = statement.where(Run.repo_id == repo_id)
    rows = db.execute(statement).all()
    return [run_serializer(run, name) for run, name in rows]


def repo_detail(db: Session, repo: Repo) -> dict[str, Any]:
    values = settings_service.get_effective_values(db)
    summary = repo_summary(db, repo, values)
    total_releases = int(
        db.execute(select(func.count()).select_from(Release).where(Release.repo_id == repo.id)).scalar() or 0
    )
    status_rows = db.execute(
        select(Audit.status, func.count())
        .select_from(Audit)
        .join(Release, Release.id == Audit.release_id)
        .where(Release.repo_id == repo.id)
        .group_by(Audit.status)
    ).all()
    by_status = {status: int(count) for status, count in status_rows}
    audited = sum(by_status.values())
    stats = {
        "releases": total_releases,
        "approved": by_status.get("approved", 0),
        "draft": by_status.get("draft", 0),
        "rejected": by_status.get("rejected", 0),
        "failed": by_status.get("failed", 0),
        "no_audit": max(0, total_releases - audited),
    }
    return {
        **summary,
        "about": _repo_about(repo),
        "latest_packages": _latest_packages(db, repo.id),
        "stats": stats,
        "recent_runs": recent_runs(db, 5, repo.id),
    }


def audit_summary(audit: Audit | None) -> dict[str, Any] | None:
    if audit is None:
        return None
    return {
        "id": audit.id,
        "status": audit.status,
        "confidence": audit.confidence,
        "high_risk": bool(audit.high_risk),
        "risk_flags": _risk_flags(audit),
        "reviewed_at": to_iso(audit.reviewed_at),
        "model": audit.model,
    }


def audit_detail(
    audit: Audit | None,
    release: Release | None = None,
) -> dict[str, Any] | None:
    if audit is None:
        return None
    return {
        "id": audit.id,
        "status": audit.status,
        "prompt_version": audit.prompt_version,
        "model": audit.model,
        "draft_json": _draft_json(audit),
        "draft_md": audit.draft_md,
        "final_md": audit.final_md,
        "confidence": audit.confidence,
        "high_risk": bool(audit.high_risk),
        "risk_flags": _risk_flags(audit),
        "tokens_in": int(audit.tokens_in or 0),
        "tokens_out": int(audit.tokens_out or 0),
        "cost_usd": float(audit.cost_usd or 0.0),
        "error": audit.error,
        "failure_category": _audit_failure_category(audit, release),
        "review_note": audit.review_note,
        "reviewed_at": to_iso(audit.reviewed_at),
        "created_at": to_iso(audit.created_at),
        "updated_at": to_iso(audit.updated_at),
    }


def version_list_item(release: Release, audit: Audit | None) -> dict[str, Any]:
    return {
        "id": release.id,
        "version": release.version,
        "published_at": to_iso(release.published_at),
        "is_prerelease": bool(release.is_prerelease),
        "is_baseline": bool(release.is_baseline),
        "body_source": release.body_source,
        "has_body": bool((release.raw_body or "").strip()),
        "refetch_attempts": int(release.refetch_attempts or 0),
        "source_url": release.source_url,
        "fetched_at": to_iso(release.fetched_at),
        "summary": _draft_summary(audit),
        "audit": audit_summary(audit),
    }


def release_detail(release: Release, repo: Repo, audit: Audit | None, db: Session) -> dict[str, Any]:
    return {
        "id": release.id,
        "repo": {
            "id": repo.id,
            "name": repo.name,
            "owner": repo.owner,
            "repo": repo.repo,
            "url": repo.url,
        },
        "version": release.version,
        "published_at": to_iso(release.published_at),
        "is_prerelease": bool(release.is_prerelease),
        "is_baseline": bool(release.is_baseline),
        "source_url": release.source_url,
        "raw_body": release.raw_body,
        "body_source": release.body_source,
        "has_body": bool((release.raw_body or "").strip()),
        "refetch_attempts": int(release.refetch_attempts or 0),
        "refetch_attempted_at": to_iso(release.refetch_attempted_at),
        "raw_hash": release.raw_hash,
        "fetched_at": to_iso(release.fetched_at),
        "packages": _display_packages(_json_list(release.packages_json), _active_package_targets(db)),
        "audit": audit_detail(audit, release),
    }


def _review_audit_job(job: Job | None) -> dict[str, Any] | None:
    if job is None:
        return None
    return {
        "id": job.id,
        "status": job.status,
        "attempts": int(job.attempts or 0),
        "last_error": job.last_error,
        "updated_at": to_iso(job.updated_at),
        "leased_until": to_iso(job.leased_until),
    }


def _audit_failure_category(audit: Audit | None, release: Release | None = None) -> str | None:
    if audit is None:
        return None
    return classify_audit_failure(
        audit.error,
        raw_body=getattr(release, "raw_body", None),
        status=audit.status,
    )


def review_item(
    release: Release,
    repo: Repo,
    audit: Audit,
    audit_job: Job | None = None,
) -> dict[str, Any]:
    return {
        "release_id": release.id,
        "version": release.version,
        "repo_id": repo.id,
        "repo_name": repo.name,
        "published_at": to_iso(release.published_at),
        "source_url": release.source_url,
        "audit": {
            "id": audit.id,
            "status": audit.status,
            "confidence": audit.confidence,
            "high_risk": bool(audit.high_risk),
            "risk_flags": _risk_flags(audit),
            "model": audit.model,
            "updated_at": to_iso(audit.updated_at),
            "failure_category": _audit_failure_category(audit, release),
        },
        "draft_md": audit.draft_md,
        "final_md": audit.final_md,
        "review_note": audit.review_note,
        "error": audit.error,
        "audit_job": _review_audit_job(audit_job),
    }


def audit_log_item(row: AuditLog) -> dict[str, Any]:
    return {
        "id": row.id,
        "ts": to_iso(row.ts),
        "session_id": row.session_id,
        "ip": row.ip,
        "action": row.action,
        "target": row.target,
        "detail": _json_dict(row.detail_json),
        "result": row.result,
    }


def github_oauth_meta(db: Session, runtime: Any, callback: str) -> dict[str, Any]:
    status = github_oauth.oauth_status(db, runtime, callback)
    return status


def _timezone_meta(values: dict[str, Any], runtime: Any) -> dict[str, Any]:
    """站点时区与容器时区信息，供设置页明确展示。"""

    from ..core.timeutil import get_zone, utcnow

    name = str(values.get("timezone") or "Asia/Shanghai")
    container = str(getattr(runtime.config, "timezone", "") or "")
    try:
        zone = get_zone(name)
        local = utcnow().replace(tzinfo=timezone.utc).astimezone(zone)
        offset = local.utcoffset()
        offset_text = "UTC" if not offset else f"UTC{'+' if offset.total_seconds() >= 0 else '-'}{abs(int(offset.total_seconds())) // 3600:02d}:{abs(int(offset.total_seconds())) % 3600 // 60:02d}"
        current = local.isoformat(timespec="seconds")
    except ValueError:
        offset_text = "未知"
        current = None
    return {
        "name": name,
        "container": container,
        "same_as_container": bool(container and container == name),
        "utc_offset": offset_text,
        "local_time": current,
    }


def settings_response(db: Session, runtime: Any, request: Any) -> dict[str, Any]:
    values = settings_service.get_effective_values(db)
    callback = github_oauth.callback_url(db, request)
    meta: dict[str, Any] = {
        "version": runtime.version,
        "timezone": _timezone_meta(values, runtime),
        "quiet_hours": quiet_hours.status_payload(values),
    }
    meta.update(auth.password_meta(db, runtime))
    meta.update(
        {
            "totp_configured": auth.totp_configured(runtime),
            "llm_configured": settings_service.llm_configured(db),
            "github_oauth": github_oauth_meta(db, runtime, callback),
            "data_dir": str(runtime.config.data_dir),
            "listening": {"host": runtime.config.host, "port": int(runtime.config.port)},
        }
    )
    return {
        "values": values,
        "secrets": settings_service.secrets_status(db),
        "defaults": settings_service.default_values(),
        "sensitive_keys": settings_service.sensitive_keys(),
        "meta": meta,
    }
