"""审核失败原因分类：把「正文缺失」「上游/配置异常」与其它失败区分开。

分类只依赖 audits.error 文本与 versions.raw_body 是否为空，
因此前端展示、后端筛选和 CLI 统计都使用同一套判定，避免不一致。
"""

from __future__ import annotations

from typing import Any

FAILURE_MISSING_BODY = "missing_body"
FAILURE_UPSTREAM = "upstream"
FAILURE_OTHER = "other"

FAILURE_CATEGORIES = (FAILURE_MISSING_BODY, FAILURE_UPSTREAM, FAILURE_OTHER)

_MISSING_BODY_PREFIXES = ("正文为空", "正文缺失")

_UPSTREAM_PREFIXES = (
    "LLM 请求失败",
    "LLM 请求超时",
    "LLM 网络错误",
    "LLM 上游错误",
    "LLM 响应格式异常",
    "LLM 响应内容为空",
    "LLM 输出校验失败",
    "LLM 未配置",
    "最近 24 小时 LLM token 预算已用尽",
    "LLM 每日 token 预算已用尽",
    "LLM 配置",
)


def classify_audit_failure(
    error: str | None,
    *,
    raw_body: str | None = None,
    status: str | None = None,
) -> str | None:
    """返回失败分类；非失败状态返回 None。"""

    if status is not None and status != "failed":
        return None
    text = (error or "").strip()
    if text.startswith(_MISSING_BODY_PREFIXES):
        return FAILURE_MISSING_BODY
    if not (raw_body or "").strip():
        # 没有正文且已失败：无论错误文本如何，本质都是「未获取正文」。
        return FAILURE_MISSING_BODY
    if text.startswith(_UPSTREAM_PREFIXES):
        return FAILURE_UPSTREAM
    if not text:
        return FAILURE_OTHER
    return FAILURE_OTHER


def audit_failure_category(audit: Any, release: Any = None) -> str | None:
    """按 Audit/Release 模型对象给出失败分类。"""

    return classify_audit_failure(
        getattr(audit, "error", None),
        raw_body=getattr(release, "raw_body", None) if release is not None else None,
        status=getattr(audit, "status", None),
    )
