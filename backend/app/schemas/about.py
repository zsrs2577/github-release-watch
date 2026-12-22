"""仓库简介翻译输出 schema。"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .audit import extract_json_object

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")


class AboutTranslation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    description_zh: str = Field(min_length=1, max_length=1200)


def parse_about_result(content: str) -> str:
    """解析简介翻译输出，返回清理后的中文简介。"""

    data = extract_json_object(content)
    if isinstance(data.get("description_zh"), str):
        text = re.sub(r"\s+", " ", data["description_zh"]).strip()
        data["description_zh"] = text
    try:
        result = AboutTranslation.model_validate(data)
    except ValidationError as exc:
        errors = []
        for error in exc.errors()[:5]:
            loc = ".".join(str(part) for part in error.get("loc", ()))
            errors.append(f"{loc or 'root'}: {error.get('msg')}")
        raise ValueError("简介翻译 JSON 不符合 schema：" + "; ".join(errors)) from None
    return result.description_zh.strip()


def validate_about_translation(original: str, translated: str) -> None:
    """拦截明显未翻译/仍以英文为主的输出，避免把混杂文本展示为中文。"""

    source = (original or "").strip()
    target = (translated or "").strip()
    if not target:
        raise ValueError("简介翻译结果为空")
    if _LATIN_WORD_RE.search(source) and not _CJK_RE.search(target):
        raise ValueError("简介翻译结果不含中文，疑似未翻译")
