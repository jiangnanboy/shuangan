"""Application settings — read from environment with sensible dev defaults.

Production uses PostgreSQL via ``SHUANG_CONSOLE_DB_URL``; local development
falls back to a SQLite file (no external service required).
"""

from __future__ import annotations

import os
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SHUANG_CONSOLE_", env_file=".env", extra="ignore")

    # --- runtime -----------------------------------------------------
    app_name: str = "ShuangAn Console"
    env: str = "dev"  # dev | test | prod
    debug: bool = True

    # --- database ----------------------------------------------------
    database_url: str = "sqlite:///./shuang_console_dev.db"
    auto_create_tables: bool = True

    @model_validator(mode="after")
    def _honour_legacy_db_url_name(self) -> "Settings":
        # pydantic-settings maps env vars from the *field name*, so the
        # canonical variable is SHUANG_CONSOLE_DATABASE_URL. The deployment
        # docs/compose have always used SHUANG_CONSOLE_DB_URL — honour that as
        # a fallback unless the canonical variable is explicitly set.
        legacy = os.environ.get("SHUANG_CONSOLE_DB_URL")
        if legacy and "database_url" not in self.model_fields_set:
            self.database_url = legacy
        return self

    # --- auth (dev default secret — override in production) ----------
    jwt_secret: str = "dev-only-change-me-please-use-a-long-random-secret"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    refresh_token_minutes: int = 60 * 24 * 7
    invite_token_hours: int = 24 * 7  # membership invites expire after 7 days
    password_reset_token_hours: int = 2  # "forgot password" links expire after 2h
    allow_signup: bool = True         # open registration (disable for managed tenants)

    # --- agent gateway (P2) -------------------------------------------
    # Default LLM used to assemble per-org agents, e.g. "ollama:llama3:8b",
    # "deepseek:deepseek-chat" (add the provider's key env var, e.g.
    # DEEPSEEK_API_KEY) or "qwen:qwen-plus". Tenants can override this global
    # default per-org in the console's「模型」page (local Ollama, DeepSeek,
    # or any OpenAI-compatible endpoint with a per-tenant key). Leave empty
    # for the console to answer with a "not configured" notice instead of a
    # fake model reply.
    default_llm: str = ""
    chat_turn_timeout_seconds: float = 300.0  # max wall time for one agent turn
    chat_llm_notice_message: str = (
        "当前组织尚未接入可用的 LLM，暂不能进行智能问答。请组织管理员在"
        "「模型」页配置模型（本地 Ollama / DeepSeek / OpenAI 兼容接口）；"
        "开发环境也可设置环境变量 SHUANG_CONSOLE_DEFAULT_LLM，如 "
        "ollama:llama3:8b 或 deepseek:deepseek-chat。数据源连接器可在"
        "控制台「连接器」页配置。"
    )
    chat_llm_error_message: str = (
        "本次回复失败：LLM 后端不可用或调用出错，请稍后重试（若尚未配置 LLM，"
        "请在「模型」页配置或设置 SHUANG_CONSOLE_DEFAULT_LLM）。"
    )

    # --- connectors / secrets (P3) -------------------------------------
    # Fernet key (32-byte urlsafe base64) used to encrypt connector secrets at
    # rest. When empty, a development-only key is derived deterministically
    # from the JWT secret so dev databases stay readable between restarts.
    # Production MUST set SHUANG_CONSOLE_ENCRYPTION_KEY to a stable value.
    encryption_key: str = ""
    connector_test_timeout_seconds: float = 20.0  # max wall time for a test connection
    agent_start_timeout_seconds: float = 30.0  # max wall time to boot one org agent

    # --- ops dashboard (P4) --------------------------------------------
    ops_cache_seconds: float = 30.0  # TTL for connector reads served to the dashboard

    # --- monitoring (P5) -----------------------------------------------
    # Comma-separated emails that may access the platform-level monitoring
    # endpoints (/admin/system, /admin/tenants). Org owners/admins always see
    # their own org's /monitor/* pages.
    platform_admin_emails: str = ""
    monitor_default_days: int = 30  # window for usage / cost series

    # --- cors ---------------------------------------------------------
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # --- workflow scheduler (P9) ----------------------------------------
    # Background loop that auto-runs workflows with schedule/condition/alarm
    # triggers. Disabled automatically in the test env; tick is the polling
    # interval in seconds.
    workflow_scheduler_enabled: bool = True
    workflow_scheduler_tick_seconds: float = 30.0

    # --- password reset e-mail (optional) --------------------------------
    # When smtp_host is left blank the console skips outgoing mail: the "forgot
    # password" request answers generically and org admins generate reset links
    # from the members page instead (copy & hand over).
    public_base_url: str = "http://localhost:5173"  # origin used in reset links
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_use_tls: bool = True

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_from_email)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


def validate_prod_settings(settings: Settings) -> None:
    """Fail fast when env=prod yet weak/dev values are in use."""
    problems: list[str] = []
    if settings.jwt_secret.startswith("dev-only"):
        problems.append("SHUANG_CONSOLE_JWT_SECRET must not be the dev default in production")
    if not settings.encryption_key:
        problems.append("SHUANG_CONSOLE_ENCRYPTION_KEY is required in production")
    if settings.database_url.startswith("sqlite"):
        problems.append("SHUANG_CONSOLE_DB_URL must be PostgreSQL in production")
    if problems:
        raise RuntimeError("; ".join(problems))
