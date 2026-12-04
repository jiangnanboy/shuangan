"""API v1 router aggregator."""

from __future__ import annotations

from fastapi import APIRouter

from app.api import admin, auth, chat, connectors, llm, monitor, ops, orgs, workflows

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(orgs.router)
api_router.include_router(chat.router)
api_router.include_router(connectors.router)
api_router.include_router(llm.router)
api_router.include_router(ops.router)
api_router.include_router(monitor.router)
api_router.include_router(admin.router)
api_router.include_router(workflows.router)
