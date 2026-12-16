"""UTC / 时区时间工具。

数据库统一存 naive UTC ``datetime``；对外使用带 ``Z`` 的 ISO 8601 字符串。
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def utcnow() -> datetime:
    """当前 UTC 时间（naive）。"""

    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_iso(value: datetime | None) -> str | None:
    """把 naive/aware datetime 序列化为 UTC ISO 8601（秒精度，Z 结尾）。"""

    if value is None:
        return None
    if isinstance(value, str):
        value = parse_iso(value)
        if value is None:
            return None
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value.replace(microsecond=0).isoformat() + "Z"


def parse_iso(value: str | None) -> datetime | None:
    """解析 ISO 8601 / GitHub 时间；返回 naive UTC。"""

    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    # GitHub Atom 里偶发 "+0800" 这类偏移写法，统一为 "+08:00"
    text = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", text)
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def get_zone(name: str) -> ZoneInfo:
    """获取 IANA 时区；无效时抛出 ValueError。"""

    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, KeyError) as exc:  # pragma: no cover - 依赖系统 tzdata
        raise ValueError(f"无效的时区：{name}") from exc


def validate_timezone(name: object) -> str:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("时区不能为空")
    cleaned = name.strip()
    get_zone(cleaned)
    return cleaned


def local_date_str(value: datetime | None, tz_name: str, fallback: datetime | None = None) -> str | None:
    """把 UTC datetime 转成设置时区下的 ``YYYY-MM-DD``。"""

    target = value or fallback
    if target is None:
        return None
    if target.tzinfo is None:
        target = target.replace(tzinfo=timezone.utc)
    return target.astimezone(get_zone(tz_name)).strftime("%Y-%m-%d")


def date_to_utc_bounds(date_str: str, tz_name: str) -> tuple[datetime, datetime]:
    """把设置时区下的某个自然日换算为 UTC 半开区间 ``[start, end)``。"""

    parsed = date.fromisoformat(date_str)
    zone = get_zone(tz_name)
    start_local = datetime.combine(parsed, time(0, 0, 0), tzinfo=zone)
    end_local = start_local + timedelta(days=1)
    start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None)
    end_utc = end_local.astimezone(timezone.utc).replace(tzinfo=None)
    return start_utc, end_utc


def date_start_utc(date_str: str, tz_name: str) -> datetime:
    """设置时区下某日 00:00 对应的 UTC 时间。"""

    return date_to_utc_bounds(date_str, tz_name)[0]


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def is_date_str(value: str) -> bool:
    if not isinstance(value, str) or not _DATE_RE.match(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True
