import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.database import engine
from app.main import app


@pytest.fixture
def connection():
    with engine.connect() as conn, conn.begin() as transaction:
        try:
            yield conn
        finally:
            transaction.rollback()


@pytest.fixture
async def client(connection):
    def isolated():
        with Session(connection, join_transaction_mode="create_savepoint") as db:
            yield db

    app.dependency_overrides[get_session] = isolated
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as api:
            response = await api.get("/api/v1/employees")
            api.headers.update(
                {
                    "Origin": "http://127.0.0.1:5173",
                    "X-AISC-CSRF": response.headers["X-AISC-CSRF"],
                }
            )
            yield api
    finally:
        del app.dependency_overrides[get_session]


@pytest.fixture
async def assignment(client):
    employee = await client.post(
        "/api/v1/employees",
        json={"name": "Alex", "role": "Frontend", "instructions": "Build UI."},
    )
    employee_id = employee.json()["id"]
    project = await client.post(
        "/api/v1/projects",
        json={
            "name": "Sandbox",
            "objective": "Running log",
            "employee_ids": [employee_id],
        },
    )
    return {
        "project_id": project.json()["id"],
        "employee_id": employee_id,
        "title": " Workout summary ",
        "description": "Display the latest run.",
        "acceptance_criteria": [" Show distance ", "Show time"],
    }
