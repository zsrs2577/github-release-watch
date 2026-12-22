"""LLM 审核输出 schema（audit_v3：置信度衡量审核结果对原文的忠实度）。"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ..core.logging import REDACTOR

ALLOWED_CATEGORIES = ("功能", "修复", "性能", "安全", "其他")


def _redact(value: Any, limit: int = 250) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    text = REDACTOR.redact(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


class AuditRisk(BaseModel):
    model_config = ConfigDict(extra="ignore")

    breaking: bool = False
    security: bool = False
    major: bool = False


class AuditItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    category: Literal["功能", "修复", "性能", "安全", "其他"]
    text_zh: str = Field(min_length=1)
    evidence: str | None = None


class AuditResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary: str = Field(min_length=1, max_length=1200)
    no_user_visible_changes: bool = False
    confidence: Literal["high", "medium", "low"]
    risk: AuditRisk = Field(default_factory=AuditRisk)
    items: list[AuditItem] = Field(default_factory=list)
    notes: str = ""

    @field_validator("summary")
    @classmethod
    def _validate_summary(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("summary 不能为空")
        return text

    @model_validator(mode="after")
    def _validate_items(self) -> "AuditResult":
        if not self.no_user_visible_changes and not self.items:
            raise ValueError("items 不能为空（除非 no_user_visible_changes 为 true）")
        return self

    def risk_dict(self) -> dict[str, bool]:
        return {
            "breaking": bool(self.risk.breaking),
            "security": bool(self.risk.security),
            "major": bool(self.risk.major),
        }

    @property
    def high_risk(self) -> bool:
        return any(self.risk_dict().values())


def extract_json_object(content: str) -> dict[str, Any]:
    """从模型输出中提取 JSON 对象（容忍代码块与前后说明文字）。"""

    if not isinstance(content, str) or not content.strip():
        raise ValueError("模型输出为空")
    text = content.strip()
    fenced = re.match(r"^```[a-zA-Z0-9_-]*\s*\n?(.*?)\n?```\s*$", text, flags=re.S)
    if fenced:
        text = fenced.group(1).strip()
    try:
        data = json.loads(text)
    except ValueError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("模型输出不是有效 JSON") from None
        try:
            data = json.loads(text[start : end + 1])
        except ValueError as exc:
            raise ValueError(f"模型输出 JSON 解析失败：{exc}") from None
    if not isinstance(data, dict):
        raise ValueError("模型输出必须是 JSON 对象")
    return data


def parse_audit_result(content: str) -> AuditResult:
    """解析并严格校验审核输出。"""

    data = extract_json_object(content)
    if isinstance(data.get("confidence"), str):
        data["confidence"] = data["confidence"].strip().lower()
    if isinstance(data.get("summary"), str):
        data["summary"] = data["summary"].strip()
    if "risk" not in data or data.get("risk") is None:
        data["risk"] = {}
    if isinstance(data.get("items"), list):
        normalized_items = []
        for item in data["items"]:
            if isinstance(item, dict):
                cleaned = dict(item)
                if isinstance(cleaned.get("category"), str):
                    cleaned["category"] = cleaned["category"].strip()
                if isinstance(cleaned.get("text_zh"), str):
                    cleaned["text_zh"] = cleaned["text_zh"].strip()
                normalized_items.append(cleaned)
        data["items"] = normalized_items
    try:
        return AuditResult.model_validate(data)
    except ValidationError as exc:
        errors = []
        for error in exc.errors()[:5]:
            loc = ".".join(str(part) for part in error.get("loc", ()))
            errors.append(f"{loc or 'root'}: {error.get('msg')}")
        raise ValueError("审核 JSON 不符合 schema：" + _redact("; ".join(errors))) from None


def parse_cached_result(response_json: str) -> AuditResult:
    try:
        data = json.loads(response_json)
    except ValueError as exc:
        raise ValueError("缓存内容无效") from exc
    if not isinstance(data, dict):
        raise ValueError("缓存内容无效")
    return AuditResult.model_validate(data)


def render_draft_md(
    result: AuditResult,
    *,
    version: str,
    date_str: str,
    source_url: str | None,
) -> str:
    """渲染审核草稿 Markdown。"""

    lines = [f"## {version} · {date_str}", ""]
    if result.no_user_visible_changes or not result.items:
        lines.append("- 无明显用户可见变更")
    else:
        for item in result.items:
            text = item.text_zh.strip()
            lines.append(f"- **{item.category}**：{text}")
    if source_url:
        lines += ["", f"发布页：{source_url}"]
    return "\n".join(lines).rstrip() + "\n"
