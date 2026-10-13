import os
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


# The launcher runs an isolated copy of the backend from /tmp.  Persistent
# local secrets (Upstox and Telegram) must remain in the user-owned project
# config, not disappear whenever that runtime copy is refreshed.
BACKEND_ENV_FILE = Path(os.getenv("JOVADO_CONFIG_ENV_FILE", Path(__file__).resolve().parents[2] / ".env"))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_ENV_FILE, extra="ignore")

    database_url: str = "postgresql+psycopg://jovado:jovado_dev@localhost:5440/jovado"

    upstox_api_key: str = ""
    upstox_api_secret: str = ""
    upstox_redirect_uri: str = ""
    upstox_access_token: SecretStr | None = None

    # Kept only in the local backend environment file.  The value is never
    # returned by an API response or bundled into the frontend.
    telegram_bot_token: SecretStr | None = None


settings = Settings()
