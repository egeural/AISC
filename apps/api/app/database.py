from sqlalchemy import URL, create_engine, text

from app.config import Settings

settings = Settings()
engine = create_engine(
    URL.create(
        "postgresql+psycopg",
        username="aisc",
        password=settings.db_password.get_secret_value(),
        host="127.0.0.1",
        port=settings.db_port,
        database="aisc",
    ),
    hide_parameters=True,
    pool_pre_ping=True,
    pool_timeout=3,
    connect_args={"connect_timeout": 2, "options": "-c statement_timeout=3000"},
)


def check_database() -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1")).scalar_one()
