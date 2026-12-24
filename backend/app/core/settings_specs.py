"""运行时设置清单：默认值、校验范围、敏感键与密钥键。

与 docs/PROJECT_INIT.md §6.5、docs/API.md §3 保持一致。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SettingSpec:
    key: str
    kind: str  # int / float / bool / str / enum / url / llm_url / timezone / json / quiet_hours
    default: Any
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] | None = None
    sensitive: bool = False
    secret: bool = False


PACKAGE_PLATFORMS = ("windows", "linux", "macos", "other")
PACKAGE_ARCHES = ("x64", "x86", "arm64", "universal", "unknown")
LLM_QUIET_DAY_KEYS = ("0", "1", "2", "3", "4", "5", "6")  # 0=周一 … 6=周日

LLM_QUIET_HOURS_DEFAULT = {
    "timezone": "",
    "days": {key: {"enabled": False, "windows": []} for key in LLM_QUIET_DAY_KEYS},
}

PACKAGE_TARGET_DEFAULT = [
    {"label": "Windows x64", "platform": "windows", "arch": "x64"},
    {"label": "Ubuntu/Debian x86_64", "platform": "linux", "arch": "x64"},
]


def _spec(
    key: str,
    kind: str,
    default: Any,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
    choices: tuple[str, ...] | None = None,
    sensitive: bool = False,
    secret: bool = False,
) -> SettingSpec:
    return SettingSpec(
        key=key,
        kind=kind,
        default=default,
        minimum=minimum,
        maximum=maximum,
        choices=choices,
        sensitive=sensitive,
        secret=secret,
    )


_SPEC_LIST: list[SettingSpec] = [
    # ---------- 仓库与调度 ----------
    _spec("repo_check_interval_minutes", "int", 60, minimum=5, maximum=10080),
    _spec("repo_check_jitter_percent", "int", 5, minimum=0, maximum=30),
    _spec("baseline_entries", "int", 10, minimum=0, maximum=100),
    _spec("max_new_versions_per_run", "int", 300, minimum=1, maximum=1000),
    _spec("default_channel", "enum", "stable", choices=("stable", "any")),
    _spec("default_source_strategy", "enum", "auto", choices=("auto", "releases", "tags", "changelog")),
    _spec("scheduler_enabled", "bool", True),
    _spec("scheduler_poll_seconds", "int", 5, minimum=2, maximum=60),
    _spec("fetch_concurrency", "int", 2, minimum=1, maximum=8),
    _spec("llm_concurrency", "int", 3, minimum=1, maximum=8),
    _spec("job_lease_seconds", "int", 600, minimum=60, maximum=3600),
    _spec("job_max_attempts", "int", 3, minimum=1, maximum=10),
    _spec("version_refetch_max_attempts", "int", 2, minimum=0, maximum=10),
    # 仓库页 ↑/↓ 排序按钮的长按阈值（毫秒）：按满该时长弹出「一次移动多位」面板。
    _spec("repo_move_long_press_ms", "int", 300, minimum=100, maximum=2000),
    # ---------- GitHub 与网络 ----------
    _spec("github_oauth_client_id", "str", ""),
    _spec("github_oauth_client_secret", "secret", "", sensitive=True, secret=True),
    _spec("github_oauth_scopes", "str", "read:user"),
    _spec("github_request_timeout_seconds", "int", 20, minimum=5, maximum=120),
    _spec("github_request_retries", "int", 2, minimum=0, maximum=5),
    _spec("github_request_interval_seconds", "float", 1.0, minimum=0.0, maximum=10.0),
    _spec("github_proxy", "url", "", sensitive=True),
    _spec("public_base_url", "url", "", sensitive=True),
    _spec("trust_proxy_headers", "bool", False, sensitive=True),
    # ---------- LLM（仅 chat completions） ----------
    _spec("llm_base_url", "llm_url", "", sensitive=True),
    _spec("llm_api_key", "secret", "", sensitive=True, secret=True),
    _spec("llm_model", "str", ""),
    _spec("llm_temperature", "float", 0.2, minimum=0, maximum=2),
    _spec("llm_timeout_seconds", "int", 120, minimum=10, maximum=600),
    _spec("llm_max_output_tokens", "int", 4096, minimum=256, maximum=32768),
    _spec("llm_max_input_chars", "int", 80000, minimum=1000, maximum=200000),
    _spec("llm_retries", "int", 3, minimum=0, maximum=10),
    _spec("llm_auto_audit", "bool", True),
    _spec("llm_daily_token_budget", "int", 0, minimum=0, maximum=10**12),
    # 禁止审核时段：按「容器时区」的自然日与 [start,end) 区间判定；不跨天，08:00:00–24:00:00。
    _spec("llm_quiet_hours_enabled", "bool", False),
    _spec("llm_quiet_hours", "quiet_hours", LLM_QUIET_HOURS_DEFAULT),
    _spec("llm_price_input_per_million", "float", 0.0, minimum=0, maximum=10**6),
    _spec("llm_price_output_per_million", "float", 0.0, minimum=0, maximum=10**6),
    _spec("llm_proxy", "url", "", sensitive=True),
    # ---------- 安装包目标 ----------
    _spec("package_targets", "json", PACKAGE_TARGET_DEFAULT),
    # ---------- 待审与自动通过 ----------
    _spec("review_auto_approve_enabled", "bool", False),
    _spec("review_auto_approve_min_confidence", "enum", "high", choices=("low", "medium", "high")),
    # 兼容旧客户端/旧配置保留；高风险标记已不参与自动通过，读取后忽略。
    _spec("review_auto_approve_skip_high_risk", "bool", True),
    _spec("review_auto_retry_enabled", "bool", True),
    _spec("review_auto_retry_max_rounds", "int", 0, minimum=0, maximum=100),
    # ---------- 认证与会话 ----------
    _spec("session_days", "int", 30, minimum=1, maximum=365),
    _spec("session_max_days", "int", 90, minimum=1, maximum=3650),
    _spec("elevate_minutes", "int", 5, minimum=1, maximum=1440),
    _spec("login_max_attempts", "int", 5, minimum=1, maximum=1000),
    _spec("login_window_seconds", "int", 300, minimum=10, maximum=86400),
    _spec("cookie_secure", "enum", "auto", choices=("auto", "always", "never"), sensitive=True),
    _spec("timezone", "timezone", "Asia/Shanghai"),
]

SETTING_SPECS: dict[str, SettingSpec] = {spec.key: spec for spec in _SPEC_LIST}
SETTING_KEYS: tuple[str, ...] = tuple(spec.key for spec in _SPEC_LIST)
SECRET_SETTING_KEYS: tuple[str, ...] = tuple(spec.key for spec in _SPEC_LIST if spec.secret)
SENSITIVE_KEYS: tuple[str, ...] = (
    "llm_api_key",
    "llm_base_url",
    "llm_proxy",
    "github_proxy",
    "github_oauth_client_secret",
    "public_base_url",
    "trust_proxy_headers",
    "cookie_secure",
)
DEFAULT_VALUES: dict[str, Any] = {spec.key: spec.default for spec in _SPEC_LIST if not spec.secret}
DEFAULTS_FOR_VALUES: dict[str, Any] = {key: DEFAULT_VALUES[key] for key in SETTING_SPECS if not SETTING_SPECS[key].secret}
