"""GitHub 关键站点连通性测试（供设置页测试按钮使用）。"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlsplit

import httpx

from ..core.errors import validation_error
from ..core.logging import get_logger
from ..core.settings_specs import SETTING_SPECS
from ..core.timeutil import to_iso, utcnow
from . import github, github_oauth, secrets as secrets_service, settings as settings_service

logger = get_logger("github_health")

TEST_REPO_OWNER = "octocat"
TEST_REPO_NAME = "Hello-World"


def mask_proxy(proxy: str | None) -> str | None:
    """返回隐藏凭据的代理展示值。"""

    text = str(proxy or "").strip()
    if not text:
        return None
    try:
        parts = urlsplit(text)
    except ValueError:
        return "<无效代理地址>"
    if parts.username or parts.password:
        netloc = parts.hostname or ""
        if parts.port:
            netloc += f":{parts.port}"
        netloc = f"***:***@{netloc}"
    else:
        netloc = parts.netloc
    return f"{parts.scheme}://{netloc}{parts.path}" if parts.scheme or parts.path else text


def resolve_test_proxy(
    db: Any,
    runtime: Any,
    proxy_override: str | None,
) -> tuple[str | None, bool]:
    """返回测试使用的代理与是否来自表单覆盖；空字符串表示直连。"""

    values = settings_service.get_effective_values(db)
    if proxy_override is None:
        return github.resolve_proxy(values), False
    raw = proxy_override.strip()
    try:
        parsed = settings_service.parse_value(
            SETTING_SPECS["github_proxy"],
            raw,
            allow_private_llm=runtime.config.allow_private_llm,
        )
    except (ValueError, TypeError) as exc:
        raise validation_error(f"proxy 校验失败：{exc}") from None
    return (parsed or None), True


def _check_http(
    client: httpx.Client,
    *,
    key: str,
    label: str,
    url: str,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    started = time.monotonic()
    status_code: int | None = None
    try:
        response = client.get(url, headers=headers)
        status_code = response.status_code
        latency = int((time.monotonic() - started) * 1000)
        ok = 200 <= response.status_code < 400
        error = None
        if not ok:
            preview = github.sanitize_message(response.text, limit=120)
            error = f"HTTP {response.status_code}" + (f": {preview}" if preview else "")
        return {
            "key": key,
            "label": label,
            "url": url,
            "ok": ok,
            "status_code": status_code,
            "latency_ms": latency,
            "error": error,
        }
    except httpx.TimeoutException as exc:
        return {
            "key": key,
            "label": label,
            "url": url,
            "ok": False,
            "status_code": None,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "error": f"请求超时: {github.sanitize_message(exc)}",
        }
    except httpx.HTTPError as exc:
        return {
            "key": key,
            "label": label,
            "url": url,
            "ok": False,
            "status_code": None,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "error": f"网络错误: {github.sanitize_message(exc)}",
        }


def test_connectivity(
    db: Any,
    runtime: Any,
    *,
    proxy_override: str | None = None,
    timeout_seconds: int | None = None,
) -> dict[str, Any]:
    """测试 GitHub API / 网页 / Raw / git 四个关键路径；逐项返回结果。"""

    values = settings_service.get_effective_values(db)
    timeout = float(timeout_seconds or values.get("github_request_timeout_seconds", 20))
    timeout = max(5.0, min(120.0, timeout))
    proxy, from_override = resolve_test_proxy(db, runtime, proxy_override)
    token = secrets_service.get_secret_value(db, runtime, github_oauth.TOKEN_SECRET_NAME)
    # 网络请求期间不持有 SQLite 事务，避免阻塞调度器与会话写入。
    db.commit()

    config = runtime.config
    api_url = f"{config.github_api_base}/rate_limit"
    web_url = f"{config.github_web_base}/robots.txt"
    raw_url = f"{config.github_raw_base}/github/gitignore/HEAD/README.md"
    checks: list[dict[str, Any]] = []
    client = github.build_http_client(
        runtime,
        proxy=proxy,
        timeout=timeout,
        interval=github.request_interval(values),
    )
    try:
        api_check = _check_http(
            client,
            key="api",
            label="GitHub API",
            url=api_url,
            headers=github.auth_headers(token),
        )
        if token and api_check["status_code"] == 401:
            retry = _check_http(
                client,
                key="api",
                label="GitHub API",
                url=api_url,
                headers=github.auth_headers(None),
            )
            if retry["ok"]:
                retry["detail"] = "OAuth 授权已失效，匿名 API 可用"
            api_check = retry
        checks.append(api_check)
        checks.append(
            _check_http(
                client,
                key="web",
                label="GitHub 网页",
                url=web_url,
                headers={"Accept": "text/html,application/xhtml+xml"},
            )
        )
        checks.append(
            _check_http(
                client,
                key="raw",
                label="Raw 内容",
                url=raw_url,
                headers={"Accept": "text/plain"},
            )
        )
    finally:
        client.close()

    started = time.monotonic()
    git_url = f"{config.github_web_base}/{TEST_REPO_OWNER}/{TEST_REPO_NAME}"
    tags, detail = github.git_ls_remote(
        runtime,
        TEST_REPO_OWNER,
        TEST_REPO_NAME,
        proxy=proxy,
        timeout=timeout,
        interval=github.request_interval(values),
    )
    git_ok = tags is not None
    checks.append(
        {
            "key": "git",
            "label": "git ls-remote",
            "url": git_url,
            "ok": git_ok,
            "status_code": None,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "error": None if git_ok else github.sanitize_message(detail or "git ls-remote 失败"),
            "detail": None if not git_ok else github.sanitize_message(detail or "") or None,
        }
    )

    ok = all(item["ok"] for item in checks)
    result = {
        "ok": ok,
        "proxy": mask_proxy(proxy),
        "proxy_from_form": from_override,
        "timeout_seconds": int(timeout),
        "checked_at": to_iso(utcnow()),
        "checks": checks,
    }
    logger.info(
        "GitHub 连通性测试：%s（%s）",
        "全部通过" if ok else "存在失败项",
        ", ".join(f"{item['key']}={'ok' if item['ok'] else 'fail'}" for item in checks),
    )
    return result
