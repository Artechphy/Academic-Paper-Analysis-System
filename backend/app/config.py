from pathlib import Path
import shutil
from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEVELOPMENT_JWT_SECRET = "paper-analyzer-development-only-jwt-secret"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = (
        "postgresql+psycopg://paper_admin:paper_admin_dev@127.0.0.1:55432/paper_analyzer"
    )
    app_env: str = "development"
    enable_legacy_v1_api: bool | None = None
    auth_jwt_secret: str = Field(default=_DEVELOPMENT_JWT_SECRET, min_length=32, repr=False)
    jwt_ttl_seconds: int = Field(default=3600, gt=0)
    s0_demo_password: str = "Demo@2026"
    seed_demo_accounts: bool = False
    s0_max_upload_bytes: int = Field(default=50 * 1024 * 1024, gt=0)
    storage_dir: Path = Path(__file__).resolve().parents[1] / "storage"
    mongo_url: str = "mongodb://127.0.0.1:57017"
    mongo_db: str = "paper_analyzer"
    mongo_enabled: bool = True
    render_assets_dir: Path = Path(__file__).resolve().parents[1] / "storage" / "render_assets"
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str | None = None
    llm_model: str = "deepseek-chat"
    llm_timeout_s: float = 25.0
    xelatex_bin: str = Field(default_factory=lambda: shutil.which("xelatex") or "/opt/homebrew/bin/xelatex")
    soffice_bin: str = Field(default_factory=lambda: shutil.which("soffice") or "/opt/homebrew/bin/soffice")
    revisions_dir: Path = Path(__file__).resolve().parents[1] / "storage" / "revisions"
    sse_heartbeat_seconds: int = Field(default=15, ge=1, le=120)
    sse_buffer_size: int = Field(default=128, ge=8, le=4096)
    sse_subscriber_queue_size: int = Field(default=64, ge=4, le=1024)
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @model_validator(mode="after")
    def require_production_secret(self) -> Self:
        if self.app_env.strip().lower() == "production" and self.auth_jwt_secret == _DEVELOPMENT_JWT_SECRET:
            raise ValueError("AUTH_JWT_SECRET must be set to an external secret in production")
        return self

    @property
    def demo_accounts_enabled(self) -> bool:
        return self.seed_demo_accounts and self.app_env.strip().lower() in {"development", "test"}

    @property
    def legacy_v1_api_enabled(self) -> bool:
        if self.enable_legacy_v1_api is not None:
            return self.enable_legacy_v1_api
        return self.app_env.strip().lower() != "production"


settings = Settings()
