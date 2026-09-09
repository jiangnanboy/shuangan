"""Production-settings guard (P6): weak dev values must fail fast when env=prod."""

from __future__ import annotations

import pytest

from app.core.config import Settings, validate_prod_settings


def test_prod_rejects_dev_defaults() -> None:
    settings = Settings(
        env="prod",
        database_url="sqlite:///./x.db",
        jwt_secret="dev-only-change-me-please-use-a-long-random-secret",
        encryption_key="",
    )
    with pytest.raises(RuntimeError) as exc:
        validate_prod_settings(settings)
    message = str(exc.value)
    assert "JWT_SECRET" in message
    assert "ENCRYPTION_KEY" in message
    assert "PostgreSQL" in message


def test_prod_passes_with_production_values() -> None:
    settings = Settings(
        env="prod",
        database_url="postgresql+psycopg://user:pass@db:5432/shuang",
        jwt_secret="x" * 40,
        encryption_key="y" * 44,
    )
    validate_prod_settings(settings)  # must not raise
