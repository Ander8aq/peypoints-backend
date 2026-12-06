from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_TEST_WEBHOOK_SECRET = "whsec_dGVzdF9zZWNyZXRfa2V5X2Zvcl9wZXlwb2ludHNfMjAyNg=="


class Settings(BaseSettings):
    """Configuración centralizada de la aplicación vía variables de entorno."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "PeyPoints Backend"
    app_env: str = "development"
    log_level: str = "INFO"
    host: str = "0.0.0.0"
    port: int = 8000

    database_url: str = "sqlite:///./peypoints.db"
    cors_origins: str = "*"

    # Pey API Configuration
    pey_mode: Literal["mock", "test", "live"] = "mock"
    pey_base_url: str = "https://api.pey.mx"
    pey_api_key_test: str = ""
    pey_api_key_live: str = ""
    pey_bank_account_id: str = ""
    pey_webhook_secret: str = DEFAULT_TEST_WEBHOOK_SECRET
    pey_webhook_tolerance_seconds: int = 300
    pey_default_expiration_seconds: int = 360

    default_negocio_id: int = 1
    allow_dev_simulation: bool = True

    @field_validator("pey_webhook_secret", mode="before")
    @classmethod
    def _fallback_empty_webhook_secret(cls, v: object) -> object:
        """Usa el secreto de prueba válido si la plataforma de despliegue envía cadena vacía."""
        if isinstance(v, str) and not v.strip():
            return DEFAULT_TEST_WEBHOOK_SECRET
        return v

    @property
    def active_pey_api_key(self) -> str:
        """Retorna la API Key correspondiente al modo Pey activo."""
        if self.pey_mode == "live":
            return self.pey_api_key_live
        return self.pey_api_key_test

    @property
    def cors_origins_list(self) -> list[str]:
        """Convierte CORS_ORIGINS separado por comas en una lista limpia."""
        raw = self.cors_origins.strip()
        if not raw or raw == "*":
            return ["*"]
        return [origin.strip() for origin in raw.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Retorna la instancia cacheada de configuración."""
    return Settings()
