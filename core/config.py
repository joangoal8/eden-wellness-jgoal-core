"""
Application configuration using Pydantic Settings.
Loads from environment variables or .env file.
"""
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )
    
    # Database (Supabase PostgreSQL)
    database_url: str = "postgresql+asyncpg://postgres:password@localhost:5432/goalytics"
    
    # JWT Authentication (legacy, kept for compatibility)
    jwt_secret_key: str = "dev-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 10080  # 7 days
    
    # Firebase Authentication
    firebase_service_account_path: str | None = None  # Path to service account JSON
    
    # AI Providers
    openai_api_key: str | None = None
    google_api_key: str | None = None
    anthropic_api_key: str | None = None
    default_ai_provider: Literal["openai", "gemini", "anthropic"] = "openai"
    
    # Stripe Billing
    stripe_secret_key: str = ""
    stripe_publishable_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_price_id: str = ""  # Your subscription price ID
    stripe_trial_days: int = 7  # Free trial duration
    
    # CORS
    allowed_origins: str = "http://localhost:3000"
    
    # Frontend URLs (for Stripe redirects)
    frontend_url: str = "http://localhost:3000"
    
    # Environment
    environment: Literal["development", "staging", "production"] = "development"
    
    @property
    def cors_origins(self) -> list[str]:
        """Parse comma-separated CORS origins."""
        return [origin.strip() for origin in self.allowed_origins.split(",")]
    
    @property
    def is_development(self) -> bool:
        return self.environment == "development"


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance."""
    return Settings()
