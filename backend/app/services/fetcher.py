"""抓取任务执行：版本入库、baseline、deferred、backfill、自动审核联动与 run 记录。"""

from __future__ import annotations

import hashlib
import json
import random
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.logging import get_logger
from ..core.timeutil import to_iso, utcnow
from ..db.models import Audit, Job, Release, Repo, Run
from . import github, github_oauth, jobs, llm, search, settings as settings_service

logger = get_logger("fetcher")


class FetchError(Exception):
    """抓取失败（可重试）。"""


class FetchPermanentError(Exception):
    """抓取判定为不可自动重试的错误（如版本回归）。"""


def effective_interval_minutes(repo: Repo, values: dict[str, Any]) -> int:
    if repo.interval_minutes is not None:
        return int(repo.interval_minutes)
    return int(values.get("repo_check_interval_minutes", 60))


def effective_baseline_entries(repo: Repo, values: dict[str, Any]) -> int:
    if repo.baseline_entries is not None:
        return int(repo.baseline_entries)
    return int(values.get("baseline_entries", 10))


def compute_next_check(
    now: datetime,
    interval_minutes: int,
    jitter_percent: int,
    *,
    rng: random.Random | None = None,
) -> datetime:
    interval_seconds = max(60, int(interval_minutes) * 60)
    jitter = 0.0
    if jitter_percent > 0:
        generator = rng or random
        jitter = generator.uniform(-1.0, 1.0) * (float(jitter_percent) / 100.0) * interval_seconds
    return now + timedelta(seconds=max(60.0, interval_seconds + jitter))


def hash_body(text: str | None) -> str | None:
    if not text or not text.strip():
        return None
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _repo_release_audits(db: Session, release_ids: list[int]) -> dict[int, Audit]:
    if not release_ids:
        return {}
    rows = db.execute(select(Audit).where(Audit.release_id.in_(release_ids))).scalars().all()
    return {row.release_id: row for row in rows}


def process_fetch_result(
    db: Session,
    runtime: Any,
    repo: Repo,
    discovery: github.FetchDiscovery,
    *,
    trigger: str,
    backfill: bool,
    started_at: datetime,
    values: dict[str, Any],
) -> Run:
    """把一次发现结果落库（版本、run、仓库状态、FTS、自动审核任务）。"""

    now = utcnow()
    max_new = int(values.get("max_new_versions_per_run", 300))
    jitter = int(values.get("repo_check_jitter_percent", 5))
    interval = effective_interval_minutes(repo, values)
    baseline_mode = repo.last_success_at is None
    meta: dict[str, Any] = {}
    meta["llm_auto_audit"] = bool(values.get("llm_auto_audit", True))
    meta["llm_configured"] = settings_service.llm_configured(db)
    if discovery.notes:
        meta["discovery_notes"] = discovery.notes
    if discovery.errors:
        meta["discovery_errors"] = discovery.errors

    existing_rows = db.execute(select(Release).where(Release.repo_id == repo.id)).scalars().all()
    existing: dict[str, Release] = {github.canon(row.version): row for row in existing_rows}
    all_versions: list[Release] = list(existing_rows)
    updated_versions: list[str] = []
    updated_ids: list[int] = []
    created: list[Release] = []
    deferred: list[github.RemoteVersion] = []
    deferred_versions: list[str] = []
    baseline_truncated = 0
    baseline_flag = baseline_mode

    pool = sorted(discovery.versions, key=lambda item: github.ver_key(item.version))
    no_stable = bool(discovery.notes.get("no_stable"))
    no_versions = not pool and not no_stable
    if no_versions:
        meta["note"] = "no_versions"

    if not no_stable and not no_versions:
        if baseline_mode:
            limit = effective_baseline_entries(repo, values)
            picked = pool[-limit:] if limit > 0 else []
            if len(picked) > max_new:
                baseline_truncated = len(picked) - max_new
                picked = picked[-max_new:]
            new_items = picked
            meta["baseline"] = {"entries": len(picked), "truncated": baseline_truncated}
        else:
            known_rows = [row for row in existing_rows]
            known_max: Release | None = None
            if known_rows:
                known_max = max(known_rows, key=lambda row: github.ver_key(row.version))
            if known_max is None:
                candidates = list(pool)
            else:
                latest = max(pool, key=lambda item: github.ver_key(item.version))
                if github.ver_key(latest.version) < github.ver_key(known_max.version):
                    raise FetchPermanentError(
                        f"版本回归：最新版本 {latest.version} 小于已记录版本 {known_max.version}"
                        "（可能回滚或版本号规则变化），请人工确认"
                    )
                candidates = [item for item in pool if github.ver_key(item.version) > github.ver_key(known_max.version)]
            new_items = candidates[:max_new]
            deferred = candidates[max_new:]
            deferred_versions = [item.version for item in deferred]
        meta["deferred_versions"] = deferred_versions
        # 已存在版本的正文/时间/URL 补全（普通抓取补缺，backfill 可刷新）
        for remote in pool:
            key = github.canon(remote.version)
            release = existing.get(key)
            if release is None:
                continue
            changed = False
            remote_body = remote.raw_body or ""
            existing_body = release.raw_body or ""
            if remote_body.strip() and remote_body != existing_body:
                if trigger == "backfill" or not existing_body.strip():
                    release.raw_body = remote_body
                    release.raw_hash = hash_body(remote_body)
                    release.body_source = remote.body_source
                    changed = True
            if remote.published_at is not None and release.published_at is None:
                release.published_at = remote.published_at
                changed = True
            elif remote.published_at is not None and trigger == "backfill" and remote.published_at != release.published_at:
                release.published_at = remote.published_at
                changed = True
            if remote.source_url and not release.source_url:
                release.source_url = remote.source_url
                changed = True
            elif remote.source_url and trigger == "backfill" and remote.source_url != release.source_url:
                release.source_url = remote.source_url
                changed = True
            if changed:
                updated_versions.append(release.version)
                updated_ids.append(release.id)
        # 新版本入库
        for remote in new_items:
            key = github.canon(remote.version)
            if key in existing:
                continue
            body = remote.raw_body or ""
            release = Release(
                repo_id=repo.id,
                version=remote.version,
                published_at=remote.published_at,
                is_prerelease=bool(remote.is_prerelease),
                source_url=remote.source_url,
                raw_body=body,
                raw_hash=hash_body(body),
                body_source=remote.body_source or "none",
                is_baseline=baseline_flag,
                fetched_at=now,
            )
            db.add(release)
            db.flush()
            existing[key] = release
            all_versions.append(release)
            created.append(release)
        for release in created:
            search.reindex_release(db, release.id)
        for release_id in updated_ids:
            search.reindex_release(db, release_id)
    else:
        meta["deferred_versions"] = []

    # 自动审核联动
    audit_meta: dict[str, Any] = {"enqueued": 0, "reused": 0, "skipped_no_body": [], "skipped_reason": None}
    auto_setting = bool(values.get("llm_auto_audit", True))
    llm_ok = bool(meta["llm_configured"])
    audit_candidates: list[Release] = []
    if trigger == "backfill":
        audit_rows = _repo_release_audits(db, [row.id for row in existing.values()])
        for release in existing.values():
            audit = audit_rows.get(release.id)
            if not (release.raw_body or "").strip():
                continue
            if audit is None or audit.status == "failed":
                audit_candidates.append(release)
    else:
        for release in created:
            if (release.raw_body or "").strip():
                audit_candidates.append(release)
            else:
                audit_meta["skipped_no_body"].append(release.version)
    for release in list(audit_candidates):
        if not (release.raw_body or "").strip():
            audit_meta["skipped_no_body"].append(release.version)
            audit_candidates.remove(release)
    if audit_candidates:
        if trigger != "backfill" and not auto_setting:
            audit_meta["skipped_reason"] = "auto_audit_disabled"
        elif not llm_ok:
            audit_meta["skipped_reason"] = "llm_not_configured"
        elif llm.budget_exhausted(db):
            audit_meta["skipped_reason"] = "budget_exhausted"
        else:
            for release in audit_candidates:
                job, created_job = jobs.enqueue_audit(
                    db, release.id, "backfill" if trigger == "backfill" else "auto"
                )
                if created_job:
                    audit_meta["enqueued"] += 1
                else:
                    audit_meta["reused"] += 1
            db.flush()
    meta["audit"] = audit_meta
    meta["created_versions"] = [row.version for row in created]
    meta["updated_versions"] = updated_versions
    if deferred_versions:
        meta["deferred_versions"] = deferred_versions

    # 仓库状态
    all_versions.sort(key=lambda row: github.ver_key(row.version))
    repo.last_version = all_versions[-1].version if all_versions else None
    repo.last_checked_at = now
    repo.last_success_at = now
    if trigger == "backfill" and repo.next_check_at is not None and repo.next_check_at > now:
        pass
    else:
        repo.next_check_at = compute_next_check(now, interval, jitter)
    repo.updated_at = now

    partial = bool(discovery.partial or deferred_versions)
    error_msg = github.github_error_summary(discovery) if partial else None
    if no_stable:
        status = "unchanged"
        error_msg = None
    elif baseline_mode:
        status = "success" if (created or updated_versions) else ("partial" if partial else "unchanged")
    else:
        if partial:
            status = "partial"
        elif created or updated_versions:
            status = "success"
        else:
            status = "unchanged"
    if no_stable:
        meta["no_stable"] = True
    repo.last_error = error_msg if status in ("partial", "error") else None

    run = Run(
        repo_id=repo.id,
        trigger=trigger,
        started_at=started_at,
        finished_at=now,
        status=status,
        route=discovery.route,
        fetched_count=discovery.fetched_count,
        new_count=len(created),
        deferred_count=len(deferred_versions),
        error=error_msg,
        meta_json=json.dumps(meta, ensure_ascii=False, default=str),
    )
    db.add(run)
    db.flush()
    return run


def record_fetch_failure(
    db: Session,
    runtime: Any,
    job: Job,
    error_message: str,
    *,
    permanent: bool,
) -> Run | None:
    """任务最终失败：写 error run、更新仓库 last_error 与 next_check_at。"""

    payload = jobs.get_job_payload(job)
    repo = db.get(Repo, payload.get("repo_id")) if payload.get("repo_id") is not None else None
    if repo is None:
        return None
    now = utcnow()
    trigger = str(payload.get("trigger") or "schedule")
    values = settings_service.get_effective_values(db)
    interval = effective_interval_minutes(repo, values)
    jitter = int(values.get("repo_check_jitter_percent", 5))
    meta = {"job_id": job.id, "attempts": job.attempts, "permanent": permanent}
    run = Run(
        repo_id=repo.id,
        trigger=trigger,
        started_at=job.created_at or now,
        finished_at=now,
        status="error",
        route=None,
        fetched_count=0,
        new_count=0,
        deferred_count=0,
        error=error_message,
        meta_json=json.dumps(meta, ensure_ascii=False),
    )
    db.add(run)
    repo.last_checked_at = now
    repo.last_error = error_message
    repo.next_check_at = compute_next_check(now, interval, jitter)
    repo.updated_at = now
    db.flush()
    return run


def execute_fetch_job(runtime: Any, job_id: int) -> None:
    """执行已领取的 fetch_repo 任务；异常交由调度器统一处理重试/失败。"""

    with runtime.session() as db:
        job = db.get(Job, job_id)
        if job is None or job.status != "running":
            return
        payload = jobs.get_job_payload(job)
        repo = db.get(Repo, payload.get("repo_id")) if payload.get("repo_id") is not None else None
        if repo is None:
            job.status = "done"
            job.leased_until = None
            job.updated_at = utcnow()
            return
        trigger = str(payload.get("trigger") or "schedule")
        backfill = bool(payload.get("backfill")) or trigger == "backfill"
        started_at = utcnow()
        values = settings_service.get_effective_values(db)
        db.flush()
        # 释放此前写入产生的 SQLite 写锁；token 续期与网络发现期间不得持有写事务。
        db.commit()
        token = github_oauth.ensure_valid_access_token(runtime)
        discovery = github.discover_remote_versions(db, runtime, repo, values, token=token)
        if discovery.auth_failed:
            # Releases/Tags API 带 token 返回 401：匿名 API 已在本轮回退，清理失效授权供后续使用。
            github_oauth.invalidate_access_token(db, runtime)
        process_fetch_result(
            db,
            runtime,
            repo,
            discovery,
            trigger=trigger,
            backfill=backfill,
            started_at=started_at,
            values=values,
        )
        job.status = "done"
        job.leased_until = None
        job.last_error = None
        job.updated_at = utcnow()
        db.flush()
