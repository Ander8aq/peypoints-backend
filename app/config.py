import base64
import logging
import secrets
from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("peypoints.config")

# Secreto público conocido de versiones anteriores: prohibido en producción/test/live.
COMPROMISED_PUBLIC_WEBHOOK_SECRET = "whsec_dGVzdF9zZWNyZXRfa2V5X2Zvcl9wZXlwb2ludHNfMjAyNg=="


def _generate_ephemeral_webhook_secret() -> str:
    return f"whsec_{base64.b64encode(secrets.token_bytes(32)).decode('ascii')}"


def _is_valid_whsec(secret: str) -> bool:
    if not secret.startswith("whsec_"):
        return False
    b64_part = secret[len("whsec_") :]
    if len(b64_part) < 16:
        return False
    try:
        decoded = base64.b64decode(b64_part, validate=True)
        return len(decoded) >= 16
    except Exception:
        return False


def _is_placeholder_secret(value: str) -> bool:
    lowered = value.strip().lower()
    if not lowered:
        return True
    markers = ("replace_me", "reemplazar", "example", "changeme", "placeholder")
    return any(marker in lowered for marker in markers)


_DEFAULT_SEED_PASSWORDS = frozenset({"AdminPey2026!", "CajeroPey2026!"})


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
    pey_webhook_secret: str = ""
    pey_webhook_tolerance_seconds: int = 300
    pey_default_expiration_seconds: int = 360

    default_negocio_id: int = 1
    allow_dev_simulation: bool = False

    # Autenticación JWT y usuarios semilla
    jwt_secret_key: str = ""
    jwt_expire_minutes: int = 480
    seed_admin_username: str = "admin"
    seed_admin_password: str = "AdminPey2026!"
    seed_cajero_username: str = "cajero"
    seed_cajero_password: str = "CajeroPey2026!"

    @model_validator(mode="after")
    def _validate_security_posture(self) -> "Settings":
        """Endurece secretos, API keys y simulación según el entorno y PEY_MODE."""
        is_prod_env = self.app_env.strip().lower() in {"production", "prod", "staging"}
        is_real_pey = self.pey_mode in {"test", "live"}

        # B5: apagar simulación de pagos fuera de entorno local/mock.
        if (is_prod_env or is_real_pey) and self.allow_dev_simulation:
            logger.warning(
                "ALLOW_DEV_SIMULATION deshabilitado automáticamente en env=%s / pey_mode=%s",
                self.app_env,
                self.pey_mode,
            )
            self.allow_dev_simulation = False

        # P-01: prohibir contraseñas semilla por defecto o débiles en producción.
        if is_prod_env:
            for field_name, pwd in (
                ("SEED_ADMIN_PASSWORD", self.seed_admin_password),
                ("SEED_CAJERO_PASSWORD", self.seed_cajero_password),
            ):
                if pwd in _DEFAULT_SEED_PASSWORDS or len(pwd) < 10 or _is_placeholder_secret(pwd):
                    raise ValueError(
                        f"{field_name} debe definirse con una contraseña segura "
                        "(mínimo 10 caracteres, distinta a la de ejemplo) en producción."
                    )

        # B12: fallar al arrancar en test/live si falta API key real.
        if is_real_pey:
            api_key = self.active_pey_api_key.strip()
            if _is_placeholder_secret(api_key):
                raise ValueError(
                    f"PEY_API_KEY_{self.pey_mode.upper()} real es obligatoria cuando "
                    f"PEY_MODE={self.pey_mode}."
                )

        # B2: rechazar secreto público o vacío en producción o test/live.
        webhook_secret = self.pey_webhook_secret.strip()
        if is_real_pey or is_prod_env:
            if (
                _is_placeholder_secret(webhook_secret)
                or webhook_secret == COMPROMISED_PUBLIC_WEBHOOK_SECRET
                or not _is_valid_whsec(webhook_secret)
            ):
                raise ValueError(
                    "PEY_WEBHOOK_SECRET inválido o público. Configura un secreto Base64 real "
                    "con prefijo whsec_ en producción o PEY_MODE=test/live."
                )

            jwt_secret = self.jwt_secret_key.strip()
            if _is_placeholder_secret(jwt_secret) or len(jwt_secret) < 32:
                raise ValueError(
                    "JWT_SECRET_KEY es obligatorio (mínimo 32 caracteres) en producción "
                    "o PEY_MODE=test/live."
                )
        else:
            if (
                not webhook_secret
                or webhook_secret == COMPROMISED_PUBLIC_WEBHOOK_SECRET
                or not _is_valid_whsec(webhook_secret)
            ):
                self.pey_webhook_secret = _generate_ephemeral_webhook_secret()

            if not self.jwt_secret_key.strip() or _is_placeholder_secret(self.jwt_secret_key):
                self.jwt_secret_key = secrets.token_urlsafe(32)

        return self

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
