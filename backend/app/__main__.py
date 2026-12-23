"""``python -m app`` 启动入口：单进程单 worker，读取 APP_HOST / APP_PORT。"""

from __future__ import annotations

import uvicorn

from .core.config import AppSettings
from .main import create_app

_LOG_LEVELS = {"critical", "error", "warning", "info", "debug", "trace"}


def main() -> None:
    settings = AppSettings.from_env()
    application = create_app(settings=settings)
    log_level = settings.log_level.lower()
    if log_level not in _LOG_LEVELS:
        log_level = "info"
    # 不使用 uvicorn 的 proxy_headers：是否信任 X-Forwarded-* 由设置 trust_proxy_headers 控制；
    # 关闭访问日志避免 OAuth 回调 code 等进入访问日志。
    uvicorn.run(
        application,
        host=settings.host,
        port=settings.port,
        workers=1,
        log_level=log_level,
        proxy_headers=False,
        access_log=False,
        # 关闭时先等待在途 HTTP 请求，再由 lifespan 停止调度器并把未完成任务回队。
        timeout_graceful_shutdown=10,
    )


if __name__ == "__main__":
    main()
