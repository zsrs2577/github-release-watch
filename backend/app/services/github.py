"""GitHub 版本发现：REST API releases/tags、Atom 回退、git ls-remote、CHANGELOG 解析。"""

from __future__ import annotations

import html
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote, unquote

import httpx

from ..core.logging import REDACTOR, get_logger
from ..core.timeutil import date_start_utc, parse_iso
from ..db.models import Repo

logger = get_logger("github")

USER_AGENT = "github-release-watch/0.1 (+https://github.com/)"
MAX_API_PAGES = 100
ATOM_NS = {"a": "http://www.w3.org/2005/Atom"}

VER_RE = re.compile(r"(?<![\w.])[vV]?(\d+(?:\.\d+){1,3}(?:-[0-9A-Za-z.]+)?)")
SEMVER_RE = re.compile(r"^[vV]?(\d+(?:\.\d+)*)(?:-([0-9A-Za-z.\-]+))?(?:\+[0-9A-Za-z.\-]+)?$")
PRERELEASE_RE = re.compile(
    r"-(alpha|beta|rc|pre|preview|nightly|snapshot|dev|next|canary)(?:[.\-\d]|$)", re.IGNORECASE
)
_COMMIT_URL_RE = re.compile(
    r"https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/(compare|commits)/([^\s<>\"']+)",
    re.IGNORECASE,
)
_FULL_CHANGELOG_RE = re.compile(r"\bfull\s+changelog\b\s*:?", re.IGNORECASE)
_COMMIT_CONTEXT_MAX_COMMITS = 30
_COMMIT_CONTEXT_MAX_CHARS = 12_000
_RELEASE_TAG_URL_RE = re.compile(r"/releases/tag/([^/?#]+)")
_TAG_BODY_MAX_CHARS = 20_000
_TAG_BODY_TRUNCATE_SUFFIX = "\n\n…（正文过长，已截断）"


class UpstreamError(Exception):
    """出站请求失败（已脱敏、单行）。"""


class UpstreamHttpError(UpstreamError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


def sanitize_message(value: Any, limit: int = 300) -> str:
    text = str(value or "").replace("\r", " ").replace("\n", " ")
    text = re.sub(r"\s+", " ", text).strip()
    text = REDACTOR.redact(text)
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text


# ---------------------------------------------------------------------------
# 版本号工具
# ---------------------------------------------------------------------------


def canon(version: str) -> str:
    """用于比较/去重的规范形式：去掉前导 v。"""

    return re.sub(r"^[vV]", "", (version or "").strip())


def extract_version(title: str) -> str | None:
    if not title:
        return None
    cleaned = re.sub(r"^(dsh-|release\s+)", "", title.strip(), flags=re.I)
    matches = [m.group(0) for m in VER_RE.finditer(cleaned)]
    if not matches:
        return None
    return matches[-1]


def is_prerelease_version(version: str) -> bool:
    return bool(PRERELEASE_RE.search(version or ""))


def ver_key(version: str) -> Any:
    """可比较的语义化版本键；无法解析时退化为字符串比较。"""

    match = SEMVER_RE.match((version or "").strip())
    if not match:
        return (0, (0, 0, 0, 0), (0, ()), version or "")
    nums = [int(part) for part in match.group(1).split(".")]
    nums = (nums + [0, 0, 0, 0])[:4]
    pre = match.group(2)
    if pre is None:
        prekey: Any = (1, ())
    else:
        tokens = []
        for token in re.split(r"[.\-]", pre):
            if token.isdigit():
                tokens.append((0, int(token), ""))
            else:
                tokens.append((1, 0, token.lower()))
        prekey = (0, tuple(tokens))
    return (1, tuple(nums), prekey, version)


@dataclass
class RemoteVersion:
    version: str
    published_at: datetime | None = None
    is_prerelease: bool = False
    source_url: str | None = None
    raw_body: str = ""
    body_source: str = "none"
    assets: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class FetchDiscovery:
    versions: list[RemoteVersion] = field(default_factory=list)
    route: str = "none"
    partial: bool = False
    auth_failed: bool = False
    errors: dict[str, str] = field(default_factory=dict)
    notes: dict[str, Any] = field(default_factory=dict)
    fetched_count: int = 0
    about: dict[str, Any] | None = None


@dataclass(frozen=True)
class CommitSource:
    kind: str
    ref: str = ""
    base: str = ""
    head: str = ""


# ---------------------------------------------------------------------------
# HTTP 基础
# ---------------------------------------------------------------------------


_REQUEST_PACE_LOCK = threading.Lock()
_REQUEST_PACE_LAST = 0.0


def request_interval(values: dict[str, Any] | None) -> float:
    """读取 GitHub 请求最小间隔设置（秒）；用于避免连续请求触发风控。"""

    if not values:
        return 0.0
    try:
        seconds = float(values.get("github_request_interval_seconds", 1.0))
    except (TypeError, ValueError):
        seconds = 1.0
    return max(0.0, min(60.0, seconds))


def pace_request(interval: float) -> None:
    """进程级限速：保证两次 GitHub 出站请求至少间隔 ``interval`` 秒。"""

    interval = max(0.0, min(60.0, float(interval or 0.0)))
    if interval <= 0:
        return
    global _REQUEST_PACE_LAST
    with _REQUEST_PACE_LOCK:
        now = time.monotonic()
        wait = _REQUEST_PACE_LAST + interval - now
        if wait > 0:
            time.sleep(wait)
        _REQUEST_PACE_LAST = time.monotonic()


def build_http_client(
    runtime: Any,
    *,
    proxy: str | None = None,
    timeout: float = 20.0,
    transport: Any = None,
    interval: float = 0.0,
) -> httpx.Client:
    """构造带超时/代理/可选测试 transport 的 httpx 客户端；``interval`` 为请求最小间隔。"""

    transport_obj = transport if transport is not None else getattr(runtime.config, "github_transport", None)
    kwargs: dict[str, Any] = {
        "timeout": httpx.Timeout(timeout),
        "follow_redirects": False,
        "headers": {"User-Agent": USER_AGENT},
    }
    if transport_obj is not None:
        kwargs["transport"] = transport_obj
    elif proxy:
        kwargs["proxy"] = proxy
    client = httpx.Client(**kwargs)
    if interval > 0:
        client.event_hooks["request"].append(lambda request: pace_request(interval))
    return client


def _retry_delay(response: httpx.Response) -> float:
    raw = response.headers.get("retry-after")
    if raw:
        try:
            return max(0.0, min(float(raw), 2.0))
        except ValueError:
            return 0.0
    return 0.0


def request_http(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    retries: int = 0,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    data: Any = None,
    accept_statuses: tuple[int, ...] = (),
) -> httpx.Response:
    """带有限重试的请求；网络错误/5xx/429 重试，2xx 返回，其余抛 UpstreamHttpError。"""

    attempts = max(0, int(retries)) + 1
    last_error = "出站请求失败"
    for attempt in range(attempts):
        try:
            response = client.request(method, url, headers=headers, params=params, data=data)
        except httpx.TimeoutException as exc:
            last_error = f"请求超时: {sanitize_message(exc)}"
            if attempt + 1 < attempts:
                continue
            raise UpstreamError(last_error) from exc
        except httpx.HTTPError as exc:
            last_error = f"网络错误: {sanitize_message(exc)}"
            if attempt + 1 < attempts:
                continue
            raise UpstreamError(last_error) from exc
        if 200 <= response.status_code < 300:
            return response
        if response.status_code in accept_statuses:
            return response
        preview = sanitize_message(response.text, limit=160)
        message = f"HTTP {response.status_code}" + (f": {preview}" if preview else "")
        retryable = response.status_code == 429 or 500 <= response.status_code < 600
        if retryable and attempt + 1 < attempts:
            delay = _retry_delay(response)
            if delay:
                time.sleep(delay)
            continue
        if response.status_code == 403 and response.headers.get("x-ratelimit-remaining") == "0":
            message = "GitHub API 限流（HTTP 403）"
        raise UpstreamHttpError(response.status_code, message)
    raise UpstreamError(last_error)


# ---------------------------------------------------------------------------
# 代理选择
# ---------------------------------------------------------------------------


def resolve_proxy(values: dict[str, Any], repo: Repo | None = None) -> str | None:
    configured = str(values.get("github_proxy") or "").strip()
    if repo is None:
        return configured or None
    mode = (repo.proxy_mode or "inherit").lower()
    if mode == "direct":
        return None
    if mode == "proxy":
        return configured or None
    return configured or None


def auth_headers(token: str | None) -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


# ---------------------------------------------------------------------------
# Atom / HTML
# ---------------------------------------------------------------------------


def strip_html(fragment: str) -> str:
    """把 release HTML 正文转成可读纯文本（只做格式转换，不删句子）。"""

    if not fragment:
        return ""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", fragment, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<li[^>]*>", "\n- ", text, flags=re.I)
    text = re.sub(r"<h([1-6])[^>]*>", r"\n### ", text, flags=re.I)
    text = re.sub(r"</(p|div|li|ul|ol|h[1-6]|tr|blockquote|pre|table)>", "\n", text, flags=re.I)
    text = re.sub(r"<code[^>]*>", "`", text, flags=re.I)
    text = re.sub(r"</code>", "`", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = text.replace("\u200b", "").replace("\r", "")
    lines: list[str] = []
    for line in text.split("\n"):
        line = re.sub(r"[ \t\u00a0]+", " ", line).strip()
        if line == "":
            if lines and lines[-1] != "":
                lines.append("")
            continue
        lines.append(line)
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def parse_atom_feed(
    raw: bytes | str,
    *,
    web_base: str,
    owner: str,
    repo: str,
    max_body_chars: int,
) -> list[RemoteVersion]:
    """解析 GitHub releases.atom。"""

    from lxml import etree

    data = raw.encode("utf-8") if isinstance(raw, str) else raw
    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=True, huge_tree=False)
    root = etree.fromstring(data, parser=parser)
    entries: list[RemoteVersion] = []
    for node in root.findall("a:entry", ATOM_NS):
        title = (node.findtext("a:title", default="", namespaces=ATOM_NS) or "").strip()
        updated = (node.findtext("a:updated", default="", namespaces=ATOM_NS) or "").strip()
        published = (node.findtext("a:published", default="", namespaces=ATOM_NS) or "").strip()
        link = ""
        for link_node in node.findall("a:link", ATOM_NS):
            href = link_node.get("href") or ""
            if href and (link_node.get("rel") in (None, "alternate") or not link):
                link = href
                if link_node.get("rel") in (None, "alternate"):
                    break
        content_node = node.find("a:content", ATOM_NS)
        body_html = ""
        if content_node is not None and content_node.text:
            body_html = content_node.text
        body = strip_html(body_html)
        if len(body) > max_body_chars:
            body = body[:max_body_chars] + "\n\n…（正文过长已截断，如需全文请打开 release 页面）"
        tag = ""
        if "/releases/tag/" in link:
            tag = unquote(link.split("/releases/tag/", 1)[1].split("?", 1)[0].strip("/"))
        version = extract_version(tag) or extract_version(title) or (tag or title).strip()
        if not version:
            continue
        url = link or f"{web_base}/{owner}/{repo}/releases/tag/{quote(tag or version)}"
        stamp = published or updated
        entries.append(
            RemoteVersion(
                version=version,
                published_at=parse_iso(stamp),
                is_prerelease=is_prerelease_version(version),
                source_url=url,
                raw_body=body,
                body_source="atom",
            )
        )
    return entries


# ---------------------------------------------------------------------------
# Releases / Tags API
# ---------------------------------------------------------------------------


def _parse_release_assets(item: dict[str, Any]) -> list[dict[str, Any]]:
    """只保留前端需要的资产字段；下载仍使用 GitHub 原始 URL。"""

    assets: list[dict[str, Any]] = []
    raw_assets = item.get("assets")
    if not isinstance(raw_assets, list):
        return assets
    for raw in raw_assets:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        url = str(raw.get("browser_download_url") or "").strip()
        if not name or not url:
            continue
        try:
            asset_id = int(raw.get("id") or 0)
        except (TypeError, ValueError):
            asset_id = 0
        try:
            size = max(0, int(raw.get("size") or 0))
        except (TypeError, ValueError):
            size = 0
        label = str(raw.get("label") or "").strip()
        content_type = str(raw.get("content_type") or "").strip()
        assets.append(
            {
                "id": asset_id,
                "name": name[:255],
                "url": url[:2048],
                "size": size,
                "content_type": content_type[:128],
                "label": label[:255],
            }
        )
    return assets


def discover_releases_api(
    runtime: Any,
    client: httpx.Client,
    owner: str,
    repo: str,
    *,
    token: str | None,
    api_base: str,
    web_base: str,
    retries: int,
) -> list[RemoteVersion]:
    versions: list[RemoteVersion] = []
    seen: set[str] = set()
    for page in range(1, MAX_API_PAGES + 1):
        url = f"{api_base}/repos/{owner}/{repo}/releases"
        response = request_http(
            client,
            "GET",
            url,
            retries=retries,
            headers=auth_headers(token),
            params={"per_page": 100, "page": page},
        )
        try:
            items = response.json()
        except ValueError as exc:
            raise UpstreamError("GitHub releases API 返回非 JSON") from exc
        if not isinstance(items, list):
            raise UpstreamError("GitHub releases API 返回格式异常")
        for item in items:
            if not isinstance(item, dict) or item.get("draft"):
                continue
            tag = str(item.get("tag_name") or "").strip()
            if not tag:
                continue
            version = extract_version(tag) or tag
            key = canon(version)
            if key in seen:
                continue
            seen.add(key)
            body = item.get("body")
            raw_body = body if isinstance(body, str) else ""
            published = parse_iso(item.get("published_at") or item.get("created_at"))
            source_url = item.get("html_url") or f"{web_base}/{owner}/{repo}/releases/tag/{quote(tag)}"
            assets = _parse_release_assets(item)
            versions.append(
                RemoteVersion(
                    version=version,
                    published_at=published,
                    is_prerelease=bool(item.get("prerelease")) or is_prerelease_version(version),
                    source_url=source_url,
                    raw_body=raw_body,
                    body_source="api",
                    assets=assets,
                )
            )
        if len(items) < 100:
            break
    return versions


def discover_tags_api(
    runtime: Any,
    client: httpx.Client,
    owner: str,
    repo: str,
    *,
    token: str | None,
    api_base: str,
    web_base: str,
    retries: int,
) -> list[RemoteVersion]:
    versions: list[RemoteVersion] = []
    seen: set[str] = set()
    for page in range(1, MAX_API_PAGES + 1):
        url = f"{api_base}/repos/{owner}/{repo}/tags"
        response = request_http(
            client,
            "GET",
            url,
            retries=retries,
            headers=auth_headers(token),
            params={"per_page": 100, "page": page},
        )
        try:
            items = response.json()
        except ValueError as exc:
            raise UpstreamError("GitHub tags API 返回非 JSON") from exc
        if not isinstance(items, list):
            raise UpstreamError("GitHub tags API 返回格式异常")
        for item in items:
            if not isinstance(item, dict):
                continue
            tag = str(item.get("name") or "").strip()
            if not tag:
                continue
            version = extract_version(tag)
            if not version:
                continue
            key = canon(version)
            if key in seen:
                continue
            seen.add(key)
            versions.append(
                RemoteVersion(
                    version=version,
                    published_at=None,
                    is_prerelease=is_prerelease_version(version),
                    source_url=f"{web_base}/{owner}/{repo}/releases/tag/{quote(tag)}",
                    raw_body="",
                    body_source="tags",
                )
            )
        if len(items) < 100:
            break
    return versions


# ---------------------------------------------------------------------------
# git ls-remote
# ---------------------------------------------------------------------------


def git_ls_remote(
    runtime: Any,
    owner: str,
    repo: str,
    *,
    proxy: str | None,
    timeout: float = 60.0,
    interval: float = 0.0,
) -> tuple[list[str] | None, str]:
    """用 ``git ls-remote --tags --refs`` 枚举全部 tag；返回 ``(tags, detail)``。"""

    hook = getattr(runtime.config, "git_ls_remote_hook", None)
    if hook is not None:
        tags = hook(owner, repo, proxy, timeout)
        if isinstance(tags, tuple):
            return tags[0], str(tags[1])
        return list(tags or []), f"{len(tags or [])} tags"

    pace_request(interval)
    web_base = runtime.config.github_web_base
    url = f"{web_base}/{owner}/{repo}"
    cmd = ["git"]
    if proxy:
        cmd += ["-c", f"http.proxy={proxy}", "-c", "http.version=HTTP/1.1"]
    cmd += ["-c", "credential.helper=", "ls-remote", "--tags", "--refs", url]
    import os as _os

    env = dict(_os.environ)
    env.update(
        {
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ASKPASS": "true",
            "LC_ALL": "C",
        }
    )
    env.setdefault("HOME", "/tmp")
    if proxy:
        env["HTTPS_PROXY"] = proxy
        env["HTTP_PROXY"] = proxy
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    except FileNotFoundError:
        return None, "未找到 git 命令"
    except subprocess.TimeoutExpired:
        return None, "git ls-remote 超时"
    except OSError as exc:
        return None, sanitize_message(f"git ls-remote 失败: {exc}")
    if proc.returncode != 0:
        detail = (proc.stderr or "").strip().splitlines()
        return None, sanitize_message(detail[-1] if detail else f"git ls-remote 退出码 {proc.returncode}")
    tags: list[str] = []
    for line in (proc.stdout or "").splitlines():
        if "refs/tags/" not in line:
            continue
        tag = line.split("refs/tags/", 1)[1].strip()
        if not tag or tag.endswith("^{}"):
            continue
        tags.append(tag)
    return tags, f"{len(tags)} tags"


# ---------------------------------------------------------------------------
# CHANGELOG
# ---------------------------------------------------------------------------


_CHANGELOG_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
_DATE_IN_TEXT_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
_LINK_IN_TEXT_RE = re.compile(r"https?://[^\s)>\]]+")


def parse_changelog_text(
    content: str,
    *,
    web_base: str,
    owner: str,
    repo: str,
    tz_name: str,
    max_body_chars: int,
) -> list[RemoteVersion]:
    """把 CHANGELOG.md 按版本标题拆段。"""

    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    sections: list[tuple[str, str, list[str]]] = []
    current: tuple[str, str, list[str]] | None = None
    for line in lines:
        heading = _CHANGELOG_HEADING_RE.match(line)
        if heading:
            text = heading.group(2).strip()
            version = extract_version(text)
            if version:
                date_match = _DATE_IN_TEXT_RE.search(text)
                date_text = date_match.group(1) if date_match else ""
                current = (version, date_text, [])
                sections.append(current)
                continue
            if current is not None and heading.group(1) in ("#", "##"):
                # 非版本标题（如 "Unreleased"）结束当前段
                if heading.group(1) == "##" or not text:
                    current = None
                    continue
        if current is not None:
            current[2].append(line)

    versions: list[RemoteVersion] = []
    seen: set[str] = set()
    for version, date_text, body_lines in sections:
        key = canon(version)
        if key in seen:
            continue
        seen.add(key)
        body = "\n".join(body_lines).strip()
        source_url = None
        url_match = _LINK_IN_TEXT_RE.search(body)
        if url_match:
            candidate = url_match.group(0).rstrip(".,;")
            if "/releases/tag/" in candidate or candidate.startswith("http"):
                source_url = candidate
        if not source_url:
            source_url = f"{web_base}/{owner}/{repo}/releases/tag/{quote(version)}"
        published_at = None
        if date_text:
            try:
                published_at = date_start_utc(date_text, tz_name)
            except ValueError:
                published_at = None
        if len(body) > max_body_chars:
            body = body[:max_body_chars] + "\n\n…（正文过长已截断，如需全文请打开 release 页面）"
        versions.append(
            RemoteVersion(
                version=version,
                published_at=published_at,
                is_prerelease=is_prerelease_version(version),
                source_url=source_url,
                raw_body=body,
                body_source="changelog",
            )
        )
    return versions


def fetch_changelog_text(
    runtime: Any,
    client: httpx.Client,
    owner: str,
    repo: str,
    *,
    token: str | None,
    raw_base: str,
    api_base: str,
    retries: int,
) -> str:
    names = ("CHANGELOG.md", "CHANGES.md", "HISTORY.md")
    last_error = "未找到 CHANGELOG 文件"
    for name in names:
        raw_url = f"{raw_base}/{owner}/{repo}/HEAD/{name}"
        try:
            response = request_http(client, "GET", raw_url, retries=retries, accept_statuses=(404,))
        except UpstreamError as exc:
            last_error = sanitize_message(exc)
            continue
        if response.status_code == 200 and response.text.strip():
            return response.text
        last_error = f"raw {name} 返回 HTTP {response.status_code}"
        if token:
            api_url = f"{api_base}/repos/{owner}/{repo}/contents/{name}"
            headers = auth_headers(token)
            headers["Accept"] = "application/vnd.github.raw"
            try:
                api_response = request_http(
                    client, "GET", api_url, retries=retries, headers=headers, accept_statuses=(404,)
                )
            except UpstreamError as exc:
                last_error = sanitize_message(exc)
                continue
            if api_response.status_code == 200 and api_response.text.strip():
                return api_response.text
    raise UpstreamError(f"CHANGELOG 抓取失败：{last_error}")


def is_low_value_release_body(body: str) -> bool:
    """判断发布说明是否只有链接/标题等空壳内容，需要改用 commit 信息兜底。"""

    text = strip_html(body or "")
    text = re.sub(r"https?://\S+", " ", text)
    text = _FULL_CHANGELOG_RE.sub(" ", text)
    text = re.sub(r"[#>*_`~\-]+", " ", text)
    text = re.sub(r"[^\w\u4e00-\u9fff]+", "", text)
    return len(text) < 12


def extract_commit_source(
    body: str,
    *,
    owner: str,
    repo: str,
    source_url: str | None = None,
) -> CommitSource | None:
    """从 Full Changelog/compare 链接提取当前仓库的 commit 范围；只允许当前仓库。"""

    for match in _COMMIT_URL_RE.finditer(body or ""):
        url_owner, url_repo, kind, raw_path = match.groups()
        if url_owner.lower() != owner.lower() or url_repo.lower() != repo.lower():
            continue
        path = unquote(raw_path).split("?", 1)[0].split("#", 1)[0].strip()
        path = path.rstrip(".,;:)]}>")
        if kind.lower() == "compare":
            parts = re.split(r"\.{2,3}", path, maxsplit=1)
            if len(parts) == 2 and parts[0] and parts[1]:
                return CommitSource("compare", base=parts[0], head=parts[1])
            continue
        if path:
            return CommitSource("commits", ref=path)
    tag_match = re.search(r"/releases/tag/([^/?#]+)", source_url or "")
    if tag_match:
        return CommitSource("commits", ref=unquote(tag_match.group(1)))
    return None


def _format_commit_context(commits: list[Any]) -> str:
    lines = ["### 提交记录（发布说明缺失时的补充）"]
    total = 0
    count = 0
    for item in commits:
        if not isinstance(item, dict):
            continue
        commit = item.get("commit") if isinstance(item.get("commit"), dict) else {}
        message = str(commit.get("message") or "").strip()
        if not message:
            continue
        sha = str(item.get("sha") or "")[:7]
        date = str((commit.get("author") or {}).get("date") or "").strip()
        first, *rest = message.splitlines()
        body = " ".join(part.strip() for part in rest if part.strip())
        line = f"- {date} `{sha}` {first[:300]}"
        if body:
            line += f" — {body[:500]}"
        if total + len(line) > _COMMIT_CONTEXT_MAX_CHARS:
            break
        lines.append(line)
        total += len(line)
        count += 1
        if count >= _COMMIT_CONTEXT_MAX_COMMITS:
            break
    return "\n".join(lines) if count else ""


def fetch_commit_context(
    runtime: Any,
    values: dict[str, Any],
    repo: Repo,
    release: Any,
    body: str,
    *,
    token: str | None = None,
) -> str | None:
    """根据发布说明里的 commit/compare 链接拉取提交描述，供 LLM 二次整理。"""

    source = extract_commit_source(
        body,
        owner=repo.owner,
        repo=repo.repo,
        source_url=getattr(release, "source_url", None),
    )
    if source is None:
        return None
    proxy = resolve_proxy(values, repo)
    timeout = float(values.get("github_request_timeout_seconds", 20))
    retries = int(values.get("github_request_retries", 2))
    api_base = runtime.config.github_api_base.rstrip("/")
    client = build_http_client(
        runtime, proxy=proxy, timeout=timeout, interval=request_interval(values)
    )
    try:
        if source.kind == "compare":
            url = (
                f"{api_base}/repos/{repo.owner}/{repo.repo}/compare/"
                f"{quote(source.base, safe='')}...{quote(source.head, safe='')}"
            )
            response = request_http(client, "GET", url, retries=retries, headers=auth_headers(token))
            data = response.json()
            commits = data.get("commits") if isinstance(data, dict) else None
        else:
            url = f"{api_base}/repos/{repo.owner}/{repo.repo}/commits"
            response = request_http(
                client,
                "GET",
                url,
                retries=retries,
                headers=auth_headers(token),
                params={"sha": source.ref, "per_page": _COMMIT_CONTEXT_MAX_COMMITS},
            )
            data = response.json()
            commits = data if isinstance(data, list) else None
        return _format_commit_context(commits or []) or None
    except (ValueError, UpstreamError):
        return None
    finally:
        client.close()


def tag_name_from_source(source_url: str | None, version: str) -> str:
    """从 release 页面链接还原真实 tag 名；缺失时退回版本号。"""

    match = _RELEASE_TAG_URL_RE.search(source_url or "")
    if match:
        tag = unquote(match.group(1)).strip()
        if tag:
            return tag
    return version


def _truncate_tag_body(text: str) -> str:
    text = text.strip()
    if len(text) <= _TAG_BODY_MAX_CHARS:
        return text
    keep = _TAG_BODY_MAX_CHARS - len(_TAG_BODY_TRUNCATE_SUFFIX)
    return text[:keep].rstrip() + _TAG_BODY_TRUNCATE_SUFFIX


def _commit_message_from_payload(data: Any) -> str | None:
    if not isinstance(data, dict):
        return None
    commit = data.get("commit")
    if not isinstance(commit, dict):
        return None
    message = str(commit.get("message") or "").strip()
    return message or None


def fetch_tag_commit_message(
    client: httpx.Client,
    owner: str,
    repo: str,
    tag: str,
    *,
    token: str | None,
    api_base: str,
    retries: int,
) -> str | None:
    """抓取 tag 对应 commit message（GitHub 页面在 release 正文为空时展示的文字）。

    优先用 ``/commits/{tag}`` 一次拿到 commit 说明；当 commit 说明为空或过短时，
    再检查是否为 annotated tag，尝试读取 tag 对象自身的 message。
    """

    headers = auth_headers(token)
    tag_ref = quote(tag, safe="")
    message: str | None = None
    response = request_http(
        client,
        "GET",
        f"{api_base}/repos/{owner}/{repo}/commits/{tag_ref}",
        retries=retries,
        headers=headers,
        accept_statuses=(404, 409, 422),
    )
    if response.status_code == 200:
        try:
            message = _commit_message_from_payload(response.json())
        except ValueError:
            message = None
    if message is None or len(message) < 20:
        try:
            ref_response = request_http(
                client,
                "GET",
                f"{api_base}/repos/{owner}/{repo}/git/ref/tags/{tag_ref}",
                retries=retries,
                headers=headers,
                accept_statuses=(404,),
            )
            tag_message: str | None = None
            if ref_response.status_code == 200:
                payload = ref_response.json()
                target = payload.get("object") if isinstance(payload, dict) else None
                if (
                    isinstance(target, dict)
                    and target.get("type") == "tag"
                    and target.get("sha")
                ):
                    tag_response = request_http(
                        client,
                        "GET",
                        f"{api_base}/repos/{owner}/{repo}/git/tags/{target['sha']}",
                        retries=retries,
                        headers=headers,
                        accept_statuses=(404,),
                    )
                    if tag_response.status_code == 200:
                        tag_payload = tag_response.json()
                        if isinstance(tag_payload, dict):
                            tag_message = str(tag_payload.get("message") or "").strip() or None
            if tag_message and (message is None or len(tag_message) > len(message)):
                message = tag_message
        except (ValueError, UpstreamError):
            # annotated tag 读取失败不影响已拿到的 commit 说明
            pass
    if not message:
        return None
    return _truncate_tag_body(message)


def discover_atom(
    runtime: Any,
    client: httpx.Client,
    owner: str,
    repo: str,
    *,
    web_base: str,
    retries: int,
    max_body_chars: int,
) -> list[RemoteVersion]:
    url = f"{web_base}/{owner}/{repo}/releases.atom"
    response = request_http(client, "GET", url, retries=retries)
    return parse_atom_feed(
        response.content, web_base=web_base, owner=owner, repo=repo, max_body_chars=max_body_chars
    )


# ---------------------------------------------------------------------------
# 发现编排
# ---------------------------------------------------------------------------


def _merge_versions(
    releases: list[RemoteVersion],
    tags: list[RemoteVersion],
    *,
    web_base: str,
    owner: str,
    repo: str,
) -> list[RemoteVersion]:
    catalog: dict[str, RemoteVersion] = {}
    for item in releases:
        key = canon(item.version)
        if key not in catalog:
            catalog[key] = item
    for item in tags:
        key = canon(item.version)
        if key not in catalog:
            catalog[key] = item
        else:
            existing = catalog[key]
            if not existing.raw_body and item.raw_body:
                existing.raw_body = item.raw_body
                existing.body_source = item.body_source
            if existing.published_at is None and item.published_at is not None:
                existing.published_at = item.published_at
            if not existing.source_url and item.source_url:
                existing.source_url = item.source_url
            if not existing.assets and item.assets:
                existing.assets = item.assets
    merged = list(catalog.values())
    merged.sort(key=lambda item: (ver_key(item.version), item.published_at or datetime.min))
    return merged


def fetch_repo_about(
    client: httpx.Client,
    owner: str,
    repo: str,
    *,
    token: str | None,
    api_base: str,
    retries: int,
) -> dict[str, Any] | None:
    """抓取 GitHub 仓库 About 面板所需字段；失败不阻断版本发现。"""

    response = request_http(
        client,
        "GET",
        f"{api_base}/repos/{owner}/{repo}",
        retries=retries,
        headers=auth_headers(token),
    )
    try:
        data = response.json()
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    topics = data.get("topics")
    license_data = data.get("license")
    license_name = ""
    if isinstance(license_data, dict):
        license_name = str(license_data.get("spdx_id") or license_data.get("name") or "").strip()
    return {
        "description": str(data.get("description") or "").strip()[:2000],
        "homepage": str(data.get("homepage") or "").strip()[:2048],
        "topics": [str(item).strip()[:64] for item in (topics or []) if str(item).strip()][:20]
        if isinstance(topics, list)
        else [],
        "language": str(data.get("language") or "").strip()[:64],
        "stars": int(data.get("stargazers_count") or 0),
        "forks": int(data.get("forks_count") or 0),
        "license": license_name[:64],
        "archived": bool(data.get("archived")),
        "default_branch": str(data.get("default_branch") or "").strip()[:128],
        "pushed_at": str(data.get("pushed_at") or "").strip()[:64],
    }


def discover_remote_versions(
    db: Any,
    runtime: Any,
    repo: Repo,
    values: dict[str, Any],
    *,
    token: str | None,
    client: httpx.Client | None = None,
    refresh_about: bool = True,
) -> FetchDiscovery:
    """按仓库 source_strategy/channel 执行版本发现（含回退）。"""

    config = runtime.config
    api_base = config.github_api_base
    web_base = config.github_web_base
    raw_base = config.github_raw_base
    retries = int(values.get("github_request_retries", 2))
    timeout = float(values.get("github_request_timeout_seconds", 20))
    max_body_chars = int(values.get("llm_max_input_chars", 80000))
    tz_name = str(values.get("timezone", "Asia/Shanghai"))
    strategy = (repo.source_strategy or "auto").lower()
    channel = (repo.channel or "stable").lower()
    proxy = resolve_proxy(values, repo)
    owns_client = client is None
    if client is None:
        client = build_http_client(
            runtime, proxy=proxy, timeout=timeout, interval=request_interval(values)
        )

    discovery = FetchDiscovery()
    releases: list[RemoteVersion] = []
    tag_versions: list[RemoteVersion] = []
    active_token = token

    def call_api(fn: Any) -> Any:
        """带 token 的 API 调用遇到 401 时，自动以匿名方式重试一次并标记授权失效。"""

        nonlocal active_token
        try:
            return fn(active_token)
        except UpstreamHttpError as exc:
            if exc.status_code != 401 or not active_token:
                raise
            discovery.auth_failed = True
            discovery.errors["oauth_auth"] = sanitize_message(exc)
            discovery.notes["oauth_auth_error"] = sanitize_message(exc)
            active_token = None
            return fn(None)

    if refresh_about:
        try:
            discovery.about = fetch_repo_about(
                client,
                repo.owner,
                repo.repo,
                token=active_token,
                api_base=api_base,
                retries=retries,
            )
        except UpstreamError as exc:
            discovery.notes["about_error"] = sanitize_message(exc)
    else:
        discovery.notes["about_skipped"] = "about_refresh_interval"

    def git_tags() -> tuple[list[RemoteVersion] | None, str]:
        tags, detail = git_ls_remote(
            runtime,
            repo.owner,
            repo.repo,
            proxy=proxy,
            timeout=max(30.0, min(120.0, timeout * 3)),
            interval=request_interval(values),
        )
        if tags is None:
            return None, detail
        parsed: list[RemoteVersion] = []
        seen: set[str] = set()
        for tag in tags:
            version = extract_version(tag)
            if not version:
                continue
            key = canon(version)
            if key in seen:
                continue
            seen.add(key)
            parsed.append(
                RemoteVersion(
                    version=version,
                    published_at=None,
                    is_prerelease=is_prerelease_version(version),
                    source_url=f"{web_base}/{repo.owner}/{repo.repo}/releases/tag/{quote(tag)}",
                    raw_body="",
                    body_source="tags",
                )
            )
        return parsed, detail

    try:
        if strategy == "changelog":
            text = fetch_changelog_text(
                runtime,
                client,
                repo.owner,
                repo.repo,
                token=token,
                raw_base=raw_base,
                api_base=api_base,
                retries=retries,
            )
            releases = parse_changelog_text(
                text,
                web_base=web_base,
                owner=repo.owner,
                repo=repo.repo,
                tz_name=tz_name,
                max_body_chars=max_body_chars,
            )
            discovery.route = "changelog"
            if not releases:
                raise UpstreamError("CHANGELOG 未解析出任何版本")
        elif strategy == "tags":
            if active_token:
                try:
                    tag_versions = call_api(
                        lambda api_token: discover_tags_api(
                            runtime,
                            client,
                            repo.owner,
                            repo.repo,
                            token=api_token,
                            api_base=api_base,
                            web_base=web_base,
                            retries=retries,
                        )
                    )
                    discovery.route = "api"
                except UpstreamError as exc:
                    discovery.errors["tags_api"] = sanitize_message(exc)
                    discovery.notes["tags_api_error"] = sanitize_message(exc)
            if not tag_versions:
                git_result, detail = git_tags()
                if git_result is None:
                    if discovery.route == "api":
                        discovery.notes["tags_git_error"] = detail
                        discovery.partial = True
                    else:
                        raise UpstreamError(f"tag 列表抓取失败：{detail}")
                else:
                    tag_versions = git_result
                    discovery.route = "git"
            releases = tag_versions
        elif strategy == "releases":
            try:
                releases = call_api(
                    lambda api_token: discover_releases_api(
                        runtime,
                        client,
                        repo.owner,
                        repo.repo,
                        token=api_token,
                        api_base=api_base,
                        web_base=web_base,
                        retries=retries,
                    )
                )
                discovery.route = "api"
            except UpstreamError as exc:
                discovery.errors["releases_api"] = sanitize_message(exc)
                discovery.notes["releases_api_error"] = sanitize_message(exc)
                releases = discover_atom(
                    runtime,
                    client,
                    repo.owner,
                    repo.repo,
                    web_base=web_base,
                    retries=retries,
                    max_body_chars=max_body_chars,
                )
                discovery.route = "atom"
        else:  # auto
            api_ok = False
            try:
                releases = call_api(
                    lambda api_token: discover_releases_api(
                        runtime,
                        client,
                        repo.owner,
                        repo.repo,
                        token=api_token,
                        api_base=api_base,
                        web_base=web_base,
                        retries=retries,
                    )
                )
                api_ok = True
            except UpstreamError as exc:
                discovery.errors["releases_api"] = sanitize_message(exc)
                discovery.notes["releases_api_error"] = sanitize_message(exc)
            if api_ok:
                tags_via = None
                if active_token:
                    try:
                        tag_versions = call_api(
                            lambda api_token: discover_tags_api(
                                runtime,
                                client,
                                repo.owner,
                                repo.repo,
                                token=api_token,
                                api_base=api_base,
                                web_base=web_base,
                                retries=retries,
                            )
                        )
                        tags_via = "api"
                    except UpstreamError as exc:
                        discovery.errors["tags_api"] = sanitize_message(exc)
                        discovery.notes["tags_api_error"] = sanitize_message(exc)
                if tags_via is None:
                    git_result, detail = git_tags()
                    if git_result is None:
                        discovery.errors["tags_git"] = detail
                        discovery.notes["tags_git_error"] = detail
                        discovery.partial = True
                        tags_via = "git"
                    else:
                        tag_versions = git_result
                        tags_via = "git"
                discovery.route = f"api+{tags_via}"
            else:
                atom_ok = False
                try:
                    releases = discover_atom(
                        runtime,
                        client,
                        repo.owner,
                        repo.repo,
                        web_base=web_base,
                        retries=retries,
                        max_body_chars=max_body_chars,
                    )
                    atom_ok = True
                except UpstreamError as exc:
                    discovery.errors["atom"] = sanitize_message(exc)
                    discovery.notes["atom_error"] = sanitize_message(exc)
                git_result, detail = git_tags()
                if git_result is None:
                    discovery.errors["tags_git"] = detail
                    discovery.notes["tags_git_error"] = detail
                else:
                    tag_versions = git_result
                discovery.route = "atom+git"
                if not atom_ok or git_result is None:
                    discovery.partial = True
                if not atom_ok and git_result is None:
                    summary = github_error_summary(discovery)
                    raise UpstreamError(
                        "releases API、Atom 与 tag 列表均抓取失败"
                        + (f"（{summary}）" if summary else "")
                    )
    finally:
        if owns_client:
            client.close()

    merged = _merge_versions(releases, tag_versions, web_base=web_base, owner=repo.owner, repo=repo.repo)
    discovery.fetched_count = len(merged)
    # channel 过滤
    if channel == "stable":
        pool = [item for item in merged if not (item.is_prerelease or is_prerelease_version(item.version))]
        if not pool and merged:
            discovery.notes["no_stable"] = True
            discovery.notes["no_stable_message"] = "该仓库没有正式版（全部为预发布），如需跟踪请把渠道改为 any"
    else:
        pool = merged
    discovery.versions = pool
    return discovery


def github_error_summary(discovery: FetchDiscovery) -> str | None:
    if not discovery.errors:
        return None
    parts = [f"{key}: {value}" for key, value in discovery.errors.items()]
    return sanitize_message("；".join(parts), limit=500)
