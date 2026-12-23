"""LLM 禁止审核时段（quiet hours）校验与判定。

设计约束：
- 按站点时区（``timezone`` 设置，默认与容器 TZ 一致）的自然日判定；
- 每天可有多个 ``[start, end)`` 区间，支持 00:00:00–24:00:00，但不跨天；
- 全局开关 ``llm_quiet_hours_enabled`` 一键启停；关闭后保留已配置的时段；
- 时段与模型配置完全独立，换模型不会影响已保存的时间段。
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from ..core.settings_specs import LLM_QUIET_DAY_KEYS
from ..core.timeutil import get_zone, utcnow

MAX_WINDOWS_PER_DAY = 12
_SECONDS_PER_DAY = 24 * 60 * 60
_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")
_DAY_LABELS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def day_label(key: str) -> str:
    try:
        return _DAY_LABELS[int(key)]
    except (ValueError, IndexError):
        return str(key)


def _parse_seconds(raw: Any, *, allow_end_of_day: bool) -> int:
    """把 HH:MM[:SS] 解析为当日秒数；结束时间允许 24:00:00。"""

    text = str(raw or "").strip()
    match = _TIME_RE.match(text)
    if match is None:
        raise ValueError(f"时间格式必须是 HH:MM 或 HH:MM:SS：{text or '（空）'}")
    hour, minute, second = int(match.group(1)), int(match.group(2)), int(match.group(3) or 0)
    if allow_end_of_day and (hour, minute, second) == (24, 0, 0):
        return _SECONDS_PER_DAY
    if not (0 <= hour <= 23) or not (0 <= minute <= 59) or not (0 <= second <= 59):
        raise ValueError(f"时间超出范围（仅支持 00:00:00–24:00:00，且不能跨天）：{text}")
    return hour * 3600 + minute * 60 + second


def _format_seconds(value: int) -> str:
    if value >= _SECONDS_PER_DAY:
        return "24:00:00"
    hour, remainder = divmod(value, 3600)
    minute, second = divmod(remainder, 60)
    return f"{hour:02d}:{minute:02d}:{second:02d}"


def normalize(raw: Any) -> dict[str, Any]:
    """校验并规范化 quiet hours 设置；失败抛 ValueError。"""

    if not isinstance(raw, dict):
        raise ValueError("llm_quiet_hours 必须是对象")
    raw_days = raw.get("days")
    if raw_days is None:
        raw_days = {}
    if not isinstance(raw_days, dict):
        raise ValueError("llm_quiet_hours.days 必须是对象")
    unknown = set(raw_days) - set(LLM_QUIET_DAY_KEYS)
    if unknown:
        raise ValueError(f"llm_quiet_hours.days 含未知星期：{', '.join(sorted(unknown))}")
    days: dict[str, Any] = {}
    for key in LLM_QUIET_DAY_KEYS:
        item = raw_days.get(key) or {}
        if not isinstance(item, dict):
            raise ValueError(f"{day_label(key)} 的配置必须是对象")
        enabled = bool(item.get("enabled", False))
        raw_windows = item.get("windows") or []
        if not isinstance(raw_windows, list):
            raise ValueError(f"{day_label(key)} 的时段必须是列表")
        if len(raw_windows) > MAX_WINDOWS_PER_DAY:
            raise ValueError(f"{day_label(key)} 最多配置 {MAX_WINDOWS_PER_DAY} 个时段")
        windows: list[dict[str, Any]] = []
        for index, window in enumerate(raw_windows, start=1):
            if not isinstance(window, dict):
                raise ValueError(f"{day_label(key)} 第 {index} 个时段必须是对象")
            start = _parse_seconds(window.get("start"), allow_end_of_day=False)
            end = _parse_seconds(window.get("end"), allow_end_of_day=True)
            if start >= end:
                raise ValueError(
                    f"{day_label(key)} 第 {index} 个时段开始时间必须早于结束时间（不支持跨天）"
                )
            windows.append({"start": start, "end": end})
        windows.sort(key=lambda item: item["start"])
        for left, right in zip(windows, windows[1:]):
            if left["end"] > right["start"]:
                raise ValueError(
                    f"{day_label(key)} 的时段重叠：{_format_seconds(left['start'])}–"
                    f"{_format_seconds(left['end'])} 与 {_format_seconds(right['start'])}–"
                    f"{_format_seconds(right['end'])}"
                )
        days[key] = {
            "enabled": enabled,
            "windows": [
                {"start": _format_seconds(item["start"]), "end": _format_seconds(item["end"])}
                for item in windows
            ],
        }
    return {"days": days}


def default_value() -> dict[str, Any]:
    return {"days": {key: {"enabled": False, "windows": []} for key in LLM_QUIET_DAY_KEYS}}


def _day_windows(hours: dict[str, Any], key: str) -> list[tuple[int, int]]:
    item = (hours.get("days") or {}).get(key) or {}
    if not item.get("enabled"):
        return []
    result: list[tuple[int, int]] = []
    for window in item.get("windows") or []:
        result.append(
            (
                _parse_seconds(window.get("start"), allow_end_of_day=False),
                _parse_seconds(window.get("end"), allow_end_of_day=True),
            )
        )
    return result


def is_blocked_now(
    hours: dict[str, Any],
    *,
    tz_name: str,
    now: datetime | None = None,
) -> tuple[bool, datetime | None]:
    """返回 (当前是否处于禁止审核时段, 本时段结束的 UTC 时间)。"""

    current = now or utcnow()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    local = current.astimezone(get_zone(tz_name))
    seconds = local.hour * 3600 + local.minute * 60 + local.second
    for start, end in _day_windows(hours, str(local.weekday())):
        if start <= seconds < end:
            midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
            end_local = midnight + timedelta(seconds=end)
            return True, end_local.astimezone(timezone.utc).replace(tzinfo=None)
    return False, None


def block_note(values: dict[str, Any], *, now: datetime | None = None) -> str | None:
    """若当前处于禁止审核时段，返回面向用户的提示文案。"""

    if not bool(values.get("llm_quiet_hours_enabled")):
        return None
    hours = values.get("llm_quiet_hours") or default_value()
    tz_name = str(values.get("timezone") or "Asia/Shanghai")
    blocked, until = is_blocked_now(hours, tz_name=tz_name, now=now)
    if not blocked:
        return None
    suffix = f"（预计 {until.isoformat()}Z 之后开始）" if until else ""
    return f"当前处于禁止审核时段，任务已排队，将在允许时段自动开始{suffix}"


def status_payload(
    values: dict[str, Any],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """供 API 展示的当前 quiet hours 状态。"""

    enabled = bool(values.get("llm_quiet_hours_enabled"))
    hours = values.get("llm_quiet_hours") or default_value()
    tz_name = str(values.get("timezone") or "Asia/Shanghai")
    blocked, until = is_blocked_now(hours, tz_name=tz_name, now=now) if enabled else (False, None)
    current = now or utcnow()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    local = current.astimezone(get_zone(tz_name))
    return {
        "enabled": enabled,
        "blocked": bool(blocked),
        "blocked_until": until.isoformat() + "Z" if until else None,
        "timezone": tz_name,
        "local_time": local.isoformat(timespec="seconds"),
        "weekday": day_label(str(local.weekday())),
    }
