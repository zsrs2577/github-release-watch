"""应用版本号读取（唯一硬编码来源为 backend/pyproject.toml）。"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version as _dist_version
from pathlib import Path
import tomllib

_PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def get_version() -> str:
    """返回已安装包的版本号；未安装（源码直跑）时读取同目录 pyproject 的版本。"""

    try:
        return _dist_version("github-release-watch")
    except PackageNotFoundError:  # pragma: no cover - 仅在未安装时触发
        try:
            data = tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))
            return str(data["project"]["version"])
        except (OSError, KeyError, tomllib.TOMLDecodeError):
            return "0.0.0"
