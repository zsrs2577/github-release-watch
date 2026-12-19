"""GitHub OAuth 弹窗授权：HMAC state 绑定会话、换取 token、加密保存与状态查询。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..core.logging import get_logger
from ..core.timeutil import parse_iso, to_iso, utcnow
from . import auth, secrets as secrets_service, settings as settings_service
from .github import build_http_client, resolve_proxy, sanitize_message, request_http

logger = get_logger("github_oauth")

TOKEN_SECRET_NAME = "github_oauth_token"
REFRESH_SECRET_NAME = "github_oauth_refresh_token"
CLIENT_SECRET_NAME = "github_oauth_client_secret"
STATE_TTL_SECONDS = 600
REFRESH_SKEW_SECONDS = 300


class OAuthError(Exception):
    """GitHub 授权流程错误（消息可展示给用户，不含敏感值）。"""


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padded = text + "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _state_key(runtime: Any) -> bytes:
    return hmac.new(runtime.crypto.master_key, b"github-oauth-state-v1", hashlib.sha256).digest()


def build_oauth_state(
    runtime: Any,
    session_id: str,
    *,
    ttl_seconds: int = STATE_TTL_SECONDS,
    now_epoch: int | None = None,
) -> tuple[str, datetime]:
    """生成绑定会话、10 分钟过期的 HMAC state（不依赖额外表）。"""

    exp = int(now_epoch if now_epoch is not None else time.time()) + int(ttl_seconds)
    payload = {"sid": session_id, "exp": exp, "nonce": secrets.token_hex(8)}
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body = _b64url_encode(raw)
    signature = _b64url_encode(hmac.new(_state_key(runtime), body.encode("ascii"), hashlib.sha256).digest())
    state = f"{body}.{signature}"
    expires = datetime.fromtimestamp(exp, tz=timezone.utc).replace(tzinfo=None)
    return state, expires


def verify_oauth_state(runtime: Any, state: str | None, session_id: str | None) -> None:
    """校验 state 签名、过期时间与会话绑定；失败抛 OAuthError。"""

    if not state or "." not in state:
        raise OAuthError("state 无效")
    body, signature = state.rsplit(".", 1)
    expected = _b64url_encode(hmac.new(_state_key(runtime), body.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(signature, expected):
        raise OAuthError("state 校验失败")
    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise OAuthError("state 无效") from None
    if not isinstance(payload, dict):
        raise OAuthError("state 无效")
    if int(payload.get("exp") or 0) < int(time.time()):
        raise OAuthError("state 已过期，请重新发起授权")
    if not session_id or payload.get("sid") != session_id:
        raise OAuthError("state 与当前会话不匹配")


def callback_url(db: Session, request: Any) -> str:
    return auth.public_base_url(db, request) + "/api/github/oauth/callback"


def oauth_status(db: Session, runtime: Any, callback: str) -> dict[str, Any]:
    values = settings_service.get_effective_values(db)
    configured = bool(values.get("github_oauth_client_id")) and secrets_service.has_secret(
        db, CLIENT_SECRET_NAME
    )
    connected = secrets_service.has_secret(db, TOKEN_SECRET_NAME)
    meta = secrets_service.get_secret_meta(db, TOKEN_SECRET_NAME) if connected else {}
    return {
        "configured": configured,
        "connected": connected,
        "login": meta.get("login") if connected else None,
        "avatar_url": meta.get("avatar_url") if connected else None,
        "scopes": meta.get("scopes") if connected else None,
        "connected_at": meta.get("connected_at") if connected else None,
        "expires_at": meta.get("expires_at") if connected else None,
        "refresh_supported": connected and secrets_service.has_secret(db, REFRESH_SECRET_NAME),
        "callback_url": callback,
    }


def start_authorization(
    db: Session,
    runtime: Any,
    request: Any,
    session: Any,
) -> dict[str, Any]:
    """生成 GitHub authorize URL；未配置 client id/secret 时 409。"""

    values = settings_service.get_effective_values(db)
    client_id = str(values.get("github_oauth_client_id") or "").strip()
    if not client_id or not secrets_service.has_secret(db, CLIENT_SECRET_NAME):
        raise AppError(
            409,
            "GITHUB_OAUTH_NOT_CONFIGURED",
            "GitHub OAuth 未配置：请先在设置页填写 Client ID 与 Client Secret",
        )
    redirect_uri = callback_url(db, request)
    state, expires = build_oauth_state(runtime, session.id)
    scopes = str(values.get("github_oauth_scopes") or "").strip()
    params: dict[str, str] = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "allow_signup": "false",
    }
    if scopes:
        params["scope"] = scopes
    authorize_base = runtime.config.github_oauth_base.rstrip("/") + "/login/oauth/authorize"
    return {
        "authorize_url": f"{authorize_base}?{urlencode(params)}",
        "state_expires_at": to_iso(expires),
    }


def _exchange_code(
    runtime: Any,
    *,
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
    proxy: str | None,
    timeout: float,
    retries: int,
) -> dict[str, Any]:
    """用 code 换 token；返回 GitHub 响应（含可选的 refresh_token 与 expires_in）。"""

    token_url = runtime.config.github_oauth_base.rstrip("/") + "/login/oauth/access_token"
    with build_http_client(runtime, proxy=proxy, timeout=timeout) as client:
        response = request_http(
            client,
            "POST",
            token_url,
            retries=retries,
            headers={"Accept": "application/json", "User-Agent": "github-release-watch/0.1"},
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
            },
        )
        try:
            data = response.json()
        except ValueError:
            raise OAuthError("GitHub 授权失败（响应格式异常）") from None
        if not isinstance(data, dict) or not data.get("access_token"):
            error = data.get("error_description") or data.get("error") if isinstance(data, dict) else ""
            raise OAuthError("GitHub 授权失败" + (f"：{sanitize_message(error, 120)}" if error else ""))
        return {
            "access_token": str(data["access_token"]),
            "scope": str(data.get("scope") or ""),
            "refresh_token": str(data["refresh_token"]) if data.get("refresh_token") else None,
            "expires_in": _positive_int(data.get("expires_in")),
            "refresh_token_expires_in": _positive_int(data.get("refresh_token_expires_in")),
        }


def _positive_int(value: Any) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _refresh_access_token(
    runtime: Any,
    *,
    client_id: str,
    client_secret: str,
    refresh_token: str,
    proxy: str | None,
    timeout: float,
    retries: int,
) -> dict[str, Any]:
    """用 refresh token 换新 access token；OAuth 明确拒绝时抛 OAuthError，网络错误向上抛出。"""

    token_url = runtime.config.github_oauth_base.rstrip("/") + "/login/oauth/access_token"
    with build_http_client(runtime, proxy=proxy, timeout=timeout) as client:
        response = request_http(
            client,
            "POST",
            token_url,
            retries=retries,
            headers={"Accept": "application/json", "User-Agent": "github-release-watch/0.1"},
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
            accept_statuses=(400, 401),
        )
    try:
        data = response.json()
    except ValueError:
        raise OAuthError("GitHub 授权续期失败（响应格式异常）") from None
    if not isinstance(data, dict) or not data.get("access_token"):
        error = data.get("error_description") or data.get("error") if isinstance(data, dict) else ""
        raise OAuthError("GitHub 授权续期失败" + (f"：{sanitize_message(error, 120)}" if error else ""))
    return data


def _clear_oauth_tokens(runtime: Any) -> bool:
    """清除 access/refresh token（调用方保证不处于需要保留事务的网络请求中）。"""

    with runtime.session() as db:
        removed = invalidate_access_token(db, runtime)
    return removed


def invalidate_access_token(db: Session, runtime: Any) -> bool:
    """删除已失效的 access token 与 refresh token，使后续请求回退到匿名接口。"""

    removed = False
    for name in (TOKEN_SECRET_NAME, REFRESH_SECRET_NAME):
        if secrets_service.delete_secret(db, name):
            removed = True
    if removed:
        logger.warning("GitHub OAuth 授权已失效，已清除本地 token；需要时请在设置页重新连接 GitHub")
        db.flush()
    return removed


def ensure_valid_access_token(runtime: Any) -> str | None:
    """返回可用 access token；临近过期时用 refresh token 自动续期，失效时清理并回退匿名。"""

    with runtime.session() as db:
        token = secrets_service.get_secret_value(db, runtime, TOKEN_SECRET_NAME, touch=True)
        if not token:
            return None
        meta = secrets_service.get_secret_meta(db, TOKEN_SECRET_NAME)
        expires_at = parse_iso(meta.get("expires_at"))
        if expires_at is None:
            # 旧版授权或不过期的 OAuth App：沿用现有 token，401 时由抓取链路自动回退匿名接口。
            return token
        if utcnow() < expires_at - timedelta(seconds=REFRESH_SKEW_SECONDS):
            return token
        refresh_token = secrets_service.get_secret_value(db, runtime, REFRESH_SECRET_NAME)
        if not refresh_token:
            logger.warning("GitHub OAuth access token 即将过期且没有 refresh token，已清除授权并回退匿名接口")
            invalidate_access_token(db, runtime)
            return None
        values = settings_service.get_effective_values(db)
        client_id = str(values.get("github_oauth_client_id") or "").strip()
        client_secret = secrets_service.get_secret_value(db, runtime, CLIENT_SECRET_NAME)
        proxy = resolve_proxy(values)
        timeout = float(values.get("github_request_timeout_seconds", 20))
        retries = int(values.get("github_request_retries", 2))
    if not client_id or not client_secret:
        logger.warning("GitHub OAuth 客户端配置不完整，无法续期；本次回退匿名接口")
        return None
    try:
        data = _refresh_access_token(
            runtime,
            client_id=client_id,
            client_secret=client_secret,
            refresh_token=refresh_token,
            proxy=proxy,
            timeout=timeout,
            retries=retries,
        )
    except OAuthError as exc:
        logger.warning("GitHub OAuth 续期被拒绝，已清除授权：%s", sanitize_message(exc))
        _clear_oauth_tokens(runtime)
        return None
    except Exception as exc:  # noqa: BLE001 - 网络类错误保留凭据，下次抓取再续期
        logger.warning("GitHub OAuth 续期暂不可用（保留凭据）：%s", sanitize_message(exc))
        return None
    new_access = str(data["access_token"])
    new_refresh = str(data["refresh_token"]) if data.get("refresh_token") else None
    expires_in = _positive_int(data.get("expires_in"))
    refresh_expires_in = _positive_int(data.get("refresh_token_expires_in"))
    now = utcnow()
    with runtime.session() as db:
        merged = secrets_service.get_secret_meta(db, TOKEN_SECRET_NAME)
        merged["token_refreshed_at"] = to_iso(now)
        if expires_in:
            merged["expires_at"] = to_iso(now + timedelta(seconds=expires_in))
        else:
            merged.pop("expires_at", None)
        if refresh_expires_in:
            merged["refresh_token_expires_at"] = to_iso(now + timedelta(seconds=refresh_expires_in))
        if data.get("scope"):
            merged["scopes"] = str(data["scope"])
        secrets_service.set_secret(db, runtime, TOKEN_SECRET_NAME, new_access, meta=merged)
        if new_refresh:
            secrets_service.set_secret(
                db,
                runtime,
                REFRESH_SECRET_NAME,
                new_refresh,
                meta={"expires_at": merged.get("refresh_token_expires_at")},
            )
        db.flush()
    logger.info("GitHub OAuth access token 已自动续期")
    return new_access


def handle_callback(
    db: Session,
    runtime: Any,
    request: Any,
    *,
    code: str | None,
    state: str | None,
    error: str | None,
    session: Any,
) -> dict[str, Any]:
    """处理 GitHub 回调：校验 state、换 token、取用户信息并加密保存。"""

    if session is None:
        raise OAuthError("当前会话无效，请重新登录后再连接 GitHub")
    verify_oauth_state(runtime, state, session.id)
    if error:
        raise OAuthError("GitHub 授权被取消或失败")
    if not code:
        raise OAuthError("缺少授权 code")
    values = settings_service.get_effective_values(db)
    client_id = str(values.get("github_oauth_client_id") or "").strip()
    client_secret = secrets_service.get_secret_value(db, runtime, CLIENT_SECRET_NAME)
    if not client_id or not client_secret:
        raise OAuthError("GitHub OAuth 尚未配置完整")
    redirect_uri = callback_url(db, request)
    timeout = float(values.get("github_request_timeout_seconds", 20))
    retries = int(values.get("github_request_retries", 2))
    try:
        token_data = _exchange_code(
            runtime,
            client_id=client_id,
            client_secret=client_secret,
            code=code,
            redirect_uri=redirect_uri,
            proxy=resolve_proxy(values),
            timeout=timeout,
            retries=retries,
        )
    except OAuthError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("GitHub OAuth 回调上游失败：%s", sanitize_message(exc))
        raise OAuthError("GitHub 授权失败，请稍后重试") from None
    token = str(token_data["access_token"])
    granted_scope = str(token_data.get("scope") or "")
    login, avatar_url = _fetch_user(runtime, token, proxy=resolve_proxy(values), timeout=timeout, retries=retries)
    now = utcnow()
    meta = {
        "login": login,
        "avatar_url": avatar_url,
        "scopes": granted_scope or str(values.get("github_oauth_scopes") or ""),
        "connected_at": to_iso(now),
    }
    expires_in = _positive_int(token_data.get("expires_in"))
    refresh_expires_in = _positive_int(token_data.get("refresh_token_expires_in"))
    if expires_in:
        meta["expires_at"] = to_iso(now + timedelta(seconds=expires_in))
    if refresh_expires_in:
        meta["refresh_token_expires_at"] = to_iso(now + timedelta(seconds=refresh_expires_in))
    secrets_service.set_secret(db, runtime, TOKEN_SECRET_NAME, token, meta=meta)
    refresh_token = token_data.get("refresh_token")
    if refresh_token:
        secrets_service.set_secret(
            db,
            runtime,
            REFRESH_SECRET_NAME,
            str(refresh_token),
            meta={"expires_at": meta.get("refresh_token_expires_at")},
        )
    else:
        secrets_service.delete_secret(db, REFRESH_SECRET_NAME)
    db.flush()
    return meta


def _fetch_user(
    runtime: Any,
    token: str,
    *,
    proxy: str | None,
    timeout: float,
    retries: int,
) -> tuple[str, str | None]:
    api_base = runtime.config.github_api_base.rstrip("/")
    with build_http_client(runtime, proxy=proxy, timeout=timeout) as client:
        response = request_http(
            client,
            "GET",
            f"{api_base}/user",
            retries=retries,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "Authorization": f"Bearer {token}",
                "User-Agent": "github-release-watch/0.1",
            },
        )
    try:
        user = response.json()
    except ValueError:
        raise OAuthError("获取 GitHub 用户信息失败") from None
    login = user.get("login") if isinstance(user, dict) else None
    if not isinstance(login, str) or not login:
        raise OAuthError("获取 GitHub 用户信息失败")
    avatar = user.get("avatar_url") if isinstance(user, dict) else None
    return login, avatar if isinstance(avatar, str) else None


def disconnect(db: Session, runtime: Any) -> bool:
    removed = bool(secrets_service.delete_secret(db, TOKEN_SECRET_NAME))
    if secrets_service.delete_secret(db, REFRESH_SECRET_NAME):
        removed = True
    return removed
