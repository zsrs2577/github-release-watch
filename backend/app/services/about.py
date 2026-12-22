"""仓库 GitHub About 数据：每日刷新、翻译状态与合并保留。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any

from ..core.timeutil import parse_iso

ABOUT_REFRESH_HOURS = 24
_TRANSLATION_KEYS = (
    "description_zh",
    "translated_at",
    "translation_model",
    "translation_source_hash",
    "translation_attempted_at",
)
_DISPLAY_KEYS = (
    "description",
    "homepage",
    "topics",
    "language",
    "stars",
    "forks",
    "license",
    "archived",
    "default_branch",
    "pushed_at",
)


def parse_about(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def dump_about(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def about_source_hash(description: str) -> str:
    return hashlib.sha256(description.encode("utf-8")).hexdigest()


def description_text(data: dict[str, Any] | None) -> str:
    if not isinstance(data, dict):
        return ""
    return str(data.get("description") or "").strip()


def needs_translation(data: dict[str, Any] | None) -> bool:
    """原始简介非空且当前没有与原文对应的译文时返回 True。"""

    description = description_text(data)
    if not description:
        return False
    translated = str((data or {}).get("description_zh") or "").strip()
    source_hash = str((data or {}).get("translation_source_hash") or "")
    return not translated or source_hash != about_source_hash(description)


def refresh_due(fetched_at: datetime | None, now: datetime) -> bool:
    if fetched_at is None:
        return True
    return now - fetched_at >= timedelta(hours=ABOUT_REFRESH_HOURS)


def translation_due(data: dict[str, Any] | None, now: datetime) -> bool:
    """翻译失败后隔天再重试，避免每次抓取都重复调用 LLM。"""

    if not isinstance(data, dict):
        return True
    attempted = parse_iso(data.get("translation_attempted_at"))
    if attempted is None:
        return True
    return now - attempted >= timedelta(hours=ABOUT_REFRESH_HOURS)


def mark_translation_attempted(data: dict[str, Any], now: datetime) -> dict[str, Any]:
    from ..core.timeutil import to_iso

    updated = dict(data)
    updated["translation_attempted_at"] = to_iso(now)
    return updated


def merge_fetched(
    previous: dict[str, Any] | None,
    fetched: dict[str, Any],
) -> dict[str, Any]:
    """合并新抓取的 About；仅当原始 description 未变化时保留已有译文。"""

    merged = dict(fetched)
    if isinstance(previous, dict) and description_text(previous) == description_text(merged):
        for key in _TRANSLATION_KEYS:
            if key in previous:
                merged[key] = previous[key]
    return merged


def apply_translation(
    data: dict[str, Any],
    description_zh: str,
    *,
    model: str | None,
    now: datetime,
) -> dict[str, Any]:
    from ..core.timeutil import to_iso

    updated = dict(data)
    updated["description_zh"] = description_zh.strip()
    updated["translated_at"] = to_iso(now)
    updated["translation_model"] = model
    updated["translation_source_hash"] = about_source_hash(description_text(data))
    return updated


def for_display(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """对外展示：description 优先返回中文译文，同时保留原文与翻译元数据。"""

    if not isinstance(data, dict):
        return None
    result = {key: data.get(key) for key in _DISPLAY_KEYS}
    original = description_text(data)
    translated = str(data.get("description_zh") or "").strip()
    source_hash = str(data.get("translation_source_hash") or "")
    valid_translation = bool(translated) and source_hash == about_source_hash(original)
    result["description"] = translated if valid_translation else original
    result["description_original"] = original
    result["translated"] = valid_translation
    result["translated_at"] = data.get("translated_at") if valid_translation else None
    result["model"] = data.get("translation_model") if valid_translation else None
    result["topics"] = result.get("topics") if isinstance(result.get("topics"), list) else []
    result["stars"] = int(result.get("stars") or 0)
    result["forks"] = int(result.get("forks") or 0)
    result["archived"] = bool(result.get("archived"))
    return result
