"""FastAPI 应用装配：lifespan、API、安全响应头、静态 SPA 托管。"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse

from .api.errors import register_exception_handlers
from .api.router import build_api_router
from .core.config import AppSettings
from .core.errors import AppError
from .core.logging import get_logger
from .services.runtime import AppRuntime, build_runtime, teardown_runtime
from .services.scheduler import Scheduler

logger = get_logger("main")

CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "media-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def _safe_static_file(dist: Path, full_path: str) -> Path | None:
    if not full_path:
        return None
    try:
        root = dist.resolve()
        candidate = (dist / full_path).resolve()
    except OSError:
        return None
    try:
        candidate.relative_to(root)
    except ValueError:
        raise AppError(404, "NOT_FOUND", "资源不存在") from None
    return candidate if candidate.is_file() else None


def create_app(
    settings: AppSettings | None = None,
    *,
    start_scheduler: bool | None = None,
) -> FastAPI:
    """创建独立应用实例；测试可传入隔离的 ``AppSettings`` 并禁用调度器线程。"""

    config = settings or AppSettings.from_env()
    run_scheduler = config.start_scheduler if start_scheduler is None else bool(start_scheduler)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        runtime: AppRuntime = build_runtime(config, initialize=True)
        scheduler = Scheduler(runtime, start_thread=run_scheduler)
        application.state.runtime = runtime
        application.state.scheduler = scheduler
        logger.info(
            "GitHub Release Watch %s 启动：data_dir=%s，静态目录=%s，调度器=%s",
            runtime.version,
            config.data_dir,
            runtime.frontend_dist,
            "running" if scheduler.running else "disabled",
        )
        try:
            yield
        finally:
            try:
                scheduler.stop()
            except Exception:  # pragma: no cover
                logger.exception("调度器停止异常")
            teardown_runtime(runtime)
            logger.info("GitHub Release Watch 已停止")

    application = FastAPI(
        title="GitHub Release Watch",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    register_exception_handlers(application)

    @application.middleware("http")
    async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        for key, value in SECURITY_HEADERS.items():
            if key not in response.headers:
                response.headers[key] = value
        if request.url.path.startswith("/api"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    application.include_router(build_api_router())

    @application.get("/healthz")
    def healthz(request: Request) -> dict[str, str]:
        runtime = getattr(request.app.state, "runtime", None)
        version = runtime.version if runtime is not None else ""
        return {"status": "ok", "version": version}

    @application.get("/{full_path:path}")
    def spa_fallback(full_path: str, request: Request):  # type: ignore[no-untyped-def]
        path = request.url.path
        if path == "/api" or path.startswith("/api/"):
            raise AppError(404, "NOT_FOUND", "接口不存在")
        runtime = getattr(request.app.state, "runtime", None)
        dist = runtime.frontend_dist if runtime is not None else None
        if dist is not None and dist.is_dir():
            candidate = _safe_static_file(dist, full_path)
            if candidate is not None:
                return FileResponse(candidate)
            index = dist / "index.html"
            if index.is_file():
                return FileResponse(index)
        raise AppError(404, "NOT_FOUND", "资源不存在")

    return application


app = create_app()
