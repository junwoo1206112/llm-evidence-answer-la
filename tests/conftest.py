from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
REVIEW_TOKEN = "test-review-token"


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        db_path=tmp_path / "test.db",
        fixtures_dir=ROOT / "fixtures",
        artifacts_dir=tmp_path / "artifacts",
        review_token=REVIEW_TOKEN,
    )


@pytest.fixture()
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture()
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def seeded_client(client: TestClient) -> TestClient:
    client.app.state.service.seed_fixtures()
    return client
