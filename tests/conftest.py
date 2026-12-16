"""Tests must not write to the user's activity database or call configured providers."""

import os
import tempfile
from pathlib import Path

import pytest

_store = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = "sqlite:///" + (Path(_store.name) / "history.db").as_posix()
os.environ["ENVIRONMENT"] = "development"
os.environ["ENCRYPTION_KEY"] = "A" * 42 + "A="
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["GITHUB_TOKEN"] = ""


@pytest.fixture(autouse=True)
def isolated_store():
    from app.db import Credential, SessionLocal, clear_history, engine, init_db
    from app.repository import _cache

    _cache.clear()
    init_db()
    clear_history()
    with SessionLocal() as session:
        session.query(Credential).delete()
        session.commit()
    yield
    engine.dispose()
    _cache.clear()
