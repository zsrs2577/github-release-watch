"""请求体模型（Pydantic v2）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    password: str = Field(min_length=1, max_length=4096)
    totp: str = Field(min_length=1, max_length=32)


class ElevateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    totp: str = Field(min_length=1, max_length=32)


class RepoCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    url: str = Field(min_length=1, max_length=512)
    name: str | None = Field(default=None, max_length=200)
    channel: Literal["stable", "any"] | None = None
    source_strategy: Literal["auto", "releases", "tags", "changelog"] | None = None
    interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    baseline_entries: int | None = Field(default=None, ge=0, le=100)
    proxy_mode: Literal["inherit", "proxy", "direct"] | None = None
    enabled: bool | None = None
    group_id: int | None = Field(default=None, ge=1)
    icon_data: str | None = Field(default=None, max_length=1_000_000)
    icon_source_type: Literal["upload", "url", "website", "library"] | None = None
    icon_source_url: str | None = Field(default=None, max_length=2048)
    homepage_url: str | None = Field(default=None, max_length=512)


class RepoUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    url: str | None = None
    name: str | None = Field(default=None, max_length=200)
    channel: Literal["stable", "any"] | None = None
    source_strategy: Literal["auto", "releases", "tags", "changelog"] | None = None
    interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    baseline_entries: int | None = Field(default=None, ge=0, le=100)
    proxy_mode: Literal["inherit", "proxy", "direct"] | None = None
    enabled: bool | None = None
    group_id: int | None = Field(default=None, ge=1)
    icon_data: str | None = Field(default=None, max_length=1_000_000)
    icon_source_type: Literal["upload", "url", "website", "library"] | None = None
    icon_source_url: str | None = Field(default=None, max_length=2048)
    homepage_url: str | None = Field(default=None, max_length=512)
    clear_icon: bool = False


class RepoGroupCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=50)


class RepoGroupOrderRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    group_ids: list[int] = Field(min_length=1, max_length=500)


class RepoMoveRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    direction: Literal["up", "down"]
    # 一次移动的位数；缺省 1 表示单步。超界时移动到列表首/尾。
    steps: int = Field(default=1, ge=1, le=500)


class IconResolveRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    method: Literal["url", "website", "library"]
    url: str = Field(min_length=1, max_length=2048)


class VersionPatchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    final_md: str | None = None
    draft_md: str | None = None


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    final_md: str | None = None


class RejectRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    note: str | None = Field(default=None, max_length=4000)


class BulkReviewRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    version_ids: list[int] = Field(min_length=1, max_length=500)
    action: Literal["approve", "reject", "reaudit", "refetch"]
    note: str | None = Field(default=None, max_length=4000)


class LlmTestRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    base_url: str | None = None
    api_key: str | None = None
    model: str | None = None
    temperature: float | None = None
    timeout_seconds: int | None = None
    max_output_tokens: int | None = None
    proxy: str | None = None


class GithubTestRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    proxy: str | None = None
    timeout_seconds: int | None = Field(default=None, ge=5, le=120)
