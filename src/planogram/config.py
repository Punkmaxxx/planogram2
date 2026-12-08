"""Settings for Planogram 2.0. Env prefix PLANOGRAM_, .env supported."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="PLANOGRAM_")

    db_path: Path = Path("planogram.db")
    data_dir: Path = Path("data")

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.db_path}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
