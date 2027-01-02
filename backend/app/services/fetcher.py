"""抓取任务执行：版本入库、baseline、deferred、backfill、自动审核联动与 run 记录。"""

from __future__ import annotations

import hashlib
import json
import random
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.logging import get_logger
from ..core.timeutil import to_iso, utcnow
from ..db.models import Audit, Job, Release, Repo, Run
from . import about as about_service, github, github_oauth, jobs, llm, search, settings as settings_service

logger = get_logger("fetcher")


class FetchError(Exception):
    """抓取失败（可重试）。"""


class FetchPermanentError(Exception):
    """抓取判定为不可自动重试的错误（如版本回归）。"""


MISSING_BODY_ERROR_PREFIX = "正文为空："
PACKAGES_BACKFILL_LIMIT = 3
# 正文来源优先级：真实发布说明（GitHub API / Atom / CHANGELOG）优先于辅助来源
# （tag/commit 说明、空 tags）。普通抓取只在正文为空、或远端来源优先级更高（例如先前
# 只能拿到 commit 说明，现在 release 已有真实正文）时更新已有正文，避免辅助说明占住正文；
# backfill 仍可刷新任意已有正文。
BODY_SOURCE_PRIORITY: dict[str, int] = {
    "api": 40,
    "atom": 30,
    "changelog": 30,
    "commit": 20,
    "tags": 10,
    "none": 0,
}
# 大部分仓库单次抓取只会新增少量版本；批量空正文仓库（如 Chromium 构建）需要更大的
# 单轮配额，否则旧的失败版本会长期轮不到。匿名 API 每小时仅 60 次，单独收紧。
TAG_BODY_LOOKUP_LIMIT = 50
TAG_BODY_LOOKUP_ANON_LIMIT = 8
ABOUT_REFRESH_HOURS = about_service.ABOUT_REFRESH_HOURS


def enqueue_due_about_refresh(
    db: Session,
    runtime: Any,
    *,
    now: datetime | None = None,
) -> int:
    """把超过 24 小时未刷新 About 的启用仓库入队；返回本轮新入队数量。"""

    values = settings_service.get_effective_values(db)
    if not values.get("scheduler_enabled", True):
        return 0
    current = now or utcnow()
    cutoff = current - timedelta(hours=ABOUT_REFRESH_HOURS)
    repos = (
        db.execute(
            select(Repo)
            .where(Repo.enabled.is_(True))
            # 从未抓取过 About 的仓库由首次版本抓取顺带获取。
            .where(Repo.about_fetched_at.is_not(None))
            .where(Repo.about_fetched_at <= cutoff)
            .order_by(Repo.id.asc())
        )
        .scalars()
        .all()
    )
    if not repos:
        return 0
    # 最近失败的刷新任务 24 小时内不重复入队，避免每个 tick 都重新请求 GitHub。
    recent_failed = (
        db.execute(
            select(Job)
            .where(Job.kind == jobs.JOB_ABOUT_REFRESH)
            .where(Job.status == "failed")
            .where(Job.updated_at > cutoff)
        )
        .scalars()
        .all()
    )
    skip_ids: set[int] = set()
    for row in recent_failed:
        payload = jobs.get_job_payload(row)
        repo_id = payload.get("repo_id")
        if repo_id is not None:
            skip_ids.add(int(repo_id))
    enqueued = 0
    for repo in repos:
        if repo.id in skip_ids:
            continue
        # 仓库正在抓取时由抓取任务顺带刷新 About；这里不重复入队。
        if jobs.get_active_job(db, jobs.JOB_FETCH, jobs.fetch_dedupe_key(repo.id)) is not None:
            continue
        _job, created = jobs.enqueue_about_refresh(db, repo.id, "schedule")
        if created:
            enqueued += 1
    if enqueued:
        db.flush()
    return enqueued


def execute_about_refresh_job(runtime: Any, job_id: int) -> None:
    """执行 repo_about_refresh：抓取 GitHub About、保留旧译文并触发翻译任务。"""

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
        values = settings_service.get_effective_values(db)
        timeout = float(values.get("github_request_timeout_seconds", 20))
        retries = int(values.get("github_request_retries", 2))
        proxy = github.resolve_proxy(values, repo)
        token = github_oauth.ensure_valid_access_token(runtime)
        # 网络请求期间不持有 SQLite 写事务。
        db.commit()
        client = github.build_http_client(
            runtime,
            proxy=proxy,
            timeout=timeout,
            interval=github.request_interval(values),
        )
        try:
            fetched = github.fetch_repo_about(
                client,
                repo.owner,
                repo.repo,
                token=token,
                api_base=runtime.config.github_api_base,
                retries=retries,
            )
        finally:
            client.close()
        now = utcnow()
        if fetched is None:
            raise FetchError("GitHub About 返回为空")
        previous = about_service.parse_about(repo.about_json)
        merged = about_service.merge_fetched(previous, fetched)
        repo.about_json = about_service.dump_about(merged)
        repo.about_fetched_at = now
        repo.updated_at = now
        if (
            about_service.needs_translation(merged)
            and about_service.translation_due(merged, now)
            and settings_service.llm_configured(db)
            and not llm.budget_exhausted(db)
        ):
            jobs.enqueue_about(db, repo.id, "auto")
        db.flush()
        job.status = "done"
        job.leased_until = None
        job.last_error = None
        job.updated_at = now
        db.flush()


def reset_refetch_attempts(db: Session, repo_id: int, *, release_id: int | None = None) -> int:
    """人工彻底重新获取时重置自动重试计数，返回被重置的版本数。"""

    stmt = select(Release).where(Release.repo_id == repo_id)
    if release_id is not None:
        stmt = stmt.where(Release.id == release_id)
    rows = db.execute(stmt).scalars().all()
    changed = 0
    for row in rows:
        if int(row.refetch_attempts or 0) or row.refetch_attempted_at is not None:
            row.refetch_attempts = 0
            row.refetch_attempted_at = None
            changed += 1
    if changed:
        db.flush()
    return changed


def _mark_missing_body_manual(
    db: Session, runtime: Any, release: Release, *, max_attempts: int
) -> bool:
    """自动重新获取耗尽后，将仍无正文的版本转入失败待审队列供人工处理。"""

    if (
        jobs.get_active_job(db, jobs.JOB_AUDIT, jobs.audit_dedupe_key(release.id))
        is not None
    ):
        return False
    audit = (
        db.execute(select(Audit).where(Audit.release_id == release.id)).scalars().first()
    )
    if audit is not None and audit.status in ("approved", "rejected"):
        return False
    if audit is not None and audit.status == "failed" and (
        audit.error or ""
    ).startswith(MISSING_BODY_ERROR_PREFIX):
        return False
    if max_attempts > 0:
        error = f"正文为空：自动重新获取 {max_attempts} 次后仍无正文，请人工处理"
    else:
        error = "正文为空：自动重新获取未启用，请人工处理"
    llm.mark_audit_failed(db, runtime, release.id, error)
    return True


def enqueue_refetch_missing_versions(
    db: Session, runtime: Any, *, now: datetime | None = None
) -> int:
    """扫描正文缺失的版本，按配置次数自动入队回填；耗尽后转人工审核。

    返回本轮新入队的仓库数量。人工“彻底重新获取”会重置计数并立即入队，无需等待本扫描。
    """

    values = settings_service.get_effective_values(db)
    max_attempts = int(values.get("version_refetch_max_attempts", 2) or 0)
    if max_attempts <= 0:
        return 0
    current = now or utcnow()
    empty_rows = (
        db.execute(
            select(Release)
            .join(Repo, Repo.id == Release.repo_id)
            .where(
                Repo.enabled.is_(True),
                or_(
                    Release.raw_body.is_(None),
                    func.length(func.trim(Release.raw_body, " \t\r\n")) == 0,
                ),
            )
            .order_by(Release.repo_id.asc(), Release.id.asc())
        )
        .scalars()
        .all()
    )
    by_repo: dict[int, list[Release]] = {}
    for release in empty_rows:
        by_repo.setdefault(release.repo_id, []).append(release)
    scheduled = 0
    manual = 0
    for repo_id, releases in by_repo.items():
        repo = db.get(Repo, repo_id)
        if repo is None:
            continue
        if (
            jobs.get_active_job(db, jobs.JOB_FETCH, jobs.fetch_dedupe_key(repo_id))
            is not None
        ):
            continue
        due: list[Release] = []
        exhausted: list[Release] = []
        for release in releases:
            attempts = int(release.refetch_attempts or 0)
            if attempts >= max_attempts:
                exhausted.append(release)
                continue
            if attempts == 0 or release.refetch_attempted_at is None:
                due.append(release)
                continue
            delay = min(60 * (2 ** min(attempts - 1, 5)), 1800)
            if current >= release.refetch_attempted_at + timedelta(seconds=delay):
                due.append(release)
        if due:
            job, created = jobs.enqueue_fetch(
                db, repo_id, "backfill", backfill=True, priority=5
            )
            if created:
                for release in due:
                    release.refetch_attempts = int(release.refetch_attempts or 0) + 1
                    release.refetch_attempted_at = current
                db.flush()
                scheduled += 1
                logger.info(
                    "仓库 %s/%s 有 %s 个正文缺失版本，自动重新获取入队（任务 #%s，第 %s 轮，上限 %s）",
                    repo.owner,
                    repo.repo,
                    len(due),
                    job.id,
                    min(int(r.refetch_attempts or 0) for r in due),
                    max_attempts,
                )
            # 刚入队的回填可能补全正文，本轮不把同仓库的耗尽版本提前标为人工。
            continue
        for release in exhausted:
            if _mark_missing_body_manual(db, runtime, release, max_attempts=max_attempts):
                manual += 1
    if manual:
        logger.info(
            "正文缺失自动重新获取耗尽，转入人工审核的版本数：%s", manual
        )
    return scheduled


def effective_interval_minutes(repo: Repo, values: dict[str, Any]) -> int:
    if repo.interval_minutes is not None:
        return int(repo.interval_minutes)
    return int(values.get("repo_check_interval_minutes", 60))


def effective_baseline_entries(repo: Repo, values: dict[str, Any]) -> int:
    if repo.baseline_entries is not None:
        return int(repo.baseline_entries)
    return int(values.get("baseline_entries", 10))


def _recency_key(item: Any) -> tuple[int, datetime, Any]:
    """最近版本排序键：有发布时间的优先，再按时间与语义版本比较。"""

    published = getattr(item, "published_at", None)
    return (
        1 if published is not None else 0,
        published or datetime.min,
        github.ver_key(str(getattr(item, "version", "") or "")),
    )


def latest_version_name(releases: list[Release]) -> str | None:
    """按发布时间优先、语义版本兜底的规则返回最近版本的版本号。"""

    if not releases:
        return None
    return max(releases, key=_recency_key).version


def _pick_baseline(pool: list[Any], limit: int) -> list[Any]:
    """baseline 优先取最近发布的版本，避免旧版本号规则重置后选中远古 tag。"""

    if limit <= 0:
        return []
    dated = [item for item in pool if getattr(item, "published_at", None) is not None]
    undated = [item for item in pool if getattr(item, "published_at", None) is None]
    dated.sort(key=lambda item: (item.published_at, github.ver_key(item.version)))
    if len(dated) >= limit:
        return dated[-limit:]
    undated.sort(key=lambda item: github.ver_key(item.version))
    return dated + undated[-(limit - len(dated)) :]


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


def _assets_json(assets: list[dict[str, Any]] | None) -> str | None:
    if not assets:
        return None
    return json.dumps(assets, ensure_ascii=False, sort_keys=True)


def body_source_priority(source: str | None) -> int:
    """正文来源优先级：数值越大越接近真实发布说明。"""

    return BODY_SOURCE_PRIORITY.get((source or "none").strip().lower(), 0)


def should_refresh_body(
    *,
    trigger: str,
    existing_body: str,
    existing_source: str | None,
    remote_source: str | None,
) -> bool:
    """是否用远端正文覆盖已有正文：先处理真实正文，没有正文才保留辅助信息。"""

    if trigger == "backfill":
        return True
    if not existing_body.strip():
        return True
    # 普通抓取只在远端来源更接近真实正文时升级（如 commit 说明 → release 正文、空 tags → API）。
    return body_source_priority(remote_source) > body_source_priority(existing_source)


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
    about_meta: dict[str, Any] = {"fetched": False, "enqueued": False, "reused": False, "skipped_reason": None}
    if discovery.about:
        previous_about = about_service.parse_about(repo.about_json)
        merged_about = about_service.merge_fetched(previous_about, discovery.about)
        repo.about_json = about_service.dump_about(merged_about)
        repo.about_fetched_at = now
        about_meta["fetched"] = True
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
    body_changed: list[Release] = []
    packages_needed: list[Release] = []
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
            picked = _pick_baseline(pool, limit)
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
                candidates = sorted(pool, key=_recency_key)
            else:
                latest = max(pool, key=lambda item: github.ver_key(item.version))
                known_max_published = max(
                    (row.published_at for row in known_rows if row.published_at is not None),
                    default=None,
                )

                candidate_map: dict[str, github.RemoteVersion] = {}
                newer_date_candidate = False
                for item in pool:
                    key = github.canon(item.version)
                    if key in existing:
                        continue
                    if known_max_published is None:
                        include = github.ver_key(item.version) > github.ver_key(known_max.version)
                    elif item.published_at is None:
                        # 已有带发布时间的版本时，无日期的旧 tag 不参与增量发现。
                        include = False
                    elif item.published_at > known_max_published:
                        include = True
                        newer_date_candidate = True
                    else:
                        include = bool(
                            item.published_at == known_max_published
                            and github.ver_key(item.version) > github.ver_key(known_max.version)
                        )
                    if include:
                        candidate_map[key] = item
                if (
                    github.ver_key(latest.version) < github.ver_key(known_max.version)
                    and not newer_date_candidate
                ):
                    raise FetchPermanentError(
                        f"版本回归：最新版本 {latest.version} 小于已记录版本 {known_max.version}"
                        "（可能回滚或版本号规则变化），请人工确认"
                    )
                candidates = sorted(candidate_map.values(), key=_recency_key)
            new_items = candidates[:max_new]
            deferred = candidates[max_new:]
            deferred_versions = [item.version for item in deferred]
        meta["deferred_versions"] = deferred_versions
        # 已存在版本的正文/时间/URL 补全（普通抓取按来源优先级升级，backfill 可刷新）
        for remote in pool:
            key = github.canon(remote.version)
            release = existing.get(key)
            if release is None:
                continue
            changed = False
            remote_body = remote.raw_body or ""
            existing_body = release.raw_body or ""
            if remote_body.strip() and remote_body != existing_body:
                if should_refresh_body(
                    trigger=trigger,
                    existing_body=existing_body,
                    existing_source=release.body_source,
                    remote_source=remote.body_source,
                ):
                    release.raw_body = remote_body
                    release.raw_hash = hash_body(remote_body)
                    release.body_source = remote.body_source
                    release.refetch_attempts = 0
                    release.refetch_attempted_at = None
                    body_changed.append(release)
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
            remote_assets_json = _assets_json(remote.assets)
            if remote_assets_json:
                release_assets_json = release.assets_json
                if remote_assets_json != release_assets_json:
                    release.assets_json = remote_assets_json
                    release.packages_json = None
                    packages_needed.append(release)
                    changed = True
                elif release.packages_json is None:
                    packages_needed.append(release)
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
                assets_json=_assets_json(remote.assets),
                is_baseline=baseline_flag,
                fetched_at=now,
            )
            db.add(release)
            db.flush()
            existing[key] = release
            all_versions.append(release)
            created.append(release)
            if remote.assets:
                packages_needed.append(release)
        for release in created:
            search.reindex_release(db, release.id)
        for release_id in updated_ids:
            search.reindex_release(db, release_id)
    else:
        meta["deferred_versions"] = []

    # 已有版本原文发生变化时，旧审核结果立即失效并重新排队，避免“原文已更新但审核仍是旧结论”。
    body_changed_ids = {release.id for release in body_changed}
    invalidated_versions: list[str] = []
    if body_changed:
        changed_audits = _repo_release_audits(db, [release.id for release in body_changed])
        for release in body_changed:
            audit = changed_audits.get(release.id)
            if audit is None:
                continue
            has_old_content = bool(
                audit.draft_json
                or audit.draft_md
                or audit.final_md
                or audit.confidence is not None
                or audit.reviewed_at is not None
            )
            if audit.status not in ("approved", "rejected", "draft"):
                continue
            if audit.status == "draft" and not has_old_content:
                continue
            audit.status = "draft"
            audit.draft_json = None
            audit.draft_md = None
            audit.final_md = None
            audit.confidence = None
            audit.high_risk = False
            audit.risk_flags_json = json.dumps(
                {"breaking": False, "security": False, "major": False},
                ensure_ascii=False,
            )
            audit.error = None
            audit.review_note = "原文已更新，旧审核已失效，待重新审核"
            audit.reviewed_at = None
            audit.auto_retry_round = 0
            audit.updated_at = now
            invalidated_versions.append(release.version)
            search.reindex_release(db, release.id)
        if invalidated_versions:
            db.flush()
        meta["body_changed_versions"] = [release.version for release in body_changed]
        meta["invalidated_audits"] = invalidated_versions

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
            has_blank_draft = (
                audit is not None
                and audit.status == "draft"
                and not (audit.draft_json or audit.draft_md or audit.final_md)
            )
            if (
                audit is None
                or audit.status == "failed"
                or release.id in body_changed_ids
                or has_blank_draft
            ):
                audit_candidates.append(release)
    else:
        for release in created:
            if (release.raw_body or "").strip():
                audit_candidates.append(release)
            else:
                audit_meta["skipped_no_body"].append(release.version)
        for release in body_changed:
            if (release.raw_body or "").strip():
                audit_candidates.append(release)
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
    packages_meta: dict[str, Any] = {"enqueued": 0, "reused": 0, "skipped_reason": None}
    unique_packages: list[Release] = []
    seen_package_ids: set[int] = set()
    for release in packages_needed:
        if release.id in seen_package_ids:
            continue
        if not (release.assets_json or "").strip():
            continue
        seen_package_ids.add(release.id)
        unique_packages.append(release)
    created_ids = {release.id for release in created}
    existing_packages = [release for release in unique_packages if release.id not in created_ids]
    existing_packages.sort(key=_recency_key, reverse=True)
    unique_packages = [release for release in unique_packages if release.id in created_ids] + existing_packages[
        :PACKAGES_BACKFILL_LIMIT
    ]
    packages_meta["backfill_limit"] = PACKAGES_BACKFILL_LIMIT
    if unique_packages:
        if not llm_ok:
            packages_meta["skipped_reason"] = "llm_not_configured"
        elif llm.budget_exhausted(db):
            packages_meta["skipped_reason"] = "budget_exhausted"
        else:
            for release in unique_packages:
                job, created_job = jobs.enqueue_packages(
                    db, release.id, "backfill" if trigger == "backfill" else "auto"
                )
                if created_job:
                    packages_meta["enqueued"] += 1
                else:
                    packages_meta["reused"] += 1
            db.flush()
    meta["packages"] = packages_meta
    about_data = about_service.parse_about(repo.about_json)
    if about_service.needs_translation(about_data) and about_service.translation_due(about_data, now):
        if not llm_ok:
            about_meta["skipped_reason"] = "llm_not_configured"
        elif llm.budget_exhausted(db):
            about_meta["skipped_reason"] = "budget_exhausted"
        else:
            job, created_job = jobs.enqueue_about(
                db, repo.id, "backfill" if trigger == "backfill" else "auto"
            )
            if created_job:
                about_meta["enqueued"] = True
            else:
                about_meta["reused"] = True
            db.flush()
    meta["about"] = about_meta
    meta["created_versions"] = [row.version for row in created]
    meta["updated_versions"] = updated_versions
    if deferred_versions:
        meta["deferred_versions"] = deferred_versions

    # 仓库状态
    repo.last_version = max(all_versions, key=_recency_key).version if all_versions else None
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


def resolve_missing_tag_bodies(
    db: Session,
    runtime: Any,
    repo: Repo,
    discovery: github.FetchDiscovery,
    values: dict[str, Any],
    *,
    backfill: bool,
    token: str | None = None,
    limit: int = TAG_BODY_LOOKUP_LIMIT,
) -> int:
    """为 release 正文为空的版本补充 tag/commit 说明（GitHub 页面实际展示的文字）。

    只在版本没有任何真实正文时才补充（辅助信息）；远端已有 release 正文（API/Atom/CHANGELOG）
    的版本不会触发，避免辅助说明占住真实正文。只处理：此前因“正文为空”审核失败且已耗尽
    自动重试的版本、本轮新发现的空正文版本、backfill 任务中的空正文版本。失败版本优先，避免
    持续新增的空正文版本把配额占满，导致旧失败记录永远轮不到。每轮最多处理 ``limit`` 条；
    匿名 API 进一步收紧。网络请求前释放写事务，与 ``fetch_commit_context`` 保持一致。
    """

    empty_versions = [
        remote for remote in discovery.versions if not (remote.raw_body or "").strip()
    ]
    if not empty_versions:
        return 0
    rows = db.execute(
        select(
            Release.version,
            Release.raw_body,
            Release.refetch_attempted_at,
            Audit.status,
            Audit.error,
        )
        .outerjoin(Audit, Audit.release_id == Release.id)
        .where(Release.repo_id == repo.id)
    ).all()
    existing: dict[str, tuple[str, str | None, str, datetime | None]] = {}
    for version, raw_body, refetch_attempted_at, audit_status, audit_error in rows:
        existing[github.canon(version)] = (
            raw_body or "",
            audit_status,
            audit_error or "",
            refetch_attempted_at,
        )
    new_candidates: list[github.RemoteVersion] = []
    failed_candidates: list[tuple[datetime, github.RemoteVersion]] = []
    backfill_candidates: list[github.RemoteVersion] = []
    for remote in empty_versions:
        row = existing.get(github.canon(remote.version))
        if row is None:
            new_candidates.append(remote)
            continue
        body, audit_status, audit_error, attempted_at = row
        if body.strip():
            continue
        missing_body_failed = (
            audit_status == "failed" and audit_error.startswith(MISSING_BODY_ERROR_PREFIX)
        )
        if missing_body_failed:
            failed_candidates.append((attempted_at or datetime.min, remote))
        elif backfill:
            backfill_candidates.append(remote)
    if not new_candidates and not failed_candidates and not backfill_candidates:
        return 0
    # 旧失败版本按上次尝试时间从早到晚轮转，保证多轮之后每个失败记录都能被处理。
    failed_candidates.sort(
        key=lambda item: (item[0], github.ver_key(item[1].version)),
    )
    failed = [item for _, item in failed_candidates]
    new_candidates.sort(key=_recency_key, reverse=True)
    backfill_candidates.sort(key=lambda item: github.ver_key(item.version), reverse=True)
    effective_limit = max(0, int(limit))
    if token is None:
        effective_limit = min(effective_limit, TAG_BODY_LOOKUP_ANON_LIMIT)
    todo = (failed + new_candidates + backfill_candidates)[:effective_limit]
    if not todo:
        return 0
    owner, repo_name = repo.owner, repo.repo
    # 网络阶段不得持有 SQLite 写事务。
    db.commit()
    proxy = github.resolve_proxy(values, repo)
    timeout = float(values.get("github_request_timeout_seconds", 20))
    retries = int(values.get("github_request_retries", 2))
    api_base = runtime.config.github_api_base.rstrip("/")
    client = github.build_http_client(
        runtime, proxy=proxy, timeout=timeout, interval=github.request_interval(values)
    )
    resolved = 0
    try:
        for remote in todo:
            tag = github.tag_name_from_source(remote.source_url, remote.version)
            try:
                message = github.fetch_tag_commit_message(
                    client,
                    owner,
                    repo_name,
                    tag,
                    token=token,
                    api_base=api_base,
                    retries=retries,
                )
            except github.UpstreamError as exc:
                logger.warning(
                    "版本 %s 的 tag/commit 说明获取失败：%s",
                    remote.version,
                    str(exc)[:200],
                )
                continue
            if message:
                remote.raw_body = message
                remote.body_source = "commit"
                resolved += 1
    finally:
        client.close()
    if resolved:
        logger.info("仓库 %s/%s 本轮补充 %d 条 tag/commit 说明", owner, repo_name, resolved)
    return resolved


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
        about_refresh_active = (
            jobs.get_active_job(
                db, jobs.JOB_ABOUT_REFRESH, jobs.about_refresh_dedupe_key(repo.id)
            )
            is not None
        )
        refresh_about = backfill or (
            about_service.refresh_due(repo.about_fetched_at, utcnow())
            and not about_refresh_active
        )
        discovery = github.discover_remote_versions(
            db,
            runtime,
            repo,
            values,
            token=token,
            refresh_about=refresh_about,
        )
        if discovery.auth_failed:
            # Releases/Tags API 带 token 返回 401：匿名 API 已在本轮回退，清理失效授权供后续使用。
            github_oauth.invalidate_access_token(db, runtime)
        resolve_missing_tag_bodies(
            db,
            runtime,
            repo,
            discovery,
            values,
            backfill=backfill,
            token=token,
        )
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
