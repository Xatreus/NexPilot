"""Environment-backed local and managed deployment settings."""

from functools import lru_cache
from typing import Literal, get_args
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.models import ProviderId


class Settings(BaseSettings):
    app_name: str = "NexPilot"
    environment: Literal["development", "production"] = "development"
    public_origin: str | None = None
    admin_default_provider: ProviderId | None = None
    workspace_password: SecretStr | None = None
    encryption_key: SecretStr | None = None
    database_url: str = "sqlite:///./data/nexpilot.db"
    github_token: str | None = Field(default=None, repr=False)
    groq_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    zai_api_key: SecretStr | None = None
    nvidia_api_key: SecretStr | None = None
    cloudflare_api_key: SecretStr | None = None
    cloudflare_account_id: str | None = Field(default=None, repr=False)
    ai_fallback_order: str = "groq,gemini,zai,nvidia,cloudflare"
    openrouter_api_key: str | None = Field(default=None, repr=False)
    openrouter_model: str = "openrouter/free"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    request_timeout_seconds: float = Field(default=20, gt=0, le=90)
    request_limit: int = Field(default=120, ge=10, le=5000)
    history_limit: int = Field(default=500, ge=10, le=10000)
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
        hide_input_in_errors=True,
    )

    @property
    def backups(self):
        if self.ai_fallback_order.strip().lower() == "off":
            return ()
        return tuple(dict.fromkeys(x.strip().lower() for x in self.ai_fallback_order.split(",")))

    @model_validator(mode="after")
    def deployment(self):
        if not set(self.backups) <= set(get_args(ProviderId)):
            raise ValueError("Set AI_FALLBACK_ORDER to provider IDs in order, or off.")
        if self.encryption_key:
            Fernet(self.encryption_key.get_secret_value())
        if self.workspace_password and len(self.workspace_password.get_secret_value()) < 24:
            raise ValueError("WORKSPACE_PASSWORD must have at least 24 characters.")
        if self.environment == "production":
            if not self.encryption_key or not self.workspace_password:
                raise ValueError("Set a dedicated ENCRYPTION_KEY and WORKSPACE_PASSWORD.")
            if self.encryption_key.get_secret_value() == self.workspace_password.get_secret_value():
                raise ValueError("The encryption key and password must be different.")
            origin = urlsplit(self.public_origin or "")
            if (
                origin.scheme != "https"
                or not origin.hostname
                or origin.username
                or origin.password
                or origin.path
                or origin.query
                or origin.fragment
                or "*" in origin.netloc
            ):
                raise ValueError("Set PUBLIC_ORIGIN to an exact HTTPS origin without a path.")
            if urlsplit(self.openrouter_base_url).scheme != "https":
                raise ValueError("The configured model endpoint must use HTTPS.")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
