from typing import Optional
from pydantic import model_validator, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    # Application
    APP_ENV: str = ""
    TEST_MODE: bool = False
    DEBUG: bool = False

    # Database
    DATABASE_URL: str = ""
    DB_PATH: str = ""
    SCHEMA_PATH: str = "./storage/schema.sql"
    CLEANUP_DB_ON_START: bool = False

    # API and Security
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = ""
    JWT_EXPIRATION_MINUTES: int = 60 * 24
    ADMIN_SETUP_TOKEN: str = ""
    REQUEST_TIMEOUT: int = 30
    
    # Sources
    ACTIVE_SOURCES: str = ""

    # Email (SMTP)
    SMTP_HOST: str ="smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_TLS: bool = True
    SMTP_FROM_EMAIL: str = ""
    FRONTEND_URL: str = ""

    # Scheduler
    SCHEDULER_ENABLED: bool = True
    SCHEDULE_CHECKER_INTERVAL_MINUTES: int = 5 # pour du dev/test
    SEARCH_RESCHEDULE_INTERVAL_MINUTES: int = 20  # relancer les searches toutes les x minutes
    CLEANUP_ORPHANED_LISTINGS_INTERVAL_MINUTES: int = 120  # nettoyer les listings orphelins toutes les x minutes

    # External Services
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    SCRAPINGBEE_API_KEY: str = ""
    SCRAPINGBEE_ENDPOINT: str = "https://app.scrapingbee.com/api/v1"
    SCRAPINGBEE_MAX_CONCURRENCY: int = 10

    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "plain"
    
    # Limits
    DEFAULT_SEARCH_LIMIT: int = 10
    ADMIN_SEARCH_LIMIT: int = 999999999
    MAX_LISTINGS_LIMIT: Optional[int] = None

    # Frontend
    # CORS_ORIGINS: str = "http://localhost:3000,http://localhost:8000"

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",   # ignore les variables inconnues dans .env
    )

    @computed_field
    @property
    def DB_BACKEND(self) -> str:
        """'postgres' si DATABASE_URL est défini, 'sqlite' sinon."""
        return "postgres" if self.DATABASE_URL else "sqlite"

    @model_validator(mode="after")
    def _compute_db_path(self):
        if not self.DB_PATH:  # si pas déjà défini dans .env
            object.__setattr__(
                self, 
                "DB_PATH",
                "./storage/ami_test.db" if self.TEST_MODE else "./storage/ami.db"
            )
        return self