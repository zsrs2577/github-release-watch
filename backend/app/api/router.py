"""汇总所有 API 路由。"""

from __future__ import annotations

from fastapi import APIRouter

from . import (
    audit,
    audit_jobs,
    auth,
    github,
    icons,
    jobs,
    repo_groups,
    reports,
    repos,
    reviews,
    runs,
    search,
    settings,
    status,
    versions,
)


def build_api_router() -> APIRouter:
    router = APIRouter()
    router.include_router(auth.public_router)
    router.include_router(auth.protected_router)
    router.include_router(settings.router)
    router.include_router(github.public_router)
    router.include_router(github.protected_router)
    router.include_router(repos.router)
    router.include_router(icons.router)
    router.include_router(repo_groups.router)
    router.include_router(versions.router)
    router.include_router(reviews.router)
    router.include_router(reports.router)
    router.include_router(search.router)
    router.include_router(runs.router)
    router.include_router(jobs.router)
    router.include_router(audit_jobs.router)
    router.include_router(status.router)
    router.include_router(audit.router)
    return router
