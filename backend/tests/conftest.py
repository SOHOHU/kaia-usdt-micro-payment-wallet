from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import Settings
from backend.app.main import create_app


@pytest.fixture()
def client(tmp_path: Path):
    db_path = tmp_path / "wallet_test.db"
    app = create_app(Settings(database_url=f"sqlite:///{db_path}"))
    with TestClient(app) as test_client:
        yield test_client

