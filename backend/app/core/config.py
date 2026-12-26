from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")

    db_host: str = "localhost"
    db_port: int = 3306
    db_user: str = "root"
    db_password: str = "6378"
    db_name: str = "RupeePluse02"

    firebase_project_id: str = ""
    jwt_secret: str = "change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 72

    google_client_secret_path: str = ""
    google_gmail_scopes: str = "https://www.googleapis.com/auth/gmail.metadata https://www.googleapis.com/auth/gmail.readonly"
    gmail_redirect_uri: str = "http://localhost:8000/api/gmail/callback"

    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:latest"
    ollama_autostart: bool = True

    sync_poll_interval_seconds: int = 300
    history_months: int = 8
    scan_page_size: int = 100
    max_messages_per_run: int = 5000

    # Production / scaling
    redis_url: str = ""  # e.g. redis://localhost:6379/0 — enables Celery + cross-process SSE
    use_celery: bool = False
    gmail_pubsub_topic: str = ""  # projects/<proj>/topics/<topic> for Gmail Watch
    gmail_webhook_token: str = ""  # shared secret appended to the Pub/Sub push URL

    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    cors_origins: str = "http://localhost:8000,http://127.0.0.1:8000"

    @property
    def database_url(self) -> str:
        return (
            f"mysql+pymysql://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}?charset=utf8mb4"
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def gmail_scopes(self) -> list[str]:
        return [s.strip() for s in self.google_gmail_scopes.split() if s.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
