import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.database import engine
from app.main import app


@pytest.fixture
async def client():
    with engine.connect() as connection, connection.begin() as transaction:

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
            transaction.rollback()
