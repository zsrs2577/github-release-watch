"""抓取与调度：API/git/Atom/CHANGELOG 发现、baseline/deferred/backfill、重试、租约、并发与线程。"""

from __future__ import annotations

import html
import json
import re
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx

from app.core.timeutil import utcnow
from app.db.models import Audit, Job, LlmCall, Release, Repo, Run, Secret
from app.services import fetcher
from app.services import jobs as jobs_service
from app.services import secrets as secrets_service
from conftest import (
    auth_headers,
    create_repo,
    expire_elevation,
    fresh_totp,
    login,
    reset_totp_replay,
    seed_release,
)


def _release(
    version: str,
    body: str = "",
    *,
    prerelease: bool = False,
    draft: bool = False,
    published: str | None = "2026-12-01T10:00:00Z",
    repo: str = "acme/app",
    assets: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "tag_name": version,
        "name": version,
        "body": body,
        "draft": draft,
        "prerelease": prerelease,
        "published_at": published,
        "html_url": f"https://github.com/{repo}/releases/tag/{version}",
        "assets": assets or [],
    }


def _atom_feed(entries: list[tuple[str, str, str]], repo: str = "acme/app") -> bytes:
    parts = ['<?xml version="1.0" encoding="UTF-8"?>', '<feed xmlns="http://www.w3.org/2005/Atom">']
    for version, updated, body_html in entries:
        parts.append(
            "<entry>"
            f"<title>{html.escape(version)}</title>"
            f'<link rel="alternate" href="https://github.com/{repo}/releases/tag/{html.escape(version)}"/>'
            f"<updated>{updated}</updated>"
            f'<content type="html">{html.escape(body_html)}</content>'
            "</entry>"
        )
    parts.append("</feed>")
    return "".join(parts).encode("utf-8")


class FakeGitHub:
    """离线模拟 GitHub REST API / releases.atom / raw CHANGELOG 与 git ls-remote。"""

    def __init__(
        self,
        *,
        releases: list[dict] | None = None,
        tags: list[str] | None = None,
        atom: bytes | None = None,
        changelog: str | None = None,
        fail_releases: bool = False,
        fail_releases_times: int = 0,
        fail_tags_api: bool = True,
        fail_atom: bool = True,
        git_tags: list[str] | None = None,
        git_fail: bool = False,
        reject_token: bool = False,
        fail_user: bool = False,
        slow_repos: set[str] | None = None,
        about: dict[str, Any] | None = None,
        commit_messages: dict[str, str] | None = None,
        tag_messages: dict[str, str] | None = None,
    ) -> None:
        self.releases = releases or []
        self.tags = tags if tags is not None else []
        self.atom = atom
        self.changelog = changelog
        self.fail_releases = fail_releases
        self.fail_releases_times = fail_releases_times
        self.fail_tags_api = fail_tags_api
        self.fail_atom = fail_atom
        self.git_tags = git_tags if git_tags is not None else []
        self.git_fail = git_fail
        self.reject_token = reject_token
        self.fail_user = fail_user
        self.slow_repos = slow_repos or set()
        self.about = about
        # tag / 版本 → commit message（模拟 /commits/{ref} 返回）
        self.commit_messages = commit_messages or {}
        # tag → annotated tag message（模拟 /git/ref/tags + /git/tags 返回）
        self.tag_messages = tag_messages or {}
        self.requests: list[str] = []
        self.git_calls: list[str] = []
        self.auth_headers: list[str | None] = []
        self.release_api_calls = 0
        self.tag_api_calls = 0
        self.tag_message_calls = 0

    # -- HTTP -----------------------------------------------------------
    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        self.auth_headers.append(request.headers.get("authorization"))
        host = request.url.host
        path = request.url.path
        params = request.url.params
        if host == "api.github.com":
            if self.reject_token and request.headers.get("authorization"):
                return httpx.Response(401, json={"message": "Bad credentials"})
            for slow in self.slow_repos:
                if path.startswith(f"/repos/{slow}/"):
                    time.sleep(0.25)
            if path.endswith("/releases"):
                self.release_api_calls += 1
                if self.fail_releases:
                    return httpx.Response(500, json={"message": "simulated failure"})
                if self.fail_releases_times > 0:
                    self.fail_releases_times -= 1
                    return httpx.Response(500, json={"message": "transient failure"})
                page = int(params.get("page", "1"))
                per_page = int(params.get("per_page", "100"))
                start = (page - 1) * per_page
                return httpx.Response(200, json=self.releases[start : start + per_page])
            if path.endswith("/tags"):
                self.tag_api_calls += 1
                if self.fail_tags_api:
                    return httpx.Response(500, json={"message": "tags failure"})
                page = int(params.get("page", "1"))
                per_page = int(params.get("per_page", "100"))
                start = (page - 1) * per_page
                items = [{"name": tag} for tag in self.tags[start : start + per_page]]
                return httpx.Response(200, json=items)
            if "/contents/" in path:
                if self.changelog is not None:
                    return httpx.Response(200, text=self.changelog)
                return httpx.Response(404, text="not found")
            if path.endswith("/user"):
                if self.fail_user:
                    return httpx.Response(500, json={"message": "user failure"})
                return httpx.Response(200, json={"login": "octocat", "avatar_url": None})
            commit_match = re.match(r"^/repos/[^/]+/[^/]+/commits/(.+)$", path)
            if commit_match:
                self.tag_message_calls += 1
                ref = unquote(commit_match.group(1))
                message = self.commit_messages.get(ref)
                if message is None:
                    return httpx.Response(404, json={"message": "Not Found"})
                return httpx.Response(
                    200,
                    json={
                        "sha": f"{abs(hash(ref)):040x}"[:40],
                        "commit": {
                            "message": message,
                            "author": {"date": "2026-12-01T10:00:00Z"},
                        },
                    },
                )
            ref_match = re.match(r"^/repos/[^/]+/[^/]+/git/ref/tags/(.+)$", path)
            if ref_match:
                self.tag_message_calls += 1
                tag = unquote(ref_match.group(1))
                if tag in self.tag_messages:
                    return httpx.Response(
                        200,
                        json={
                            "ref": f"refs/tags/{tag}",
                            "object": {"type": "tag", "sha": "a" * 40, "url": ""},
                        },
                    )
                if tag in self.commit_messages:
                    return httpx.Response(
                        200,
                        json={
                            "ref": f"refs/tags/{tag}",
                            "object": {"type": "commit", "sha": "b" * 40, "url": ""},
                        },
                    )
                return httpx.Response(404, json={"message": "Not Found"})
            tag_obj_match = re.match(r"^/repos/[^/]+/[^/]+/git/tags/([0-9a-f]+)$", path)
            if tag_obj_match:
                if tag_obj_match.group(1) == "a" * 40:
                    for message in self.tag_messages.values():
                        return httpx.Response(
                            200,
                            json={
                                "tag": "annotated",
                                "message": message,
                                "object": {"type": "commit", "sha": "b" * 40},
                            },
                        )
                return httpx.Response(404, json={"message": "Not Found"})
            if self.about is not None and path.count("/") == 3:
                return httpx.Response(200, json=self.about)
            return httpx.Response(404, json={"message": "not found"})
        if host == "github.com" and path.endswith("/releases.atom"):
            if self.fail_atom or self.atom is None:
                return httpx.Response(500, text="atom failure")
            return httpx.Response(200, content=self.atom, headers={"content-type": "application/atom+xml"})
        if host == "raw.githubusercontent.com":
            if self.changelog is not None and path.rsplit("/", 1)[-1] in ("CHANGELOG.md", "CHANGES.md", "HISTORY.md"):
                return httpx.Response(200, text=self.changelog)
            return httpx.Response(404, text="not found")
        return httpx.Response(404, json={"message": "not found"})

    # -- git ------------------------------------------------------------
    def git(self, owner: str, repo: str, proxy: str | None, timeout: float):
        self.git_calls.append(f"{owner}/{repo}")
        if self.git_fail:
            return None, "fatal: unable to access repository"
        return list(self.git_tags), f"{len(self.git_tags)} tags"


class LlmStub:
    def __init__(self, *, category: str = "功能", text: str = "新增功能", high_risk: bool = False) -> None:
        self.calls: list[dict] = []
        self.category = category
        self.text = text
        self.high_risk = high_risk

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.calls.append(body)
        content = json.dumps(
            {
                "summary": "本版本是自动审核测试用概要。",
                "no_user_visible_changes": False,
                "confidence": "high",
                "risk": {"breaking": self.high_risk, "security": False, "major": False},
                "items": [{"category": self.category, "text_zh": self.text}],
                "notes": "",
            },
            ensure_ascii=False,
        )
        return httpx.Response(
            200,
            json={
                "model": "mock-model",
                "choices": [{"message": {"role": "assistant", "content": content}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
            },
        )


def _open_github(app_factory, fake: FakeGitHub, **overrides):
    return app_factory(
        github_transport=httpx.MockTransport(fake.handler),
        git_ls_remote_hook=fake.git,
        **overrides,
    )


def _configure_llm(client, headers) -> None:
    response = client.put(
        "/api/settings",
        headers=headers,
        json={"llm_base_url": "https://llm.test/v1", "llm_model": "mock-model", "llm_api_key": "sk-fetch-test-1"},
    )
    assert response.status_code == 200, response.text


def _elevate(client, settings, headers) -> None:
    reset_totp_replay(client)
    response = client.post("/api/auth/elevate", headers=headers, json={"totp": fresh_totp(client, settings)})
    assert response.status_code == 200, response.text


def _runs(client) -> list[Run]:
    with client.app.state.runtime.session() as db:
        return db.query(Run).order_by(Run.id).all()


# ---------------------------------------------------------------------------
# 发现与 baseline 语义
# ---------------------------------------------------------------------------


def test_fetch_api_plus_git_baseline_and_existing_rerun(app_factory) -> None:
    fake = FakeGitHub(
        releases=[
            _release("v1.0.0", ""),
            _release("v1.1.0", "### Features\n- Added widgets"),
            _release("v1.2.0-rc.1", "rc body", prerelease=True),
            _release("v9.9.9", "draft body", draft=True),
        ],
        git_tags=["v1.0.0", "v1.1.0", "v1.2.0"],
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"version_refetch_max_attempts": 0})
    repo = create_repo(client, headers)
    rid = repo["id"]
    check = client.post(f"/api/repos/{rid}/check", headers=headers)
    assert check.status_code == 200
    assert client.app.state.scheduler.tick(wait=True) >= 1
    runs = _runs(client)
    assert len(runs) == 1
    run = runs[0]
    assert run.trigger == "manual"
    assert run.status == "success"
    assert run.route == "api+git"
    assert run.fetched_count == 4  # 3 个 API release + 1 个仅 tag（draft 被忽略）
    assert run.new_count == 3
    assert run.deferred_count == 0
    assert run.error is None
    meta = json.loads(run.meta_json)
    assert meta["llm_configured"] is False
    assert meta["baseline"] == {"entries": 3, "truncated": 0}
    assert meta["created_versions"] == ["v1.0.0", "v1.1.0", "v1.2.0"]
    assert meta["deferred_versions"] == []
    assert meta["audit"] == {
        "enqueued": 0,
        "reused": 0,
        "skipped_no_body": ["v1.0.0", "v1.2.0"],
        "skipped_reason": "llm_not_configured",
    }
    with client.app.state.runtime.session() as db:
        releases = db.query(Release).order_by(Release.version).all()
        by_version = {r.version: r for r in releases}
        assert set(by_version) == {"v1.0.0", "v1.1.0", "v1.2.0"}  # stable 渠道过滤 rc
        assert all(r.is_baseline for r in releases)
        assert by_version["v1.1.0"].raw_body == "### Features\n- Added widgets"
        assert by_version["v1.1.0"].body_source == "api"
        assert by_version["v1.0.0"].raw_body == ""
        assert by_version["v1.2.0"].body_source == "tags"
        assert by_version["v1.2.0"].raw_body == ""
        assert by_version["v1.1.0"].raw_hash
        repo_row = db.get(Repo, rid)
        # 无发布时间的 tag 不再压过带发布时间的版本
        assert repo_row.last_version == "v1.1.0"
        assert repo_row.last_success_at is not None and repo_row.last_checked_at is not None
        assert repo_row.next_check_at > utcnow()
        assert repo_row.last_error is None
        assert db.query(Job).count() == 1
        assert db.query(Job).first().status == "done"
    # 真实 API 调用与 git 调用
    assert fake.release_api_calls == 1
    assert fake.tag_api_calls == 0  # 无 token，直接用 git
    assert fake.git_calls == ["acme/app"]
    # 第二次：无新版本 → unchanged，不覆盖已有内容
    client.post(f"/api/repos/{rid}/check", headers=headers)
    assert client.app.state.scheduler.tick(wait=True) >= 1
    runs = _runs(client)
    assert len(runs) == 2
    second = runs[1]
    assert second.status == "unchanged"
    assert second.new_count == 0
    assert second.route == "api+git"
    meta2 = json.loads(second.meta_json)
    assert "baseline" not in meta2
    assert meta2["updated_versions"] == []
    with client.app.state.runtime.session() as db:
        assert db.query(Release).count() == 3


def test_fetch_stores_release_assets_and_repo_about(app_factory) -> None:
    fake = FakeGitHub(
        releases=[
            _release(
                "v1.0.0",
                "notes",
                assets=[
                    {
                        "id": 101,
                        "name": "App-Setup.exe",
                        "size": 123456,
                        "content_type": "application/octet-stream",
                        "browser_download_url": "https://github.com/acme/app/releases/download/v1.0.0/App-Setup.exe",
                    }
                ],
            )
        ],
        git_tags=["v1.0.0"],
        about={
            "description": "A useful app",
            "homepage": "https://example.com/app",
            "topics": ["windows", "tool"],
            "language": "Rust",
            "stargazers_count": 42,
            "forks_count": 3,
            "license": {"spdx_id": "MIT"},
            "archived": False,
            "default_branch": "main",
            "pushed_at": "2026-12-01T10:00:00Z",
        },
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    assert client.post(f"/api/repos/{rid}/check", headers=headers).status_code == 200
    assert client.app.state.scheduler.tick(wait=True) >= 1

    with client.app.state.runtime.session() as db:
        release = db.query(Release).filter(Release.version == "v1.0.0").one()
        assets = json.loads(release.assets_json or "[]")
        assert assets == [
            {
                "id": 101,
                "name": "App-Setup.exe",
                "url": "https://github.com/acme/app/releases/download/v1.0.0/App-Setup.exe",
                "size": 123456,
                "content_type": "application/octet-stream",
                "label": "",
            }
        ]
        assert release.packages_json is None
        repo_row = db.get(Repo, rid)
        about = json.loads(repo_row.about_json or "{}")
        assert about["description"] == "A useful app"
        assert about["topics"] == ["windows", "tool"]
        assert about["stars"] == 42
        assert about["license"] == "MIT"
        assert repo_row.about_fetched_at is not None
        # 未配置 LLM 时只保存资产，不创建选包任务
        assert db.query(Job).count() == 1


def test_fetch_refreshes_about_daily_and_translates_on_change(app_factory) -> None:
    about_request_count = {"value": 0}
    fake = FakeGitHub(
        releases=[_release("v1.0.0", "notes")],
        git_tags=["v1.0.0"],
        about={
            "description": "A useful app — Modern tool for every day.",
            "homepage": "https://example.com/app",
            "topics": ["tool"],
            "language": "Rust",
            "stargazers_count": 42,
            "forks_count": 3,
        },
    )
    original_handler = fake.handler

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com" and request.url.path.count("/") == 3:
            about_request_count["value"] += 1
        return original_handler(request)

    client, settings = _open_github(app_factory, fake)
    client.app.state.runtime.config.github_transport = httpx.MockTransport(handler)
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"scheduler_enabled": False})
    repo = create_repo(client, headers)
    rid = repo["id"]
    assert client.post(f"/api/repos/{rid}/check", headers=headers).status_code == 200
    assert client.app.state.scheduler.tick(wait=True) >= 1

    with client.app.state.runtime.session() as db:
        repo_row = db.get(Repo, rid)
        assert repo_row is not None
        about = json.loads(repo_row.about_json or "{}")
        assert about["description"] == "A useful app — Modern tool for every day."
        assert "description_zh" not in about
        assert about_request_count["value"] == 1

    # 能返回有效中文简介后再触发翻译任务
    interpretation = {"hits": 0}

    def llm_handler(request: httpx.Request) -> httpx.Response:
        interpretation["hits"] += 1
        body = json.loads(request.content)
        content = json.dumps({"description_zh": "一款实用的日常工具。"}, ensure_ascii=False)
        return httpx.Response(
            200,
            json={
                "model": body.get("model", "mock-model"),
                "choices": [{"message": {"role": "assistant", "content": content}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )

    client.app.state.runtime.config.llm_transport = httpx.MockTransport(llm_handler)
    _configure_llm(client, headers)
    # 未到 24 小时：不应再次访问 GitHub About，但仍会补翻译
    assert client.post(f"/api/repos/{rid}/check", headers=headers).status_code == 200
    assert client.app.state.scheduler.tick(wait=True) >= 1
    with client.app.state.runtime.session() as db:
        assert about_request_count["value"] == 1
        repo_row = db.get(Repo, rid)
        about = json.loads(repo_row.about_json or "{}")
        assert about["description_zh"] == "一款实用的日常工具。"
        from app.db.models import Job

        about_jobs = db.query(Job).filter(Job.kind == "repo_about").all()
        assert len(about_jobs) == 1
        assert about_jobs[0].status == "done"
    detail = client.get(f"/api/repos/{rid}").json()
    assert detail["about"]["description"] == "一款实用的日常工具。"
    assert detail["about"]["description_original"] == "A useful app — Modern tool for every day."
    assert detail["about"]["translated"] is True
    # 原文未变化时保留译文
    from app.core.timeutil import utcnow as test_utcnow

    with client.app.state.runtime.session() as db:
        repo_row = db.get(Repo, rid)
        assert repo_row is not None
        about = json.loads(repo_row.about_json or "{}")
        assert about["description_zh"] == "一款实用的日常工具。"
        assert "translation_source_hash" in about
        repo_row.about_fetched_at = test_utcnow() - timedelta(hours=25)
        # 改原文：旧译文必须失效并重新翻译
        about["description"] = "A changed description."
        repo_row.about_json = json.dumps(about, ensure_ascii=False)
        db.flush()
    assert client.post(f"/api/repos/{rid}/check", headers=headers).status_code == 200
    assert client.app.state.scheduler.tick(wait=True) >= 1
    with client.app.state.runtime.session() as db:
        assert about_request_count["value"] == 2
        repo_row = db.get(Repo, rid)
        about = json.loads(repo_row.about_json or "{}")
        assert about["description_zh"] == "一款实用的日常工具。"
    assert interpretation["hits"] >= 2


def test_fetch_channel_any_and_baseline_entries_override(app_factory) -> None:
    fake = FakeGitHub(
        releases=[
            _release("v1.0.0", "one"),
            _release("v1.1.0", "two"),
            _release("v1.2.0", "three"),
            _release("v1.3.0-rc.1", "rc four", prerelease=True),
        ],
        git_tags=["v1.0.0", "v1.1.0", "v1.2.0", "v1.3.0-rc.1"],
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers, channel="any", baseline_entries=2)
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    run = _runs(client)[0]
    assert run.status == "success"
    assert run.new_count == 2
    meta = json.loads(run.meta_json)
    assert meta["baseline"] == {"entries": 2, "truncated": 0}
    with client.app.state.runtime.session() as db:
        versions = {r.version: r for r in db.query(Release).all()}
        assert set(versions) == {"v1.2.0", "v1.3.0-rc.1"}
        assert versions["v1.3.0-rc.1"].is_prerelease is True
        assert versions["v1.3.0-rc.1"].raw_body == "rc four"
        assert versions["v1.2.0"].raw_body == "three"


def test_fetch_global_baseline_setting_and_llm_auto_audit_disabled(app_factory) -> None:
    fake = FakeGitHub(
        releases=[_release("v1.0.0", "one"), _release("v1.1.0", "two")],
        git_tags=["v1.0.0", "v1.1.0"],
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"baseline_entries": 1, "llm_auto_audit": False})
    repo = create_repo(client, headers)
    rid = repo["id"]
    assert repo["effective_baseline_entries"] == 1
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    run = _runs(client)[0]
    assert run.new_count == 1
    with client.app.state.runtime.session() as db:
        releases = db.query(Release).all()
        assert [r.version for r in releases] == ["v1.1.0"]


def test_fetch_version_scheme_reset_uses_publish_dates(app_factory) -> None:
    """旧版本号规则（0.22.x）与当前规则（v0.8.x）并存时，以发布时间判断最近版本。"""

    fake = FakeGitHub(
        releases=[
            _release("0.22.12", "old", published="2019-01-27T12:10:52Z"),
            _release("0.22.11", "old", published="2018-09-02T08:53:54Z"),
            _release("v0.8.4", "current", published="2026-11-16T18:33:25Z"),
            _release("v0.8.3", "previous", published="2026-09-25T16:59:43Z"),
            _release("v0.8.2", "previous", published="2026-09-03T17:00:05Z"),
        ],
        git_tags=["0.22.6", "0.22.7", "0.22.8", "v0.8.2", "v0.8.3", "v0.8.4"],
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers, baseline_entries=3)
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    run = _runs(client)[0]
    assert run.status == "success"
    meta = json.loads(run.meta_json)
    assert meta["created_versions"] == ["v0.8.2", "v0.8.3", "v0.8.4"]
    with client.app.state.runtime.session() as db:
        assert {r.version for r in db.query(Release).all()} == {"v0.8.2", "v0.8.3", "v0.8.4"}
        assert db.get(Repo, rid).last_version == "v0.8.4"
    detail = client.get(f"/api/repos/{rid}").json()
    assert detail["last_version"] == "v0.8.4"
    assert detail["latest_release"]["version"] == "v0.8.4"
    # 无发布时间的旧 tag 排在带发布时间的版本之后
    seed_release(client, rid, "0.22.8", published_at=None, audit_status=None, is_baseline=True)
    listed = client.get(f"/api/repos/{rid}/versions").json()["items"]
    assert [item["version"] for item in listed] == ["v0.8.4", "v0.8.3", "v0.8.2", "0.22.8"]
    assert client.get(f"/api/repos/{rid}").json()["latest_release"]["version"] == "v0.8.4"

    # 新版本号 v0.9.0 语义上小于旧 tag 0.22.8，但发布时间更新，仍应被增量发现
    fake.releases = fake.releases + [
        _release("v0.9.0", "new", published="2026-12-20T10:00:00Z"),
    ]
    fake.git_tags = fake.git_tags + ["v0.9.0"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    runs = _runs(client)
    assert runs[-1].status == "success"
    assert json.loads(runs[-1].meta_json)["created_versions"] == ["v0.9.0"]
    with client.app.state.runtime.session() as db:
        assert {r.version for r in db.query(Release).all()} == {
            "v0.8.2",
            "v0.8.3",
            "v0.8.4",
            "v0.9.0",
            "0.22.8",
        }
        assert db.get(Repo, rid).last_version == "v0.9.0"
    detail = client.get(f"/api/repos/{rid}").json()
    assert detail["latest_release"]["version"] == "v0.9.0"
    listed = client.get(f"/api/repos/{rid}/versions").json()["items"]
    assert [item["version"] for item in listed] == [
        "v0.9.0",
        "v0.8.4",
        "v0.8.3",
        "v0.8.2",
        "0.22.8",
    ]


def test_fetch_no_stable_and_empty_notes(app_factory) -> None:
    fake = FakeGitHub(releases=[_release("v1.0.0-rc.1", "rc", prerelease=True)], git_tags=["v1.0.0-rc.1"])
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)  # stable
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    run = _runs(client)[0]
    assert run.status == "unchanged"
    assert run.new_count == 0
    meta = json.loads(run.meta_json)
    assert meta["no_stable"] is True
    assert meta["discovery_notes"]["no_stable"] is True
    assert "没有正式版" in meta["discovery_notes"]["no_stable_message"]
    with client.app.state.runtime.session() as db:
        assert db.query(Release).count() == 0
        repo_row = db.get(Repo, rid)
        assert repo_row.last_success_at is not None
        assert repo_row.next_check_at > utcnow()
    # 远程完全为空 → note no_versions，仍视为成功检查
    fake.releases = []
    fake.git_tags = []
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    runs = _runs(client)
    meta2 = json.loads(runs[-1].meta_json)
    assert meta2.get("note") == "no_versions"
    assert runs[-1].status == "unchanged"


def test_fetch_deferred_by_max_new_versions(app_factory) -> None:
    fake = FakeGitHub(
        releases=[_release("v1.0.0", "one")],
        git_tags=["v1.0.0"],
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    assert _runs(client)[0].new_count == 1
    # 新增三个版本，限制每次最多 2 个
    client.put("/api/settings", headers=headers, json={"max_new_versions_per_run": 2})
    fake.releases = [
        _release("v1.0.0", "one"),
        _release("v1.1.0", "two"),
        _release("v1.2.0", "three"),
        _release("v1.3.0", "four"),
    ]
    fake.git_tags = ["v1.0.0", "v1.1.0", "v1.2.0", "v1.3.0"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    runs = _runs(client)
    second = runs[1]
    assert second.status == "partial"
    assert second.new_count == 2
    assert second.deferred_count == 1
    meta = json.loads(second.meta_json)
    assert meta["deferred_versions"] == ["v1.3.0"]
    assert meta["created_versions"] == ["v1.1.0", "v1.2.0"]
    with client.app.state.runtime.session() as db:
        assert {r.version for r in db.query(Release).all()} == {"v1.0.0", "v1.1.0", "v1.2.0"}
        assert db.get(Repo, rid).last_version == "v1.2.0"
    # 下一轮补齐 v1.3.0
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    third = _runs(client)[-1]
    assert third.status == "success"
    assert third.new_count == 1
    assert third.deferred_count == 0
    assert json.loads(third.meta_json)["created_versions"] == ["v1.3.0"]


# ---------------------------------------------------------------------------
# backfill
# ---------------------------------------------------------------------------


def test_fetch_backfill_fills_bodies_and_enqueues_missing_or_failed_audits(app_factory) -> None:
    fake = FakeGitHub(
        releases=[
            _release("v1.0.0", "Full notes for v1.0.0"),
            _release("v1.1.0", "Full notes for v1.1.0"),
            _release("v1.2.0", "Full notes for v1.2.0"),
        ],
        git_tags=["v1.0.0", "v1.1.0", "v1.2.0"],
    )
    llm = LlmStub(category="功能", text="回填审核结果")
    client, settings = _open_github(app_factory, fake, llm_transport=httpx.MockTransport(llm.handler))
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    v1 = seed_release(client, rid, "v1.0.0", raw_body="", published_at=None, audit_status=None, body_source="none")
    v2 = seed_release(client, rid, "v1.1.0", raw_body="stale body", published_at="2026-11-01T00:00:00Z", audit_status="failed", body_source="none")
    v3 = seed_release(
        client,
        rid,
        "v1.2.0",
        raw_body="existing body",
        published_at="2026-12-01T10:00:00Z",
        audit_status="approved",
        final_md="## v1.2.0\n\n- **功能**：已有审核",
    )
    future = utcnow() + timedelta(hours=2)
    runtime = client.app.state.runtime
    with runtime.session() as db:
        row = db.get(Repo, rid)
        row.last_success_at = utcnow() - timedelta(days=1)
        row.last_version = "v1.2.0"
        row.next_check_at = future
        db.flush()
    # 配置 LLM，并关闭自动审核开关：backfill 仍应入队
    _configure_llm(client, headers)
    client.put("/api/settings", headers=headers, json={"llm_auto_audit": False})
    response = client.post(f"/api/repos/{rid}/backfill", headers=headers)
    assert response.status_code == 200
    assert response.json()["enqueued"] is True
    client.app.state.scheduler.tick(wait=True)
    runs = _runs(client)
    assert len(runs) == 1
    run = runs[0]
    assert run.trigger == "backfill"
    assert run.status == "success"
    assert run.new_count == 0
    meta = json.loads(run.meta_json)
    assert meta["updated_versions"] == ["v1.0.0", "v1.1.0", "v1.2.0"]
    assert meta["body_changed_versions"] == ["v1.0.0", "v1.1.0", "v1.2.0"]
    assert meta["invalidated_audits"] == ["v1.2.0"]
    assert meta["audit"]["enqueued"] == 3
    assert meta["audit"]["reused"] == 0
    assert meta["audit"]["skipped_reason"] is None
    with runtime.session() as db:
        by_id = {r.id: r for r in db.query(Release).all()}
        assert by_id[v1].raw_body == "Full notes for v1.0.0"
        assert by_id[v1].body_source == "api"
        assert by_id[v1].published_at == by_id[v2].published_at  # API 发布时间补全
        assert by_id[v2].raw_body == "Full notes for v1.1.0"
        assert by_id[v3].raw_body == "Full notes for v1.2.0"  # backfill 刷新已有正文
        audits = {a.release_id: a for a in db.query(Audit).all()}
        assert audits[v1].status == "draft"
        assert audits[v2].status == "draft"  # failed 被重新审核
        assert audits[v3].status == "draft"  # 正文刷新后旧通过结果失效并重新审核
        assert audits[v3].final_md is None
        assert "回填审核结果" in (audits[v3].draft_md or "")
        row = db.get(Repo, rid)
        assert row.next_check_at.replace(microsecond=0) == future.replace(microsecond=0)  # 保留未来计划
        assert db.query(Job).filter(Job.status != "done").count() == 0
        assert db.query(LlmCall).count() == 3


def test_fetch_body_change_invalidates_approved_audit_without_llm(app_factory) -> None:
    fake = FakeGitHub(
        releases=[_release("v1.0.0", "完整的新正文，包含大量修复")],
        git_tags=["v1.0.0"],
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    release_id = seed_release(
        client,
        rid,
        "v1.0.0",
        raw_body="Atom 短正文",
        body_source="atom",
        audit_status="approved",
        draft_md="## old draft",
        final_md="## old final",
        confidence="high",
    )
    runtime = client.app.state.runtime
    with runtime.session() as db:
        row = db.get(Repo, rid)
        row.last_success_at = utcnow() - timedelta(days=1)
        row.last_version = "v1.0.0"
        row.next_check_at = utcnow() + timedelta(hours=2)
        jobs_service.enqueue_fetch(db, rid, "backfill", backfill=True)
        db.flush()
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        release = db.get(Release, release_id)
        assert release.raw_body == "完整的新正文，包含大量修复"
        audit = db.query(Audit).filter(Audit.release_id == release_id).first()
        assert audit is not None
        assert audit.status == "draft"
        assert audit.draft_json is None and audit.draft_md is None and audit.final_md is None
        assert audit.confidence is None
        assert audit.review_note and audit.review_note.startswith("原文已更新")
        run = db.query(Run).filter(Run.trigger == "backfill").order_by(Run.id.desc()).first()
        meta = json.loads(run.meta_json)
        assert meta["body_changed_versions"] == ["v1.0.0"]
        assert meta["invalidated_audits"] == ["v1.0.0"]
        assert meta["audit"]["skipped_reason"] == "llm_not_configured"
        assert db.query(Job).filter(Job.kind == "audit_release").count() == 0


# ---------------------------------------------------------------------------
# 自动审核联动
# ---------------------------------------------------------------------------


def test_fetch_auto_audit_chain_budget_and_disabled(app_factory) -> None:
    fake = FakeGitHub(
        releases=[
            _release("v1.0.0", "Notes one"),
            _release("v1.1.0", "Notes two"),
            _release("v1.2.0", ""),
        ],
        git_tags=["v1.0.0", "v1.1.0", "v1.2.0"],
    )
    llm = LlmStub(category="功能", text="自动审核内容")
    client, settings = _open_github(app_factory, fake, llm_transport=httpx.MockTransport(llm.handler))
    headers = auth_headers(login(client, settings))
    _configure_llm(client, headers)
    client.put("/api/settings", headers=headers, json={"version_refetch_max_attempts": 0})
    repo = create_repo(client, headers)
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    runs = _runs(client)
    assert len(runs) == 1
    meta = json.loads(runs[0].meta_json)
    assert meta["llm_configured"] is True
    assert meta["audit"]["enqueued"] == 2
    assert meta["audit"]["skipped_no_body"] == ["v1.2.0"]
    assert meta["audit"]["skipped_reason"] is None
    assert len(llm.calls) == 2
    with client.app.state.runtime.session() as db:
        audits = db.query(Audit).all()
        assert len(audits) == 2
        assert all(a.status == "draft" for a in audits)
        assert all("自动审核内容" in a.draft_md for a in audits)
        assert db.query(Job).filter(Job.kind == "audit_release", Job.status == "done").count() == 2
    # 复核队列可见
    assert client.get("/api/reviews").json()["total"] == 2
    # 预算耗尽：新版本创建但不入队审核
    client.put("/api/settings", headers=headers, json={"llm_daily_token_budget": 1})
    fake.releases.append(_release("v2.0.0", "Notes four"))
    fake.git_tags.append("v2.0.0")
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    run2 = _runs(client)[-1]
    meta2 = json.loads(run2.meta_json)
    assert meta2["audit"]["enqueued"] == 0
    assert meta2["audit"]["skipped_reason"] == "budget_exhausted"
    assert meta2["audit"]["skipped_no_body"] == []
    assert run2.new_count == 1
    # 关闭自动审核开关：同样跳过
    client.put("/api/settings", headers=headers, json={"llm_daily_token_budget": 0, "llm_auto_audit": False})
    fake.releases.append(_release("v2.1.0", "Notes five"))
    fake.git_tags.append("v2.1.0")
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    run3 = _runs(client)[-1]
    meta3 = json.loads(run3.meta_json)
    assert meta3["audit"]["enqueued"] == 0
    assert meta3["audit"]["skipped_reason"] == "auto_audit_disabled"
    assert len(llm.calls) == 2
    detail = client.get(f"/api/repos/{rid}").json()
    assert detail["stats"]["releases"] == 5
    assert detail["stats"]["draft"] == 2
    assert detail["stats"]["no_audit"] == 3


# ---------------------------------------------------------------------------
# 回退与策略
# ---------------------------------------------------------------------------


def test_fetch_auto_falls_back_to_atom_plus_git(app_factory) -> None:
    fake = FakeGitHub(
        releases=[],
        atom=_atom_feed(
            [
                ("v1.1.0", "2026-12-01T10:00:00Z", "<h3>Fixed</h3><ul><li>First fix</li></ul>"),
                ("v1.0.0", "2026-11-01T10:00:00Z", "<p>Initial release</p><script>alert(1)</script>"),
            ]
        ),
        git_tags=["v1.0.0", "v1.1.0", "v2.0.0"],
        fail_releases=True,
        fail_atom=False,
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"github_request_retries": 0})
    repo = create_repo(client, headers)
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    run = _runs(client)[0]
    assert run.status == "success"
    assert run.route == "atom+git"
    assert run.error is None
    meta = json.loads(run.meta_json)
    assert meta["discovery_errors"]["releases_api"]
    assert meta["created_versions"] == ["v1.0.0", "v1.1.0", "v2.0.0"]
    with client.app.state.runtime.session() as db:
        by_version = {r.version: r for r in db.query(Release).all()}
        assert by_version["v1.1.0"].raw_body == "### Fixed\n\n- First fix"
        assert by_version["v1.1.0"].body_source == "atom"
        assert "Initial release" in by_version["v1.0.0"].raw_body
        assert "<p>" not in by_version["v1.0.0"].raw_body
        assert "alert" not in by_version["v1.0.0"].raw_body  # script 标签内容去除
        assert by_version["v2.0.0"].body_source == "tags"
        assert by_version["v2.0.0"].raw_body == ""
    # 回退 atom 请求走 web_base
    assert any(url.endswith("/acme/app/releases.atom") for url in fake.requests)


def test_fetch_auto_atom_and_git_fail_is_retryable_and_becomes_error_run(app_factory) -> None:
    fake = FakeGitHub(fail_releases=True, fail_atom=True, git_fail=True)
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"github_request_retries": 0, "job_max_attempts": 2})
    repo = create_repo(client, headers)
    rid = repo["id"]
    future = utcnow() + timedelta(hours=1)
    runtime = client.app.state.runtime
    with runtime.session() as db:
        db.get(Repo, rid).next_check_at = future
        db.flush()
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        job = db.query(Job).filter(Job.kind == "fetch_repo").one()
        job_id = job.id
        assert job.status == "queued"
        assert job.attempts == 1
        assert job.available_at > utcnow()
        assert "均抓取失败" in (job.last_error or "")
        assert db.query(Run).count() == 0
        assert db.get(Repo, rid).last_error is None  # 尚未最终失败，不写业务错误
    with runtime.session() as db:
        db.get(Job, job_id).available_at = utcnow() - timedelta(seconds=1)
        db.flush()
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        job = db.get(Job, job_id)
        assert job.status == "failed"
        assert job.attempts == 2
        runs = db.query(Run).all()
        assert len(runs) == 1
        assert runs[0].status == "error"
        assert runs[0].route is None
        assert runs[0].error and "均抓取失败" in runs[0].error
        assert "releases_api" in runs[0].error
        meta = json.loads(runs[0].meta_json)
        assert meta["permanent"] is False
        row = db.get(Repo, rid)
        assert row.last_error and "均抓取失败" in row.last_error
        assert row.next_check_at > utcnow()
    # 错误 run 可通过 API 查看
    listed = client.get("/api/runs").json()
    assert listed["total"] == 1
    assert listed["items"][0]["status"] == "error"


def test_fetch_version_regression_permanent_error(app_factory) -> None:
    fake = FakeGitHub(releases=[_release("v1.0.0", "one"), _release("v2.0.0", "two")], git_tags=["v1.0.0", "v2.0.0"])
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    assert _runs(client)[0].new_count == 2
    # 远端出现回滚（最新 < 已记录最大版本���
    fake.releases = [_release("v1.5.0", "regressed")]
    fake.git_tags = ["v1.5.0"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    runs = _runs(client)
    assert len(runs) == 2
    assert runs[1].status == "error"
    assert "版本回归" in (runs[1].error or "")
    with client.app.state.runtime.session() as db:
        job = db.query(Job).order_by(Job.id.desc()).first()
        assert job.status == "failed"
        assert job.attempts == 1  # 永久错误不重试
        assert "版本回归" in (job.last_error or "")
        assert {r.version for r in db.query(Release).all()} == {"v1.0.0", "v2.0.0"}
        row = db.get(Repo, rid)
        assert row.last_version == "v2.0.0"
        assert "版本回归" in (row.last_error or "")


def test_delete_upstream_removed_version_unblocks_version_regression(app_factory) -> None:
    """上游删除已入库的最大版本会触发版本回归；删除该版本后应解除阻塞并继续发现新版本。"""

    fake = FakeGitHub(releases=[_release("v1.0.0", "one"), _release("v2.0.0", "two")], git_tags=["v1.0.0", "v2.0.0"])
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    with client.app.state.runtime.session() as db:
        removed = db.query(Release).filter(Release.version == "v2.0.0").one()
        removed_id = removed.id
    # 上游删除 v2.0.0 并只保留较新的 v1.5.0：已知最大版本仍是 v2.0.0 → 版本回归永久失败
    fake.releases = [_release("v1.0.0", "one"), _release("v1.5.0", "one five")]
    fake.git_tags = ["v1.0.0", "v1.5.0"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    runs = _runs(client)
    assert runs[-1].status == "error"
    assert "版本回归" in (runs[-1].error or "")
    with client.app.state.runtime.session() as db:
        row = db.get(Repo, rid)
        assert row.last_version == "v2.0.0"
        assert "版本回归" in (row.last_error or "")
    # 删除被上游移除的 v2.0.0（需 elevate）：重算 last_version 并清除版本回归错误
    expire_elevation(client)
    assert client.delete(f"/api/versions/{removed_id}", headers=headers).status_code == 403
    _elevate(client, settings, headers)
    assert client.delete(f"/api/versions/{removed_id}", headers=headers).status_code == 204
    with client.app.state.runtime.session() as db:
        assert db.get(Release, removed_id) is None
        row = db.get(Repo, rid)
        assert row.last_version == "v1.0.0"
        assert row.last_error is None
    # 再手动检查：不再被版本回归阻塞，v1.5.0 正常入库
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    runs = _runs(client)
    assert runs[-1].status == "success"
    with client.app.state.runtime.session() as db:
        assert {r.version for r in db.query(Release).filter(Release.repo_id == rid)} == {"v1.0.0", "v1.5.0"}
        row = db.get(Repo, rid)
        assert row.last_version == "v1.5.0"
        assert row.last_error is None


def test_fetch_tags_strategy_with_token_uses_tags_api(app_factory) -> None:
    fake = FakeGitHub(
        tags=["v1.0.0", "v1.1.0", "v1.2.0-beta.1"],
        fail_tags_api=False,
        git_fail=True,
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    runtime = client.app.state.runtime
    with runtime.session() as db:
        secrets_service.set_secret(
            db,
            runtime,
            "github_oauth_token",
            "gho-tags-api-token",
            meta={"login": "octocat", "scopes": "read:user"},
        )
        db.flush()
    repo = create_repo(client, headers, source_strategy="tags", channel="stable")
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    run = _runs(client)[0]
    assert run.status == "success"
    assert run.route == "api"
    meta = json.loads(run.meta_json)
    assert meta["created_versions"] == ["v1.0.0", "v1.1.0"]
    assert fake.tag_api_calls == 1
    assert fake.tag_api_calls and fake.tag_api_calls != 0
    assert fake.git_calls == []
    assert "Bearer gho-tags-api-token" in fake.auth_headers
    with runtime.session() as db:
        by_version = {r.version: r for r in db.query(Release).all()}
        assert set(by_version) == {"v1.0.0", "v1.1.0"}  # stable 过滤 beta
        assert all(r.body_source == "tags" for r in by_version.values() if r.version != "v1.0.0" or True)
    # token 使用记录被更新
    with runtime.session() as db:
        token_meta = secrets_service.get_secret_meta(db, "github_oauth_token")
    assert token_meta["login"] == "octocat"


def test_fetch_invalid_oauth_token_falls_back_to_anonymous_api(app_factory) -> None:
    fake = FakeGitHub(
        releases=[_release("v1.0.0", "body")],
        git_tags=["v1.0.0"],
        reject_token=True,
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    runtime = client.app.state.runtime
    with runtime.session() as db:
        secrets_service.set_secret(
            db,
            runtime,
            "github_oauth_token",
            "gho-expired-legacy-token",
            meta={"login": "octocat", "scopes": "read:user", "connected_at": "2026-12-17T11:21:41Z"},
        )
        secrets_service.set_secret(db, runtime, "github_oauth_refresh_token", "ghr-old", meta={})
        db.flush()
    repo = create_repo(client, headers)
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    runs = _runs(client)
    assert len(runs) == 1
    run = runs[0]
    assert run.status == "success"
    assert run.route == "api+git"
    meta = json.loads(run.meta_json)
    assert "HTTP 401" in meta["discovery_errors"]["oauth_auth"]
    assert meta["created_versions"] == ["v1.0.0"]
    assert "Bearer gho-expired-legacy-token" in fake.auth_headers
    assert None in fake.auth_headers
    assert fake.tag_api_calls == 0
    with runtime.session() as db:
        assert db.get(Secret, "github_oauth_token") is None
        assert db.get(Secret, "github_oauth_refresh_token") is None
    assert client.get("/api/github/oauth/status").json()["connected"] is False


def test_fetch_network_call_releases_sqlite_write_lock(app_factory) -> None:
    """GitHub 抓取网络请求期间不得占用 SQLite 写事务（token touch 的写锁需先释放）。"""

    fake = FakeGitHub(releases=[_release("v1.0.0", "body")], git_tags=["v1.0.0"])
    state: dict[str, object] = {}
    probe: dict[str, str] = {}
    original_handler = fake.handler

    def handler(request: httpx.Request) -> httpx.Response:
        if "write" not in probe:
            runtime = state["runtime"]
            rid = state["repo_id"]
            assert runtime is not None and isinstance(rid, int)
            db_path = Path(runtime.config.data_dir) / "data.sq"  # type: ignore[attr-defined]
            con = sqlite3.connect(db_path, timeout=0.25)
            try:
                con.execute("UPDATE repos SET updated_at = updated_at WHERE id = ?", (rid,))
                con.commit()
                probe["write"] = "ok"
            except sqlite3.OperationalError as exc:
                probe["write"] = f"locked: {exc}"
            finally:
                con.close()
        return original_handler(request)

    client, settings = app_factory(
        github_transport=httpx.MockTransport(handler),
        git_ls_remote_hook=fake.git,
    )
    headers = auth_headers(login(client, settings))
    runtime = client.app.state.runtime
    with runtime.session() as db:
        secrets_service.set_secret(
            db,
            runtime,
            "github_oauth_token",
            "gho-fetch-lock-token",
            meta={"login": "octocat", "scopes": "read:user"},
        )
        db.flush()
    repo = create_repo(client, headers)
    rid = repo["id"]
    state["runtime"] = runtime
    state["repo_id"] = rid
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)

    assert probe.get("write") == "ok"
    run = _runs(client)[0]
    assert run.status == "success"
    assert run.new_count == 1


def test_fetch_releases_strategy_falls_back_to_atom(app_factory) -> None:
    fake = FakeGitHub(
        fail_releases=True,
        atom=_atom_feed([("v1.0.0", "2026-12-01T10:00:00Z", "<p>Atom body</p>")]),
        git_tags=[],
        fail_atom=False,
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"github_request_retries": 0})
    repo = create_repo(client, headers, source_strategy="releases")
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    run = _runs(client)[0]
    assert run.route == "atom"
    assert run.status == "success"
    meta = json.loads(run.meta_json)
    assert meta["discovery_errors"]["releases_api"]
    with client.app.state.runtime.session() as db:
        release = db.query(Release).one()
        assert release.version == "v1.0.0"
        assert release.raw_body == "Atom body"
        assert release.body_source == "atom"


def test_fetch_changelog_strategy(app_factory) -> None:
    changelog = (
        "# Changelog\n\n"
        "## v1.0.0 · 2026-12-01\n"
        "- Added alpha\n"
        "发布页：https://github.com/acme/app/releases/tag/v1.0.0\n\n"
        "## v1.1.0 · 2026-12-05\n"
        "- Added beta\n"
    )
    fake = FakeGitHub(changelog=changelog, fail_releases=True, fail_atom=True, git_fail=True)
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers, source_strategy="changelog")
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    run = _runs(client)[0]
    assert run.status == "success"
    assert run.route == "changelog"
    benign = json.loads(run.meta_json)
    assert benign["created_versions"] == ["v1.0.0", "v1.1.0"]
    with client.app.state.runtime.session() as db:
        by_version = {r.version: r for r in db.query(Release).all()}
        assert by_version["v1.0.0"].body_source == "changelog"
        assert "Added alpha" in by_version["v1.0.0"].raw_body
        assert by_version["v1.0.0"].source_url == "https://github.com/acme/app/releases/tag/v1.0.0"
        # 日期按 Asia/Shanghai 零点转 UTC
        assert by_version["v1.0.0"].published_at == datetime(2026, 11, 30, 16, 0, 0)
    assert any("raw.githubusercontent.com/acme/app/HEAD/CHANGELOG.md" in url for url in fake.requests)


# ---------------------------------------------------------------------------
# 失败重试、租约回收、并发、优先级与线程
# ---------------------------------------------------------------------------


def test_scheduler_lease_reclaim_requeues_and_fails(app_factory) -> None:
    fake = FakeGitHub(releases=[_release("v1.0.0", "one")], git_tags=["v1.0.0"])
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"job_max_attempts": 3, "scheduler_enabled": False})
    repo = create_repo(client, headers)
    rid = repo["id"]
    runtime = client.app.state.runtime
    # 模拟进程崩溃遗留的 running 任务（租约已过期）
    with runtime.session() as db:
        job, _ = jobs_service.enqueue_fetch(db, rid, "manual")
        job.status = "running"
        job.attempts = 1
        job.leased_until = utcnow() - timedelta(seconds=5)
        job_id = job.id
        db.flush()
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        job = db.get(Job, job_id)
        assert job.status == "done"
        assert job.attempts == 2  # 回收后重新领取，attempts 累加
        assert job.leased_until is None
        runs = db.query(Run).all()
        assert len(runs) == 1 and runs[0].status == "success"
        assert db.query(Release).count() == 1
    # 再次模拟过期且 attempts 已达上限 → 最终失败并写 error run
    future = utcnow() + timedelta(hours=1)
    with runtime.session() as db:
        repo_row = db.get(Repo, rid)
        repo_row.next_check_at = future
        db.flush()
        job = Job(
            kind="fetch_repo",
            payload_json=json.dumps({"repo_id": rid, "trigger": "manual", "backfill": False}),
            status="running",
            priority=10,
            dedupe_key="lease-expired-test",
            attempts=3,
            available_at=utcnow(),
            leased_until=utcnow() - timedelta(seconds=10),
            last_error=None,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(job)
        db.flush()
        expired_id = job.id
        # 同时给审核任务制造过期租约（attempts 达上限）
        release = db.query(Release).first()
        audit_job = Job(
            kind="audit_release",
            payload_json=json.dumps({"release_id": release.id, "trigger": "manual"}),
            status="running",
            priority=10,
            dedupe_key="lease-expired-audit-test",
            attempts=3,
            available_at=utcnow(),
            leased_until=utcnow() - timedelta(seconds=10),
            last_error=None,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(audit_job)
        db.flush()
        audit_job_id = audit_job.id
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        job = db.get(Job, expired_id)
        assert job.status == "failed"
        assert "租约过期" in (job.last_error or "")
        error_runs = db.query(Run).filter(Run.status == "error").all()
        assert len(error_runs) == 1
        assert "租约过期" in (error_runs[0].error or "")
        assert json.loads(error_runs[0].meta_json)["permanent"] is True
        audit_job = db.get(Job, audit_job_id)
        assert audit_job.status == "failed"
        audit_row = db.query(Audit).one()
        assert audit_row.status == "failed"
        assert "租约过期" in (audit_row.error or "")


def test_scheduler_startup_recovers_interrupted_running_job(app_factory, tmp_path: Path) -> None:
    """模拟进程崩溃：重启后遗留 running 任务立即回队并继续执行，不必等租约过期。"""

    fake = FakeGitHub(releases=[_release("v1.0.0", "recovered")], git_tags=["v1.0.0"])
    shared = tmp_path / "shared"
    client1, settings1 = _open_github(app_factory, fake, data_dir=shared)
    headers = auth_headers(login(client1, settings1))
    repo = create_repo(client1, headers)
    runtime = client1.app.state.runtime
    with runtime.session() as db:
        job, _ = jobs_service.enqueue_fetch(db, repo["id"], "manual")
        job.status = "running"
        job.attempts = 2
        job.leased_until = utcnow() + timedelta(minutes=10)
        job_id = job.id
        db.flush()
    client2, settings2 = _open_github(app_factory, fake, data_dir=shared)
    runtime2 = client2.app.state.runtime
    with runtime2.session() as db:
        job = db.get(Job, job_id)
        assert job.status == "queued"
        assert job.leased_until is None
        assert job.attempts == 2  # 崩溃中断不计为失败，尝试次数保留
        assert "服务重启" in (job.last_error or "")
    client2.app.state.scheduler.tick(wait=True)
    with runtime2.session() as db:
        job = db.get(Job, job_id)
        assert job.status == "done"
        assert job.attempts == 3
        runs = db.query(Run).all()
        assert len(runs) == 1 and runs[0].status == "success"
        assert db.query(Release).count() == 1


def test_scheduler_stop_requeues_running_jobs(app_factory) -> None:
    """计划内停止（如容器升级）时，运行中任务回队且不消耗尝试次数。"""

    fake = FakeGitHub(releases=[_release("v1.0.0", "one")], git_tags=["v1.0.0"])
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    runtime = client.app.state.runtime
    with runtime.session() as db:
        job, _ = jobs_service.enqueue_fetch(db, repo["id"], "manual")
        job.status = "running"
        job.attempts = 1
        job.leased_until = utcnow() + timedelta(minutes=10)
        job_id = job.id
        db.flush()
    client.app.state.scheduler.stop()
    with runtime.session() as db:
        job = db.get(Job, job_id)
        assert job.status == "queued"
        assert job.leased_until is None
        assert job.attempts == 0  # 停止中断不计入失败重试
        assert "服务停止" in (job.last_error or "")


def test_scheduler_concurrency_and_priority(app_factory) -> None:
    fake = FakeGitHub(
        releases=[_release("v1.0.0", "one")],
        git_tags=["v1.0.0"],
        slow_repos={"acme/app"},
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"scheduler_enabled": False, "fetch_concurrency": 1})
    repo_low = create_repo(client, headers, name="Low", url="https://github.com/acme/app")
    repo_high = create_repo(client, headers, name="High", url="https://github.com/acme/high")
    runtime = client.app.state.runtime
    with runtime.session() as db:
        low_job, _ = jobs_service.enqueue_fetch(db, repo_low["id"], "manual")
        low_id = low_job.id
        db.flush()
        high_job = jobs_service.enqueue_job(
            db,
            jobs_service.JOB_FETCH,
            {"repo_id": repo_high["id"], "trigger": "manual", "backfill": False},
            dedupe_key=jobs_service.fetch_dedupe_key(repo_high["id"]),
            priority=50,
        )[0]
        high_id = high_job.id
        db.flush()
    # 只领取一个：应为高优先级；低优先级保持 queued
    assert client.app.state.scheduler.tick(wait=False) == 1
    deadline = time.time() + 5
    while time.time() < deadline:
        with runtime.session() as db:
            high_status = db.get(Job, high_id).status
            low_status = db.get(Job, low_id).status
        if high_status in ("done", "running") and low_status == "queued":
            break
        time.sleep(0.05)
    assert high_status in ("done", "running") and low_id not in (None,)
    assert low_status == "queued"
    # 等待高优先级完成后，下一轮领取低优先级
    client.app.state.scheduler._wait_futures(5)
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        assert db.get(Job, high_id).status == "done"
        assert db.get(Job, low_id).status == "done"
        assert db.query(Run).count() == 2
        assert {r.status for r in db.query(Run).all()} == {"success"}


def test_scheduler_enabled_false_still_manual(app_factory) -> None:
    fake = FakeGitHub(releases=[_release("v1.0.0", "one")], git_tags=["v1.0.0"])
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"scheduler_enabled": False})
    repo = create_repo(client, headers)
    rid = repo["id"]
    # 自动调度关闭：到点仓库不入队
    assert client.app.state.scheduler.tick(wait=True) == 0
    with client.app.state.runtime.session() as db:
        assert db.query(Job).count() == 0
    # 手动检查仍可执行
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    with client.app.state.runtime.session() as db:
        assert db.query(Run).count() == 1
        assert db.query(Release).count() == 1


def test_scheduler_thread_processes_due_repo(app_factory) -> None:
    fake = FakeGitHub(releases=[_release("v1.0.0", "thread body")], git_tags=["v1.0.0"])
    client, settings = _open_github(app_factory, fake, start_scheduler=True)
    headers = auth_headers(login(client, settings))
    runtime = client.app.state.runtime
    scheduler = client.app.state.scheduler
    assert scheduler.running is True
    status = client.get("/api/status").json()
    assert status["scheduler"]["running"] is True
    repo = create_repo(client, headers)
    assert repo["id"]
    deadline = time.time() + 8
    runs: list[Run] = []
    while time.time() < deadline:
        with runtime.session() as db:
            runs = db.query(Run).all()
            releases = db.query(Release).all()
        if runs and releases:
            break
        time.sleep(0.1)
    assert runs and runs[0].status == "success"
    assert runs[0].trigger == "schedule"
    assert len(releases) == 1 and releases[0].raw_body == "thread body"
    with runtime.session() as db:
        from app.db.models import AuditLog

        # 调度线程不负责业务读接口；状态接口应显示最近 tick
        status2 = client.get("/api/status").json()
        assert status2["scheduler"]["active_fetch"] == 0
        assert status2["scheduler"]["last_tick_at"] is not None


def test_missing_body_auto_refetch_fills_body_and_resets_attempts(app_factory) -> None:
    fake = FakeGitHub(releases=[_release("v1.0.0", "recovered body")], git_tags=["v1.0.0"])
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    release_id = seed_release(
        client, rid, "v1.0.0", raw_body="", body_source="tags", is_baseline=True
    )
    runtime = client.app.state.runtime
    with runtime.session() as db:
        row = db.get(Repo, rid)
        row.last_success_at = utcnow()
        row.next_check_at = utcnow() + timedelta(hours=1)
        db.flush()
        assert fetcher.enqueue_refetch_missing_versions(db, runtime) == 1
        job = db.query(Job).filter(Job.kind == "fetch_repo").order_by(Job.id.desc()).first()
        assert job is not None and job.status == "queued"
        payload = json.loads(job.payload_json)
        assert payload["trigger"] == "backfill"
        assert payload["backfill"] is True
        release = db.get(Release, release_id)
        assert release.refetch_attempts == 1
        assert release.refetch_attempted_at is not None
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        release = db.get(Release, release_id)
        assert release.raw_body == "recovered body"
        assert release.body_source == "api"
        assert release.refetch_attempts == 0
        assert release.refetch_attempted_at is None
        assert fetcher.enqueue_refetch_missing_versions(db, runtime) == 0


def test_missing_body_refetch_exhausted_enters_failed_review(app_factory) -> None:
    fake = FakeGitHub(releases=[], git_tags=[])
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    response = client.put(
        "/api/settings",
        headers=headers,
        json={"version_refetch_max_attempts": 1, "scheduler_enabled": False},
    )
    assert response.status_code == 200, response.text
    repo = create_repo(client, headers)
    rid = repo["id"]
    release_id = seed_release(
        client, rid, "v1.0.0", raw_body="", body_source="tags", is_baseline=True
    )
    runtime = client.app.state.runtime
    with runtime.session() as db:
        row = db.get(Repo, rid)
        row.last_success_at = utcnow()
        row.next_check_at = utcnow() + timedelta(hours=1)
        db.flush()
        assert fetcher.enqueue_refetch_missing_versions(db, runtime) == 1
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        release = db.get(Release, release_id)
        assert release.raw_body == ""
        assert release.refetch_attempts == 1
        assert db.query(Audit).filter(Audit.release_id == release_id).first() is None
        # 重试次数耗尽 → 下一轮扫描转失败待审队列，不再继续自动入队
        assert fetcher.enqueue_refetch_missing_versions(db, runtime) == 0
        audit = db.query(Audit).filter(Audit.release_id == release_id).first()
        assert audit is not None
        assert audit.status == "failed"
        assert audit.error and audit.error.startswith("正文为空：自动重新获取 1 次")
        assert fetcher.enqueue_refetch_missing_versions(db, runtime) == 0
        assert db.query(Job).filter(Job.kind == "fetch_repo", Job.status.in_(("queued", "running"))).count() == 0
    failed = client.get("/api/reviews", params={"status": "failed"}).json()
    assert any(item["release_id"] == release_id for item in failed["items"])


def test_scheduler_refreshes_stale_about_without_waiting_for_fetch(app_factory) -> None:
    """About 每日刷新由调度器独立驱动：仓库下一抓取在 1 小时后不应阻塞 About 刷新。"""

    fake = FakeGitHub(
        releases=[_release("v1.0.0", "notes")],
        git_tags=["v1.0.0"],
        about={"description": "Fresh description.", "homepage": "https://example.com", "topics": ["tool"]},
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"scheduler_enabled": False})
    repo = create_repo(client, headers)
    rid = repo["id"]
    # 模拟已抓取过的仓库：About 超过 24 小时、下一次版本抓取在 1 小时后
    with client.app.state.runtime.session() as db:
        row = db.get(Repo, rid)
        assert row is not None
        row.last_success_at = utcnow()
        row.next_check_at = utcnow() + timedelta(hours=1)
        row.about_json = json.dumps({"description": "Old description."}, ensure_ascii=False)
        row.about_fetched_at = utcnow() - timedelta(hours=25)
        db.flush()
    # 自动调度关闭时不应自动刷新
    assert client.app.state.scheduler.tick(wait=True) == 0
    # 开启调度：不应入队版本抓取，但应入队 About 刷新并刷新成功。
    # 新入队的任务 available_at 可能略晚于本 tick 的 now，因此下一轮才会被领取执行。
    client.put("/api/settings", headers=headers, json={"scheduler_enabled": True})
    client.app.state.scheduler.tick(wait=True)
    assert client.app.state.scheduler.tick(wait=True) >= 1
    with client.app.state.runtime.session() as db:
        fetch_jobs = db.query(Job).filter(Job.kind == "fetch_repo").all()
        assert fetch_jobs == []
        about_jobs = db.query(Job).filter(Job.kind == "repo_about_refresh").all()
        assert len(about_jobs) == 1
        assert about_jobs[0].status == "done"
        row = db.get(Repo, rid)
        assert row is not None
        data = json.loads(row.about_json or "{}")
        assert data["description"] == "Fresh description."
        assert row.about_fetched_at > utcnow() - timedelta(minutes=1)
        # 仍是与版本抓取无关的 About 刷新，没有写入版本 run
        assert db.query(Run).count() == 0
    # 24 小时内不再重复入队
    assert client.app.state.scheduler.tick(wait=True) == 0
    with client.app.state.runtime.session() as db:
        assert db.query(Job).filter(Job.kind == "repo_about_refresh").count() == 1


def test_scheduler_about_refresh_failure_backs_off_for_a_day(app_factory) -> None:
    fake = FakeGitHub(releases=[_release("v1.0.0", "notes")], git_tags=["v1.0.0"])
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"scheduler_enabled": False, "job_max_attempts": 1})
    repo = create_repo(client, headers)
    rid = repo["id"]
    with client.app.state.runtime.session() as db:
        row = db.get(Repo, rid)
        assert row is not None
        row.about_fetched_at = utcnow() - timedelta(hours=25)
        # 下一次版本抓取在 1 小时后：避免正常抓取产生 run，干扰“About 刷新失败不写 run”断言
        row.next_check_at = utcnow() + timedelta(hours=1)
        db.flush()
    # About API 返回 404 → 刷新失败；当前假 GitHub 没有配置 about
    client.put("/api/settings", headers=headers, json={"scheduler_enabled": True})
    for _ in range(3):
        client.app.state.scheduler.tick(wait=True)
    with client.app.state.runtime.session() as db:
        jobs_rows = db.query(Job).filter(Job.kind == "repo_about_refresh").all()
        assert len(jobs_rows) == 1
        assert jobs_rows[0].status == "failed"
        # 失败后不更新 about_fetched_at，也不写版本 run
        row = db.get(Repo, rid)
        assert row is not None
        assert row.about_fetched_at < utcnow() - timedelta(hours=24)
        assert db.query(Run).count() == 0


# ─────
# tag/commit 说明兜底正文
# ─────


def test_tag_only_version_gets_commit_message_body(app_factory) -> None:
    """只有 tag、没有 release 的版本：用 tag 对应 commit message 补正文并自动审核。"""

    fake = FakeGitHub(
        releases=[],
        git_tags=["v0.5.3", "v0.5.4"],
        commit_messages={
            "v0.5.3": "chore: 上一个版本",
            "v0.5.4": "fix(ci): 让缩放换算测试可在无 Electron 二进制的 CI 环境运行\n\n"
            "CI 用 ELECTRON_SKIP_BINARY_DOWNLOAD=1 + npm ci，node_modules/electron 没有 path.txt。",
        },
    )
    llm = LlmStub(text="修复 CI 环境下的缩放换算测试")
    client, settings = _open_github(
        app_factory, fake, llm_transport=httpx.MockTransport(llm.handler)
    )
    headers = auth_headers(login(client, settings))
    _configure_llm(client, headers)
    repo = create_repo(client, headers)
    rid = repo["id"]
    assert client.post(f"/api/repos/{rid}/check", headers=headers).status_code == 200
    assert client.app.state.scheduler.tick(wait=True) >= 1
    run = _runs(client)[0]
    assert run.status == "success"
    assert run.route in ("git", "api+git")
    with client.app.state.runtime.session() as db:
        by_version = {r.version: r for r in db.query(Release).all()}
        latest = by_version["v0.5.4"]
        assert latest.raw_body.startswith("fix(ci): 让缩放换算测试可在无 Electron 二进制的 CI 环境运行")
        assert latest.body_source == "commit"
        assert "node_modules/electron 没有 path.txt" in latest.raw_body
        assert latest.raw_hash
        audit = db.query(Audit).filter(Audit.release_id == latest.id).one_or_none()
        assert audit is not None
        assert audit.status in ("draft", "approved")
    meta = json.loads(run.meta_json)
    assert meta["audit"]["skipped_no_body"] == []


def test_release_with_empty_body_falls_back_to_commit_message(app_factory) -> None:
    """有 release 但正文为空（如 biliup v1.1.9）：补 commit message 作为正文。"""

    fake = FakeGitHub(
        releases=[_release("v1.1.9", "")],
        git_tags=["v1.1.9"],
        commit_messages={"v1.1.9": "Refactor models and context for streamer separation\n\nSplit LiveStreamer and UploadStreamer models."},
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    with client.app.state.runtime.session() as db:
        release = db.query(Release).filter(Release.version == "v1.1.9").one()
        assert release.raw_body.startswith("Refactor models and context")
        assert release.body_source == "commit"
        assert release.refetch_attempts == 0


def test_annotated_tag_message_preferred_over_short_commit(app_factory) -> None:
    """annotated tag 的 tag message 比 commit 标题更完整时优先使用。"""

    fake = FakeGitHub(
        releases=[],
        git_tags=["v2.0.0"],
        commit_messages={"v2.0.0": "v2.0.0"},
        tag_messages={
            "v2.0.0": "v2.0.0 正式版\n\n- 重构了数据模型与上下文管理\n- 修复流媒体分离后的上传回归"
        },
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    with client.app.state.runtime.session() as db:
        release = db.query(Release).filter(Release.version == "v2.0.0").one()
        assert "重构了数据模型与上下文管理" in release.raw_body
        assert release.body_source == "commit"


def test_normal_fetch_upgrades_auxiliary_body_to_release_body(app_factory) -> None:
    """已有正文来自 tag/commit 说明：远端出现真实发布说明后，普通抓取自动升级正文。"""

    fake = FakeGitHub(
        releases=[_release("v1.0.0", "真实发布说明：新增批量导出与性能优化")],
        git_tags=["v1.0.0"],
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    release_id = seed_release(
        client,
        rid,
        "v1.0.0",
        raw_body="feat: 辅助的提交说明",
        published_at="2026-12-01T10:00:00Z",
        body_source="commit",
        audit_status="approved",
        draft_md="## 旧草稿",
        final_md="## 旧定稿",
    )
    runtime = client.app.state.runtime
    with runtime.session() as db:
        row = db.get(Repo, rid)
        row.last_success_at = utcnow() - timedelta(days=1)
        row.last_version = "v1.0.0"
        row.next_check_at = utcnow() + timedelta(hours=2)
        db.flush()
    assert client.post(f"/api/repos/{rid}/check", headers=headers).status_code == 200
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        release = db.get(Release, release_id)
        assert release.raw_body == "真实发布说明：新增批量导出与性能优化"
        assert release.body_source == "api"
        audit = db.query(Audit).filter(Audit.release_id == release_id).first()
        assert audit is not None and audit.status == "draft"
        assert audit.review_note and audit.review_note.startswith("原文已更新")
        run = db.query(Run).order_by(Run.id.desc()).first()
        meta = json.loads(run.meta_json)
        assert meta["body_changed_versions"] == ["v1.0.0"]
        assert meta["invalidated_audits"] == ["v1.0.0"]


def test_normal_fetch_upgrades_atom_body_to_release_body(app_factory) -> None:
    """已有正文来自 Atom 回退时，普通抓取拿到 API 正文后自动升级。"""

    fake = FakeGitHub(
        releases=[_release("v1.1.0", "API 完整发布说明")],
        git_tags=["v1.1.0"],
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    release_id = seed_release(
        client,
        rid,
        "v1.1.0",
        raw_body="Atom 回退正文",
        published_at="2026-12-01T10:00:00Z",
        body_source="atom",
    )
    runtime = client.app.state.runtime
    with runtime.session() as db:
        row = db.get(Repo, rid)
        row.last_success_at = utcnow() - timedelta(days=1)
        row.last_version = "v1.1.0"
        row.next_check_at = utcnow() + timedelta(hours=2)
        db.flush()
    assert client.post(f"/api/repos/{rid}/check", headers=headers).status_code == 200
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        release = db.get(Release, release_id)
        assert release.raw_body == "API 完整发布说明"
        assert release.body_source == "api"


def test_normal_fetch_does_not_overwrite_real_body_with_changed_real_body(app_factory) -> None:
    """同为真实正文时普通抓取不覆盖已有正文（避免频繁失效审核），需 backfill 才刷新。"""

    fake = FakeGitHub(
        releases=[_release("v1.2.0", "更新后的发布说明")],
        git_tags=["v1.2.0"],
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    release_id = seed_release(
        client,
        rid,
        "v1.2.0",
        raw_body="原有发布说明",
        published_at="2026-12-01T10:00:00Z",
        body_source="api",
        audit_status="approved",
    )
    runtime = client.app.state.runtime
    with runtime.session() as db:
        row = db.get(Repo, rid)
        row.last_success_at = utcnow() - timedelta(days=1)
        row.last_version = "v1.2.0"
        row.next_check_at = utcnow() + timedelta(hours=2)
        db.flush()
    assert client.post(f"/api/repos/{rid}/check", headers=headers).status_code == 200
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        release = db.get(Release, release_id)
        assert release.raw_body == "原有发布说明"
        assert release.body_source == "api"
        audit = db.query(Audit).filter(Audit.release_id == release_id).first()
        assert audit is not None and audit.status == "approved"


def test_failed_missing_body_version_recovers_on_backfill(app_factory) -> None:
    """此前因正文为空审核失败（重试耗尽）的版本：下一轮抓取自动补正文并重置计数。"""

    fake = FakeGitHub(
        releases=[],
        git_tags=["v3.0.0"],
        commit_messages={"v3.0.0": "feat: 恢复正文的提交说明\n\n详细信息在此。"},
    )
    llm = LlmStub(text="恢复正文后的审核结果")
    client, settings = _open_github(
        app_factory, fake, llm_transport=httpx.MockTransport(llm.handler)
    )
    headers = auth_headers(login(client, settings))
    _configure_llm(client, headers)
    client.put("/api/settings", headers=headers, json={"version_refetch_max_attempts": 0})
    repo = create_repo(client, headers)
    rid = repo["id"]
    release_id = seed_release(
        client, rid, "v3.0.0", raw_body="", body_source="tags", is_baseline=True
    )
    runtime = client.app.state.runtime
    with runtime.session() as db:
        now = utcnow()
        audit = Audit(
            release_id=release_id,
            status="failed",
            error=fetcher.MISSING_BODY_ERROR_PREFIX + "自动重新获取 2 次",
            created_at=now,
            updated_at=now,
        )
        db.add(audit)
        row = db.get(Repo, rid)
        row.last_success_at = utcnow()
        db.flush()
    with runtime.session() as db:
        job, _created = fetcher.jobs.enqueue_fetch(db, rid, "backfill", backfill=True)
        assert job is not None
    client.app.state.scheduler.tick(wait=True)
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        release = db.get(Release, release_id)
        assert release.raw_body.startswith("feat: 恢复正文的提交说明")
        assert release.body_source == "commit"
        assert release.refetch_attempts == 0
        audit = db.query(Audit).filter(Audit.release_id == release_id).one()
        assert audit.status == "draft"


def test_empty_body_without_any_message_stays_empty(app_factory) -> None:
    """GitHub 侧完全没有 tag/commit 说明时保持空正文，不误写占位文本。"""

    fake = FakeGitHub(releases=[], git_tags=["v4.0.0"], commit_messages={})
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    repo = create_repo(client, headers)
    rid = repo["id"]
    client.post(f"/api/repos/{rid}/check", headers=headers)
    client.app.state.scheduler.tick(wait=True)
    with client.app.state.runtime.session() as db:
        release = db.query(Release).filter(Release.version == "v4.0.0").one()
        assert release.raw_body == ""
        assert release.body_source == "tags"


def test_failed_missing_body_prioritized_over_new_empty_versions(app_factory) -> None:
    """批量空正文仓库中，旧的失败版本必须优先于持续新增的空正文版本补正文。"""

    versions = [f"v{i}.0.0" for i in range(1, 61)]
    fake = FakeGitHub(
        releases=[_release("v0.0.1", "")] + [_release(version, "") for version in versions],
        commit_messages={
            "v0.0.1": "fix: 旧失败版本正文",
            **{version: f"feat: 新版本 {version}" for version in versions},
        },
    )
    client, settings = _open_github(app_factory, fake)
    headers = auth_headers(login(client, settings))
    client.put("/api/settings", headers=headers, json={"version_refetch_max_attempts": 2})
    repo = create_repo(client, headers)
    rid = repo["id"]
    release_id = seed_release(
        client, rid, "v0.0.1", raw_body="", body_source="tags", is_baseline=True
    )
    runtime = client.app.state.runtime
    with runtime.session() as db:
        now = utcnow()
        db.add(
            Audit(
                release_id=release_id,
                status="failed",
                error=fetcher.MISSING_BODY_ERROR_PREFIX + "自动重新获取 2 次后仍无正文，请人工处理",
                created_at=now,
                updated_at=now,
            )
        )
        release = db.get(Release, release_id)
        release.refetch_attempts = 2
        release.refetch_attempted_at = now - timedelta(hours=2)
        row = db.get(Repo, rid)
        row.last_success_at = now - timedelta(minutes=5)
        row.next_check_at = now + timedelta(hours=1)
        db.flush()
    assert client.post(f"/api/repos/{rid}/check", headers=headers).status_code == 200
    client.app.state.scheduler.tick(wait=True)
    with runtime.session() as db:
        target = db.get(Release, release_id)
        assert target.raw_body == "fix: 旧失败版本正文"
        assert target.body_source == "commit"
        by_version = {item.version: item for item in db.query(Release).all()}
        # 失败版本占 1 个名额，剩余 49 个给最新的新版本；最老的新版本本轮保持为空。
        assert by_version["v60.0.0"].raw_body == "feat: 新版本 v60.0.0"
        assert by_version["v60.0.0"].body_source == "commit"
        assert by_version["v1.0.0"].raw_body == ""
        assert by_version["v1.0.0"].body_source == "api"
