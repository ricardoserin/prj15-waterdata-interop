import json
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración leída de variables de entorno (ver .env.example en la raíz)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Interop Ambiental"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://interop:interop@localhost:5432/interop"

    # Seguridad
    jwt_secret: str = Field(default="dev-only-change-me-0123456789abcdef0123456789", min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    refresh_cookie_name: str = "interop_refresh"
    refresh_cookie_secure: bool = False
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    password_reset_minutes: int = 30
    password_min_length: int = 10

    # Correo: "outbox" guarda en la tabla email_outbox (desarrollo); "smtp" envía de verdad.
    email_backend: Literal["outbox", "smtp"] = "outbox"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "no-reply@interop.local"
    smtp_starttls: bool = True
    frontend_base_url: str = "http://localhost:8080"

    # Auditoría: "sensitive" registra escrituras, denegaciones, errores y lecturas sensibles
    # (bitácora, usuarios, exportaciones); "all" registra además toda consulta GET.
    audit_reads: Literal["sensitive", "all"] = "sensitive"
    audit_retention_days: int = 1825

    # Semilla
    seed_on_start: bool = False
    seed_random_state: int = 20251031
    demo_password: str = "Interop#2026"

    # Modelo de lenguaje externo (opcional). Sin claves, la aplicación funciona igual.
    llm_provider: Literal["auto", "openai", "gemini", "mock", "none"] = "auto"
    llm_timeout_seconds: int = 45
    llm_max_tokens: int = 700
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: str | None = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_model: str = "gemini-2.0-flash"

    # NoDecode: la variable llega como "a,b" (o JSON "[...]"); sin esto pydantic-settings exige JSON y falla.
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173", "http://localhost:8080"]
    display_timezone: str = "America/Lima"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        if isinstance(v, str):
            if v.strip().startswith("["):
                return json.loads(v)
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.is_production and settings.jwt_secret.startswith("dev-only"):
        raise RuntimeError("JWT_SECRET debe definirse en producción")
    return settings
