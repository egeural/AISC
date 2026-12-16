from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.database import engine
from app.main import app

client = TestClient(app, base_url="http://127.0.0.1")


def test_outage_does_not_break_liveness_or_leak_details():
    error = OperationalError("secret", {}, Exception("sensitive"))
    with patch("app.api.health.check_database", side_effect=error) as probe:
        assert client.get("/health").json() == {"status": "ok", "version": app.version}
        probe.assert_not_called()
        response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"database": "unavailable"}


def test_postgres_readiness_and_migration():
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"database": "connected"}
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0001"
        assert conn.scalar(text("SHOW is_superuser")) == "off"


def test_docs_and_host_restriction():
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths) == {"/health", "/ready"}
    assert client.get("/health", headers={"host": "outside.test"}).status_code == 400
