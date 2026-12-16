"""旧版 release-watch 数据导入（import-legacy）与快照导出（export）。"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.logging import get_logger
from ..core.settings_specs import SETTING_SPECS
from ..core.timeutil import (
    date_start_utc,
    is_date_str,
    local_date_str,
    parse_iso,
    to_iso,
    utcnow,
)
from ..db.models import Audit, Release, Repo, Setting
from . import github, reports, search, settings as settings_service

logger = get_logger("legacy")

_CHANGELOG_SECTION_RE = re.compile(
    r"^##\s+(.+?)\s*[·•]\s*(\d{4}-\d{2}-\d{2})\s*$"
)
_RELEASE_URL_RE = re.compile(r"发布页[：:]\s*(https?://\S+)")
_SAFE_NAME_RE = re.compile(r"[^0-9A-Za-z._-]+")


def _safe_filename(value: str) -> str:
    cleaned = _SAFE_NAME_RE.sub("_", (value or "").strip()).strip("._")
    return cleaned or "unknown"


def _backup_database(data_dir: Path) -> str | None:
    db_path = data_dir / "data.sq"
    if not db_path.is_file():
        return None
    backup_dir = data_dir / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = backup_dir / f"data.sq.{stamp}.bak"
    counter = 1
    while target.exists():
        target = backup_dir / f"data.sq.{stamp}-{counter}.bak"
        counter += 1
    try:
        source = sqlite3.connect(str(db_path))
        dest = sqlite3.connect(str(target))
        try:
            source.backup(dest)
        finally:
            dest.close()
            source.close()
        try:
            target.chmod(0o600)
        except OSError:  # pragma: no cover
            pass
    except sqlite3.Error:  # pragma: no cover
        return None
    return str(target)


def _parse_legacy_repo_full(value: str) -> tuple[str, str] | None:
    text = (value or "").strip().strip("/")
    if text.endswith(".git"):
        text = text[:-4]
    if text.startswith("https://github.com/"):
        text = text[len("https://github.com/") :]
    parts = [part for part in text.split("/") if part]
    if len(parts) != 2:
        return None
    owner, repo = parts
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", owner):
        return None
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", repo):
        return None
    return owner, repo


def _seed_legacy_setting(db: Session, runtime: Any, key: str, raw: Any) -> bool:
    """仅当数据库无该设置且值合法时写入旧全局参数。"""

    if raw is None:
        return False
    if db.get(Setting, key) is not None:
        return False
    spec = SETTING_SPECS.get(key)
    if spec is None or spec.secret:
        return False
    try:
        value = settings_service.parse_value(
            spec, raw, allow_private_llm=runtime.config.allow_private_llm
        )
    except (ValueError, TypeError):
        return False
    db.add(Setting(key=key, value_json=json.dumps(value, ensure_ascii=False), updated_at=utcnow()))
    return True


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _get_or_create_release(
    db: Session,
    runtime: Any,
    repo: Repo,
    version: str,
    *,
    published_at: datetime | None,
    source_url: str | None,
    release_map: dict[str, Release],
    now: datetime,
    is_baseline: bool = True,
) -> tuple[Release, bool]:
    key = github.canon(version)
    existing = release_map.get(key)
    if existing is not None:
        return existing, False
    release = Release(
        repo_id=repo.id,
        version=version,
        published_at=published_at,
        is_prerelease=github.is_prerelease_version(version),
        source_url=source_url
        or f"{runtime.config.github_web_base}/{repo.owner}/{repo.repo}/releases/tag/{version}",
        raw_body="",
        raw_hash=None,
        body_source="none",
        is_baseline=is_baseline,
        fetched_at=now,
    )
    db.add(release)
    db.flush()
    release_map[key] = release
    return release, True


def _import_changelog(
    db: Session,
    runtime: Any,
    repo: Repo,
    path: Path,
    *,
    tz_name: str,
    now: datetime,
    summary: dict[str, Any],
) -> None:
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    sections: list[tuple[str, str, list[str]]] = []
    current: tuple[str, str, list[str]] | None = None
    for line in lines:
        match = _CHANGELOG_SECTION_RE.match(line)
        if match:
            heading, date_text = match.group(1).strip(), match.group(2).strip()
            version = github.extract_version(heading) or heading
            current = (version, date_text, [])
            sections.append(current)
            continue
        if line.startswith("## ") and current is not None:
            current = None
            continue
        if current is not None:
            current[2].append(line)
    if not sections:
        return
    releases = db.execute(select(Release).where(Release.repo_id == repo.id)).scalars().all()
    release_map: dict[str, Release] = {github.canon(row.version): row for row in releases}
    for version, date_text, body_lines in sections:
        body = "\n".join(body_lines).strip()
        if not body:
            continue
        published_at = None
        if is_date_str(date_text):
            published_at = date_start_utc(date_text, tz_name)
        url_match = _RELEASE_URL_RE.search(body)
        source_url = url_match.group(1) if url_match else None
        release, created = _get_or_create_release(
            db,
            runtime,
            repo,
            version,
            published_at=published_at,
            source_url=source_url,
            release_map=release_map,
            now=now,
        )
        if created:
            summary["releases_created"] += 1
        audit = db.execute(select(Audit).where(Audit.release_id == release.id)).scalars().first()
        if audit is None:
            audit = Audit(
                release_id=release.id,
                prompt_version="legacy",
                model=None,
                draft_json=None,
                draft_md=None,
                final_md=body,
                status="approved",
                confidence=None,
                high_risk=False,
                risk_flags_json=json.dumps({"breaking": False, "security": False, "major": False}),
                tokens_in=0,
                tokens_out=0,
                cost_usd=0.0,
                error=None,
                review_note=None,
                reviewed_at=published_at or now,
                created_at=now,
                updated_at=now,
            )
            db.add(audit)
        else:
            audit.final_md = body
            audit.status = "approved"
            audit.error = None
            audit.reviewed_at = published_at or audit.reviewed_at or now
            audit.updated_at = now
            if not audit.prompt_version:
                audit.prompt_version = "legacy"
        summary["audits_imported"] += 1
    db.flush()


def _fill_release_body(
    release: Release,
    *,
    body: str,
    published_at: datetime | None,
    source_url: str | None,
    body_source: str,
) -> bool:
    if not (body or "").strip():
        return False
    if (release.raw_body or "").strip():
        return False
    release.raw_body = body
    release.raw_hash = __import__("hashlib").sha256(body.encode("utf-8")).hexdigest()
    release.body_source = body_source
    if release.published_at is None and published_at is not None:
        release.published_at = published_at
    if not release.source_url and source_url:
        release.source_url = source_url
    return True


def _import_raw(
    db: Session,
    runtime: Any,
    raw_dir: Path,
    repo_by_legacy_id: dict[str, Repo],
    repo_by_full: dict[str, Repo],
    *,
    max_body_chars: int,
    now: datetime,
    summary: dict[str, Any],
) -> None:
    if not raw_dir.is_dir():
        return
    # 1) .atom 文件
    for atom_file in sorted(raw_dir.glob("*.atom")):
        repo = repo_by_legacy_id.get(atom_file.stem)
        if repo is None:
            continue
        try:
            entries = github.parse_atom_feed(
                atom_file.read_bytes(),
                web_base=runtime.config.github_web_base,
                owner=repo.owner,
                repo=repo.repo,
                max_body_chars=max_body_chars,
            )
        except Exception as exc:  # noqa: BLE001 - 旧文件格式异常不影响整体导入
            logger.warning("解析旧 atom 文件 %s 失败：%s", atom_file.name, exc)
            continue
        releases = db.execute(select(Release).where(Release.repo_id == repo.id)).scalars().all()
        release_map = {github.canon(row.version): row for row in releases}
        for entry in entries:
            key = github.canon(entry.version)
            release = release_map.get(key)
            if release is None:
                release, created = _get_or_create_release(
                    db,
                    runtime,
                    repo,
                    entry.version,
                    published_at=entry.published_at,
                    source_url=entry.source_url,
                    release_map=release_map,
                    now=now,
                )
                if created:
                    summary["releases_created"] += 1
            if _fill_release_body(
                release,
                body=entry.raw_body,
                published_at=entry.published_at,
                source_url=entry.source_url,
                body_source="atom",
            ):
                summary["raw_filled"] += 1
    # 2) parsed*.json
    parsed_files = [p for p in sorted(raw_dir.glob("parsed*.json"))]
    for parsed_file in parsed_files:
        data = _load_json(parsed_file)
        if not isinstance(data, dict):
            continue
        items = data.get("repos")
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            repo = None
            legacy_id = item.get("id")
            if isinstance(legacy_id, str):
                repo = repo_by_legacy_id.get(legacy_id)
            if repo is None:
                full = item.get("repo")
                if isinstance(full, str):
                    repo = repo_by_full.get(full.strip().lower())
            if repo is None:
                continue
            releases = db.execute(select(Release).where(Release.repo_id == repo.id)).scalars().all()
            release_map = {github.canon(row.version): row for row in releases}
            for version_item in item.get("new_versions") or []:
                if not isinstance(version_item, dict):
                    continue
                raw_version = str(version_item.get("version") or "").strip()
                if not raw_version:
                    continue
                version = github.extract_version(raw_version) or raw_version
                body = version_item.get("body")
                if not isinstance(body, str):
                    body = ""
                published_at = parse_iso(version_item.get("published"))
                source_url = version_item.get("url") if isinstance(version_item.get("url"), str) else None
                release = release_map.get(github.canon(version))
                if release is None:
                    release, created = _get_or_create_release(
                        db,
                        runtime,
                        repo,
                        version,
                        published_at=published_at,
                        source_url=source_url,
                        release_map=release_map,
                        now=now,
                    )
                    if created:
                        summary["releases_created"] += 1
                if _fill_release_body(
                    release,
                    body=body,
                    published_at=published_at,
                    source_url=source_url,
                    body_source="atom",
                ):
                    summary["raw_filled"] += 1
    db.flush()


def import_legacy(runtime: Any, legacy_dir: str | Path) -> dict[str, Any]:
    """导入旧版 release-watch 数据目录；返回摘要。"""

    legacy_path = Path(legacy_dir)
    if not legacy_path.is_dir():
        raise FileNotFoundError(f"旧数据目录不存在：{legacy_path}")
    summary: dict[str, Any] = {
        "legacy_dir": str(legacy_path),
        "backup": None,
        "repos_created": 0,
        "repos_updated": 0,
        "releases_created": 0,
        "audits_imported": 0,
        "raw_filled": 0,
        "reports_copied": 0,
        "settings_seeded": [],
        "fts_indexed": 0,
    }
    summary["backup"] = _backup_database(runtime.config.data_dir)
    now = utcnow()
    with runtime.session() as db:
        tz_name = str(settings_service.get_setting(db, "timezone"))
        repos_json = _load_json(legacy_path / "repos.json") or {}
        legacy_repos = repos_json.get("repos") if isinstance(repos_json, dict) else []
        if not isinstance(legacy_repos, list):
            legacy_repos = []
        repo_by_legacy_id: dict[str, Repo] = {}
        repo_by_full: dict[str, Repo] = {}
        existing_repos = db.execute(select(Repo)).scalars().all()
        existing_by_url = {repo.url.lower(): repo for repo in existing_repos}
        for item in legacy_repos:
            if not isinstance(item, dict):
                continue
            full = item.get("repo")
            parsed = _parse_legacy_repo_full(full if isinstance(full, str) else "")
            if parsed is None:
                continue
            owner, repo_name = parsed
            url = f"https://github.com/{owner}/{repo_name}"
            legacy_id = str(item.get("id") or "").strip()
            name = item.get("name_zh") or item.get("name") or repo_name
            channel = str(item.get("channel") or "stable").strip()
            if channel not in ("stable", "any"):
                channel = "stable"
            enabled = bool(item.get("enabled", True))
            repo = existing_by_url.get(url.lower())
            if repo is None:
                repo = Repo(
                    name=str(name),
                    url=url,
                    owner=owner,
                    repo=repo_name,
                    channel=channel,
                    source_strategy="auto",
                    interval_minutes=None,
                    baseline_entries=None,
                    proxy_mode="inherit",
                    enabled=enabled,
                    last_version=None,
                    last_checked_at=None,
                    last_success_at=None,
                    next_check_at=now,
                    last_error=None,
                    created_at=now,
                    updated_at=now,
                )
                db.add(repo)
                db.flush()
                existing_by_url[url.lower()] = repo
                summary["repos_created"] += 1
            else:
                repo.name = str(name)
                repo.channel = channel
                repo.enabled = enabled
                repo.updated_at = now
                summary["repos_updated"] += 1
            if legacy_id:
                repo_by_legacy_id[legacy_id] = repo
            repo_by_full[f"{owner}/{repo_name}".lower()] = repo
        # 旧全局参数映射到默认设置（仅数据库缺失时）
        if isinstance(repos_json, dict):
            mapping: list[tuple[str, Any]] = []
            if repos_json.get("proxy"):
                mapping.append(("github_proxy", str(repos_json["proxy"])))
            request_cfg = repos_json.get("request")
            if isinstance(request_cfg, dict):
                if "baseline_entries" in request_cfg:
                    mapping.append(("baseline_entries", request_cfg["baseline_entries"]))
                if "max_new_versions" in request_cfg:
                    mapping.append(("max_new_versions_per_run", request_cfg["max_new_versions"]))
                if "timeout_seconds" in request_cfg:
                    mapping.append(("github_request_timeout_seconds", request_cfg["timeout_seconds"]))
            for key, raw in mapping:
                if _seed_legacy_setting(db, runtime, key, raw):
                    summary["settings_seeded"].append(key)
        # state.json
        state = _load_json(legacy_path / "state.json") or {}
        state_repos = state.get("repos") if isinstance(state, dict) else {}
        if isinstance(state_repos, dict):
            for legacy_id, info in state_repos.items():
                if not isinstance(info, dict):
                    continue
                repo = repo_by_legacy_id.get(str(legacy_id))
                if repo is None:
                    continue
                recorded = parse_iso(info.get("recorded_at"))
                version = info.get("version")
                if isinstance(version, str) and version.strip():
                    repo.last_version = version.strip()
                if recorded is not None:
                    repo.last_checked_at = recorded
                    repo.last_success_at = recorded
                else:
                    repo.last_checked_at = repo.last_checked_at or now
                    repo.last_success_at = repo.last_success_at or now
                repo.next_check_at = now
                repo.updated_at = now
        # changelogs
        changelog_dir = legacy_path / "changelogs"
        if changelog_dir.is_dir():
            for path in sorted(changelog_dir.glob("*.md")):
                repo = repo_by_legacy_id.get(path.stem)
                if repo is None:
                    continue
                _import_changelog(
                    db,
                    runtime,
                    repo,
                    path,
                    tz_name=tz_name,
                    now=now,
                    summary=summary,
                )
        # raw
        max_body_chars = int(settings_service.get_setting(db, "llm_max_input_chars") or 40000)
        _import_raw(
            db,
            runtime,
            legacy_path / "raw",
            repo_by_legacy_id,
            repo_by_full,
            max_body_chars=max_body_chars,
            now=now,
            summary=summary,
        )
        # reports 归档保留
        reports_dir = legacy_path / "reports"
        if reports_dir.is_dir():
            target_dir = runtime.config.data_dir / "legacy-reports"
            target_dir.mkdir(parents=True, exist_ok=True)
            for path in sorted(reports_dir.glob("*.md")):
                try:
                    shutil.copy2(path, target_dir / path.name)
                    summary["reports_copied"] += 1
                except OSError:  # pragma: no cover
                    continue
        # 更新仓库 last_version / next_check_at
        db.flush()
        for repo in {row.id: row for row in repo_by_legacy_id.values()}.values():
            releases = db.execute(select(Release).where(Release.repo_id == repo.id)).scalars().all()
            if releases:
                newest = max(releases, key=lambda row: github.ver_key(row.version))
                repo.last_version = newest.version
            repo.last_success_at = repo.last_success_at or now
            repo.last_checked_at = repo.last_checked_at or now
            repo.next_check_at = now
            repo.updated_at = now
        db.flush()
        summary["fts_indexed"] = search.rebuild_index(db)
    return summary


def export_all(runtime: Any, out_dir: str | Path) -> dict[str, Any]:
    """导出 repos/changelogs/reports/raw 的 Markdown/JSON 快照（不含任何密钥）。"""

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    (out_path / "raw").mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {
        "out_dir": str(out_path),
        "repos": 0,
        "changelogs": 0,
        "reports": 0,
        "raw_files": 0,
    }
    now = utcnow()
    with runtime.session() as db:
        tz_name = str(settings_service.get_setting(db, "timezone"))
        values = settings_service.get_effective_values(db)
        repos = db.execute(select(Repo).order_by(Repo.id.asc())).scalars().all()
        repo_snapshot = []
        state_snapshot: dict[str, Any] = {}
        raw_meta: list[dict[str, Any]] = []
        for repo in repos:
            slug = repo.repo or f"repo-{repo.id}"
            repo_snapshot.append(
                {
                    "id": repo.id,
                    "name": repo.name,
                    "url": repo.url,
                    "owner": repo.owner,
                    "repo": repo.repo,
                    "channel": repo.channel,
                    "source_strategy": repo.source_strategy,
                    "interval_minutes": repo.interval_minutes,
                    "baseline_entries": repo.baseline_entries,
                    "proxy_mode": repo.proxy_mode,
                    "enabled": repo.enabled,
                    "last_version": repo.last_version,
                    "last_checked_at": to_iso(repo.last_checked_at),
                    "last_success_at": to_iso(repo.last_success_at),
                    "next_check_at": to_iso(repo.next_check_at),
                    "last_error": repo.last_error,
                    "created_at": to_iso(repo.created_at),
                    "updated_at": to_iso(repo.updated_at),
                }
            )
            state_snapshot[slug] = {
                "id": repo.id,
                "repo": f"{repo.owner}/{repo.repo}",
                "last_version": repo.last_version,
                "last_checked_at": to_iso(repo.last_checked_at),
                "last_success_at": to_iso(repo.last_success_at),
                "next_check_at": to_iso(repo.next_check_at),
                "last_error": repo.last_error,
            }
            # changelog
            changelog_dir = out_path / "changelogs"
            changelog_dir.mkdir(parents=True, exist_ok=True)
            (changelog_dir / f"{slug}.md").write_text(reports.repo_changelog(db, repo), encoding="utf-8")
            summary["changelogs"] += 1
            # raw
            releases = db.execute(
                select(Release).where(Release.repo_id == repo.id).order_by(Release.id.asc())
            ).scalars().all()
            raw_repo_dir = out_path / "raw" / slug
            written_any = False
            for release in releases:
                raw_meta.append(
                    {
                        "repo_id": repo.id,
                        "repo": f"{repo.owner}/{repo.repo}",
                        "release_id": release.id,
                        "version": release.version,
                        "published_at": to_iso(release.published_at),
                        "is_prerelease": release.is_prerelease,
                        "source_url": release.source_url,
                        "body_source": release.body_source,
                        "raw_hash": release.raw_hash,
                        "is_baseline": release.is_baseline,
                    }
                )
                if (release.raw_body or "").strip():
                    raw_repo_dir.mkdir(parents=True, exist_ok=True)
                    filename = f"{release.id}-{_safe_filename(release.version)}.md"
                    (raw_repo_dir / filename).write_text(release.raw_body, encoding="utf-8")
                    summary["raw_files"] += 1
                    written_any = True
            if not written_any:
                raw_repo_dir.mkdir(parents=True, exist_ok=True)
            summary["repos"] += 1
        (out_path / "repos.json").write_text(
            json.dumps(
                {
                    "version": runtime.version,
                    "exported_at": to_iso(now),
                    "settings": values,
                    "repos": repo_snapshot,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (out_path / "state.json").write_text(
            json.dumps(
                {"version": runtime.version, "exported_at": to_iso(now), "repos": state_snapshot},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (out_path / "raw" / "releases.json").write_text(
            json.dumps({"exported_at": to_iso(now), "releases": raw_meta}, ensure_ascii=False, indent=2)
            + "\n",
            encoding="utf-8",
        )
        # reports
        reports_dir = out_path / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        for item in reports.list_report_dates(db, tz_name):
            date_str = item["date"]
            entries = reports.build_report_entries(db, date_str, tz_name)
            (reports_dir / f"{date_str}.md").write_text(
                reports.render_report_markdown(date_str, entries), encoding="utf-8"
            )
            summary["reports"] += 1
    return summary
