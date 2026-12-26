"""Core configuration loaded from environment / .env."""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    app_secret_key: str = "change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 10080

    database_url: str = "mysql+pymysql://rupeepulse:rupeepulse@localhost:3306/rupeepulse?charset=utf8mb4"
    encryption_key: str = ""

    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/auth/google/callback"

    gmail_client_id: str = ""
    gmail_client_secret: str = ""
    gmail_redirect_uri: str = "http://localhost:8000/api/gmail/callback"

    ollama_base_url: str = "http://localhost:11434"
    granite_model: str = "granite4.2:3b"

    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"

    gmail_pubsub_topic: str = ""          # projects/<proj>/topics/<topic>
    sync_batch_size: int = 25             # messages fetched per Gmail API page
    sync_max_results: int = 5000          # cap for historical discovery
    ollama_timeout_seconds: int = 60

    @property
    def google_oauth_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def gmail_configured(self) -> bool:
        return bool(self.gmail_client_id and self.gmail_client_secret)


@lru_cache
def get_settings() -> Settings:
    return Settings()
