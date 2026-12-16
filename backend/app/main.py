"""FastAPI 应用入口（项目初始化骨架）。

当前仅提供用于容器与本地自检的 ``/healthz``。阶段 0 将在此接入：

- 配置加载与启动校验（密码 / 主密钥 / TOTP）
- SQLite 初始化与迁移
- 会话、CSRF、限速与审计中间件
- 内置调度器的启动与优雅关闭
"""

from fastapi import FastAPI


def create_app() -> FastAPI:
    """创建 FastAPI 应用实例。"""

    application = FastAPI(
        title="GitHub Release Watch",
        # 设计约定生产环境不暴露框架自带文档；如需开发期文档，由阶段 0 按环境配置开启。
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @application.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()
