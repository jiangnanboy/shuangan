"""Pytest fixtures for the console backend.

Sets a throwaway SQLite database via environment before the app is first
imported so ``Settings``/engine bind to the test database.
"""

from __future__ import annotations

import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="shuang_console_test_")
os.environ["SHUANG_CONSOLE_DB_URL"] = f"sqlite:///{_tmp.replace(os.sep, '/')}/test.db"
os.environ["SHUANG_CONSOLE_ENV"] = "test"
os.environ["SHUANG_CONSOLE_ALLOW_SIGNUP"] = "true"
os.environ["SHUANG_CONSOLE_PLATFORM_ADMIN_EMAILS"] = "platform@admin.test"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client() -> TestClient:
    from app.db import init_db
    from app.main import app

    init_db()
    with TestClient(app) as c:
        yield c
