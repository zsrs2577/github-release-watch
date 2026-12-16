"""业务/API 统一异常类型。"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """带 HTTP 状态码与错误码的业务异常，由 API 层统一包装为错误响应。"""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers or {}


def validation_error(message: str, details: Any = None) -> AppError:
    return AppError(422, "VALIDATION_ERROR", message, details=details)


def not_found(message: str = "资源不存在", code: str = "NOT_FOUND") -> AppError:
    return AppError(404, code, message)


def forbidden(message: str, code: str = "FORBIDDEN") -> AppError:
    return AppError(403, code, message)


def conflict(message: str, code: str = "CONFLICT") -> AppError:
    return AppError(409, code, message)


def unauthenticated(message: str = "未登录或会话已失效") -> AppError:
    return AppError(401, "UNAUTHENTICATED", message)


def elevate_required(message: str = "敏感操作需要二次验证") -> AppError:
    return AppError(403, "ELEVATE_REQUIRED", message)


def csrf_invalid(message: str = "CSRF 校验失败") -> AppError:
    return AppError(403, "CSRF_INVALID", message)
