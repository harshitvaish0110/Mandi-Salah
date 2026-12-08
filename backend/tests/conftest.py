import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def no_real_postgres(monkeypatch):
    """Settings read backend/.env, so without this a test run wrote question counts (dated the tests' 2 Dec) into the
    real Neon database. A test that needs the lasting database sets DATABASE_URL itself and fakes the connection."""
    from app.config import settings
    monkeypatch.setattr(settings, "database_url", "")
