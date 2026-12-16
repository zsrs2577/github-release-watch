"""应用运行时：配置、加密、数据库、限速器与引导初始化。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from ..core.config import AppSettings
from ..core.crypto import CryptoBox, load_crypto
from ..core.logging import detach_log_dir, get_logger, register_secret, setup_logging
from ..core.ratelimit import RateLimiter
from ..db.engine import (
    SessionScope,
    create_engine_for,
    make_session_factory,
    session_scope,
)
from ..db.migrations import apply_migrations
from ..version import get_version

logger = get_logger("runtime")


@dataclass
class AppRuntime:
    config: AppSettings
    crypto: CryptoBox
    engine: Engine
    session_factory: sessionmaker[Session]
    version: str = field(default_factory=get_version)
    rate_limiter: RateLimiter = field(default_factory=RateLimiter)
    frontend_dist: Path | None = None
    scheduler: Any = None

    def session(self) -> SessionScope:
        return session_scope(self.session_factory)

    def new_session(self) -> Session:
        return self.session_factory()


def build_runtime(config: AppSettings, *, initialize: bool = True) -> AppRuntime:
    """创建运行时：日志 → 数据目录 → 主密钥 → 迁移 → 设置种子 → 管理员密码/TOTP。"""

    data_dir = Path(config.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    log_dir = data_dir / "logs" if config.log_to_file else None
    setup_logging(config.log_level, log_dir)
    register_secret(config.master_key)
    register_secret(config.admin_password)
    register_secret(config.admin_password_hash)

    crypto = load_crypto(data_dir, config.master_key)
    engine = create_engine_for(data_dir)
    apply_migrations(engine)
    factory = make_session_factory(engine)
    runtime = AppRuntime(
        config=config,
        crypto=crypto,
        engine=engine,
        session_factory=factory,
        version=get_version(),
        frontend_dist=config.resolve_frontend_dist(),
    )
    if initialize:
        from . import auth, settings as settings_service

        settings_service.seed_settings_from_env(runtime)
        with runtime.session() as db:
            auth.initialize_admin_password(db, runtime)
            auth.initialize_totp(db, runtime)
    return runtime


def teardown_runtime(runtime: AppRuntime | None) -> None:
    if runtime is None:
        return
    try:
        runtime.engine.dispose()
    except Exception:  # pragma: no cover
        pass
    if runtime.config.log_to_file:
        detach_log_dir(runtime.config.data_dir / "logs")


def runtime_from_config(config: AppSettings | None = None, *, initialize: bool = True) -> AppRuntime:
    return build_runtime(config or AppSettings.from_env(), initialize=initialize)
