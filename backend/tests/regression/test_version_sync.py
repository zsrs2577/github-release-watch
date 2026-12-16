#!/usr/bin/env python3
"""版本管理一致性回归：VERSION.md / 后端 pyproject.toml / 后端 uv.lock / 前端 package.json。

对应根目录 VERSION.md「涉及版本号的文件清单」的硬约束：
  1. 四处版本号必须同源同步（backend/pyproject.toml 为唯一硬编码来源）；
  2. 变更记录条目号唯一，头部版本等于最大条目；
  3. 全文件只有一个「当前开发线」标题，且与头部版本所在线一致；
  4. 每条 `x.y.z` 变更记录必须挂在其 `x.y.x` 开发线标题下（归档段按主版本号归属）。

纯标准库，无第三方依赖，直接运行：

    backend/.venv/bin/python backend/tests/regression/test_version_sync.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
VERSION_MD = ROOT / "VERSION.md"
PYPROJECT = ROOT / "backend" / "pyproject.toml"
UV_LOCK = ROOT / "backend" / "uv.lock"
FRONTEND_PACKAGE = ROOT / "frontend" / "package.json"
PROJECT_NAME = "github-release-watch"


def _version_tuple(version: str) -> tuple[int, int, int]:
    major, minor, patch = (int(part) for part in version.split("."))
    return major, minor, patch


def check_version_sync() -> str:
    """校验四处版本号与变更记录结构，返回头部版本号。"""

    version_md = VERSION_MD.read_text(encoding="utf-8")
    pyproject = PYPROJECT.read_text(encoding="utf-8")
    uv_lock = UV_LOCK.read_text(encoding="utf-8")

    head = re.search(r"当前版本：\*\*(\d+\.\d+\.\d+)\*\*", version_md)
    assert head, "VERSION.md 缺少头部「当前版本：**x.y.z**」"
    head_version = head.group(1)

    entries = re.findall(r"^- \*\*(\d+\.\d+\.\d+)\*\*（", version_md, re.M)
    assert entries, "VERSION.md 未解析到任何 x.y.z 变更条目"

    duplicates = sorted({v for v in entries if entries.count(v) > 1})
    assert not duplicates, f"变更条目版本号重复: {duplicates}"

    max_version = max(entries, key=_version_tuple)
    assert max_version == head_version, (
        f"头部版本 {head_version} 与最大变更条目 {max_version} 不一致"
    )

    assert f'version = "{head_version}"' in pyproject, "backend/pyproject.toml 版本未同步"
    lock_pattern = (
        re.escape(f'name = "{PROJECT_NAME}"')
        + r'\s*\nversion = "'
        + re.escape(head_version)
        + '"'
    )
    assert re.search(lock_pattern, uv_lock), "backend/uv.lock 版本未同步"

    frontend_package = FRONTEND_PACKAGE.read_text(encoding="utf-8")
    assert f'"version": "{head_version}"' in frontend_package, (
        "frontend/package.json 版本未同步"
    )

    current_sections = re.findall(r"^### (\d+)\.(\d+)\.x（当前开发线）$", version_md, re.M)
    assert len(current_sections) == 1, (
        f"VERSION.md 必须且只能有一个「当前开发线」标题，实得 {len(current_sections)} 个"
    )
    head_line = ".".join(head_version.split(".")[:2])
    assert ".".join(current_sections[0]) == head_line, (
        f"「当前开发线」标题 {'.'.join(current_sections[0])}.x 与头部版本 {head_version} 不一致"
    )

    # 逐行扫描：`### x.y.x` / `### x.y.x（当前开发线）` / `### x.x 系列（归档）` 分段，
    # 条目必须落在与其版本号同号的段内（v3.4.1 曾把条目挂错标题，故钉住）。
    section: tuple[int, int, str] | None = None
    for line in version_md.splitlines():
        if line.startswith("### "):
            match_line = re.match(r"^### (\d+)\.(\d+)\.x（当前开发线）$", line)
            match_plain = re.match(r"^### (\d+)\.(\d+)\.x$", line)
            match_archive = re.match(r"^### (\d+)\.x 系列（归档）$", line)
            if match_line:
                section = (int(match_line.group(1)), int(match_line.group(2)), "line")
            elif match_plain:
                section = (int(match_plain.group(1)), int(match_plain.group(2)), "line")
            elif match_archive:
                section = (int(match_archive.group(1)), 0, "archive")
            else:
                section = None
            continue

        entry = re.match(r"^- \*\*(\d+)\.(\d+)\.(\d+)\*\*（", line)
        if not entry or not section:
            continue
        major, minor = int(entry.group(1)), int(entry.group(2))
        if section[2] == "line":
            assert (major, minor) == (section[0], section[1]), (
                f"条目 {entry.group(0)[3:]} 挂在了 {section[0]}.{section[1]}.x 标题下"
            )
        else:
            assert major == section[0], (
                f"归档条目 {entry.group(0)[3:]} 挂在了 {section[0]}.x 系列标题下"
            )

    return head_version


def main() -> int:
    head_version = check_version_sync()
    print(f"test_version_sync PASSED (v{head_version})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
