"""GitHub Release Watch 后端应用包。

目录分层（详见 docs/PROJECT_INIT.md 第 5 节）：

- api/       HTTP 路由层，按领域拆分路由模块
- core/      配置、认证、会话、CSRF、限速、日志等横切能力
- db/        SQLAlchemy 引擎、模型与迁移
- services/  调度、抓取、审核、报告、密钥、导入等业务服务
- schemas/   Pydantic 白名单 DTO
- prompts/   版本化的 LLM 提示词
"""
"""GitHub Release Watch backend package."""

from .version import get_version

__all__ = ["get_version"]
