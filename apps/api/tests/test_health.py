from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.database import engine
from app.main import app


@pytest.fixture
async def client():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://127.0.0.1"
    ) as session:
        yield session


@pytest.mark.anyio
async def test_outage_does_not_break_liveness_or_leak_details(client):
    error = OperationalError("secret", {}, Exception("sensitive"))
    with patch("app.api.health.check_database", side_effect=error) as probe:
        health = await client.get("/health")
        assert health.json() == {"status": "ok", "version": app.version}
        probe.assert_not_called()
        response = await client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"database": "unavailable"}


def test_postgres_migration_and_role():
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0007"
        assert conn.scalar(text("SHOW is_superuser")) == "off"


@pytest.mark.anyio
async def test_readiness(client):
    response = await client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"database": "connected"}


@pytest.mark.anyio
async def test_docs_and_host_restriction(client):
    assert (await client.get("/docs")).status_code == 200
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert {"/health", "/ready", "/api/v1/employees"} <= set(paths)
    response = await client.get("/health", headers={"host": "outside.test"})
    assert response.status_code == 400
