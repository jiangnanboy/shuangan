"""ShuangAn Console API entry point.

Boots the FastAPI app, creates tables, wires CORS and exposes health plus the
``/api/v1`` routes (IAM in P1; Agent gateway, dashboards in later milestones).
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.core.config import validate_prod_settings
from app.db import init_db

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.env == "prod":
        validate_prod_settings(settings)
    init_db()
    scheduler = None
    if settings.env != "test" and settings.workflow_scheduler_enabled:
        from app.services.scheduler import get_scheduler

        scheduler = get_scheduler(settings.workflow_scheduler_tick_seconds)
        scheduler.start()
    try:
        yield
    finally:
        if scheduler is not None:
            await scheduler.stop()


def _framework_version() -> str:
    try:
        from importlib.metadata import PackageNotFoundError, version

        return version("shuangan-ai")
    except PackageNotFoundError:
        return "not-installed"


app = FastAPI(
    title=settings.app_name,
    version="0.4.0",
    description="Multi-tenant web console and Agent gateway for ShuangAn.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/healthz", tags=["system"])
def healthz() -> dict[str, Any]:
    """Liveness probe."""
    return {"status": "ok", "app": settings.app_name, "env": settings.env}


@app.get("/api/v1/ping", tags=["system"])
def ping() -> dict[str, Any]:
    """Readiness marker incl. the underlying framework version."""
    return {"status": "ok", "shuangan_version": _framework_version()}

