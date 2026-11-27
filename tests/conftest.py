from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TEST_ROOT = Path(tempfile.mkdtemp(prefix="toolnet-tests-"))
os.environ["TOOLNET_ADMIN_PASSWORD"] = "test-admin-password-123"
os.environ["TOOLNET_SESSION_SECRET"] = "test-session-secret-0123456789abcdef0123456789abcdef"
os.environ["TOOLNET_DATA_DIR"] = str(_TEST_ROOT / "data")
os.environ["TOOLNET_LOG_DIR"] = str(_TEST_ROOT / "logs")
os.environ["TOOLNET_COOKIE_SECURE"] = "false"
os.environ["TOOLNET_TRUST_PROXY"] = "true"
os.environ["TOOLNET_ALLOW_CUSTOM_DOMAINS"] = "true"
os.environ["TOOLNET_SOURCE_HOSTS"] = "x.com,twitter.com,youtube.com,youtu.be,douyin.com"
os.environ["TOOLNET_MAX_DESTINATIONS"] = "2"

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.redaction import Redactor
from app.main import create_app
from tests.fakes import (
    FakeEngine,
    FakeMonitor,
    FakeRepository,
    FakeResolver,
    make_destination_adapters,
)


@pytest.fixture
def settings() -> Settings:
    return Settings.from_env()


@pytest.fixture
def fake_resolver() -> FakeResolver:
    return FakeResolver()


@pytest.fixture
def fake_engine() -> FakeEngine:
    return FakeEngine(hold=True)


@pytest.fixture
def fake_repository() -> FakeRepository:
    return FakeRepository()


@pytest.fixture
def fake_monitor() -> FakeMonitor:
    return FakeMonitor()


@pytest.fixture
def fake_destination_adapters():
    return make_destination_adapters()


@pytest.fixture
def app(
    settings: Settings,
    fake_resolver: FakeResolver,
    fake_engine: FakeEngine,
    fake_repository: FakeRepository,
    fake_monitor: FakeMonitor,
    fake_destination_adapters,
):
    return create_app(
        settings,
        resolver=fake_resolver,
        engine=fake_engine,
        repository=fake_repository,
        monitor=fake_monitor,
        redactor=Redactor(),
        destination_adapters=fake_destination_adapters,
    )


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth_client(client: TestClient):
    response = client.post(
        "/api/login",
        json={"password": os.environ["TOOLNET_ADMIN_PASSWORD"]},
        headers={"Origin": "http://testserver"},
    )
    assert response.status_code == 200, response.text
    return client
