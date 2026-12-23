"""CLI（migrate / password / totp / import-legacy / export）与旧数据导入导出。"""

from __future__ import annotations

import base64
import html
import io
import json
import re
from datetime import datetime
from pathlib import Path

import httpx
import pytest

from app import cli
from app.core.passwords import verify_password
from app.core.timeutil import to_iso, utcnow
from app.db.migrations import current_version, latest_version
from app.db.engine import create_engine_for
from app.main import create_app
from conftest import auth_headers, login, read_admin_password, read_totp_secret
from fastapi.testclient import TestClient


def _clean_env(monkeypatch) -> None:
    for name in (
        "APP_PASSWORD",
        "APP_PASSWORD_HASH",
        "APP_PASSWORD_FILE",
        "APP_TOTP",
        "APP_TOTP_FILE",
        "APP_MASTER_KEY",
    ):
        monkeypatch.delenv(name, raising=False)


def _parse_json_stdout(text: str) -> dict:
    start = text.find("{")
    end = text.rfind("}")
    assert start >= 0 and end > start, text
    return json.loads(text[start : end + 1])


def _atom(entries: list[tuple[str, str, str]]) -> bytes:
    parts = ['<?xml version="1.0" encoding="UTF-8"?>', '<feed xmlns="http://www.w3.org/2005/Atom">']
    for version, updated, body_html in entries:
        parts.append(
            "<entry>"
            f"<title>Release {version}</title>"
            f'<link rel="alternate" href="https://github.com/acme/demo/releases/tag/{version}"/>'
            f"<updated>{updated}</updated>"
            f'<content type="html">{html.escape(body_html)}</content>'
            "</entry>"
        )
    parts.append("</feed>")
    return "".join(parts).encode("utf-8")


def _make_legacy_dir(base: Path) -> Path:
    legacy = base / "legacy"
    (legacy / "changelogs").mkdir(parents=True)
    (legacy / "raw").mkdir()
    (legacy / "reports").mkdir()
    (legacy / "repos.json").write_text(
        json.dumps(
            {
                "proxy": "http://127.0.0.1:7890",
                "request": {"baseline_entries": 8, "max_new_versions": 150, "timeout_seconds": 25},
                "repos": [
                    {"id": "demo", "repo": "acme/demo", "name_zh": "演示仓库", "channel": "stable", "enabled": True},
                    {"id": "gone", "repo": "acme/gone", "name_zh": "Gone Repo", "channel": "any", "enabled": False},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (legacy / "state.json").write_text(
        json.dumps(
            {
                "repos": {
                    "demo": {
                        "version": "v1.1.0",
                        "recorded_at": "2026-12-10T08:00:00+08:00",
                        "oldest": "v1.0.0",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    (legacy / "changelogs" / "demo.md").write_text(
        "## v1.0.0 · 2026-12-01\n"
        "- **功能**：旧版功能 A\n"
        "发布页：https://github.com/acme/demo/releases/tag/v1.0.0\n\n"
        "## v1.1.0 · 2026-12-05\n"
        "- **修复**：旧版修复 B\n",
        encoding="utf-8",
    )
    (legacy / "raw" / "demo.atom").write_bytes(
        _atom(
            [
                ("v1.2.0", "2026-12-08T10:00:00Z", "<p>Atom raw body for 1.2</p>"),
                ("v1.1.0", "2026-12-05T10:00:00Z", "<p>Atom raw body for 1.1</p>"),
            ]
        )
    )
    (legacy / "raw" / "parsed.json").write_text(
        json.dumps(
            {
                "repos": [
                    {
                        "id": "demo",
                        "new_versions": [
                            {
                                "version": "v1.0.0",
                                "body": "Parsed raw body for 1.0",
                                "published": "2026-11-30T16:00:00Z",
                                "url": "https://github.com/acme/demo/releases/tag/v1.0.0",
                            }
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (legacy / "reports" / "2026-12-01.md").write_text("# 旧版日报 2026-12-01\n", encoding="utf-8")
    return legacy


def test_cli_migrate_and_basic_commands(monkeypatch, tmp_path, capsys) -> None:
    _clean_env(monkeypatch)
    data_dir = tmp_path / "cli-data"
    monkeypatch.setenv("APP_DATA_DIR", str(data_dir))
    assert cli.main(["migrate"]) == 0
    out = capsys.readouterr().out
    assert "已应用迁移" in out
    assert current_version(create_engine_for(data_dir)) == latest_version()
    assert cli.main(["migrate"]) == 0
    assert "已是最新" in capsys.readouterr().out
    # totp show / reset
    assert cli.main(["totp", "show"]) == 0
    totp_lines = capsys.readouterr().out.strip().splitlines()
    secret1 = totp_lines[0]
    assert re.fullmatch(r"[A-Z2-7]+", secret1) and len(secret1) >= 16
    assert len(totp_lines) == 2
    assert totp_lines[1].startswith("otpauth://totp/GitHub%20Release%20Watch:admin?secret=")
    assert secret1 in totp_lines[1]
    assert (Path(data_dir) / "totp_secret").read_text().strip() == secret1
    assert cli.main(["totp", "reset"]) == 0
    reset_lines = capsys.readouterr().out.strip().splitlines()
    secret2 = reset_lines[0]
    assert secret2 != secret1
    assert secret2 in reset_lines[1] and reset_lines[1].startswith("otpauth://totp/")
    assert (Path(data_dir) / "totp_secret").read_text().strip() == secret2
    # 管理员密码 show / reset
    assert cli.main(["password", "show"]) == 0
    captured = capsys.readouterr()
    pw1 = captured.out.strip()
    assert len(pw1) == 24
    assert pw1 == (Path(data_dir) / "admin_password").read_text().strip()
    assert (Path(data_dir) / "admin_password").stat().st_mode & 0o777 == 0o600
    assert cli.main(["password", "reset"]) == 0
    pw2 = capsys.readouterr().out.strip()
    assert len(pw2) == 24 and pw2 != pw1
    assert (Path(data_dir) / "admin_password").read_text().strip() == pw2


def test_cli_hash_and_compat(monkeypatch, tmp_path, capsys) -> None:
    _clean_env(monkeypatch)
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path / "hashdata"))
    plain = "my-strong-password-123"
    monkeypatch.setattr("sys.stdin", io.StringIO(plain + "\n"))
    assert cli.main(["password", "hash"]) == 0
    hash1 = capsys.readouterr().out.strip()
    assert hash1.startswith("$argon2id$")
    assert verify_password(hash1, plain)
    monkeypatch.setattr("sys.stdin", io.StringIO(plain + "\n"))
    assert cli.main(["password-hash"]) == 0
    hash2 = capsys.readouterr().out.strip()
    assert hash2.startswith("$argon2id$")
    assert verify_password(hash2, plain)
    # 长度不足
    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    assert cli.main(["password", "hash"]) == 2
    assert "不足 12" in capsys.readouterr().err


def test_cli_show_reset_with_env_override(monkeypatch, tmp_path, capsys) -> None:
    _clean_env(monkeypatch)
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path / "envdata"))
    monkeypatch.setenv("APP_PASSWORD", "env-provided-password-42")
    assert cli.main(["password", "show"]) == 0
    captured = capsys.readouterr()
    assert "环境变量" in captured.err
    assert "env-provided-password-42" not in captured.out
    assert cli.main(["password", "reset"]) == 2
    assert "环境变量" in capsys.readouterr().err
    # 未生成自动明文文件
    assert not (Path(tmp_path / "envdata") / "admin_password").exists()


def test_import_legacy_cli_and_data(monkeypatch, tmp_path, capsys) -> None:
    legacy = _make_legacy_dir(tmp_path)
    _clean_env(monkeypatch)
    data_dir = tmp_path / "imported"
    monkeypatch.setenv("APP_DATA_DIR", str(data_dir))
    assert cli.main(["import-legacy", str(legacy)]) == 0
    summary = _parse_json_stdout(capsys.readouterr().out)
    assert summary["repos_created"] == 2
    assert summary["releases_created"] == 3  # 2 个 changelog 版本 + atom 新增 v1.2.0
    assert summary["audits_imported"] == 2
    assert summary["raw_filled"] == 3  # atom 2 个 + parsed 1 个
    assert summary["reports_copied"] == 1
    assert summary["fts_indexed"] == 3
    assert set(summary["settings_seeded"]) == {
        "github_proxy",
        "baseline_entries",
        "max_new_versions_per_run",
        "github_request_timeout_seconds",
    }
    assert summary["backup"] and Path(summary["backup"]).is_file()
    assert (data_dir / "legacy-reports" / "2026-12-01.md").read_text().startswith("# 旧版日报")
    # 再次导入：不重复建版本、不重复回填
    assert cli.main(["import-legacy", str(legacy)]) == 0
    summary2 = _parse_json_stdout(capsys.readouterr().out)
    assert summary2["repos_created"] == 0
    assert summary2["repos_updated"] == 2
    assert summary2["releases_created"] == 0
    assert summary2["raw_filled"] == 0
    assert summary2["audits_imported"] == 2
    assert len(list((data_dir / "backups").glob("*.bak"))) == 2
    # 不存在目录
    assert cli.main(["import-legacy", str(tmp_path / "nope")]) == 2
    capsys.readouterr()


def test_export_and_imported_data_served(monkeypatch, tmp_path, capsys) -> None:
    legacy = _make_legacy_dir(tmp_path)
    _clean_env(monkeypatch)
    data_dir = tmp_path / "served"
    monkeypatch.setenv("APP_DATA_DIR", str(data_dir))
    assert cli.main(["import-legacy", str(legacy)]) == 0
    capsys.readouterr()
    export_dir = tmp_path / "export"
    assert cli.main(["export", str(export_dir)]) == 0
    export_summary = _parse_json_stdout(capsys.readouterr().out)
    assert export_summary["repos"] == 2
    assert export_summary["changelogs"] == 2
    assert export_summary["raw_files"] == 3
    assert export_summary["reports"] == 2
    repos_json = json.loads((export_dir / "repos.json").read_text(encoding="utf-8"))
    assert {r["name"] for r in repos_json["repos"]} == {"演示仓库", "Gone Repo"}
    assert repos_json["settings"]["repo_check_interval_minutes"] == 60
    assert repos_json["settings"]["baseline_entries"] == 8
    assert "llm_api_key" not in json.dumps(repos_json["settings"])
    assert "github_oauth_client_secret" not in json.dumps(repos_json["settings"])
    state_json = json.loads((export_dir / "state.json").read_text(encoding="utf-8"))
    demo_slug = next(iter(state_json["repos"]))
    assert state_json["repos"][demo_slug]["last_version"] in ("v1.2.0", "v1.1.0")
    assert (export_dir / "changelogs" / f"{demo_slug}.md").read_text().startswith("# 演示仓库 更新日志")
    assert any((export_dir / "reports").glob("2026-12-*.md"))
    assert (export_dir / "raw" / "releases.json").is_file()
    raw_files = list((export_dir / "raw").rglob("*.md"))
    assert len(raw_files) == 3
    # 导出不含管理员密码/TOTP 密钥/主密钥
    admin_pw = read_admin_password(
        cli.AppSettings.from_env()  # type: ignore[attr-defined]
    )
    secret = (Path(data_dir) / "totp_secret").read_text().strip()
    master_key = (Path(data_dir) / "master.key").read_text().strip()
    for path in export_dir.rglob("*"):
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            assert admin_pw not in text
            assert secret not in text
            assert master_key not in text
    # 用导入的数据启动应用
    settings = cli.AppSettings.from_env()
    with TestClient(create_app(settings)) as client:
        csrf = login(client, settings, password=admin_pw, reset_replay=False)
        headers = auth_headers(csrf)
        repos = client.get("/api/repos").json()["items"]
        by_name = {r["name"]: r for r in repos}
        assert set(by_name) == {"演示仓库", "Gone Repo"}
        demo = by_name["演示仓库"]
        assert demo["channel"] == "stable"
        assert demo["enabled"] is True
        assert by_name["Gone Repo"]["enabled"] is False
        assert by_name["Gone Repo"]["channel"] == "any"
        detail = client.get(f"/api/repos/{demo['id']}").json()
        assert detail["stats"]["releases"] == 3
        assert detail["stats"]["approved"] == 2
        assert detail["stats"]["no_audit"] == 1
        assert detail["last_version"] == "v1.2.0"
        assert detail["last_success_at"] == "2026-12-10T00:00:00Z"
        versions = client.get(f"/api/repos/{demo['id']}/versions").json()["items"]
        by_version = {v["version"]: v for v in versions}
        assert by_version["v1.2.0"]["audit"] is None
        assert by_version["v1.1.0"]["audit"]["status"] == "approved"
        # 原始正文回填
        v12 = client.get(f"/api/versions/{by_version['v1.2.0']['id']}").json()
        assert v12["raw_body"] == "Atom raw body for 1.2"
        assert v12["body_source"] == "atom"
        v11 = client.get(f"/api/versions/{by_version['v1.1.0']['id']}").json()
        assert v11["raw_body"] == "Atom raw body for 1.1"
        v10 = client.get(f"/api/versions/{by_version['v1.0.0']['id']}").json()
        assert v10["raw_body"] == "Parsed raw body for 1.0"
        # 搜索与报告
        assert client.get("/api/search", params={"q": "旧版修复"}).json()["total"] == 1
        assert client.get("/api/search", params={"q": "Atom raw"}).json()["total"] == 2
        report_dates = {item["date"] for item in client.get("/api/reports").json()["items"]}
        assert report_dates == {"2026-12-01", "2026-12-05"}
        # 旧��局参数种子 + 仓库覆盖
        values = client.get("/api/settings").json()["values"]
        assert values["github_proxy"] == "http://127.0.0.1:7890"
        assert values["baseline_entries"] == 8
        assert values["max_new_versions_per_run"] == 150
        assert values["github_request_timeout_seconds"] == 25
        # 导出不含密钥：加入 LLM 密钥后再导出
        assert client.put(
            "/api/settings", headers=headers, json={"llm_api_key": "sk-export-secret-khva"}
        ).status_code == 200
        export_dir2 = tmp_path / "export2"
        assert cli.main(["export", str(export_dir2)]) == 0
        capsys.readouterr()
        for path in export_dir2.rglob("*"):
            if path.is_file():
                assert "sk-export-secret-khva" not in path.read_text(encoding="utf-8", errors="replace")


def test_cli_reaudit_suspicious_dry_run_and_apply(monkeypatch, tmp_path, capsys) -> None:
    data_dir = tmp_path / "reauditcli"
    data_dir.mkdir()
    monkeypatch.setenv("APP_DATA_DIR", str(data_dir))
    _clean_env(monkeypatch)
    assert cli.main(["migrate"]) == 0

    import json as _json
    from datetime import timedelta as _timedelta

    from app.core.timeutil import utcnow as _utcnow
    from app.db.engine import make_session_factory
    from app.db.models import Audit, Job, Release, Repo

    engine = create_engine_for(data_dir)
    factory = make_session_factory(engine)
    now = _utcnow()
    with factory() as db:
        repo = Repo(
            name="Suspicious",
            url="https://github.com/acme/suspicious",
            owner="acme",
            repo="suspicious",
            channel="stable",
            source_strategy="auto",
            proxy_mode="inherit",
            enabled=True,
            next_check_at=now + _timedelta(hours=1),
            created_at=now,
            updated_at=now,
        )
        db.add(repo)
        db.flush()
        body = "\n".join(
            f"- 支持第 {index} 项用户可见功能，改善相关行为并修复边界问题。 @user{index}"
            for index in range(8)
        )
        release = Release(
            repo_id=repo.id,
            version="v3.0.0",
            published_at=now,
            is_prerelease=False,
            source_url="https://github.com/acme/suspicious/releases/tag/v3.0.0",
            raw_body=body,
            raw_hash="hash",
            body_source="api",
            is_baseline=False,
            fetched_at=now,
        )
        db.add(release)
        db.flush()
        db.add(
            Audit(
                release_id=release.id,
                prompt_version="audit_v1",
                model="old-model",
                draft_json=_json.dumps(
                    {
                        "summary": "该版本没有用户可见变更。",
                        "no_user_visible_changes": True,
                        "confidence": "high",
                        "risk": {"breaking": False, "security": False, "major": False},
                        "items": [],
                        "notes": "",
                    },
                    ensure_ascii=False,
                ),
                draft_md="## v3.0.0\n\n- 无明显用户可见变更\n",
                final_md=None,
                status="approved",
                confidence="high",
                high_risk=False,
                risk_flags_json=_json.dumps({"breaking": False, "security": False, "major": False}),
                tokens_in=0,
                tokens_out=0,
                cost_usd=0.0,
                error=None,
                auto_retry_round=0,
                created_at=now,
                updated_at=now,
            )
        )
        db.commit()

    assert cli.main(["reaudit-suspicious"]) == 0
    out = capsys.readouterr().out
    assert "疑似误判的审核记录：1 条" in out
    assert "[dry-run]" in out and "v3.0.0" in out
    with factory() as db:
        assert db.query(Job).count() == 0
        audit = db.query(Audit).first()
        assert audit.status == "approved"

    # 未配置 LLM 时拒绝入队并计入失败，不修改审核状态
    assert cli.main(["reaudit-suspicious", "--apply"]) == 1
    assert "LLM 未配置完整" in capsys.readouterr().err
    with factory() as db:
        assert db.query(Job).count() == 0
        assert db.query(Audit).first().status == "approved"

    # 配置 LLM 后再执行 --apply 才真正入队
    from app.core.config import AppSettings as _AppSettings
    from app.services import secrets as _secrets
    from app.services import settings as _settings
    from app.services.runtime import build_runtime as _build_runtime

    runtime = _build_runtime(_AppSettings.from_env(), initialize=True)
    with runtime.session() as db:
        _settings.update_settings(
            db,
            runtime,
            {"llm_base_url": "https://llm.test/v1", "llm_model": "audit-model"},
        )
        _secrets.set_secret(db, runtime, "llm_api_key", "sk-status-1")
        db.commit()

    assert cli.main(["reaudit-suspicious", "--apply"]) == 0
    out = capsys.readouterr().out
    assert "已入队任务" in out
    with factory() as db:
        job = db.query(Job).filter(Job.kind == "audit_release").first()
        assert job is not None and job.status == "queued"
        audit = db.query(Audit).first()
        assert audit.status == "draft"
        assert audit.reviewed_at is None
