"""LLM 审核：OpenAI 兼容 chat completions、校验重试、缓存、预算与成本核算。"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errors import AppError, validation_error
from ..core.logging import REDACTOR, get_logger
from ..core.settings_specs import SETTING_SPECS
from ..core.timeutil import local_date_str, to_iso, utcnow
from ..db.models import Audit, Job, LlmCache, LlmCall, Release, Repo
from ..prompts.audit_v4 import (
    PROMPT_VERSION,
    SCHEMA_VERSION,
    SUMMARY_PROMPT_VERSION,
    SUMMARY_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
    build_summary_user_prompt,
    build_user_prompt,
)
from ..prompts.about_v1 import (
    PROMPT_VERSION as ABOUT_PROMPT_VERSION,
    SYSTEM_PROMPT as ABOUT_SYSTEM_PROMPT,
    build_user_prompt as build_about_user_prompt,
)
from ..prompts.packages_v1 import (
    PROMPT_VERSION as PACKAGES_PROMPT_VERSION,
    SYSTEM_PROMPT as PACKAGES_SYSTEM_PROMPT,
    build_user_prompt as build_packages_user_prompt,
)
from ..schemas.audit import (
    AuditResult,
    body_has_substantive_changes,
    extract_json_object,
    parse_audit_result,
    parse_cached_result,
    render_draft_md,
)
from ..schemas.about import parse_about_result, validate_about_translation
from ..schemas.packages import parse_packages_result
from . import about as about_service, jobs, search, secrets as secrets_service, settings as settings_service
from .settings import parse_value, validate_llm_base_url

logger = get_logger("llm")


class LLMError(Exception):
    """LLM 相关错误基类。"""


class LLMNotConfigured(LLMError):
    """LLM 未配置完整。"""


class LLMConfigError(LLMError):
    """LLM 配置非法（如 base_url 不合法）。"""


class LLMBudgetExhausted(LLMError):
    """最近 24 小时 token 预算已用尽。"""


class LLMUpstreamError(LLMError):
    """上游调用失败（可重试）。"""


class AuditValidationError(LLMError):
    """模型输出 JSON 校验失败（含一次重试后仍失败）。"""


AUTO_RETRYABLE_AUDIT_FAILURE_PREFIXES = (
    "LLM 输出校验失败",
    "LLM 请求失败",
    "LLM 请求超时",
    "LLM 网络错误",
    "LLM 上游错误",
    "LLM 响应格式异常",
    "LLM 响应内容为空",
)


def is_auto_retryable_audit_failure(error: str | None) -> bool:
    """判断失败是否属于已知、可自动重试的审核错误。"""

    text = (error or "").strip()
    return any(text.startswith(prefix) for prefix in AUTO_RETRYABLE_AUDIT_FAILURE_PREFIXES)


@dataclass
class LLMConfig:
    base_url: str
    api_key: str
    model: str
    temperature: float
    timeout_seconds: int
    max_output_tokens: int
    max_input_chars: int
    retries: int
    auto_audit: bool
    daily_token_budget: int
    price_input_per_million: float
    price_output_per_million: float
    proxy: str
    allow_private: bool = False

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.model and self.api_key)


@dataclass
class LLMResponse:
    content: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float
    latency_ms: int
    model: str
    finish_reason: str | None = None


def _sanitize(value: Any, limit: int = 300) -> str:
    text = str(value or "").replace("\r", " ").replace("\n", " ")
    text = " ".join(text.split())
    text = REDACTOR.redact(text)
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text


def compute_cost(cfg: LLMConfig, prompt_tokens: int, completion_tokens: int) -> float:
    cost = (prompt_tokens / 1_000_000.0) * float(cfg.price_input_per_million or 0.0)
    cost += (completion_tokens / 1_000_000.0) * float(cfg.price_output_per_million or 0.0)
    return round(cost, 8)


def tokens_used_last_24h(db: Session) -> int:
    since = utcnow() - timedelta(hours=24)
    total = db.execute(
        select(func.coalesce(func.sum(LlmCall.prompt_tokens + LlmCall.completion_tokens), 0)).where(
            LlmCall.ts >= since
        )
    ).scalar()
    return int(total or 0)


def budget_exhausted(db: Session) -> bool:
    budget = int(settings_service.get_setting(db, "llm_daily_token_budget") or 0)
    if budget <= 0:
        return False
    return tokens_used_last_24h(db) >= budget


def build_llm_config(db: Session, runtime: Any, overrides: dict[str, Any] | None = None) -> LLMConfig:
    """读取当前 LLM 配置（可带测试覆盖项）。"""

    values = settings_service.get_effective_values(db)
    allow_private = bool(runtime.config.allow_private_llm)
    stored_key = secrets_service.get_secret_value(db, runtime, "llm_api_key")
    overrides = overrides or {}

    def override_value(key: str, setting_key: str, *, allow_empty: bool = False) -> Any:
        if key not in overrides or overrides[key] is None:
            return values[setting_key]
        raw = overrides[key]
        if isinstance(raw, str) and raw.strip() == "" and not allow_empty:
            return values[setting_key]
        spec = SETTING_SPECS[setting_key]
        try:
            return parse_value(spec, raw, allow_private_llm=allow_private)
        except (ValueError, TypeError) as exc:
            raise validation_error(f"{key} 校验失败：{exc}") from None

    base_url = override_value("base_url", "llm_base_url")
    model = override_value("model", "llm_model")
    temperature = override_value("temperature", "llm_temperature")
    timeout_seconds = override_value("timeout_seconds", "llm_timeout_seconds")
    max_output_tokens = override_value("max_output_tokens", "llm_max_output_tokens")
    if "proxy" in overrides and overrides["proxy"] is not None:
        try:
            proxy = parse_value(SETTING_SPECS["llm_proxy"], overrides["proxy"], allow_private_llm=allow_private)
        except (ValueError, TypeError) as exc:
            raise validation_error(f"proxy 校验失败：{exc}") from None
    else:
        proxy = values["llm_proxy"]
    if "api_key" in overrides and overrides["api_key"] is not None:
        raw_key = overrides["api_key"]
        if not isinstance(raw_key, str):
            raise validation_error("api_key 必须是字符串")
        api_key = raw_key.strip() or (stored_key or "")
    else:
        api_key = stored_key or ""
    try:
        base_url = validate_llm_base_url(base_url, allow_private=allow_private)
    except ValueError as exc:
        raise LLMConfigError(str(exc)) from None
    return LLMConfig(
        base_url=base_url,
        api_key=api_key,
        model=model,
        temperature=float(temperature),
        timeout_seconds=int(timeout_seconds),
        max_output_tokens=int(max_output_tokens),
        max_input_chars=int(values["llm_max_input_chars"]),
        retries=int(values["llm_retries"]),
        auto_audit=bool(values["llm_auto_audit"]),
        daily_token_budget=int(values["llm_daily_token_budget"]),
        price_input_per_million=float(values["llm_price_input_per_million"]),
        price_output_per_million=float(values["llm_price_output_per_million"]),
        proxy=proxy,
        allow_private=allow_private,
    )


def _log_call(
    db: Session,
    *,
    purpose: str,
    release_id: int | None,
    model: str | None,
    prompt_version: str | None,
    prompt_tokens: int,
    completion_tokens: int,
    cost_usd: float,
    duration_ms: int,
    status: str,
    error: str | None,
) -> None:
    db.add(
        LlmCall(
            ts=utcnow(),
            purpose=purpose,
            release_id=release_id,
            model=model,
            prompt_version=prompt_version,
            prompt_tokens=int(prompt_tokens or 0),
            completion_tokens=int(completion_tokens or 0),
            cost_usd=float(cost_usd or 0.0),
            duration_ms=int(duration_ms or 0),
            status=status,
            error=error,
        )
    )
    db.commit()


def chat_completion(
    db: Session,
    runtime: Any,
    cfg: LLMConfig,
    messages: list[dict[str, str]],
    *,
    purpose: str,
    release_id: int | None,
    prompt_version: str | None,
    max_tokens: int | None = None,
    retries: int | None = None,
) -> LLMResponse:
    """调用 OpenAI 兼容 ``POST {base_url}/chat/completions``，有限重试并记录 llm_calls。"""

    if not cfg.configured:
        raise LLMNotConfigured("LLM 未配置完整（需要 base_url、model 与 api_key）")
    if runtime.config.allow_private_llm:
        try:
            validate_llm_base_url(cfg.base_url, allow_private=True)
        except ValueError as exc:
            raise LLMConfigError(str(exc)) from None
    else:
        try:
            validate_llm_base_url(cfg.base_url, allow_private=False)
        except ValueError as exc:
            raise LLMConfigError(str(exc)) from None

    url = cfg.base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": cfg.model,
        "messages": messages,
        "temperature": cfg.temperature,
        "max_tokens": int(max_tokens or cfg.max_output_tokens),
    }
    headers = {
        "Authorization": f"Bearer {cfg.api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "github-release-watch/0.1",
    }
    attempts = 1 + max(0, int(cfg.retries if retries is None else retries))
    client_kwargs: dict[str, Any] = {
        "timeout": httpx.Timeout(float(cfg.timeout_seconds)),
        "follow_redirects": False,
    }
    transport = getattr(runtime.config, "llm_transport", None)
    if transport is not None:
        client_kwargs["transport"] = transport
    elif cfg.proxy:
        client_kwargs["proxy"] = cfg.proxy

    last_error = "LLM 请求失败"
    # 网络请求可能持续几十秒；先结束当前 SQLite 事务，避免写锁被占用导致会话更新、
    # 调度器和其他任务全部超时（WAL 下同一时间只能有一个写事务）。
    db.commit()
    with httpx.Client(**client_kwargs) as client:
        for attempt in range(attempts):
            started = time.monotonic()
            try:
                response = client.post(url, json=payload, headers=headers)
            except httpx.TimeoutException as exc:
                last_error = _sanitize(f"LLM 请求超时: {exc}")
                _log_call(
                    db,
                    purpose=purpose,
                    release_id=release_id,
                    model=cfg.model,
                    prompt_version=prompt_version,
                    prompt_tokens=0,
                    completion_tokens=0,
                    cost_usd=0.0,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    status="error",
                    error=last_error,
                )
                if attempt + 1 < attempts:
                    continue
                raise LLMUpstreamError(last_error) from exc
            except httpx.HTTPError as exc:
                last_error = _sanitize(f"LLM 网络错误: {exc}")
                _log_call(
                    db,
                    purpose=purpose,
                    release_id=release_id,
                    model=cfg.model,
                    prompt_version=prompt_version,
                    prompt_tokens=0,
                    completion_tokens=0,
                    cost_usd=0.0,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    status="error",
                    error=last_error,
                )
                if attempt + 1 < attempts:
                    continue
                raise LLMUpstreamError(last_error) from exc
            duration_ms = int((time.monotonic() - started) * 1000)
            if not (200 <= response.status_code < 300):
                preview = _sanitize(response.text, limit=180)
                last_error = f"LLM 上游错误 HTTP {response.status_code}" + (f": {preview}" if preview else "")
                _log_call(
                    db,
                    purpose=purpose,
                    release_id=release_id,
                    model=cfg.model,
                    prompt_version=prompt_version,
                    prompt_tokens=0,
                    completion_tokens=0,
                    cost_usd=0.0,
                    duration_ms=duration_ms,
                    status="error",
                    error=last_error,
                )
                retryable = response.status_code == 429 or 500 <= response.status_code < 600
                if retryable and attempt + 1 < attempts:
                    delay = 0.0
                    header = response.headers.get("retry-after")
                    if header:
                        try:
                            delay = max(0.0, min(float(header), 1.0))
                        except ValueError:
                            delay = 0.0
                    if delay:
                        time.sleep(delay)
                    continue
                raise LLMUpstreamError(last_error)
            try:
                data = response.json()
                content = data["choices"][0]["message"]["content"]
                finish_reason = data["choices"][0].get("finish_reason")
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                last_error = "LLM 响应格式异常（缺少 choices[0].message.content）"
                _log_call(
                    db,
                    purpose=purpose,
                    release_id=release_id,
                    model=cfg.model,
                    prompt_version=prompt_version,
                    prompt_tokens=0,
                    completion_tokens=0,
                    cost_usd=0.0,
                    duration_ms=duration_ms,
                    status="error",
                    error=last_error,
                )
                if attempt + 1 < attempts:
                    continue
                raise LLMUpstreamError(last_error) from exc
            if not isinstance(content, str) or not content.strip():
                last_error = "LLM 响应内容为空"
                _log_call(
                    db,
                    purpose=purpose,
                    release_id=release_id,
                    model=cfg.model,
                    prompt_version=prompt_version,
                    prompt_tokens=0,
                    completion_tokens=0,
                    cost_usd=0.0,
                    duration_ms=duration_ms,
                    status="error",
                    error=last_error,
                )
                if attempt + 1 < attempts:
                    continue
                raise LLMUpstreamError(last_error)
            usage = data.get("usage") if isinstance(data, dict) else None
            usage = usage if isinstance(usage, dict) else {}
            try:
                prompt_tokens = int(usage.get("prompt_tokens") or 0)
                completion_tokens = int(usage.get("completion_tokens") or 0)
            except (TypeError, ValueError):
                prompt_tokens = completion_tokens = 0
            prompt_tokens = max(0, prompt_tokens)
            completion_tokens = max(0, completion_tokens)
            total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))
            cost = compute_cost(cfg, prompt_tokens, completion_tokens)
            _log_call(
                db,
                purpose=purpose,
                release_id=release_id,
                model=cfg.model,
                prompt_version=prompt_version,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                cost_usd=cost,
                duration_ms=duration_ms,
                status="success",
                error=None,
            )
            return LLMResponse(
                content=content,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                cost_usd=cost,
                latency_ms=duration_ms,
                model=str(data.get("model") or cfg.model),
                finish_reason=str(finish_reason) if finish_reason else None,
            )
    raise LLMUpstreamError(last_error)


def truncate_body(body: str, max_chars: int) -> str:
    if len(body) <= max_chars:
        return body
    # 按行截断，避免把最后一条变更说明从中间切断；同时在提示中说明剩余条数，
    # 让模型知道这是不完整原文，而不是“原文就这样”。
    head = body[:max_chars]
    cut = head.rfind("\n")
    if cut > max_chars * 0.6:
        head = head[:cut]
        consumed = cut
    else:
        consumed = max_chars
    remaining_lines = len(body[consumed:].strip().splitlines())
    return (
        f"{head}\n\n…（原文过长，已截断；仍有约 {remaining_lines} 行未展示。"
        "请只整理以上已展示的内容，不要据此推断该版本没有其他变更）"
    )


TRUNCATION_MARKER = "…（原文过长，已截断"


def _looks_truncated_json(content: str) -> bool:
    """粗略判断模型输出是否在 JSON 中途被截断（花括号/方括号未闭合）。"""

    text = (content or "").strip()
    if not text:
        return False
    return text.count("{") > text.count("}") or text.count("[") > text.count("]")


def audit_cache_key(cfg: LLMConfig, body: str) -> str:
    input_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()
    material = f"{PROMPT_VERSION}|{cfg.model}|{input_hash}|{SCHEMA_VERSION}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _apply_result(
    db: Session,
    audit: Audit,
    result: AuditResult,
    *,
    release: Release,
    model: str,
    tokens_in: int,
    tokens_out: int,
    cost_usd: float,
    date_str: str,
) -> None:
    now = utcnow()
    risk = result.risk_dict()
    audit.prompt_version = PROMPT_VERSION
    audit.model = model
    audit.draft_json = json.dumps(result.model_dump(), ensure_ascii=False)
    audit.draft_md = render_draft_md(
        result, version=release.version, date_str=date_str, source_url=release.source_url
    )
    audit.final_md = None
    audit.status = "draft"
    audit.confidence = result.confidence
    audit.high_risk = any(risk.values())
    audit.risk_flags_json = json.dumps(risk, ensure_ascii=False)
    audit.tokens_in = int(tokens_in or 0)
    audit.tokens_out = int(tokens_out or 0)
    audit.cost_usd = float(cost_usd or 0.0)
    audit.error = None
    audit.auto_retry_round = 0
    audit.review_note = None
    audit.reviewed_at = None
    audit.updated_at = now
    if audit.created_at is None:  # pragma: no cover
        audit.created_at = now
    db.flush()


def generate_summary_for_audit(
    db: Session,
    runtime: Any,
    release: Release,
    audit: Audit,
) -> str:
    """为已有的结构化审核结果补生成版本概要；只更新 draft_json.summary，不改变审核状态。"""

    if not audit.draft_json:
        raise LLMError("审核记录没有结构化审核结果，无法生成版本概要")
    try:
        draft = json.loads(audit.draft_json)
    except ValueError as exc:
        raise LLMError(f"审核结构化结果无法解析：{exc}") from None
    if not isinstance(draft, dict):
        raise LLMError("审核结构化结果格式不正确")
    cfg = build_llm_config(db, runtime)
    if not cfg.configured:
        raise LLMNotConfigured("LLM 未配置完整")
    if budget_exhausted(db):
        raise LLMBudgetExhausted("最近 24 小时 token 预算已用尽")
    repo = db.get(Repo, release.repo_id)
    repo_full_name = f"{repo.owner}/{repo.repo}" if repo is not None else ""
    messages = [
        {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": build_summary_user_prompt(
                repo_full_name=repo_full_name,
                version=release.version,
                published_at=to_iso(release.published_at),
                draft_json=draft,
            ),
        },
    ]
    last_error: Exception | None = None
    summary = ""
    for _ in range(2):
        response = chat_completion(
            db,
            runtime,
            cfg,
            messages,
            purpose="summary",
            release_id=release.id,
            prompt_version=SUMMARY_PROMPT_VERSION,
            max_tokens=min(int(cfg.max_output_tokens or 800), 800),
            retries=1,
        )
        try:
            data = extract_json_object(response.content)
            summary = str(data.get("summary") or "").strip()
            if not summary:
                raise ValueError("模型输出缺少 summary")
            if len(summary) > 1200:
                summary = summary[:1199] + "…"
            break
        except ValueError as exc:
            last_error = exc
            messages = messages + [
                {"role": "assistant", "content": response.content},
                {
                    "role": "user",
                    "content": f"上一次输出不符合要求（{exc}）。请只输出 JSON：{{\"summary\": \"2～4 句中文版本概要\"}}。",
                },
            ]
    else:
        raise AuditValidationError("版本概要生成失败：" + str(last_error or "模型输出不符合要求"))
    draft["summary"] = summary
    audit.draft_json = json.dumps(draft, ensure_ascii=False)
    db.flush()
    return summary


def audit_release(
    db: Session,
    runtime: Any,
    release: Release,
    repo: Repo | None,
    audit: Audit,
    *,
    body_override: str | None = None,
) -> AuditResult:
    """对单个版本执行 LLM 审核并更新 audits；缓存命中不计费。"""

    cfg = build_llm_config(db, runtime)
    if not cfg.configured:
        raise LLMNotConfigured("LLM 未配置完整")
    raw_body = body_override if body_override is not None else (release.raw_body or "")
    body_truncated = len(raw_body) > cfg.max_input_chars
    body = truncate_body(raw_body, cfg.max_input_chars)
    body_suspect = body_has_substantive_changes(body)
    tz_name = str(settings_service.get_setting(db, "timezone"))
    date_str = local_date_str(release.published_at, tz_name, fallback=release.fetched_at) or ""
    repo_full_name = f"{repo.owner}/{repo.repo}" if repo is not None else ""
    cache_key = audit_cache_key(cfg, body)

    cached = db.get(LlmCache, cache_key)
    if cached is not None:
        try:
            cached_result = parse_cached_result(cached.response_json)
        except (ValueError, Exception):  # noqa: BLE001 - 缓存损坏时丢弃重建
            db.delete(cached)
            db.flush()
        else:
            if body_suspect and cached_result.no_user_visible_changes:
                logger.warning("版本 %s 命中「无可见变更」的疑似误判缓存，忽略缓存并重新审核", release.version)
            else:
                _log_call(
                    db,
                    purpose="audit",
                    release_id=release.id,
                    model=cfg.model,
                    prompt_version=PROMPT_VERSION,
                    prompt_tokens=0,
                    completion_tokens=0,
                    cost_usd=0.0,
                    duration_ms=0,
                    status="cached",
                    error=None,
                )
                _apply_result(
                    db,
                    audit,
                    cached_result,
                    release=release,
                    model=cfg.model,
                    tokens_in=0,
                    tokens_out=0,
                    cost_usd=0.0,
                    date_str=date_str,
                )
                return cached_result

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": build_user_prompt(
                repo_full_name=repo_full_name,
                version=release.version,
                published_at=to_iso(release.published_at),
                is_prerelease=bool(release.is_prerelease),
                body=body,
                truncated=body_truncated,
            ),
        },
    ]
    total_in = 0
    total_out = 0
    total_cost = 0.0
    result: AuditResult | None = None
    last_validation_error = ""
    validation_attempt = 0
    corrective_retry_done = False
    truncation_retry_done = False
    while True:
        response = chat_completion(
            db,
            runtime,
            cfg,
            messages,
            purpose="audit",
            release_id=release.id,
            prompt_version=PROMPT_VERSION,
            retries=cfg.retries,
        )
        total_in += response.prompt_tokens
        total_out += response.completion_tokens
        total_cost += response.cost_usd
        if response.finish_reason == "length":
            last_validation_error = "模型输出达到 max_tokens 上限被截断"
            logger.warning("版本 %s 审核输出被截断（finish_reason=length）", release.version)
            if not truncation_retry_done:
                truncation_retry_done = True
                messages = messages + [
                    {"role": "assistant", "content": response.content[:4000]},
                    {"role": "user", "content": _truncation_retry_hint()},
                ]
                continue
            raise AuditValidationError(f"LLM 输出校验失败：{last_validation_error}") from None
        try:
            candidate = parse_audit_result(response.content)
        except ValueError as exc:
            last_validation_error = _sanitize(exc, 220)
            logger.warning("版本 %s 审核输出校验失败（第 %d 次）：%s", release.version, validation_attempt + 1, last_validation_error)
            if _looks_truncated_json(response.content):
                if not truncation_retry_done:
                    truncation_retry_done = True
                    messages = messages + [
                        {"role": "assistant", "content": response.content[:4000]},
                        {"role": "user", "content": _truncation_retry_hint()},
                    ]
                    continue
                raise AuditValidationError(
                    "LLM 输出校验失败：模型输出 JSON 疑似被截断（请降低条目数量或提高 max output tokens）"
                ) from None
            if validation_attempt == 0:
                validation_attempt += 1
                messages = messages + [
                    {"role": "assistant", "content": response.content[:4000]},
                    {
                        "role": "user",
                        "content": (
                            f"上一次输出无法通过 JSON/schema 校验：{last_validation_error}。"
                            "请只输出一个符合 system 中 schema 的 JSON 对象，不要包含 Markdown 代码块、解释或多余文字。"
                        ),
                    },
                ]
                continue
            total_cost = round(total_cost, 8)
            raise AuditValidationError(f"LLM 输出校验失败：{last_validation_error}") from None
        result = candidate
        if body_suspect and candidate.no_user_visible_changes and not corrective_retry_done:
            corrective_retry_done = True
            validation_attempt += 1
            logger.warning(
                "版本 %s 原文含多条变更，但模型判定无可见变更；追加纠正提示重试", release.version
            )
            messages = messages + [
                {"role": "assistant", "content": response.content[:4000]},
                {
                    "role": "user",
                    "content": (
                        "上一次输出把原文判定为「无用户可见变更」，但原文包含多条带具体变更描述的列表项。"
                        "这通常是因为条目末尾带有 @用户名 或链接：@用户名/致谢只是贡献者标记，"
                        "只能删除标记本身，必须保留该条目的功能/修复/行为描述。"
                        "请逐条整理这些变更，输出非空 items 与正常 summary；"
                        "只有原文确实没有任何功能/行为/修复/性能/安全/兼容性变化时，"
                        "才允许 no_user_visible_changes=true。"
                    ),
                },
            ]
            continue
        break
    assert result is not None
    if body_suspect and result.no_user_visible_changes:
        note = (
            "原文包含多条带具体描述的变更条目，但模型仍判定无明显用户可见变更；"
            "已降级置信度并禁止自动通过，请人工复核。"
        )
        result.confidence = "low"
        result.notes = f"{result.notes.strip()} {note}".strip()
        logger.warning("版本 %s 纠正重试后仍判定无可见变更，降级置信度并禁止自动通过", release.version)
    total_cost = round(total_cost, 8)
    if not (body_suspect and result.no_user_visible_changes):
        cache_row = db.get(LlmCache, cache_key)
        encoded = json.dumps(result.model_dump(), ensure_ascii=False)
        if cache_row is None:
            db.add(LlmCache(key=cache_key, response_json=encoded, created_at=utcnow()))
        else:
            cache_row.response_json = encoded
            cache_row.created_at = utcnow()
    _apply_result(
        db,
        audit,
        result,
        release=release,
        model=cfg.model,
        tokens_in=total_in,
        tokens_out=total_out,
        cost_usd=total_cost,
        date_str=date_str,
    )
    return result


def _truncation_retry_hint() -> str:
    return (
        "上一次输出因达到 max_tokens 被截断，JSON 不完整。请显著精简结果："
        "items 最多 12 条，合并同类项；每条 text_zh 不超过 50 个汉字；"
        "evidence 全部省略；notes 不超过 100 个字符。"
        "优先保留最重要的用户可见变更，不要逐条罗列；请只输出完整的 JSON 对象。"
    )


def test_connection(db: Session, runtime: Any, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """用当前或覆盖配置测试 chat completions。"""

    cfg = build_llm_config(db, runtime, overrides)
    if not cfg.configured:
        raise AppError(409, "LLM_NOT_CONFIGURED", "LLM 未配置完整（需要 base_url、model 与 api_key）")
    messages = [{"role": "user", "content": "这是一次连通性测试，请只回复：OK"}]
    try:
        response = chat_completion(
            db,
            runtime,
            cfg,
            messages,
            purpose="test",
            release_id=None,
            prompt_version=None,
            max_tokens=min(cfg.max_output_tokens, 512),
            retries=0,
        )
    except LLMUpstreamError as exc:
        raise AppError(502, "UPSTREAM_ERROR", _sanitize(str(exc), 300)) from None
    except (LLMConfigError, LLMNotConfigured) as exc:
        raise AppError(409, "LLM_NOT_CONFIGURED", _sanitize(str(exc), 300)) from None
    return {
        "ok": True,
        "model": cfg.model,
        "latency_ms": response.latency_ms,
        "reply": response.content[:1000],
        "usage": {
            "prompt_tokens": response.prompt_tokens,
            "completion_tokens": response.completion_tokens,
            "total_tokens": response.total_tokens,
        },
    }


def ensure_audit_row(db: Session, runtime: Any, release_id: int) -> Audit:
    audit = db.execute(select(Audit).where(Audit.release_id == release_id)).scalars().first()
    if audit is not None:
        return audit
    now = utcnow()
    model_name = settings_service.get_setting(db, "llm_model") or None
    audit = Audit(
        release_id=release_id,
        prompt_version=PROMPT_VERSION,
        model=model_name,
        draft_json=None,
        draft_md=None,
        final_md=None,
        status="draft",
        confidence=None,
        high_risk=False,
        risk_flags_json=json.dumps({"breaking": False, "security": False, "major": False}),
        tokens_in=0,
        tokens_out=0,
        cost_usd=0.0,
        error=None,
        auto_retry_round=0,
        review_note=None,
        reviewed_at=None,
        created_at=now,
        updated_at=now,
    )
    db.add(audit)
    db.flush()
    return audit


def mark_audit_failed(db: Session, runtime: Any, release_id: int, error_message: str) -> Audit | None:
    """任务最终失败：标记 audits.status=failed 并写 error。"""

    release = db.get(Release, release_id)
    if release is None:
        return None
    audit = ensure_audit_row(db, runtime, release_id)
    audit.status = "failed"
    audit.error = _sanitize(error_message, 500)
    audit.updated_at = utcnow()
    if not audit.prompt_version:
        audit.prompt_version = PROMPT_VERSION
    if not audit.model:
        audit.model = settings_service.get_setting(db, "llm_model") or None
    search.reindex_release(db, release_id)
    db.flush()
    return audit


def classify_release_packages(
    db: Session,
    runtime: Any,
    release: Release,
    repo: Repo | None,
) -> list[dict[str, Any]]:
    """从 release 原始资产中让 LLM 挑选安装包；只保存原始下载链接。"""

    try:
        assets = json.loads(release.assets_json or "[]")
    except (ValueError, TypeError):
        assets = []
    if not isinstance(assets, list) or not assets:
        release.packages_json = "[]"
        db.flush()
        return []
    targets = settings_service.get_setting(db, "package_targets")
    if not isinstance(targets, list) or not targets:
        release.packages_json = "[]"
        db.flush()
        return []
    cfg = build_llm_config(db, runtime)
    if not cfg.configured:
        raise LLMNotConfigured("LLM 未配置完整")
    if budget_exhausted(db):
        raise LLMBudgetExhausted("最近 24 小时 token 预算已用尽")
    repo_full_name = f"{repo.owner}/{repo.repo}" if repo is not None else ""
    messages = [
        {"role": "system", "content": PACKAGES_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": build_packages_user_prompt(
                repo_full_name=repo_full_name,
                version=release.version,
                published_at=to_iso(release.published_at),
                body=release.raw_body or "",
                assets=assets,
                targets=targets,
            ),
        },
    ]
    packages: list[dict[str, Any]] | None = None
    last_error = ""
    for attempt in range(2):
        response = chat_completion(
            db,
            runtime,
            cfg,
            messages,
            purpose="packages",
            release_id=release.id,
            prompt_version=PACKAGES_PROMPT_VERSION,
        )
        try:
            packages = parse_packages_result(response.content, assets, targets=targets)
        except ValueError as exc:
            last_error = _sanitize(exc, 220)
            logger.warning("版本 %s 安装包输出校验失败（第 %d 次）：%s", release.version, attempt + 1, last_error)
            if attempt == 0:
                messages = messages + [
                    {"role": "assistant", "content": response.content[:4000]},
                    {
                        "role": "user",
                        "content": (
                            f"上一次输出无法通过 JSON/schema 校验：{last_error}。"
                            "请只输出一个符合 system 中 schema 的 JSON 对象，不要包含 Markdown 代码块、解释或多余文字。"
                        ),
                    },
                ]
                continue
            raise LLMError(f"安装包输出校验失败：{last_error}") from None
        break
    assert packages is not None
    release.packages_json = json.dumps(packages, ensure_ascii=False)
    db.flush()
    return packages


def execute_packages_job(runtime: Any, job_id: int) -> None:
    """执行 release_packages 任务；失败由调度器重试，不改变审核状态。"""

    with runtime.session() as db:
        job = db.get(Job, job_id)
        if job is None or job.status != "running":
            return
        payload = jobs.get_job_payload(job)
        release = db.get(Release, payload.get("release_id")) if payload.get("release_id") is not None else None
        if release is None:
            job.status = "done"
            job.leased_until = None
            job.updated_at = utcnow()
            return
        if release.packages_json is not None:
            job.status = "done"
            job.leased_until = None
            job.updated_at = utcnow()
            return
        repo = db.get(Repo, release.repo_id)
        classify_release_packages(db, runtime, release, repo)
        job.status = "done"
        job.leased_until = None
        job.last_error = None
        job.updated_at = utcnow()
        db.flush()


def translate_repo_about(
    db: Session,
    runtime: Any,
    repo: Repo,
    *,
    force: bool = False,
) -> dict[str, Any] | None:
    """把仓库 GitHub About 简介翻译/清理为中文并保存；返回更新后的 About。"""

    data = about_service.parse_about(repo.about_json)
    if data is None or not about_service.description_text(data):
        return None
    if not force and not about_service.needs_translation(data):
        return data
    cfg = build_llm_config(db, runtime)
    if not cfg.configured:
        raise LLMNotConfigured("LLM 未配置完整")
    if budget_exhausted(db):
        raise LLMBudgetExhausted("最近 24 小时 token 预算已用尽")
    description = about_service.description_text(data)
    messages = [
        {"role": "system", "content": ABOUT_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": build_about_user_prompt(
                repo_full_name=f"{repo.owner}/{repo.repo}",
                description=description,
            ),
        },
    ]
    last_error = ""
    translation = ""
    for attempt in range(2):
        response = chat_completion(
            db,
            runtime,
            cfg,
            messages,
            purpose="about",
            release_id=None,
            prompt_version=ABOUT_PROMPT_VERSION,
            max_tokens=min(cfg.max_output_tokens, 1024),
        )
        try:
            translation = parse_about_result(response.content)
            validate_about_translation(description, translation)
        except ValueError as exc:
            last_error = _sanitize(exc, 220)
            logger.warning("仓库 %s 简介翻译输出校验失败（第 %d 次）：%s", repo.repo, attempt + 1, last_error)
            if attempt == 0:
                messages = messages + [
                    {"role": "assistant", "content": response.content[:2000]},
                    {
                        "role": "user",
                        "content": (
                            f"上一次输出无法通过 JSON/schema 校验：{last_error}。"
                            "请只输出一个符合 system 中 schema 的 JSON 对象，不要包含 Markdown 代码块、解释或多余文字。"
                        ),
                    },
                ]
                continue
            raise LLMError(f"简介翻译输出校验失败：{last_error}") from None
        break
    updated = about_service.apply_translation(
        data,
        translation,
        model=cfg.model,
        now=utcnow(),
    )
    updated.pop("translation_attempted_at", None)
    repo.about_json = about_service.dump_about(updated)
    repo.updated_at = utcnow()
    db.flush()
    return updated


def execute_about_job(runtime: Any, job_id: int) -> None:
    """执行 repo_about 任务；失败由调度器重试，不影响抓取与审核。"""

    with runtime.session() as db:
        job = db.get(Job, job_id)
        if job is None or job.status != "running":
            return
        payload = jobs.get_job_payload(job)
        repo = db.get(Repo, payload.get("repo_id")) if payload.get("repo_id") is not None else None
        if repo is None:
            job.status = "done"
            job.leased_until = None
            job.updated_at = utcnow()
            return
        data = about_service.parse_about(repo.about_json)
        if not about_service.needs_translation(data):
            job.status = "done"
            job.leased_until = None
            job.updated_at = utcnow()
            return
        translate_repo_about(db, runtime, repo)
        job.status = "done"
        job.leased_until = None
        job.last_error = None
        job.updated_at = utcnow()
        db.flush()


def execute_audit_job(runtime: Any, job_id: int) -> None:
    """执行已领取的 audit_release 任务；异常交由调度器统一处理重试/失败。"""

    with runtime.session() as db:
        job = db.get(Job, job_id)
        if job is None or job.status != "running":
            return
        payload = jobs.get_job_payload(job)
        release = db.get(Release, payload.get("release_id")) if payload.get("release_id") is not None else None
        if release is None:
            job.status = "done"
            job.leased_until = None
            job.updated_at = utcnow()
            return
        audit = ensure_audit_row(db, runtime, release.id)
        db.flush()
        cfg = build_llm_config(db, runtime)
        if not cfg.configured:
            raise LLMNotConfigured("LLM 未配置完整")
        if budget_exhausted(db):
            raise LLMBudgetExhausted("LLM 每日 token 预算已用尽")
        repo = db.get(Repo, release.repo_id)
        audit_body = release.raw_body or ""
        if repo is not None:
            from . import github as github_service
            from . import github_oauth

            if github_service.is_low_value_release_body(audit_body):
                try:
                    values = settings_service.get_effective_values(db)
                    # 提交记录抓取是纯读网络操作；先释放审核任务写入事务，避免与 SQLite 写锁互相等待。
                    db.commit()
                    token = github_oauth.ensure_valid_access_token(runtime)
                    commit_context = github_service.fetch_commit_context(
                        runtime,
                        values,
                        repo,
                        release,
                        audit_body,
                        token=token,
                    )
                except Exception as exc:  # noqa: BLE001 - commit 兜底失败时仍按原发布说明审核
                    logger.warning("版本 %s 的 commit 信息获取失败：%s", release.version, _sanitize(exc, 220))
                else:
                    if commit_context:
                        audit_body = f"{audit_body}\n\n{commit_context}"
                        logger.info("版本 %s 发布说明为空壳，已补充 commit 上下文", release.version)
        audit_release(db, runtime, release, repo, audit, body_override=audit_body)
        # 延迟导入避免 review -> llm 的模块级循环依赖；审核完成后按当前规则决定是否自动通过。
        from . import review as review_service

        review_service.maybe_auto_approve_draft(db, release, audit)
        search.reindex_release(db, release.id)
        job.status = "done"
        job.leased_until = None
        job.last_error = None
        job.updated_at = utcnow()
        db.flush()
