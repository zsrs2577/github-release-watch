"""统一错误响应格式与异常处理。"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError, ResponseValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..core.errors import AppError
from ..core.logging import get_logger

logger = get_logger("api")


def error_payload(code: str, message: str, details: Any = None) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        body["details"] = details
    return {"error": body}


def error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    details: Any = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=error_payload(code, message, details),
        headers=headers or None,
    )


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return error_response(
        exc.status_code,
        exc.code,
        exc.message,
        details=exc.details,
        headers=exc.headers,
    )


async def request_validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    details = []
    for item in exc.errors()[:20]:
        location = ".".join(
            str(part) for part in item.get("loc", ()) if part not in ("body", "query", "path", "header")
        )
        details.append(
            {
                "loc": location or "request",
                "message": str(item.get("msg", "参数无效")),
                "type": str(item.get("type", "value_error")),
            }
        )
    message = "请求参数校验失败"
    if details:
        message = f"请求参数校验失败：{details[0]['loc']} {details[0]['message']}"
    return error_response(422, "VALIDATION_ERROR", message, details=details)


async def starlette_http_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    status_code = exc.status_code
    if status_code == 404:
        return error_response(404, "NOT_FOUND", "接口或资源不存在")
    if status_code == 405:
        # 对 /api 路径，未匹配到方法时统一按 404 处理，避免把未知 API 误报为方法错误。
        if request.url.path == "/api" or request.url.path.startswith("/api/"):
            return error_response(404, "NOT_FOUND", "接口不存在")
        return error_response(405, "METHOD_NOT_ALLOWED", "请求方法不允许")
    if status_code == 401:
        return error_response(401, "UNAUTHENTICATED", "未登录或会话已失效")
    if status_code == 403:
        return error_response(403, "FORBIDDEN", "无权访问")
    message = exc.detail if isinstance(exc.detail, str) else "请求失败"
    return error_response(
        status_code,
        "HTTP_ERROR",
        str(message)[:200],
        headers=getattr(exc, "headers", None),
    )


async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("未处理异常：%s %s", request.method, request.url.path)
    return error_response(500, "INTERNAL_ERROR", "服务器内部错误")


async def response_validation_handler(request: Request, exc: ResponseValidationError) -> JSONResponse:
    logger.exception("响应序列化失败：%s %s", request.method, request.url.path)
    return error_response(500, "INTERNAL_ERROR", "服务器内部错误")


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(RequestValidationError, request_validation_handler)
    app.add_exception_handler(StarletteHTTPException, starlette_http_handler)
    app.add_exception_handler(ResponseValidationError, response_validation_handler)
    app.add_exception_handler(Exception, generic_exception_handler)
