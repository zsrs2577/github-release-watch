"""运维 CLI：migrate / password show|reset|hash（兼容 password-hash）/ totp show|reset / import-legacy / export。"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import select

from .core.config import AppSettings
from .core.crypto import load_crypto
from .core.logging import setup_logging
from .core.passwords import generate_password, hash_password
from .db.engine import create_engine_for, make_session_factory, session_scope
from .db.migrations import apply_migrations, current_version, latest_version
from .db.models import Audit, Release
from .services import auth, legacy, settings as settings_service
from .services.runtime import build_runtime


def _read_password_from_stdin() -> str:
    if sys.stdin is not None and not sys.stdin.isatty():
        line = sys.stdin.readline()
        return line.rstrip("\r\n")
    first = getpass.getpass("输入管理员密码（至少 12 位）: ")
    second = getpass.getpass("再次输入确认: ")
    if first != second:
        raise ValueError("两次输入不一致")
    return first


def _cmd_migrate(_args: argparse.Namespace) -> int:
    config = AppSettings.from_env()
    setup_logging(config.log_level, None)
    config.data_dir.mkdir(parents=True, exist_ok=True)
    engine = create_engine_for(config.data_dir)
    try:
        before = current_version(engine)
        applied = apply_migrations(engine)
        after = current_version(engine)
    finally:
        engine.dispose()
    if applied:
        print(f"已应用迁移：{', '.join(str(v) for v in applied)}（schema v{before} → v{after}）")
    else:
        print(f"数据库已是最新（schema v{after}，最新 v{latest_version()}）")
    return 0


def _cmd_password_show(_args: argparse.Namespace) -> int:
    runtime = build_runtime(AppSettings.from_env(), initialize=True)
    with runtime.session() as db:
        state = auth.get_or_create_auth_state(db)
        source = auth.password_source(runtime.config, state)
    if source != "stored":
        print(f"管理员密码由环境变量提供（来源：{source}），无法从数据库显示明文。", file=sys.stderr)
        return 0
    content = auth.get_admin_password_file_content(runtime)
    if not content:
        print(
            f"明文文件不存在：{runtime.config.admin_password_file}；"
            "如已删除，请使用 CLI 重新生成（password reset）。",
            file=sys.stderr,
        )
        return 1
    print(content)
    print(f"（来源：{runtime.config.admin_password_file}，权限应为 0600；建议存入密码管理器后删除明文文件）", file=sys.stderr)
    return 0


def _cmd_password_reset(_args: argparse.Namespace) -> int:
    runtime = build_runtime(AppSettings.from_env(), initialize=True)
    with runtime.session() as db:
        state = auth.get_or_create_auth_state(db)
        source = auth.password_source(runtime.config, state)
        if source != "stored":
            print(
                f"当前管理员密码由环境变量提供（来源：{source}），CLI 重置不会改变登录密码；"
                "请修改 APP_PASSWORD / APP_PASSWORD_HASH 后重启。",
                file=sys.stderr,
            )
            return 2
        new_password = auth.rotate_admin_password(db, runtime)
    print(new_password)
    print(
        f"已生成新的管理员密码并写入 {runtime.config.admin_password_file}（0600）；全部会话已撤销。",
        file=sys.stderr,
    )
    return 0


def _cmd_password_hash(_args: argparse.Namespace) -> int:
    try:
        plain = _read_password_from_stdin()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if len(plain) < 12:
        print("管理员密码长度不足 12，拒绝生成哈希。", file=sys.stderr)
        return 2
    print(hash_password(plain))
    return 0


def _cmd_totp_show(_args: argparse.Namespace) -> int:
    runtime = build_runtime(AppSettings.from_env(), initialize=True)
    from .core.totp import read_totp_secret

    secret = read_totp_secret(runtime.config.totp_file)
    if not secret:
        print("TOTP 密钥不存在或不可读。", file=sys.stderr)
        return 1
    _print_totp(secret)
    print(
        "（请把该 Base32 密钥录入 TOTP 认证器；密钥不得写入日志或提交历史）",
        file=sys.stderr,
    )
    return 0


def _print_totp(secret: str) -> None:
    """输出 Base32 密钥与可直接导入认证器的 otpauth:// URI（仅标准输出）。"""

    from urllib.parse import quote

    issuer = "GitHub Release Watch"
    label = quote(f"{issuer}:admin", safe=":")
    print(secret)
    print(f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}")


def _cmd_totp_reset(_args: argparse.Namespace) -> int:
    runtime = build_runtime(AppSettings.from_env(), initialize=True)
    with runtime.session() as db:
        secret = auth.reset_totp(runtime, db)
    _print_totp(secret)
    print("已重置 TOTP 密钥并撤销全部会话；请重新录入认证器。", file=sys.stderr)
    return 0


def _cmd_import_legacy(args: argparse.Namespace) -> int:
    runtime = build_runtime(AppSettings.from_env(), initialize=True)
    try:
        summary = legacy.import_legacy(runtime, args.directory)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    runtime = build_runtime(AppSettings.from_env(), initialize=True)
    summary = legacy.export_all(runtime, args.directory)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _cmd_summarize_audits(args: argparse.Namespace) -> int:
    """为缺少版本概要的历史审核补生成 summary（不改变审核状态）。"""

    from .services import llm

    runtime = build_runtime(AppSettings.from_env(), initialize=True)
    with runtime.session() as db:
        cfg = llm.build_llm_config(db, runtime)
        if not cfg.configured:
            print("LLM 未配置完整，无法补生成版本概要", file=sys.stderr)
            return 1
        rows = db.execute(
            select(Audit, Release)
            .join(Release, Release.id == Audit.release_id)
            .where(Audit.draft_json.is_not(None))
            .order_by(Audit.id.asc())
        ).all()
        generated = skipped = failed = 0
        for audit, release in rows:
            payload: Any = {}
            try:
                payload = json.loads(audit.draft_json or "{}")
            except ValueError:
                payload = {}
            has_summary = isinstance(payload, dict) and bool(str(payload.get("summary") or "").strip())
            if has_summary and not args.force:
                skipped += 1
                continue
            try:
                summary = llm.generate_summary_for_audit(db, runtime, release, audit)
            except Exception as exc:  # noqa: BLE001 - 单条失败继续，保留调用记录
                db.commit()
                failed += 1
                print(f"#audit {audit.id} {release.version}: 失败：{exc}")
                continue
            db.commit()
            generated += 1
            print(f"#audit {audit.id} {release.version}: {summary[:90]}")
        print(f"汇总：生成 {generated}，已有概要跳过 {skipped}，失败 {failed}")
        return 0 if failed == 0 else 1


def _cmd_reaudit_suspicious(args: argparse.Namespace) -> int:
    """找出「无可见变更」但原文有多条变更的审核，默认只列出，--apply 才重新入队。"""

    from .schemas.audit import body_has_substantive_changes
    from .services import review

    runtime = build_runtime(AppSettings.from_env(), initialize=True)
    with runtime.session() as db:
        rows = db.execute(
            select(Audit, Release)
            .join(Release, Release.id == Audit.release_id)
            .where(Audit.draft_json.is_not(None))
            .order_by(Audit.id.asc())
        ).all()
        candidates: list[tuple[Audit, Release]] = []
        for audit, release in rows:
            try:
                payload = json.loads(audit.draft_json or "{}")
            except ValueError:
                continue
            if not isinstance(payload, dict) or not payload.get("no_user_visible_changes"):
                continue
            if not body_has_substantive_changes(release.raw_body or ""):
                continue
            candidates.append((audit, release))
        limit = max(1, int(args.limit))
        print(f"疑似误判的审核记录：{len(candidates)} 条（仅处理前 {limit} 条）")
        enqueued = failed = 0
        for audit, release in candidates[:limit]:
            if not args.apply:
                print(
                    f"[dry-run] #audit {audit.id} {release.version} "
                    f"prompt={audit.prompt_version or '—'} status={audit.status} "
                    f"原文 {len(release.raw_body or '')} 字符"
                )
                continue
            try:
                job, created = review.enqueue_reaudit(db, runtime, release, audit)
                db.commit()
            except Exception as exc:  # noqa: BLE001 - 单条失败继续
                db.rollback()
                failed += 1
                print(f"#audit {audit.id} {release.version}: 入队失败：{exc}", file=sys.stderr)
                continue
            enqueued += 1
            print(
                f"#audit {audit.id} {release.version}: 已入队任务 #{job.id} "
                f"created={created} prompt={audit.prompt_version or '—'}"
            )
        if args.apply:
            print(f"汇总：入队 {enqueued}，失败 {failed}")
        else:
            print("这是 dry-run；确认后追加 --apply 才会重新入队。")
        return 0 if failed == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="GitHub Release Watch 运维命令行",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_migrate = sub.add_parser("migrate", help="执行数据库迁移")
    p_migrate.set_defaults(func=_cmd_migrate)

    p_pw = sub.add_parser("password", help="管理员密码管理")
    pw_sub = p_pw.add_subparsers(dest="action", required=True)
    p_show = pw_sub.add_parser("show", help="显示当前自动生成的管理员密码")
    p_show.set_defaults(func=_cmd_password_show)
    p_reset = pw_sub.add_parser("reset", help="生成新的管理员密码并撤销全部会话")
    p_reset.set_defaults(func=_cmd_password_reset)
    p_hash = pw_sub.add_parser("hash", help="从标准输入读取密码并输出 Argon2 哈希")
    p_hash.set_defaults(func=_cmd_password_hash)

    p_hash_compat = sub.add_parser("password-hash", help="兼容别名：输出密码哈希")
    p_hash_compat.set_defaults(func=_cmd_password_hash)

    p_totp = sub.add_parser("totp", help="TOTP 密钥管理")
    totp_sub = p_totp.add_subparsers(dest="action", required=True)
    p_totp_show = totp_sub.add_parser("show", help="显示 TOTP 密钥")
    p_totp_show.set_defaults(func=_cmd_totp_show)
    p_totp_reset = totp_sub.add_parser("reset", help="重置 TOTP 密钥并撤销全部会话")
    p_totp_reset.set_defaults(func=_cmd_totp_reset)

    p_import = sub.add_parser("import-legacy", help="导入旧版 release-watch 数据目录")
    p_import.add_argument("directory", help="旧数据目录（含 repos.json/state.json/changelogs/raw/reports）")
    p_import.set_defaults(func=_cmd_import_legacy)

    p_export = sub.add_parser("export", help="导出 repos/changelogs/reports/raw 快照")
    p_export.add_argument("directory", help="导出目标目录")
    p_export.set_defaults(func=_cmd_export)

    p_summarize = sub.add_parser("summarize-audits", help="为缺少版本概要的历史审核补生成 summary")
    p_summarize.add_argument("--force", action="store_true", help="已有概要的审核也重新生成")
    p_summarize.set_defaults(func=_cmd_summarize_audits)

    p_reaudit = sub.add_parser(
        "reaudit-suspicious",
        help="列出「无可见变更」但原文含多条变更的审核；--apply 时重新入队",
    )
    p_reaudit.add_argument("--apply", action="store_true", help="真正入队（默认只列出，不修改数据）")
    p_reaudit.add_argument("--limit", type=int, default=100, help="最多处理多少条（默认 100）")
    p_reaudit.set_defaults(func=_cmd_reaudit_suspicious)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:  # pragma: no cover
        print("已取消", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
