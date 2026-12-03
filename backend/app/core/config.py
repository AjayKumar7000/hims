"""Application settings.

Every value can be overridden with an environment variable (or a `.env` file).
Nothing secret is hard-coded here: keys MUST come from the environment.
See `.env.example` in the project root for documentation of each value.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"),
        env_prefix="HIMS_",
        extra="ignore",
    )

    # --- General -----------------------------------------------------------
    env: Literal["development", "test", "production"] = "development"
    app_name: str = "HIMS"
    # Public URL of the site, used in PDF QR codes for verification links.
    public_base_url: str = "http://localhost:5173"

    # --- Database (change this one line to switch database) -----------------
    # PostgreSQL: postgresql+psycopg://user:pass@host:5432/hims
    # MySQL:      mysql+pymysql://user:pass@host:3306/hims  (pip install pymysql)
    # SQL Server: mssql+pyodbc://user:pass@dsn              (pip install pyodbc)
    # SQLite:     sqlite:///./hims.db                       (development only)
    database_url: str = "sqlite:///./hims.db"
    db_echo: bool = False

    # --- Secrets (REQUIRED in production) ------------------------------------
    # Signing key for login tokens. Generate: python -m app.cli gen-keys
    jwt_secret: str = Field(default="", repr=False)
    # Data encryption keys: "keyid:base64key[,oldkeyid:base64key]". First key encrypts;
    # all keys can decrypt (so you can rotate keys without losing old data).
    data_keys: str = Field(default="", repr=False)
    # Separate key for searchable hashes (blind indexes) of encrypted fields.
    index_key: str = Field(default="", repr=False)

    # --- Sessions ------------------------------------------------------------
    access_token_minutes: int = 15
    idle_timeout_minutes: int = 15
    absolute_session_hours: int = 12
    cookie_secure: bool = True  # set False only for http://localhost development
    cookie_domain: str | None = None

    # --- Login protection ----------------------------------------------------
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    login_rate_per_minute: int = 10
    upload_rate_per_minute: int = 60

    # --- Files ---------------------------------------------------------------
    storage_backend: Literal["local", "s3"] = "local"
    storage_dir: Path = BACKEND_DIR / "storage"
    max_upload_mb: int = 20
    s3_endpoint_url: str | None = None
    s3_bucket: str | None = None
    s3_access_key: str | None = Field(default=None, repr=False)
    s3_secret_key: str | None = Field(default=None, repr=False)

    # --- OCR -----------------------------------------------------------------
    # glm-ollama (default), glm-transformers, tesseract, mock (tests only)
    ocr_provider: str = "glm-ollama"
    ocr_fallback_provider: str | None = "tesseract"
    ollama_url: str = "http://127.0.0.1:11434"
    glm_ocr_model: str = "glm-ocr"
    glm_ocr_hf_repo: str = "zai-org/GLM-OCR"
    ocr_timeout_seconds: int = 600
    ocr_low_confidence: float = 0.6
    # Keep only English text from OCR (drops other scripts such as Hindi, Telugu, Chinese).
    ocr_english_only: bool = True
    # embedded = OCR worker runs inside the API process (simple, good for one server)
    # external = run `python -m app.workers.ocr_worker` as a separate process
    ocr_worker_mode: Literal["embedded", "external", "off"] = "embedded"
    ocr_poll_seconds: float = 2.0
    ocr_max_attempts: int = 3

    # --- Optional AI "tidy up" (off by default, must be local) ---------------
    ai_base_url: str = "http://127.0.0.1:11434"
    ai_model: str = "llama3.1:8b"
    ai_allow_remote: bool = False

    # AI summary agent: local Llama 3.1 via Ollama at ai_base_url (local-only, same rule as tidy-up).
    # OFF until an admin enables it in Settings.
    summary_agent_model: str = "llama3.1:8b"
    summary_agent_num_ctx: int = 16384           # context window; the whole admission must fit
    summary_agent_max_output_tokens: int = 6000
    summary_agent_timeout_seconds: float = 1800  # CPU-only servers can take 10+ minutes on long notes

    # --- PDF -----------------------------------------------------------------
    pdf_engine: Literal["xhtml2pdf", "weasyprint"] = "xhtml2pdf"

    # --- Web -----------------------------------------------------------------
    cors_origins: str = ""  # comma-separated; empty = same-origin only

    @field_validator("storage_dir", mode="before")
    @classmethod
    def _resolve_storage(cls, v):
        p = Path(v)
        return p if p.is_absolute() else (BACKEND_DIR / p).resolve()

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    def check_production_secrets(self) -> None:
        """Refuse to start in production with missing or weak secrets."""
        if not self.is_production:
            return
        problems = []
        if len(self.jwt_secret) < 32:
            problems.append("HIMS_JWT_SECRET missing or too short")
        if not self.data_keys:
            problems.append("HIMS_DATA_KEYS missing")
        if not self.index_key:
            problems.append("HIMS_INDEX_KEY missing")
        if self.database_url.startswith("sqlite"):
            problems.append("SQLite is not allowed in production")
        if not self.cookie_secure:
            problems.append("HIMS_COOKIE_SECURE must be true in production")
        if problems:
            raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()
