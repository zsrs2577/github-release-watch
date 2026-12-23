"""DB jobs 调度器：后台线程 + ThreadPoolExecutor，支持租约回收、并发上限与重试退避。"""

from __future__ import annotations

import concurrent.futures
import threading
import time
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.logging import get_logger
from ..core.timeutil import to_iso, utcnow
from ..db.models import Job, Repo
from . import (
    about as about_service,
    fetcher,
    github,
    jobs,
    llm,
    quiet_hours,
    review,
    settings as settings_service,
)

logger = get_logger("scheduler")

PERMANENT_ERRORS = (
    fetcher.FetchPermanentError,
    llm.LLMNotConfigured,
    llm.LLMConfigError,
    llm.LLMBudgetExhausted,
)
RETRYABLE_ERRORS = (
    llm.LLMUpstreamError,
    llm.AuditValidationError,
    github.UpstreamError,
    fetcher.FetchError,
)


def _error_text(exc: BaseException, limit: int = 500) -> str:
    return github.sanitize_message(str(exc) or exc.__class__.__name__, limit=limit)


LLM_JOB_KINDS = (
    jobs.JOB_AUDIT,
    jobs.JOB_PACKAGES,
    jobs.JOB_ABOUT,
    jobs.JOB_ABOUT_REFRESH,
)


class Scheduler:
    """单进程调度器；``tick()`` 可被测试直接调用。"""

    def __init__(self, runtime: Any, *, start_thread: bool = True) -> None:
        self.runtime = runtime
        runtime.scheduler = self
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._tick_lock = threading.Lock()
        self._futures: set[concurrent.futures.Future[Any]] = set()
        self._futures_lock = threading.Lock()
        self._fetch_pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=8, thread_name_prefix="grw-fetch"
        )
        self._llm_pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=8, thread_name_prefix="grw-llm"
        )
        self._closed = False
        self.last_tick_at: Any = None
        self.last_error: str | None = None
        # 单进程部署：启动时不可能有其他进程正在执行任务，running 只能是上次进程遗留。
        self.recover_interrupted_jobs()
        if start_thread:
            self.start()

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    @property
    def running(self) -> bool:
        thread = self._thread
        return bool(thread is not None and thread.is_alive())

    def start(self) -> None:
        if self._closed or self.running:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="grw-scheduler", daemon=True)
        self._thread.start()

    def wake(self) -> None:
        self._wake_event.set()

    def stop(self, timeout: float = 10.0) -> None:
        """停止领取新任务；仍在运行的任务会被放回队列，等待下次启动继续。"""

        if self._closed:
            return
        self._closed = True
        self._stop_event.set()
        self._wake_event.set()
        deadline = time.monotonic() + max(0.0, timeout)
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=max(0.0, deadline - time.monotonic()))
        self._wait_futures(max(0.0, deadline - time.monotonic()))
        try:
            requeued = self.requeue_running_jobs(
                "服务停止：任务被中断，已重新排队（不计入失败重试）",
                decrement_attempts=True,
            )
        except Exception:  # pragma: no cover - 关机路径不得抛出
            logger.exception("停止时重新排队运行中任务失败")
        else:
            if requeued:
                logger.warning("服务停止：%s 个运行中任务已重新排队", requeued)
        self._fetch_pool.shutdown(wait=False, cancel_futures=True)
        self._llm_pool.shutdown(wait=False, cancel_futures=True)
        self._thread = None

    def requeue_running_jobs(self, reason: str, *, decrement_attempts: bool = False) -> int:
        """把仍标记为 running 的任务放回队列；返回处理数量。

        ``decrement_attempts`` 用于计划内关闭：中断并非任务失败，回退本次尝试计数。
        崩溃/强杀场景走启动回收，保留尝试次数，避免异常任务无限重试。
        """

        with self.runtime.session() as db:
            rows = (
                db.execute(select(Job).where(Job.status == "running").order_by(Job.id.asc()))
                .scalars()
                .all()
            )
            if not rows:
                return 0
            now = utcnow()
            for job in rows:
                job.status = "queued"
                job.leased_until = None
                job.available_at = now
                if decrement_attempts:
                    job.attempts = max(0, int(job.attempts or 0) - 1)
                job.last_error = reason
                job.updated_at = now
            db.flush()
        return len(rows)

    def recover_interrupted_jobs(self) -> int:
        """启动时立即回收上次进程遗留的 running 任务，无需等待租约过期。"""

        try:
            recovered = self.requeue_running_jobs(
                "服务重启：上次未完成的任务已重新排队"
            )
        except Exception:  # pragma: no cover - 启动不得因回收失败中断
            logger.exception("启动时回收中断任务失败")
            return 0
        if recovered:
            logger.warning("服务启动：回收 %s 个上次中断的运行中任务", recovered)
        return recovered

    def _poll_seconds(self) -> float:
        try:
            with self.runtime.session() as db:
                value = int(settings_service.get_setting(db, "scheduler_poll_seconds"))
            return float(max(2, min(60, value)))
        except Exception:  # pragma: no cover
            return 5.0

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.tick()
            except Exception as exc:  # noqa: BLE001 - 调度线程不得退出
                self.last_error = _error_text(exc)
                logger.exception("调度循环异常：%s", self.last_error)
            poll = self._poll_seconds()
            self._wake_event.wait(poll)
            self._wake_event.clear()

    # ------------------------------------------------------------------
    # tick
    # ------------------------------------------------------------------
    def _tick_once(self) -> int:
        if self._closed:
            return 0
        with self._tick_lock:
            claimed: list[tuple[str, int]] = []
            try:
                with self.runtime.session() as db:
                    now = utcnow()
                    values = settings_service.get_effective_values(db)
                    self._reclaim_expired(db, values, now)
                    if values.get("scheduler_enabled", True):
                        self._enqueue_due_repos(db, now)
                        try:
                            retried = review.enqueue_auto_retry_audits(db, now=now)
                        except Exception:  # noqa: BLE001 - 自动重试失败不得阻塞调度
                            logger.exception("失败审核自动重新入队异常")
                        else:
                            if retried:
                                logger.info("自动重新入队 %s 条失败审核", retried)
                        try:
                            refetching = fetcher.enqueue_refetch_missing_versions(
                                db, self.runtime, now=now
                            )
                        except Exception:  # noqa: BLE001 - 自动补全失败不得阻塞调度
                            logger.exception("正文缺失自动重新获取异常")
                        else:
                            if refetching:
                                logger.info(
                                    "自动重新获取 %s 个仓库的缺失正文", refetching
                                )
                        try:
                            about_refreshing = fetcher.enqueue_due_about_refresh(
                                db, self.runtime, now=now
                            )
                        except Exception:  # noqa: BLE001 - 简介刷新失败不得阻塞调度
                            logger.exception("仓库 About 每日刷新入队异常")
                        else:
                            if about_refreshing:
                                logger.info("仓库 About 每日刷新入队 %s 个", about_refreshing)
                    claimed = self._claim_jobs(db, values, now)
                self.last_tick_at = utcnow()
                self.last_error = None
            except Exception as exc:
                self.last_error = _error_text(exc)
                logger.exception("调度 tick 失败：%s", self.last_error)
                raise
            for kind, job_id in claimed:
                self._submit(kind, job_id)
            submitted = len(claimed)
        return submitted

    def tick(self, *, wait: bool = False, timeout: float = 60.0) -> int:
        """一次调度：回收租约 → 到点入队 → 按并发领取并提交执行。返回提交任务数。

        ``wait=True`` 时等待本轮任务完成并继续领取后续入队的任务（例如抓取完成后
        产生的审核任务），便于测试与手动触发时同步完成。
        """

        if not wait:
            return self._tick_once()
        total = 0
        for _ in range(20):
            submitted = self._tick_once()
            total += submitted
            if submitted == 0:
                break
            self._wait_futures(timeout)
        return total

    def _enqueue_due_repos(self, db: Session, now: Any) -> None:
        repos = (
            db.execute(
                select(Repo)
                .where(Repo.enabled.is_(True))
                .where((Repo.next_check_at.is_(None)) | (Repo.next_check_at <= now))
                .order_by(Repo.id.asc())
            )
            .scalars()
            .all()
        )
        for repo in repos:
            jobs.enqueue_fetch(db, repo.id, "schedule")
        if repos:
            db.flush()

    def _reclaim_expired(self, db: Session, values: dict[str, Any], now: Any) -> None:
        max_attempts = int(values.get("job_max_attempts", 3))
        expired = (
            db.execute(
                select(Job)
                .where(Job.status == "running")
                .where(Job.leased_until.is_not(None))
                .where(Job.leased_until < now)
                .order_by(Job.id.asc())
            )
            .scalars()
            .all()
        )
        for job in expired:
            error = "任务租约过期，执行进程可能已中断"
            job.last_error = error
            job.leased_until = None
            job.updated_at = now
            if int(job.attempts or 0) >= max_attempts:
                job.status = "failed"
                self._finalize_failure(db, job, error, permanent=True)
            else:
                job.status = "queued"
                job.available_at = now
            logger.warning("回收过期租约任务 #%s（%s）", job.id, job.kind)
        if expired:
            db.flush()

    @staticmethod
    def _llm_quiet_block(values: dict[str, Any], now: Any) -> tuple[bool, Any]:
        """当前是否处于「禁止审核时段」；返回 (是否阻断, 时段结束 UTC 时间)。"""

        if not bool(values.get("llm_quiet_hours_enabled")):
            return False, None
        hours = values.get("llm_quiet_hours") or quiet_hours.default_value()
        tz_name = str(values.get("timezone") or "Asia/Shanghai")
        return quiet_hours.is_blocked_now(hours, tz_name=tz_name, now=now)

    def _claim_jobs(self, db: Session, values: dict[str, Any], now: Any) -> list[tuple[str, int]]:
        quiet_blocked, quiet_until = self._llm_quiet_block(values, now)
        if quiet_blocked:
            logger.info(
                "当前处于禁止审核时段（至 %s UTC），暂停领取 LLM 任务",
                to_iso(quiet_until),
            )
        fetch_limit = int(values.get("fetch_concurrency", 2))
        llm_limit = int(values.get("llm_concurrency", 3))
        lease_seconds = int(values.get("job_lease_seconds", 600))
        claimed: list[tuple[str, int]] = []
        for kind, limit in (
            (jobs.JOB_FETCH, fetch_limit),
            (jobs.JOB_ABOUT_REFRESH, fetch_limit),
            (jobs.JOB_AUDIT, llm_limit),
            (jobs.JOB_PACKAGES, llm_limit),
            (jobs.JOB_ABOUT, llm_limit),
        ):
            if quiet_blocked and kind in LLM_JOB_KINDS:
                # 禁止审核时段：LLM 任务保持 queued，窗口结束后再领取；
                # 抓取等不消耗 LLM 的任务不受影响。
                continue
            running = jobs.count_jobs(db, kind=kind, status="running")
            available = max(0, limit - running)
            if available <= 0:
                continue
            candidates = (
                db.execute(
                    select(Job)
                    .where(Job.kind == kind, Job.status == "queued", Job.available_at <= now)
                    .order_by(Job.priority.desc(), Job.id.asc())
                    .limit(available)
                )
                .scalars()
                .all()
            )
            for job in candidates:
                job.status = "running"
                job.attempts = int(job.attempts or 0) + 1
                job.leased_until = now + timedelta(seconds=lease_seconds)
                job.updated_at = now
                claimed.append((kind, job.id))
            if candidates:
                db.flush()
        return claimed

    # ------------------------------------------------------------------
    # 执行与失败处理
    # ------------------------------------------------------------------
    def _submit(self, kind: str, job_id: int) -> None:
        pool = self._fetch_pool if kind in (jobs.JOB_FETCH, jobs.JOB_ABOUT_REFRESH) else self._llm_pool
        try:
            future = pool.submit(_run_claimed_job, self.runtime, job_id)
        except RuntimeError:  # 调度器关闭后不再提交
            return
        with self._futures_lock:
            self._futures.add(future)
        future.add_done_callback(self._forget_future)

    def _forget_future(self, future: concurrent.futures.Future[Any]) -> None:
        with self._futures_lock:
            self._futures.discard(future)

    def _wait_futures(self, timeout: float) -> None:
        with self._futures_lock:
            futures = list(self._futures)
        if futures:
            concurrent.futures.wait(futures, timeout=timeout)

    def _finalize_failure(self, db: Session, job: Job, error: str, *, permanent: bool) -> None:
        if job.kind == jobs.JOB_FETCH:
            fetcher.record_fetch_failure(db, self.runtime, job, error, permanent=permanent)
        elif job.kind == jobs.JOB_ABOUT_REFRESH:
            # 简介刷新失败不写 run、不影响仓库状态；24 小时内不重复入队（见 enqueue_due_about_refresh）。
            job.updated_at = utcnow()
        elif job.kind == jobs.JOB_AUDIT:
            payload = jobs.get_job_payload(job)
            release_id = payload.get("release_id")
            if release_id is not None:
                llm.mark_audit_failed(db, self.runtime, int(release_id), error)
        elif job.kind == jobs.JOB_ABOUT:
            payload = jobs.get_job_payload(job)
            repo_id = payload.get("repo_id")
            repo = db.get(Repo, repo_id) if repo_id is not None else None
            if repo is not None:
                data = about_service.parse_about(repo.about_json)
                if data is not None:
                    # 翻译最终失败后按天重试，避免每次抓取都重复调用 LLM。
                    repo.about_json = about_service.dump_about(
                        about_service.mark_translation_attempted(data, utcnow())
                    )
                    db.flush()

    # ------------------------------------------------------------------
    # 状态
    # ------------------------------------------------------------------
    def failure_state(self, job_id: int, error_message: str, *, permanent: bool) -> None:
        """由工作线程调用：按重试策略更新任务状态，耗尽/永久失败时写业务失败结果。"""

        runtime = self.runtime
        with runtime.session() as db:
            job = db.get(Job, job_id)
            if job is None or job.status != "running":
                return
            now = utcnow()
            error = github.sanitize_message(error_message, limit=500)
            job.last_error = error
            job.leased_until = None
            job.updated_at = now
            max_attempts = int(settings_service.get_setting(db, "job_max_attempts"))
            if permanent or int(job.attempts or 0) >= max_attempts:
                job.status = "failed"
                self._finalize_failure(db, job, error, permanent=permanent)
                logger.warning("任务 #%s（%s）最终失败：%s", job.id, job.kind, error)
            else:
                backoff = min(30 * (2 ** max(0, int(job.attempts or 1) - 1)), 300)
                job.status = "queued"
                job.available_at = now + timedelta(seconds=backoff)
                logger.warning(
                    "任务 #%s（%s）失败（第 %s 次尝试），%ss 后重试：%s",
                    job.id,
                    job.kind,
                    job.attempts,
                    backoff,
                    error,
                )
            db.flush()

    def status(self, db: Session) -> dict[str, Any]:
        """供 /api/status 使用的调度器快照。"""

        now = utcnow()
        values = settings_service.get_effective_values(db)
        active_fetch = jobs.count_jobs(db, kind=jobs.JOB_FETCH, status="running")
        active_llm = jobs.count_jobs(db, kind=jobs.JOB_AUDIT, status="running") + jobs.count_jobs(
            db, kind=jobs.JOB_PACKAGES, status="running"
        ) + jobs.count_jobs(db, kind=jobs.JOB_ABOUT, status="running")
        return {
            "enabled": bool(values.get("scheduler_enabled", True)),
            "running": self.running,
            "last_tick_at": to_iso(self.last_tick_at),
            "poll_seconds": int(values.get("scheduler_poll_seconds", 5)),
            "active_fetch": active_fetch,
            "active_llm": active_llm,
            "queue": {
                "queued": jobs.count_jobs(db, status="queued"),
                "running": jobs.count_jobs(db, status="running"),
                "queued_fetch": jobs.count_jobs(db, kind=jobs.JOB_FETCH, status="queued"),
                "queued_llm": jobs.count_jobs(db, kind=jobs.JOB_AUDIT, status="queued")
                + jobs.count_jobs(db, kind=jobs.JOB_PACKAGES, status="queued")
                + jobs.count_jobs(db, kind=jobs.JOB_ABOUT, status="queued"),
                "failed_last_24h": jobs.count_failed_since(db, now - timedelta(hours=24)),
            },
            "llm_quiet_hours": quiet_hours.status_payload(values, now=now),
            "last_error": self.last_error,
        }


def _run_claimed_job(runtime: Any, job_id: int) -> None:
    """在 executor 线程中执行单个任务；异常转换为永久/可重试失败。"""

    scheduler = getattr(runtime, "scheduler", None)
    handler = scheduler
    try:
        with runtime.session() as db:
            job = db.get(Job, job_id)
            kind = job.kind if job is not None else None
        if kind == jobs.JOB_FETCH:
            fetcher.execute_fetch_job(runtime, job_id)
        elif kind == jobs.JOB_ABOUT_REFRESH:
            fetcher.execute_about_refresh_job(runtime, job_id)
        elif kind == jobs.JOB_AUDIT:
            llm.execute_audit_job(runtime, job_id)
        elif kind == jobs.JOB_PACKAGES:
            llm.execute_packages_job(runtime, job_id)
        elif kind == jobs.JOB_ABOUT:
            llm.execute_about_job(runtime, job_id)
        elif kind is not None:  # 未知任务类型：直接完成，避免死循环
            with runtime.session() as db:
                job = db.get(Job, job_id)
                if job is not None and job.status == "running":
                    job.status = "done"
                    job.leased_until = None
                    job.updated_at = utcnow()
    except PERMANENT_ERRORS as exc:
        logger.warning("任务 #%s 永久失败：%s", job_id, _error_text(exc))
        if handler is not None:
            handler.failure_state(job_id, _error_text(exc), permanent=True)
    except RETRYABLE_ERRORS as exc:
        logger.warning("任务 #%s 失败（可重试）：%s", job_id, _error_text(exc))
        if handler is not None:
            handler.failure_state(job_id, _error_text(exc), permanent=False)
    except Exception as exc:  # noqa: BLE001
        logger.exception("任务 #%s 执行异常", job_id)
        if handler is not None:
            handler.failure_state(job_id, _error_text(exc), permanent=False)


def attach_scheduler(runtime: Any, scheduler: Scheduler) -> None:
    runtime.scheduler = scheduler
