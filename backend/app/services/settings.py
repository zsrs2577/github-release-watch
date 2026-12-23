"""设置读写、校验、默认值与实时生效辅助。"""

from __future__ import annotations

import copy
import json
import math
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import validation_error
from ..core.logging import get_logger
from ..core.settings_specs import (
    DEFAULT_VALUES,
    PACKAGE_ARCHES,
    PACKAGE_PLATFORMS,
    SECRET_SETTING_KEYS,
    SENSITIVE_KEYS,
    SETTING_KEYS,
    SETTING_SPECS,
    SettingSpec,
)
from ..core.timeutil import utcnow, validate_timezone
from ..db.models import Setting
from . import quiet_hours, secrets as secrets_service

logger = get_logger("settings")

ALLOWED_URL_SCHEMES = ("http", "https")


def _validate_http_url(
    value: str,
    *,
    label: str,
    allow_credentials: bool = False,
    allow_query: bool = False,
) -> str:
    text = value.strip()
    if not text:
        return ""
    if any(ch.isspace() or ord(ch) < 0x20 for ch in text):
        raise ValueError(f"{label} 不能包含空白或控制字符")
    try:
        parts = urlsplit(text)
    except ValueError as exc:
        raise ValueError(f"{label} 不是合法 URL") from exc
    if parts.scheme.lower() not in ALLOWED_URL_SCHEMES:
        raise ValueError(f"{label} 仅支持 http/https")
    if not parts.hostname:
        raise ValueError(f"{label} 缺少主机名")
    if parts.username or parts.password:
        if not allow_credentials:
            raise ValueError(f"{label} 不能包含用户名或密码")
    try:
        _ = parts.port
    except ValueError as exc:
        raise ValueError(f"{label} 端口无效") from exc
    if not allow_query and (parts.query or parts.fragment):
        raise ValueError(f"{label} 不能包含查询参数或片段")
    return text.rstrip("/") if parts.path in ("", "/") else text.rstrip("/")


def _is_loopback_host(host: str) -> bool:
    host = (host or "").lower()
    return host in {"localhost", "127.0.0.1", "::1", "[::1]"} or host.endswith(".localhost")


def _is_private_host(host: str) -> bool:
    import ipaddress

    host = (host or "").strip("[]").lower()
    if _is_loopback_host(host):
        return True
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return host.endswith((".local", ".internal", ".lan"))
    return bool(addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved)


def validate_llm_base_url(value: str, *, allow_private: bool = False) -> str:
    """校验 LLM base URL：https（本地 http 例外），默认阻止私网/回环地址。"""

    text = _validate_http_url(value, label="llm_base_url")
    if not text:
        return ""
    parts = urlsplit(text)
    scheme = parts.scheme.lower()
    host = parts.hostname or ""
    local = _is_loopback_host(host)
    if scheme != "https":
        if not (scheme == "http" and local):
            raise ValueError("llm_base_url 必须使用 https（仅 localhost 允许 http）")
    if not allow_private and _is_private_host(host):
        raise ValueError("llm_base_url 不允许指向私有或回环网络地址")
    return text.rstrip("/")


def parse_value(
    spec: SettingSpec,
    raw: Any,
    *,
    allow_private_llm: bool = False,
) -> Any:
    """校验并规范化单个设置值；失败抛 ValueError。"""

    if spec.kind == "int":
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ValueError(f"{spec.key} 必须是整数")
        value: Any = int(raw)
        if spec.minimum is not None and value < spec.minimum:
            raise ValueError(f"{spec.key} 不能小于 {int(spec.minimum)}")
        if spec.maximum is not None and value > spec.maximum:
            raise ValueError(f"{spec.key} 不能大于 {int(spec.maximum)}")
        return value
    if spec.kind == "float":
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise ValueError(f"{spec.key} 必须是数字")
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError(f"{spec.key} 必须是有限数字")
        if spec.minimum is not None and value < spec.minimum:
            raise ValueError(f"{spec.key} 不能小于 {spec.minimum:g}")
        if spec.maximum is not None and value > spec.maximum:
            raise ValueError(f"{spec.key} 不能大于 {spec.maximum:g}")
        return value
    if spec.kind == "bool":
        if not isinstance(raw, bool):
            raise ValueError(f"{spec.key} 必须是布尔值")
        return raw
    if spec.kind == "quiet_hours":
        return quiet_hours.normalize(raw)
    if spec.kind == "json":
        if not isinstance(raw, list):
            raise ValueError(f"{spec.key} 必须是列表")
        if len(raw) > 12:
            raise ValueError(f"{spec.key} 最多配置 12 个目标")
        targets: list[dict[str, str]] = []
        for index, item in enumerate(raw, start=1):
            if not isinstance(item, dict):
                raise ValueError(f"{spec.key} 第 {index} 项必须是对象")
            label = str(item.get("label") or "").strip()
            platform = str(item.get("platform") or "").strip().lower()
            arch = str(item.get("arch") or "").strip().lower()
            if not label or len(label) > 80:
                raise ValueError(f"{spec.key} 第 {index} 项的标签不能为空且不超过 80 字符")
            if platform not in PACKAGE_PLATFORMS:
                raise ValueError(f"{spec.key} 第 {index} 项平台只能是 {', '.join(PACKAGE_PLATFORMS)}")
            if arch not in PACKAGE_ARCHES:
                raise ValueError(f"{spec.key} 第 {index} 项架构只能是 {', '.join(PACKAGE_ARCHES)}")
            targets.append({"label": label, "platform": platform, "arch": arch})
        if not targets:
            raise ValueError(f"{spec.key} 至少配置一个安装包目标")
        return targets
    if spec.kind == "str":
        if not isinstance(raw, str):
            raise ValueError(f"{spec.key} 必须是字符串")
        cleaned = raw.strip()
        if len(cleaned) > 2000:
            raise ValueError(f"{spec.key} 过长")
        return cleaned
    if spec.kind == "enum":
        if not isinstance(raw, str):
            raise ValueError(f"{spec.key} 必须是字符串")
        cleaned = raw.strip()
        if spec.choices and cleaned not in spec.choices:
            raise ValueError(f"{spec.key} 只能取 {', '.join(spec.choices)}")
        return cleaned
    if spec.kind == "url":
        if not isinstance(raw, str):
            raise ValueError(f"{spec.key} 必须是字符串")
        return _validate_http_url(
            raw,
            label=spec.key,
            allow_credentials=spec.key in {"github_proxy", "llm_proxy"},
        )
    if spec.kind == "llm_url":
        if not isinstance(raw, str):
            raise ValueError(f"{spec.key} 必须是字符串")
        return validate_llm_base_url(raw, allow_private=allow_private_llm)
    if spec.kind == "timezone":
        if not isinstance(raw, str):
            raise ValueError(f"{spec.key} 必须是字符串")
        return validate_timezone(raw)
    if spec.kind == "secret":  # pragma: no cover - 密钥单独处理
        raise ValueError(f"{spec.key} 是密钥项")
    raise ValueError(f"未知设置类型 {spec.kind}")  # pragma: no cover


def parse_env_seed(spec: SettingSpec, raw: str, *, allow_private_llm: bool = False) -> Any:
    """解析 APP_<SETTING_KEY> 初始值。"""

    text = raw.strip()
    if spec.kind == "bool":
        lowered = text.lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off"}:
            return False
        raise ValueError(f"{spec.key} 需要布尔值")
    if spec.kind == "int":
        return parse_value(spec, int(text), allow_private_llm=allow_private_llm)
    if spec.kind == "float":
        return parse_value(spec, float(text), allow_private_llm=allow_private_llm)
    if spec.kind in {"json", "quiet_hours"}:
        try:
            parsed = json.loads(text)
        except ValueError as exc:
            raise ValueError(f"{spec.key} 需要 JSON") from exc
        return parse_value(spec, parsed, allow_private_llm=allow_private_llm)
    return parse_value(spec, raw, allow_private_llm=allow_private_llm)


def seed_settings_from_env(runtime: Any) -> list[str]:
    """把 APP_<SETTING_KEY> 作为数据库缺失时的初始值写入，不覆盖已保存值。"""

    seeded: list[str] = []
    with runtime.session() as db:
        for key in SETTING_KEYS:
            spec = SETTING_SPECS[key]
            if spec.secret:
                continue
            if db.get(Setting, key) is not None:
                continue
            raw = runtime.config.seed_settings.get(key)
            if raw is None and key == "timezone":
                raw = runtime.config.timezone
            if raw is None and key == "public_base_url" and runtime.config.public_base_url:
                raw = runtime.config.public_base_url
            if raw is None:
                continue
            try:
                value = parse_env_seed(spec, raw, allow_private_llm=runtime.config.allow_private_llm)
            except (ValueError, TypeError) as exc:
                logger.warning("忽略无效环境变量初始值 %s：%s", key, exc)
                continue
            db.add(Setting(key=key, value_json=json.dumps(value, ensure_ascii=False), updated_at=utcnow()))
            seeded.append(key)
    if seeded:
        logger.info("已从环境变量初始化 %d 项设置", len(seeded))
    return seeded


def _decode_row(row: Setting | None) -> Any:
    if row is None:
        return None
    try:
        return json.loads(row.value_json)
    except (ValueError, TypeError):
        return None


def get_setting(db: Session, key: str) -> Any:
    """读取单项设置最新值；密钥项请使用 secrets 服务。"""

    spec = SETTING_SPECS.get(key)
    if spec is None:
        raise KeyError(f"未知设置项：{key}")
    if spec.secret:
        raise KeyError(f"{key} 是密钥项，不能直接读取")
    row = db.get(Setting, key)
    value = _decode_row(row)
    if value is None:
        return spec.default
    return value


def get_effective_values(db: Session) -> dict[str, Any]:
    """一次性读取所有非密钥设置（未保存项使用默认值）。"""

    rows = db.execute(select(Setting)).scalars().all()
    stored: dict[str, Any] = {}
    for row in rows:
        stored[row.key] = _decode_row(row)
    values: dict[str, Any] = {}
    for key in SETTING_KEYS:
        spec = SETTING_SPECS[key]
        if spec.secret:
            continue
        value = stored.get(key)
        values[key] = copy.deepcopy(spec.default) if value is None else value
    return values


def get_meta_values(db: Session) -> dict[str, Any]:
    """调度/抓取/认证等内部使用的最小设置快照（带默认值）。"""

    return get_effective_values(db)


def default_values() -> dict[str, Any]:
    return {
        key: copy.deepcopy(DEFAULT_VALUES[key])
        for key in SETTING_KEYS
        if not SETTING_SPECS[key].secret
    }


def secrets_status(db: Session) -> dict[str, bool]:
    return {
        "llm_api_key": secrets_service.has_secret(db, "llm_api_key"),
        "github_oauth_client_secret": secrets_service.has_secret(db, "github_oauth_client_secret"),
    }


def llm_configured(db: Session) -> bool:
    values = get_effective_values(db)
    return bool(values.get("llm_base_url")) and bool(values.get("llm_model")) and secrets_service.has_secret(
        db, "llm_api_key"
    )


def github_oauth_configured(db: Session) -> bool:
    values = get_effective_values(db)
    return bool(values.get("github_oauth_client_id")) and secrets_service.has_secret(
        db, "github_oauth_client_secret"
    )


def update_settings(db: Session, runtime: Any, payload: Any) -> list[str]:
    """校验并保存设置（任意子集）；返回被修改的键。"""

    if not isinstance(payload, dict):
        raise validation_error("请求体必须是键值对象")
    unknown = [key for key in payload if key not in SETTING_SPECS]
    if unknown:
        raise validation_error(
            f"未知设置项：{', '.join(str(k) for k in unknown)}",
            details=[{"key": key, "message": "未知设置项"} for key in unknown],
        )
    allow_private = bool(runtime.config.allow_private_llm)
    errors: list[dict[str, str]] = []
    parsed: list[tuple[str, Any]] = []
    for key, raw in payload.items():
        spec = SETTING_SPECS[key]
        if spec.secret:
            if raw is None:
                parsed.append((key, None))
                continue
            if not isinstance(raw, str):
                errors.append({"key": key, "message": "密钥必须是字符串或 null"})
                continue
            value = raw.strip()
            if value == "":
                errors.append({"key": key, "message": "密钥不能为空字符串；清除请传 null，省略表示不变"})
                continue
            if len(value) > 8192:
                errors.append({"key": key, "message": "密钥过长"})
                continue
            parsed.append((key, value))
            continue
        if raw is None:
            errors.append({"key": key, "message": "该设置项不能为 null"})
            continue
        try:
            parsed.append((key, parse_value(spec, raw, allow_private_llm=allow_private)))
        except (ValueError, TypeError) as exc:
            errors.append({"key": key, "message": str(exc)})
    if errors:
        raise validation_error("设置项校验失败：" + "；".join(e["message"] for e in errors), details=errors)

    changed: list[str] = []
    now = utcnow()
    for key, value in parsed:
        spec = SETTING_SPECS[key]
        if spec.secret:
            if value is None:
                secrets_service.delete_secret(db, key)
            else:
                secrets_service.set_secret(db, runtime, key, value)
            changed.append(key)
            continue
        row = db.get(Setting, key)
        encoded = json.dumps(value, ensure_ascii=False)
        if row is None:
            db.add(Setting(key=key, value_json=encoded, updated_at=now))
        else:
            row.value_json = encoded
            row.updated_at = now
        changed.append(key)
    db.flush()
    return changed


def sensitive_keys() -> list[str]:
    return list(SENSITIVE_KEYS)


def secret_setting_keys() -> list[str]:
    return list(SECRET_SETTING_KEYS)
