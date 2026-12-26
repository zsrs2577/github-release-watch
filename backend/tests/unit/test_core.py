"""核心工具单元测试：加密、密码、TOTP、限速、时间、版本、解析、迁移、日志脱敏。"""

from __future__ import annotations

import base64
import json
import logging
import random
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.api.repos import parse_github_url
from app.core import passwords, timeutil
from app.core.config import AppSettings
from app.core.crypto import CryptoBox, CryptoError, decode_master_key, load_crypto, write_private_file
from app.core.errors import AppError
from app.core.logging import REDACTOR, register_secret, setup_logging
from app.core.ratelimit import RateLimiter
from app.core.settings_specs import DEFAULT_VALUES, SETTING_KEYS, SENSITIVE_KEYS
from app.core.totp import ensure_totp_secret, read_totp_secret, reset_totp_secret
from app.db.engine import create_engine_for
from app.db.migrations import apply_migrations, current_version, latest_version
from app.schemas.audit import (
    AuditResult,
    body_has_substantive_changes,
    extract_json_object,
    parse_audit_result,
    parse_cached_result,
    render_draft_md,
)
from app.schemas.about import parse_about_result, validate_about_translation
from app.schemas.packages import parse_packages_result
from app.services import fetcher, github, search
from app.services.settings import validate_llm_base_url


def test_crypto_box_roundtrip_and_aad(tmp_path: Path) -> None:
    key = base64.b64encode(b"k" * 32).decode()
    box = CryptoBox(decode_master_key(key))
    ciphertext, nonce = box.encrypt("超级机密 sk-123", aad="llm_api_key")
    assert ciphertext != "超级机密 sk-123"
    assert box.decrypt(ciphertext, nonce, aad="llm_api_key") == "超级机密 sk-123"
    with pytest.raises(CryptoError):
        box.decrypt(ciphertext, nonce, aad="other")
    # 随机 nonce：同一明文两次密文不同
    c2, n2 = box.encrypt("超级机密 sk-123", aad="llm_api_key")
    assert (c2, n2) != (ciphertext, nonce)
    with pytest.raises(CryptoError):
        CryptoBox(b"short")  # type: ignore[arg-type]
    with pytest.raises(CryptoError):
        decode_master_key("not-base64-key")


def test_load_crypto_creates_and_reuses_key(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    first = load_crypto(data_dir, None)
    key_path = data_dir / "master.key"
    assert key_path.is_file()
    assert (key_path.stat().st_mode & 0o777) == 0o600
    second = load_crypto(data_dir, None)
    assert first.master_key == second.master_key
    # 环境变量优先且不写文件
    env_key = base64.b64encode(b"e" * 32).decode()
    other_dir = tmp_path / "env"
    third = load_crypto(other_dir, env_key)
    assert third.master_key == b"e" * 32
    assert not (other_dir / "master.key").exists()


def test_write_private_file(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "secret.txt"
    write_private_file(target, "line\n")
    assert target.read_text() == "line\n"
    assert (target.stat().st_mode & 0o777) == 0o600


def test_passwords() -> None:
    raw = passwords.hash_password("correct-horse-battery")
    assert raw.startswith("$argon2id$")
    assert passwords.verify_password(raw, "correct-horse-battery")
    assert not passwords.verify_password(raw, "wrong")
    assert passwords.is_argon2_hash(raw)
    assert not passwords.is_argon2_hash("plain")
    assert not passwords.verify_password("not-a-hash", "anything")
    generated = passwords.generate_password()
    assert len(generated) == 24
    for length in (8, 16, 32):
        assert len(passwords.generate_password(length)) == length


def test_totp_helpers(tmp_path: Path) -> None:
    path = tmp_path / "totp_secret"
    secret, created = ensure_totp_secret(path)
    assert created is True
    assert len(secret) >= 16
    assert (path.stat().st_mode & 0o777) == 0o600
    again, created2 = ensure_totp_secret(path)
    assert again == secret and created2 is False
    assert read_totp_secret(path) == secret
    new_secret = reset_totp_secret(path)
    assert new_secret != secret
    assert read_totp_secret(path) == new_secret
    # 空文件/缺失时读取返回 None
    assert read_totp_secret(tmp_path / "missing") is None


def test_rate_limiter() -> None:
    limiter = RateLimiter()
    assert limiter.retry_after("k", 3, 60) is None
    for _ in range(3):
        limiter.record_failure("k", 60)
    wait = limiter.retry_after("k", 3, 60)
    assert wait is not None and 1 <= wait <= 60
    assert limiter.retry_after("other", 3, 60) is None
    limiter.reset("k")
    assert limiter.retry_after("k", 3, 60) is None
    limiter.record_failure("x", 60)
    limiter.clear()
    assert limiter.retry_after("x", 1, 60) is None


def test_time_helpers() -> None:
    assert timeutil.to_iso(None) is None
    naive = datetime(2026, 12, 1, 10, 30, 15, 999999)
    assert timeutil.to_iso(naive) == "2026-12-01T10:30:15Z"
    assert timeutil.to_iso("2026-12-01T10:30:15Z") == "2026-12-01T10:30:15Z"
    assert timeutil.parse_iso("2026-12-01T18:30:15+08:00") == datetime(2026, 12, 1, 10, 30, 15)
    assert timeutil.parse_iso("2026-12-01T18:30:15+0800") == datetime(2026, 12, 1, 10, 30, 15)
    assert timeutil.parse_iso("bad") is None
    assert timeutil.parse_iso(None) is None
    assert timeutil.is_date_str("2026-12-01")
    assert not timeutil.is_date_str("2026-13-01")
    assert not timeutil.is_date_str("2026-12-1")
    assert timeutil.validate_timezone("Asia/Shanghai") == "Asia/Shanghai"
    with pytest.raises(ValueError):
        timeutil.validate_timezone("No/Zone")
    start, end = timeutil.date_to_utc_bounds("2026-12-01", "Asia/Shanghai")
    assert start == datetime(2026, 11, 30, 16, 0, 0)
    assert end == datetime(2026, 12, 1, 16, 0, 0)
    assert timeutil.local_date_str(datetime(2026, 12, 1, 16, 30), "Asia/Shanghai") == "2026-12-02"
    assert timeutil.local_date_str(None, "Asia/Shanghai", fallback=datetime(2026, 12, 1, 1, 0)) == "2026-12-01"
    assert timeutil.local_date_str(None, "Asia/Shanghai") is None
    assert timeutil.get_zone("UTC").key == "UTC"


def test_version_utilities() -> None:
    assert github.canon("v1.2.3") == "1.2.3"
    assert github.canon("V2.0.0") == "2.0.0"
    assert github.extract_version("v1.2.3") == "v1.2.3"
    assert github.extract_version("dsh-2.0.0-rc.1") == "2.0.0-rc.1"
    assert github.extract_version("release 3.1.4") == "3.1.4"
    assert github.extract_version("no version") is None
    assert github.extract_version("") is None
    assert github.is_prerelease_version("1.0.0-rc.1") is True
    assert github.is_prerelease_version("1.0.0-beta") is True
    assert github.is_prerelease_version("1.0.0") is False
    assert github.ver_key("v1.10.0") > github.ver_key("v1.9.0")
    assert github.ver_key("v2.0.0") > github.ver_key("v2.0.0-rc.1")
    assert github.ver_key("v1.0.0") > github.ver_key("v1.0.0-beta.1")
    assert github.ver_key("garbage")[0] == 0
    assert github.strip_html("<h1>Hi</h1><p>There &amp; <b>bold</b></p><script>x()</script>") == "### Hi\nThere & bold"
    assert github.strip_html("") == ""


def test_parse_github_url() -> None:
    assert parse_github_url("https://github.com/acme/app") == ("acme", "app", "https://github.com/acme/app")
    assert parse_github_url("https://github.com/acme/app/") == ("acme", "app", "https://github.com/acme/app")
    assert parse_github_url("https://github.com/acme/app.git") == ("acme", "app", "https://github.com/acme/app")
    assert parse_github_url("https://github.com/acme/app.git/") == ("acme", "app", "https://github.com/acme/app")
    assert parse_github_url("https://github.com/Acme/My.Repo_1") == (
        "Acme",
        "My.Repo_1",
        "https://github.com/Acme/My.Repo_1",
    )
    for bad in (
        "",
        "http://github.com/acme/app",
        "https://github.com/acme",
        "https://github.com/acme/app/x",
        "https://github.com/acme/app?x=1",
        "https://github.com/acme/app#frag",
        "https://user@github.com/acme/app",
        "https://github.com/-bad/app",
        "https://github.com/acme/..",
        "not a url",
        None,
    ):
        with pytest.raises(AppError) as info:
            parse_github_url(bad)
        assert info.value.code == "VALIDATION_ERROR"


def test_parse_atom_feed_and_changelog() -> None:
    atom = (
        '<feed xmlns="http://www.w3.org/2005/Atom">'
        "<entry><title>Release v1.1.0</title>"
        '<link rel="alternate" href="https://github.com/acme/app/releases/tag/v1.1.0"/>'
        "<updated>2026-12-02T10:00:00Z</updated>"
        '<content type="html">&lt;p&gt;Fixed &lt;b&gt;bold&lt;/b&gt;&lt;/p&gt;</content></entry>'
        "<entry><title>v1.0.0</title>"
        '<link href="https://github.com/acme/app/releases/tag/v1.0.0"/>'
        "<published>2026-12-01T10:00:00Z</published>"
        '<content type="html">&lt;ul&gt;&lt;li&gt;Init&lt;/li&gt;&lt;/ul&gt;</content></entry>'
        "</feed>"
    ).encode()
    versions = github.parse_atom_feed(atom, web_base="https://github.com", owner="acme", repo="app", max_body_chars=40000)
    assert [v.version for v in versions] == ["v1.1.0", "v1.0.0"]
    assert versions[0].raw_body == "Fixed bold"
    assert versions[0].body_source == "atom"
    assert versions[0].published_at == datetime(2026, 12, 2, 10, 0, 0)
    assert versions[1].raw_body == "- Init"
    # 正文超限截断
    truncated = github.parse_atom_feed(
        atom, web_base="https://github.com", owner="acme", repo="app", max_body_chars=5
    )
    assert "正文过长已截断" in truncated[0].raw_body

    changelog = (
        "# Changelog\n\n"
        "## v2.0.0 · 2026-12-05\n"
        "- **功能**：新增导出\n"
        "发布页：https://github.com/acme/app/releases/tag/v2.0.0\n\n"
        "## 未发布\nnot a version\n\n"
        "## v1.0.0 · 2026-12-01\n"
        "- init\n"
    )
    parsed = github.parse_changelog_text(
        changelog,
        web_base="https://github.com",
        owner="acme",
        repo="app",
        tz_name="Asia/Shanghai",
        max_body_chars=40000,
    )
    assert [v.version for v in parsed] == ["v2.0.0", "v1.0.0"]
    assert parsed[0].body_source == "changelog"
    assert "新增导出" in parsed[0].raw_body
    assert parsed[0].source_url == "https://github.com/acme/app/releases/tag/v2.0.0"
    assert parsed[0].published_at == datetime(2026, 12, 4, 16, 0, 0)
    assert parsed[1].source_url == "https://github.com/acme/app/releases/tag/v1.0.0"


def test_fetcher_helpers() -> None:
    now = datetime(2026, 12, 1, 12, 0, 0)
    nxt = fetcher.compute_next_check(now, 60, 0)
    assert nxt == now + timedelta(minutes=60)
    jittered = fetcher.compute_next_check(now, 60, 10, rng=random.Random(1))
    assert now + timedelta(minutes=54) <= jittered <= now + timedelta(minutes=66)
    assert fetcher.compute_next_check(now, 0, 0) >= now + timedelta(seconds=60)
    from types import SimpleNamespace

    assert fetcher.effective_interval_minutes(SimpleNamespace(interval_minutes=None), {"repo_check_interval_minutes": 30}) == 30
    assert fetcher.effective_interval_minutes(SimpleNamespace(interval_minutes=15), {"repo_check_interval_minutes": 30}) == 15
    assert fetcher.hash_body("") is None
    assert fetcher.hash_body("  ") is None
    assert len(fetcher.hash_body("body")) == 64
    # 正文来源优先级：真实发布说明（API/Atom/CHANGELOG）高于辅助说明（tag/commit）
    assert fetcher.body_source_priority("api") > fetcher.body_source_priority("atom")
    assert fetcher.body_source_priority("atom") > fetcher.body_source_priority("commit")
    assert fetcher.body_source_priority("commit") > fetcher.body_source_priority("tags")
    assert fetcher.body_source_priority("tags") > fetcher.body_source_priority("none")
    assert fetcher.body_source_priority(None) == 0
    assert fetcher.body_source_priority("UNKNOWN") == 0
    # 普通抓取：空正文会用远端正文补全；辅助说明不能覆盖真实正文
    assert fetcher.should_refresh_body(
        trigger="schedule", existing_body="", existing_source="tags", remote_source="api"
    )
    assert not fetcher.should_refresh_body(
        trigger="schedule", existing_body="真实正文", existing_source="api", remote_source="commit"
    )
    # 辅助说明（commit/tags）可以被真实正文升级
    assert fetcher.should_refresh_body(
        trigger="schedule", existing_body="commit message", existing_source="commit", remote_source="api"
    )
    assert fetcher.should_refresh_body(
        trigger="schedule", existing_body="atom body", existing_source="atom", remote_source="api"
    )
    # 同为真实正文且内容有变化时，普通抓取不覆盖，只有 backfill 才刷新
    assert not fetcher.should_refresh_body(
        trigger="schedule", existing_body="旧正文", existing_source="api", remote_source="api"
    )
    assert fetcher.should_refresh_body(
        trigger="backfill", existing_body="旧正文", existing_source="api", remote_source="api"
    )


def test_llm_base_url_validation() -> None:
    assert validate_llm_base_url("https://api.openai.com/v1") == "https://api.openai.com/v1"
    assert validate_llm_base_url("https://api.openai.com/v1/") == "https://api.openai.com/v1"
    with pytest.raises(ValueError):
        validate_llm_base_url("http://api.openai.com/v1")
    with pytest.raises(ValueError):
        validate_llm_base_url("https://127.0.0.1/v1")
    with pytest.raises(ValueError):
        validate_llm_base_url("https://localhost/v1")
    with pytest.raises(ValueError):
        validate_llm_base_url("https://api.openai.com/v1?x=1")
    assert validate_llm_base_url("http://127.0.0.1:9000/v1", allow_private=True) == "http://127.0.0.1:9000/v1"


def test_audit_schema_parse_and_render() -> None:
    good = {
        "summary": "本版本新增离线缓存并修复登录绕过。",
        "no_user_visible_changes": False,
        "confidence": "medium",
        "risk": {"breaking": False, "security": True, "major": False},
        "items": [
            {"category": "安全", "text_zh": "修复了登录绕过", "evidence": "Fix auth bypass"},
            {"category": "功能", "text_zh": "新增离线缓存"},
        ],
        "notes": "备注",
    }
    result = parse_audit_result(json.dumps(good, ensure_ascii=False))
    assert result.confidence == "medium"
    assert result.summary == "本版本新增离线缓存并修复登录绕过。"
    assert result.high_risk is True
    assert result.risk_dict() == {"breaking": False, "security": True, "major": False}
    md = render_draft_md(result, version="v1.0.0", date_str="2026-12-01", source_url="https://x/y")
    assert md == (
        "## v1.0.0 · 2026-12-01\n\n"
        "- **安全**：修复了登录绕过\n"
        "- **功能**：新增离线缓存\n\n"
        "发布页：https://x/y\n"
    )
    no_changes = parse_audit_result(
        json.dumps(
            {
                "no_user_visible_changes": True,
                "summary": "本版本没有用户可见变更。",
                "confidence": "high",
                "risk": {},
                "items": [],
                "notes": "",
            }
        )
    )
    assert no_changes.high_risk is False
    assert "无明显用户可见变更" in render_draft_md(no_changes, version="v2", date_str="2026-12-02", source_url=None)
    # 代码块 / 前后文本包裹
    assert extract_json_object('prefix ```json\n{"a": 1}\n``` suffix') == {"a": 1}
    assert extract_json_object('好的：{"a": {"b": 2}} 完') == {"a": {"b": 2}}
    with pytest.raises(ValueError):
        extract_json_object("no json here")
    for bad in (
        "not json",
        json.dumps({**good, "items": [{"category": "其他", "text_zh": ""}]}),
        json.dumps({k: v for k, v in good.items() if k != "summary"}),
        json.dumps({**good, "summary": "   "}),
        json.dumps({**good, "items": [{"category": "错误分类", "text_zh": "x"}]}),
        json.dumps({**good, "confidence": "maybe"}),
        json.dumps({**good, "no_user_visible_changes": False, "items": []}),
        json.dumps({**good, "items": "not a list"}),
    ):
        with pytest.raises(ValueError):
            parse_audit_result(bad)
    cached = parse_cached_result(json.dumps(good, ensure_ascii=False))
    assert cached.risk_dict() == result.risk_dict()
    with pytest.raises(ValueError):
        parse_cached_result("{}")


def test_migrations_and_fts(tmp_path: Path) -> None:
    engine = create_engine_for(tmp_path / "data")
    try:
        assert current_version(engine) == 0
        applied = apply_migrations(engine)
        assert applied == [1, 2, 3, 4, 5, 6, 7, 8, 9]
        assert current_version(engine) == latest_version() == 9
        assert apply_migrations(engine) == []
        # FTS5 trigram 可用
        from sqlalchemy import text

        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO search_fts (rowid, release_id, repo_id, repo, version, text) "
                    "VALUES (1, 1, 1, 'repo', 'v1', '支持离线缓存 offline cache')"
                )
            )
            found = conn.execute(
                text("SELECT COUNT(*) FROM search_fts WHERE search_fts MATCH :m"),
                {"m": '"离线缓" AND "offline"'},
            ).scalar()
            assert found == 1
    finally:
        engine.dispose()


def test_logging_redaction_and_file(tmp_path: Path) -> None:
    unique = "very-secret-value-khva-29183"
    register_secret(unique)
    assert unique not in REDACTOR.redact(f"value={unique} end")
    register_secret("short")
    assert "short" not in REDACTOR.redact("this is a short text")
    log_dir = tmp_path / "logs"
    setup_logging("INFO", log_dir)
    logger = logging.getLogger("grw.test")
    logger.info("测试日志 %s", unique)
    for handler in logging.getLogger("grw").handlers:
        handler.flush()
    log_file = log_dir / "app.log"
    assert log_file.is_file()
    content = log_file.read_text(encoding="utf-8")
    assert unique not in content
    assert "测试日志" in content


def test_about_translation_parse_and_language_guard() -> None:
    assert parse_about_result('{"description_zh": "  一款实用的仓库监控工具。 "}') == "一款实用的仓库监控工具。"
    with pytest.raises(ValueError):
        parse_about_result('{"description_zh": ""}')
    with pytest.raises(ValueError):
        parse_about_result("not json")
    # 纯英文输出（疑似未翻译）必须拦截
    with pytest.raises(ValueError):
        validate_about_translation("A useful tool for Windows and macOS.", "A useful tool for Windows.")
    # 含中文且保留专有名词时通过
    validate_about_translation(
        "A useful tool for Windows and macOS.",
        "一款适用于 Windows 与 macOS 的实用工具。",
    )


def test_parse_packages_filters_configured_targets_and_labels() -> None:
    assets = [
        {
            "id": 1,
            "name": "App-Setup.exe",
            "url": "https://github.com/acme/app/releases/download/v1/App-Setup.exe",
            "size": 100,
        },
        {
            "id": 2,
            "name": "App.dmg",
            "url": "https://github.com/acme/app/releases/download/v1/App.dmg",
            "size": 200,
        },
    ]
    content = json.dumps(
        {
            "packages": [
                {
                    "asset_id": 1,
                    "label": "安装包",
                    "platform": "windows",
                    "arch": "x64",
                    "kind": "installer",
                },
                {
                    "asset_id": 2,
                    "label": "macOS 包",
                    "platform": "macos",
                    "arch": "arm64",
                    "kind": "installer",
                },
            ]
        },
        ensure_ascii=False,
    )
    packages = parse_packages_result(
        content,
        assets,
        targets=[{"label": "Windows x64", "platform": "windows", "arch": "x64"}],
    )
    assert len(packages) == 1
    assert packages[0]["asset_id"] == 1
    assert packages[0]["label"] == "Windows x64 安装包"
    assert packages[0]["url"] == assets[0]["url"]


def test_settings_specs_consistency() -> None:
    assert len(SETTING_KEYS) == 51
    assert set(DEFAULT_VALUES.keys()) == set(SETTING_KEYS) - {"llm_api_key", "github_oauth_client_secret"}
    assert all(key in SETTING_KEYS for key in SENSITIVE_KEYS)
    assert "llm_api_key" not in DEFAULT_VALUES
    assert "github_oauth_client_secret" not in DEFAULT_VALUES
    assert DEFAULT_VALUES["timezone"] == "Asia/Shanghai"
    assert DEFAULT_VALUES["session_days"] == 30 and DEFAULT_VALUES["session_max_days"] == 90
    assert DEFAULT_VALUES["llm_auto_audit"] is True
    assert DEFAULT_VALUES["review_auto_approve_enabled"] is False
    assert DEFAULT_VALUES["review_auto_approve_min_confidence"] == "high"
    assert DEFAULT_VALUES["review_auto_approve_skip_high_risk"] is True
    assert DEFAULT_VALUES["review_auto_retry_enabled"] is True
    assert DEFAULT_VALUES["review_auto_retry_max_rounds"] == 0
    assert DEFAULT_VALUES["version_refetch_max_attempts"] == 2
    assert DEFAULT_VALUES["llm_concurrency"] == 3
    assert DEFAULT_VALUES["github_request_interval_seconds"] == 1.0


def test_github_request_pacing(monkeypatch) -> None:
    class FakeClock:
        def __init__(self) -> None:
            self.now = 1000.0
            self.sleeps: list[float] = []

        def monotonic(self) -> float:
            return self.now

        def sleep(self, seconds: float) -> None:
            self.sleeps.append(seconds)
            self.now += seconds

    clock = FakeClock()
    monkeypatch.setattr(github, "time", clock)
    monkeypatch.setattr(github, "_REQUEST_PACE_LAST", 0.0)
    assert github.request_interval({"github_request_interval_seconds": 1}) == 1.0
    assert github.request_interval({"github_request_interval_seconds": 0}) == 0.0
    assert github.request_interval({"github_request_interval_seconds": 99}) == 60.0
    github.pace_request(1.0)
    github.pace_request(1.0)
    github.pace_request(0)
    assert clock.sleeps == [1.0]


def test_search_index_text() -> None:
    text = search.build_index_text("Repo", "v1.0.0", "raw body", "draft md", "final md")
    assert text.split("\n") == ["Repo", "v1.0.0", "raw body", "draft md", "final md"]
    assert search.build_index_text("Repo", "v1", None, None, None) == "Repo\nv1"
    assert search._escape_like("100%_a\\b") == "100\\%\\_a\\\\b"
    plain = search._make_plain_snippet("<p>Hello <b>world</b> tag</p>", ["world"])
    assert "world" in plain and "<b>" not in plain
    snippet = search._make_plain_snippet("a" * 500 + " needle " + "b" * 500, ["needle"])
    assert "needle" in snippet
    assert snippet.startswith("……") and snippet.endswith("……")
    assert search._clean_snippet(None, ["x"], "full text x here") == "full text x here"


def test_app_settings_defaults(monkeypatch, tmp_path: Path) -> None:
    for key in list(__import__("os").environ):
        if key.startswith("APP_") or key == "FRONTEND_DIST":
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path / "d"))
    settings = AppSettings.from_env()
    assert settings.host == "0.0.0.0" and settings.port == 8000
    assert settings.data_dir == tmp_path / "d"
    assert settings.timezone == "Asia/Shanghai"
    assert settings.admin_password is None and settings.admin_password_hash is None
    assert settings.admin_password_file == tmp_path / "d" / "admin_password"
    assert settings.totp_file == tmp_path / "d" / "totp_secret"
    assert settings.start_scheduler is True and settings.allow_private_llm is False
    assert settings.seed_settings["timezone"] == "Asia/Shanghai"
    # 关闭调度器环境变量
    monkeypatch.setenv("APP_DISABLE_SCHEDULER", "1")
    monkeypatch.setenv("APP_ALLOW_PRIVATE_LLM_NETWORK", "true")
    settings2 = AppSettings.from_env()
    assert settings2.start_scheduler is False
    assert settings2.allow_private_llm is True


def test_commit_source_detection_for_empty_release_notes() -> None:
    assert github.is_low_value_release_body("Full Changelog: https://github.com/acme/app/commits/v1.0.0")
    assert not github.is_low_value_release_body("## What's Changed\n- Fix login retry")

    commits = github.extract_commit_source(
        "Full Changelog: https://github.com/acme/app/commits/v1.0.0",
        owner="acme",
        repo="app",
    )
    assert commits == github.CommitSource("commits", ref="v1.0.0")

    compare = github.extract_commit_source(
        "Full Changelog: https://github.com/acme/app/compare/v0.9.0...v1.0.0",
        owner="acme",
        repo="app",
    )
    assert compare == github.CommitSource("compare", base="v0.9.0", head="v1.0.0")

    assert (
        github.extract_commit_source(
            "Full Changelog: https://github.com/other/app/commits/v1.0.0",
            owner="acme",
            repo="app",
        )
        is None
    )


def test_body_has_substantive_changes() -> None:
    body = "\n".join(
        f"- 支持第 {index} 项用户可见功能，改善相关行为并修复边界问题。 @user{index}"
        for index in range(8)
    )
    assert body_has_substantive_changes(body) is True
    assert body_has_substantive_changes("Full Changelog: https://github.com/acme/app/commits/v1.0.0") is False
    assert body_has_substantive_changes("- 安装：下载并运行安装包。 @a\n- 感谢所有贡献者。 @b") is False


def test_classify_audit_failure() -> None:
    from app.services.audit_failure import (
        FAILURE_MISSING_BODY,
        FAILURE_OTHER,
        FAILURE_UPSTREAM,
        classify_audit_failure,
    )

    assert classify_audit_failure("正文为空：自动重新获取 2 次后仍无正文", raw_body="x") == FAILURE_MISSING_BODY
    assert classify_audit_failure(None, raw_body="  \n ") == FAILURE_MISSING_BODY
    assert classify_audit_failure("LLM 上游错误 HTTP 502", raw_body="body") == FAILURE_UPSTREAM
    assert classify_audit_failure("LLM 请求超时: read timeout", raw_body="body") == FAILURE_UPSTREAM
    assert classify_audit_failure("LLM 未配置完整（需要 base_url、model 与 api_key）", raw_body="body") == FAILURE_UPSTREAM
    assert classify_audit_failure("LLM 输出校验失败：模型输出 JSON 解析失败", raw_body="body") == FAILURE_UPSTREAM
    assert classify_audit_failure("历史遗留的人工标记", raw_body="body") == FAILURE_OTHER
    assert classify_audit_failure(None, raw_body="body") == FAILURE_OTHER
    # 非失败状态不分类
    assert classify_audit_failure("LLM 上游错误", raw_body="body", status="draft") is None
    # 空正文优先归入正文缺失，即使错误是请求失败
    assert classify_audit_failure("LLM 请求超时", raw_body="") == FAILURE_MISSING_BODY


def test_quiet_hours_normalize_and_validation() -> None:
    from app.services import quiet_hours

    value = quiet_hours.normalize(
        {
            "days": {
                "0": {"enabled": True, "windows": [{"start": "0:00", "end": "8:00"}]},
                "1": {"enabled": True, "windows": [{"start": "09:30", "end": "24:00:00"}]},
            }
        }
    )
    assert value["days"]["0"]["windows"] == [{"start": "00:00:00", "end": "08:00:00"}]
    assert value["days"]["1"]["windows"] == [{"start": "09:30:00", "end": "24:00:00"}]
    # 未提供的星期补默认空配置，保证结构稳定
    assert value["days"]["6"] == {"enabled": False, "windows": []}

    # 开始时间必须早于结束时间（不支持跨天）
    with pytest.raises(ValueError, match="不支持跨天"):
        quiet_hours.normalize({"days": {"0": {"enabled": True, "windows": [{"start": "22:00", "end": "06:00"}]}}})
    # 24:00:00 只能作为结束时间
    with pytest.raises(ValueError, match="超出范围"):
        quiet_hours.normalize({"days": {"0": {"enabled": True, "windows": [{"start": "24:00:00", "end": "24:00:00"}]}}})
    # 时段重叠必须报错
    with pytest.raises(ValueError, match="重叠"):
        quiet_hours.normalize(
            {
                "days": {
                    "0": {
                        "enabled": True,
                        "windows": [
                            {"start": "00:00:00", "end": "10:00:00"},
                            {"start": "09:00:00", "end": "12:00:00"},
                        ],
                    }
                }
            }
        )
    # 未知星期
    with pytest.raises(ValueError, match="未知星期"):
        quiet_hours.normalize({"days": {"9": {"enabled": True, "windows": []}}})


def test_quiet_hours_blocks_only_configured_window() -> None:
    from app.services import quiet_hours

    hours = quiet_hours.normalize(
        {
            "days": {
                "0": {"enabled": True, "windows": [{"start": "00:00:00", "end": "08:00:00"}]},
            }
        }
    )
    # 2026-12-21 是周一；UTC 00:30 = 上海 08:30（不在窗口内）
    blocked, _ = quiet_hours.is_blocked_now(
        hours, tz_name="Asia/Shanghai", now=datetime(2026, 12, 21, 0, 30)
    )
    assert blocked is False
    # UTC 23:30 周日 = 上海周一 07:30（在窗口内）
    blocked, until = quiet_hours.is_blocked_now(
        hours, tz_name="Asia/Shanghai", now=datetime(2026, 12, 20, 23, 30)
    )
    assert blocked is True
    assert until == datetime(2026, 12, 21, 0, 0)  # 上海 08:00
    # 未启用的星期不受影响
    blocked, _ = quiet_hours.is_blocked_now(
        hours, tz_name="Asia/Shanghai", now=datetime(2026, 12, 22, 0, 0)
    )
    assert blocked is False


def test_quiet_hours_end_of_day_window() -> None:
    from app.services import quiet_hours

    hours = quiet_hours.normalize(
        {"days": {"0": {"enabled": True, "windows": [{"start": "00:00:00", "end": "24:00:00"}]}}}
    )
    # 周一全天禁止
    blocked, until = quiet_hours.is_blocked_now(
        hours, tz_name="UTC", now=datetime(2026, 12, 21, 12, 0)
    )
    assert blocked is True
    assert until == datetime(2026, 12, 22, 0, 0)
    # 周二 00:00 起不再禁止
    blocked, _ = quiet_hours.is_blocked_now(hours, tz_name="UTC", now=datetime(2026, 12, 22, 0, 0))
    assert blocked is False


def test_tag_name_from_source_url_and_fallback() -> None:
    from app.services import github

    assert (
        github.tag_name_from_source("https://github.com/acme/app/releases/tag/v0.5.4", "0.5.4")
        == "v0.5.4"
    )
    # URL 中的中文/百分号编码 tag 需解码
    assert (
        github.tag_name_from_source(
            "https://github.com/acme/app/releases/tag/%E5%8F%91%E5%B8%83-1.0", "1.0"
        )
        == "发布-1.0"
    )
    # 无 source_url 或链接不合规时退回版本号
    assert github.tag_name_from_source(None, "v1.1.9") == "v1.1.9"
    assert github.tag_name_from_source("https://example.com/whatever", "2.0.0") == "2.0.0"


def test_fetch_tag_commit_message_prefers_commit_and_truncates() -> None:
    import httpx

    from app.services import github

    long_message = "feat: 长正文\n\n" + ("详细说明。" * 5000)

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/commits/v1.0.0"):
            return httpx.Response(200, json={"sha": "a" * 40, "commit": {"message": long_message}})
        return httpx.Response(404, json={"message": "Not Found"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        message = github.fetch_tag_commit_message(
            client, "acme", "app", "v1.0.0", token=None, api_base="https://api.github.com", retries=0
        )
    finally:
        client.close()
    assert message is not None
    assert message.startswith("feat: 长正文")
    assert len(message) <= github._TAG_BODY_MAX_CHARS
    assert message.endswith("（正文过长，已截断）")


def test_fetch_tag_commit_message_falls_back_to_annotated_tag() -> None:
    import httpx

    from app.services import github

    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls.append(path)
        if path.endswith("/commits/v2.0.0"):
            # commit 标题过短，应继续尝试 annotated tag
            return httpx.Response(200, json={"sha": "c" * 40, "commit": {"message": "v2.0.0"}})
        if "/git/ref/tags/v2.0.0" in path:
            return httpx.Response(
                200, json={"ref": "refs/tags/v2.0.0", "object": {"type": "tag", "sha": "d" * 40}}
            )
        if f"/git/tags/{'d' * 40}" in path:
            return httpx.Response(
                200,
                json={
                    "tag": "v2.0.0",
                    "message": "v2.0.0 正式版\n\n- 重构数据模型\n- 修复上传回归",
                    "object": {"type": "commit", "sha": "c" * 40},
                },
            )
        return httpx.Response(404, json={"message": "Not Found"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        message = github.fetch_tag_commit_message(
            client, "acme", "app", "v2.0.0", token=None, api_base="https://api.github.com", retries=0
        )
    finally:
        client.close()
    assert message is not None
    assert "重构数据模型" in message
    assert any("/git/ref/tags/v2.0.0" in path for path in calls)


def test_fetch_tag_commit_message_returns_none_when_absent() -> None:
    import httpx

    from app.services import github

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "Not Found"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        assert (
            github.fetch_tag_commit_message(
                client, "acme", "app", "v9.9.9", token=None, api_base="https://api.github.com", retries=0
            )
            is None
        )
    finally:
        client.close()


def test_fetch_tag_commit_message_escapes_special_tag_names() -> None:
    import httpx

    from app.services import github

    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.raw_path.decode())
        return httpx.Response(200, json={"sha": "e" * 40, "commit": {"message": "release notes for special tag"}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        message = github.fetch_tag_commit_message(
            client, "acme", "app", "release/1.0", token=None, api_base="https://api.github.com", retries=0
        )
    finally:
        client.close()
    assert message == "release notes for special tag"
    # 斜杠必须编码，否则会被当成路径分隔导致 404
    assert "release%2F1.0" in seen[0]
