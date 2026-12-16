"""管理员密码、TOTP、会话、CSRF、elevate 与登录限速。"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from ..core.config import AppSettings
from ..core.crypto import CryptoError, read_secret_file, write_private_file
from ..core.errors import AppError, elevate_required
from ..core.logging import get_logger, register_secret
from ..core.passwords import (
    generate_password,
    hash_password,
    is_argon2_hash,
    verify_password,
)
from ..core.ratelimit import RateLimiter
from ..core.timeutil import to_iso, utcnow
from ..core.totp import TOTP_STEP_SECONDS, ensure_totp_secret, read_totp_secret, reset_totp_secret
from ..db.models import AuthState, SessionRecord
from . import secrets as secrets_service
from . import settings as settings_service

logger = get_logger("auth")

COOKIE_NAME = "rw_session"


class AuthError(Exception):
    """认证/验证失败基类。"""


class InvalidCredentials(AuthError):
    """密码或 TOTP 校验失败（统一文案）。"""


class TotpReplay(AuthError):
    """TOTP 被重放。"""


# ---------------------------------------------------------------------------
# auth_state / 管理员密码
# ---------------------------------------------------------------------------


def get_or_create_auth_state(db: Session) -> AuthState:
    state = db.get(AuthState, 1)
    if state is None:
        state = AuthState(
            id=1,
            totp_last_used_step=None,
            password_hash=None,
            password_fingerprint=None,
            updated_at=utcnow(),
        )
        db.add(state)
        db.flush()
    return state


def password_source(config: AppSettings, state: AuthState) -> str:
    if config.admin_password_hash:
        return "env_hash"
    if config.admin_password:
        return "env_plain"
    return "stored"


def compute_password_fingerprint(runtime: Any, state: AuthState) -> str:
    source = password_source(runtime.config, state)
    if source == "env_hash":
        material = "env_hash:" + (runtime.config.admin_password_hash or "")
    elif source == "env_plain":
        material = "env_plain:" + (runtime.config.admin_password or "")
    else:
        material = "stored:" + (state.password_hash or "")
    return hmac.new(runtime.crypto.master_key, ("admin-password-fingerprint:" + material).encode("utf-8"), hashlib.sha256).hexdigest()


def revoke_all_sessions(db: Session, *, except_session_id: str | None = None) -> int:
    now = utcnow()
    statement = update(SessionRecord).where(SessionRecord.revoked_at.is_(None))
    if except_session_id:
        statement = statement.where(SessionRecord.id != except_session_id)
    result = db.execute(statement.values(revoked_at=now))
    return int(result.rowcount or 0)


def get_admin_password_file_content(runtime: Any) -> str | None:
    return read_secret_file(runtime.config.admin_password_file)


def initialize_admin_password(db: Session, runtime: Any) -> None:
    """启动时解析管理员密码来源、必要时生成并撤销失效会话。"""

    config = runtime.config
    state = get_or_create_auth_state(db)
    source = password_source(config, state)
    if source == "env_hash":
        if not is_argon2_hash(config.admin_password_hash):
            raise RuntimeError("APP_PASSWORD_HASH 必须是 Argon2 哈希")
    elif source == "env_plain":
        plain = config.admin_password or ""
        if len(plain) < 12:
            raise RuntimeError("APP_PASSWORD 长度不足 12，拒绝启动")
        register_secret(plain)
    else:
        if not state.password_hash:
            generated = generate_password()
            write_private_file(config.admin_password_file, generated + "\n")
            state.password_hash = hash_password(generated)
            register_secret(generated)
            logger.info(
                "已生成管理员密码并写入 %s（权限 0600）；请登录后妥善保存或使用 CLI 查看",
                config.admin_password_file,
            )
    fingerprint = compute_password_fingerprint(runtime, state)
    if state.password_fingerprint and state.password_fingerprint != fingerprint:
        revoked = revoke_all_sessions(db)
        logger.info("管理员密码来源或哈希已变化，已撤销全部会话（%d 个）", revoked)
    state.password_fingerprint = fingerprint
    state.updated_at = utcnow()
    db.flush()


def initialize_totp(db: Session, runtime: Any) -> None:
    """确保 TOTP 密钥存在；新生成时撤销旧会话并重置防重放步骤。"""

    secret, created = ensure_totp_secret(runtime.config.totp_file)
    register_secret(secret)
    state = get_or_create_auth_state(db)
    if created:
        state.totp_last_used_step = None
        state.updated_at = utcnow()
        revoked = revoke_all_sessions(db)
        logger.info("TOTP 已初始化，请通过 CLI totp show 查看（密钥不写入日志）；撤销会话 %d 个", revoked)
    else:
        state.updated_at = utcnow()
    db.flush()


def reset_totp(runtime: Any, db: Session) -> str:
    """重置 TOTP 密钥并撤销全部会话（CLI 使用）。"""

    secret = reset_totp_secret(runtime.config.totp_file)
    register_secret(secret)
    state = get_or_create_auth_state(db)
    state.totp_last_used_step = None
    state.updated_at = utcnow()
    revoke_all_sessions(db)
    db.flush()
    return secret


def verify_admin_password(db: Session, runtime: Any, plain: str) -> bool:
    """按当前来源校验管理员密码。"""

    config = runtime.config
    state = get_or_create_auth_state(db)
    source = password_source(config, state)
    if not isinstance(plain, str) or not plain:
        return False
    if source == "env_plain":
        return hmac.compare_digest(plain, config.admin_password or "")
    if source == "env_hash":
        return verify_password(config.admin_password_hash, plain)
    return verify_password(state.password_hash, plain)


def rotate_admin_password(db: Session, runtime: Any) -> str:
    """生成新管理员密码（仅非环境变量模式），写 0600 文件并撤销全部会话。"""

    state = get_or_create_auth_state(db)
    if password_source(runtime.config, state) != "stored":
        raise AppError(
            409,
            "PASSWORD_ENV_OVERRIDE",
            "管理员密码由环境变量提供，无法在页面生成；请修改 APP_PASSWORD / APP_PASSWORD_HASH 后重启",
        )
    generated = generate_password()
    write_private_file(runtime.config.admin_password_file, generated + "\n")
    register_secret(generated)
    state.password_hash = hash_password(generated)
    state.password_fingerprint = compute_password_fingerprint(runtime, state)
    state.updated_at = utcnow()
    revoke_all_sessions(db)
    db.flush()
    logger.info("管理员密码已重置并写入 %s（权限 0600），全部会话已撤销", runtime.config.admin_password_file)
    return generated


def password_meta(db: Session, runtime: Any) -> dict[str, Any]:
    state = get_or_create_auth_state(db)
    source = password_source(runtime.config, state)
    return {
        "password_source": source,
        "password_env_override": source in ("env_plain", "env_hash"),
        "password_rotate_allowed": source == "stored",
        "password_file_exists": runtime.config.admin_password_file.is_file(),
    }


# ---------------------------------------------------------------------------
# TOTP 校验（±1 步 + 防重放）
# ---------------------------------------------------------------------------


def verify_totp(db: Session, runtime: Any, code: str) -> bool:
    """校验 6 位 TOTP（允许 ±1 步），并持久化 last_used_step 防重放。"""

    if not isinstance(code, str):
        return False
    cleaned = code.strip().replace(" ", "")
    if len(cleaned) != 6 or not cleaned.isdigit():
        return False
    secret = read_totp_secret(runtime.config.totp_file)
    if not secret:
        return False
    try:
        import pyotp

        totp = pyotp.TOTP(secret)
    except Exception:  # pragma: no cover
        return False
    now_step = int(time.time() // TOTP_STEP_SECONDS)
    matched: int | None = None
    for step in (now_step - 1, now_step, now_step + 1):
        try:
            expected = totp.at(step * TOTP_STEP_SECONDS)
        except Exception:  # pragma: no cover
            continue
        if hmac.compare_digest(expected, cleaned):
            matched = step
            break
    if matched is None:
        return False
    state = get_or_create_auth_state(db)
    if state.totp_last_used_step is not None and matched <= state.totp_last_used_step:
        return False
    state.totp_last_used_step = matched
    state.updated_at = utcnow()
    db.flush()
    return True


def totp_configured(runtime: Any) -> bool:
    return bool(read_totp_secret(runtime.config.totp_file))


# ---------------------------------------------------------------------------
# 会话
# ---------------------------------------------------------------------------


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(
    db: Session,
    runtime: Any,
    *,
    ip: str | None,
    user_agent: str | None,
) -> tuple[SessionRecord, str]:
    token = secrets.token_urlsafe(32)
    now = utcnow()
    session_days = int(settings_service.get_setting(db, "session_days"))
    max_days = int(settings_service.get_setting(db, "session_max_days"))
    elevate_minutes = int(settings_service.get_setting(db, "elevate_minutes"))
    record = SessionRecord(
        id=hash_session_token(token),
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(days=session_days),
        absolute_expires_at=now + timedelta(days=max_days),
        elevated_until=now + timedelta(minutes=elevate_minutes),
        csrf_token=secrets.token_urlsafe(32),
        ip=(ip or None) and str(ip)[:64],
        user_agent=(user_agent or None) and str(user_agent)[:512],
        revoked_at=None,
    )
    if record.expires_at > record.absolute_expires_at:
        record.expires_at = record.absolute_expires_at
    db.add(record)
    db.flush()
    return record, token


def get_session_by_token(db: Session, runtime: Any, token: str | None) -> SessionRecord | None:
    """按 Cookie token 取有效会话；活跃时滑动续期。"""

    if not token:
        return None
    record = db.get(SessionRecord, hash_session_token(token))
    if record is None or record.revoked_at is not None:
        return None
    now = utcnow()
    if now >= record.expires_at or now >= record.absolute_expires_at:
        return None
    session_days = int(settings_service.get_setting(db, "session_days"))
    new_expires = min(now + timedelta(days=session_days), record.absolute_expires_at)
    changed = False
    if new_expires > record.expires_at:
        record.expires_at = new_expires
        changed = True
    if (now - record.last_seen_at).total_seconds() >= 1:
        record.last_seen_at = now
        changed = True
    if changed:
        db.flush()
    return record


def revoke_session(db: Session, record: SessionRecord) -> None:
    record.revoked_at = utcnow()
    db.flush()


def check_csrf(record: SessionRecord, header_value: str | None) -> bool:
    provided = header_value or ""
    return bool(provided) and hmac.compare_digest(provided, record.csrf_token)


def is_elevated(record: SessionRecord, now: datetime | None = None) -> bool:
    current = now or utcnow()
    return record.elevated_until is not None and record.elevated_until > current


def require_elevated(record: SessionRecord) -> None:
    if not is_elevated(record):
        raise elevate_required()


def elevate(db: Session, record: SessionRecord, totp_code: str, runtime: Any) -> datetime:
    """TOTP 二次验证，成功后延长 elevated_until。"""

    if not verify_totp(db, runtime, totp_code):
        raise InvalidCredentials("验证失败")
    minutes = int(settings_service.get_setting(db, "elevate_minutes"))
    record.elevated_until = utcnow() + timedelta(minutes=minutes)
    record.last_seen_at = utcnow()
    db.flush()
    return record.elevated_until


def session_info(db: Session, runtime: Any, record: SessionRecord) -> dict[str, Any]:
    state = get_or_create_auth_state(db)
    return {
        "authenticated": True,
        "csrf_token": record.csrf_token,
        "elevated_until": to_iso(record.elevated_until) if is_elevated(record) else None,
        "totp_configured": totp_configured(runtime),
        "password_source": password_source(runtime.config, state),
    }


def client_ip(request: Any, trust_proxy: bool) -> str:
    if trust_proxy:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            first = forwarded.split(",")[0].strip()
            if first:
                return first[:64]
    client = getattr(request, "client", None)
    host = getattr(client, "host", None) if client is not None else None
    return (host or "unknown")[:64]


def effective_scheme(request: Any, trust_proxy: bool) -> str:
    scheme = request.url.scheme
    if trust_proxy:
        forwarded = request.headers.get("x-forwarded-proto")
        if forwarded:
            first = forwarded.split(",")[0].strip().lower()
            if first in ("http", "https"):
                return first
    return scheme


def public_base_url(db: Session, request: Any) -> str:
    configured = str(settings_service.get_setting(db, "public_base_url") or "").strip().rstrip("/")
    if configured:
        return configured
    trust = bool(settings_service.get_setting(db, "trust_proxy_headers"))
    scheme = effective_scheme(request, trust)
    host = request.headers.get("host") or request.url.netloc
    if trust:
        forwarded_host = request.headers.get("x-forwarded-host")
        if forwarded_host:
            host = forwarded_host.split(",")[0].strip()
    return f"{scheme}://{host}".rstrip("/")


def cookie_secure(db: Session, request: Any) -> bool:
    mode = str(settings_service.get_setting(db, "cookie_secure") or "auto")
    if mode == "always":
        return True
    if mode == "never":
        return False
    configured = str(settings_service.get_setting(db, "public_base_url") or "").strip()
    if configured:
        return configured.lower().startswith("https://")
    trust = bool(settings_service.get_setting(db, "trust_proxy_headers"))
    return effective_scheme(request, trust) == "https"


def login_limiter_key(ip: str, scope: str = "login") -> str:
    return f"{scope}:{ip}"


def check_rate_limit(db: Session, runtime: Any, ip: str, scope: str = "login") -> None:
    limiter: RateLimiter = runtime.rate_limiter
    max_attempts = int(settings_service.get_setting(db, "login_max_attempts"))
    window = int(settings_service.get_setting(db, "login_window_seconds"))
    retry_after = limiter.retry_after(login_limiter_key(ip, scope), max_attempts, window)
    if retry_after is not None:
        raise AppError(
            429,
            "RATE_LIMITED",
            "尝试过于频繁，请稍后再试",
            headers={"Retry-After": str(retry_after)},
        )


def record_rate_limit_failure(db: Session, runtime: Any, ip: str, scope: str = "login") -> None:
    window = int(settings_service.get_setting(db, "login_window_seconds"))
    runtime.rate_limiter.record_failure(login_limiter_key(ip, scope), window)


def reset_rate_limit(runtime: Any, ip: str, scope: str = "login") -> None:
    runtime.rate_limiter.reset(login_limiter_key(ip, scope))
