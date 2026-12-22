"""LLM 发布包挑选输出 schema 与资产回填。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .audit import extract_json_object

PLATFORMS = ("windows", "linux", "macos", "other")
ARCHES = ("x64", "x86", "arm64", "universal", "unknown")
KINDS = ("installer", "portable", "archive", "package", "other")


class PackageSelection(BaseModel):
    model_config = ConfigDict(extra="ignore")

    asset_id: int
    label: str = Field(min_length=1, max_length=120)
    platform: Literal["windows", "linux", "macos", "other"]
    arch: Literal["x64", "x86", "arm64", "universal", "unknown"]
    kind: Literal["installer", "portable", "archive", "package", "other"]


class PackagesResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    packages: list[PackageSelection] = Field(default_factory=list, max_length=30)


def parse_packages_result(
    content: str,
    assets: list[dict[str, Any]],
    targets: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """解析模型输出，并用程序保存的原始资产回填名称/URL/大小。"""

    data = extract_json_object(content)
    if isinstance(data.get("packages"), list):
        normalized = []
        for item in data["packages"]:
            if not isinstance(item, dict):
                continue
            cleaned = dict(item)
            for key in ("platform", "arch", "kind"):
                if isinstance(cleaned.get(key), str):
                    cleaned[key] = cleaned[key].strip().lower()
            if isinstance(cleaned.get("label"), str):
                cleaned["label"] = cleaned["label"].strip()
            normalized.append(cleaned)
        data["packages"] = normalized
    try:
        result = PackagesResult.model_validate(data)
    except ValidationError as exc:
        errors = []
        for error in exc.errors()[:5]:
            loc = ".".join(str(part) for part in error.get("loc", ()))
            errors.append(f"{loc or 'root'}: {error.get('msg')}")
        raise ValueError("安装包 JSON 不符合 schema：" + "; ".join(errors)) from None

    by_id = {
        int(asset.get("id") or 0): asset
        for asset in assets
        if isinstance(asset, dict) and int(asset.get("id") or 0) > 0
    }
    target_map: dict[tuple[str, str], dict[str, Any]] = {}
    if targets:
        for target in targets:
            if not isinstance(target, dict):
                continue
            platform = str(target.get("platform") or "").strip().lower()
            arch = str(target.get("arch") or "").strip().lower()
            if platform and arch:
                target_map.setdefault((platform, arch), target)
    selected: list[dict[str, Any]] = []
    seen: set[int] = set()
    unknown = 0
    for item in result.packages:
        if item.asset_id in seen:
            continue
        asset = by_id.get(item.asset_id)
        if asset is None:
            unknown += 1
            continue
        url = str(asset.get("url") or "").strip()
        if not url.startswith(("https://", "http://")):
            unknown += 1
            continue
        if target_map and (item.platform, item.arch) not in target_map:
            continue
        target = target_map.get((item.platform, item.arch)) if target_map else None
        target_label = str((target or {}).get("label") or "").strip()
        label = item.label.strip() or str(asset.get("name") or "")
        if target_label and target_label not in label:
            kind_label = {
                "installer": "安装包",
                "portable": "便携包",
                "archive": "压缩包",
                "package": "软件包",
                "other": "包",
            }.get(item.kind, "包")
            label = f"{target_label} {kind_label}"
        seen.add(item.asset_id)
        selected.append(
            {
                "asset_id": item.asset_id,
                "name": str(asset.get("name") or ""),
                "url": url,
                "size": int(asset.get("size") or 0),
                "label": label,
                "platform": item.platform,
                "arch": item.arch,
                "kind": item.kind,
            }
        )
        if len(selected) >= 20:
            break
    if unknown and not selected:
        raise ValueError("安装包 JSON 引用了不存在的 asset_id")
    return selected
