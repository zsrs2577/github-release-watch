"""引导配置（环境变量 / 测试注入）。

这里只放启动期参数；所有运行时设置存 ``settings`` 表，通过 ``APP_<SETTING_KEY>``
作为数据库缺失时的初始种子。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]

# 启动期保留变量，不作为 APP_<SETTING_KEY> 种子
BOOTSTRAP_ENV_NAMES = {
    "APP_HOST",
    "APP_PORT",
    "APP_DATA_DIR",
    "APP_PASSWORD",
    "APP_PASSWORD_HASH",
    "APP_PASSWORD_FILE",
    "APP_TOTP_FILE",
    "APP_MASTER_KEY",
    "APP_PUBLIC_BASE_URL",
    "APP_TZ",
    "APP_LOG_LEVEL",
    "APP_LOG_TO_FILE",
    "APP_ALLOW_PRIVATE_LLM_NETWORK",
    "APP_DISABLE_SCHEDULER",
    "APP_GITHUB_API_BASE",
    "APP_GITHUB_WEB_BASE",
    "APP_GITHUB_OAUTH_BASE",
    "APP_GITHUB_RAW_BASE",
    "FRONTEND_DIST",
}


def _env_str(name: str) -> str | None:
    raw = os.environ.get(name)
    if raw is None:
        return None
    if raw.strip() == "":
        return None
    return raw.strip()


def _env_int(name: str, default: int) -> int:
    raw = _env_str(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = _env_str(name)
    if raw is None:
        return default
    return raw.lower() in {"1", "true", "yes", "on"}


@dataclass
class AppSettings:
    """应用启动参数；测试可直接构造并传给 ``create_app``。"""

    host: str = "0.0.0.0"
    port: int = 8000
    data_dir: Path = field(default_factory=lambda: REPO_ROOT / "data")
    # 管理员密码来源（优先级：hash > plain > DB 存储 > 自动生成）
    admin_password: str | None = None
    admin_password_hash: str | None = None
    admin_password_file: Path | None = None
    totp_file: Path | None = None
    master_key: str | None = None
    public_base_url: str | None = None
    timezone: str = "Asia/Shanghai"
    log_level: str = "INFO"
    log_to_file: bool = True
    frontend_dist: Path | None = None
    seed_settings: dict[str, str] = field(default_factory=dict)
    start_scheduler: bool = True
    allow_private_llm: bool = False
    # 内部出站地址改写（测试 / 自建镜像）
    github_api_base: str = "https://api.github.com"
    github_web_base: str = "https://github.com"
    github_oauth_base: str = "https://github.com"
    github_raw_base: str = "https://raw.githubusercontent.com"
    iconify_api_base: str = "https://api.iconify.design"
    # 测试注入点
    github_transport: Any = None
    llm_transport: Any = None
    icon_transport: Any = None
    git_ls_remote_hook: Any = None

    def __post_init__(self) -> None:
        self.data_dir = Path(self.data_dir)
        if self.admin_password_file is None:
            self.admin_password_file = self.data_dir / "admin_password"
        else:
            self.admin_password_file = Path(self.admin_password_file)
        if self.totp_file is None:
            self.totp_file = self.data_dir / "totp_secret"
        else:
            self.totp_file = Path(self.totp_file)
        if self.frontend_dist is not None:
            self.frontend_dist = Path(self.frontend_dist)
        for attr in ("github_api_base", "github_web_base", "github_oauth_base", "github_raw_base"):
            value = getattr(self, attr)
            if isinstance(value, str):
                setattr(self, attr, value.rstrip("/"))

    @classmethod
    def from_env(cls) -> "AppSettings":
        """从环境变量加载启动配置。"""

        from .settings_specs import SETTING_SPECS  # 延迟导入避免循环

        data_dir = _env_str("APP_DATA_DIR")
        seed: dict[str, str] = {}
        for key, spec in SETTING_SPECS.items():
            if spec.secret:
                continue
            env_name = "APP_" + key.upper()
            if env_name in BOOTSTRAP_ENV_NAMES and key != "public_base_url":
                continue
            raw = os.environ.get(env_name)
            if raw is not None and raw.strip() != "":
                seed[key] = raw
        tz = _env_str("APP_TZ") or "Asia/Shanghai"
        if "timezone" not in seed:
            seed["timezone"] = _env_str("APP_TIMEZONE") or tz
        public_base_url = _env_str("APP_PUBLIC_BASE_URL")
        if public_base_url:
            seed["public_base_url"] = public_base_url
        frontend_dist = _env_str("FRONTEND_DIST")
        return cls(
            host=_env_str("APP_HOST") or "0.0.0.0",
            port=_env_int("APP_PORT", 8000),
            data_dir=Path(data_dir) if data_dir else REPO_ROOT / "data",
            admin_password=os.environ.get("APP_PASSWORD") or None,
            admin_password_hash=_env_str("APP_PASSWORD_HASH"),
            admin_password_file=Path(_env_str("APP_PASSWORD_FILE")) if _env_str("APP_PASSWORD_FILE") else None,
            totp_file=Path(_env_str("APP_TOTP_FILE")) if _env_str("APP_TOTP_FILE") else None,
            master_key=_env_str("APP_MASTER_KEY"),
            public_base_url=public_base_url,
            timezone=tz,
            log_level=(_env_str("APP_LOG_LEVEL") or "INFO").upper(),
            log_to_file=_env_bool("APP_LOG_TO_FILE", True),
            frontend_dist=Path(frontend_dist) if frontend_dist else None,
            seed_settings=seed,
            start_scheduler=not _env_bool("APP_DISABLE_SCHEDULER", False),
            allow_private_llm=_env_bool("APP_ALLOW_PRIVATE_LLM_NETWORK", False),
            github_api_base=_env_str("APP_GITHUB_API_BASE") or "https://api.github.com",
            github_web_base=_env_str("APP_GITHUB_WEB_BASE") or "https://github.com",
            github_oauth_base=_env_str("APP_GITHUB_OAUTH_BASE") or "https://github.com",
            github_raw_base=_env_str("APP_GITHUB_RAW_BASE") or "https://raw.githubusercontent.com",
        )

    def resolve_frontend_dist(self) -> Path | None:
        """按 FRONTEND_DIST / 镜像内 /app/static / 仓库 frontend/dist 顺序探测静态目录。"""

        candidates: list[Path] = []
        if self.frontend_dist is not None:
            candidates.append(self.frontend_dist)
        candidates.extend(
            [
                Path("/app/static"),
                REPO_ROOT / "frontend" / "dist",
                Path(__file__).resolve().parents[3] / "frontend" / "dist",
            ]
        )
        for candidate in candidates:
            try:
                if candidate.is_dir():
                    return candidate
            except OSError:  # pragma: no cover
                continue
        return None
