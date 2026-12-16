from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[3] / ".env",
        env_prefix="AISC_",
        extra="ignore",
    )
    db_password: SecretStr = Field(min_length=1)
    db_port: int = Field(default=5432, ge=1, le=65535)
