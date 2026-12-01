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
    
    # Coach: any provider behind core.llm (see core/llm/providers.py); model names are the provider's own.
    # Without the provider's credentials the coach answers 503
    llm_provider: Literal["anthropic"] = "anthropic"
    anthropic_api_key: str = ""  # From the Claude Console
    coach_model: str = "claude-opus-5-5"
    safety_model: str = "claude-opus-5-5"
    coach_daily_limit: int = 60
    # The Eden Coach Managed Agent (core/coach/managed_agent/agent_registry.py prints it when creating the agent).
    # When set, the coach runs on it; otherwise on the Messages API loop (core/coach/agent.py)
    eden_coach_agent_id: str = ""
    # Managed Agents calls need a workspace: set this when the API key is not scoped to one (Console > Workspaces)
    anthropic_workspace_id: str = ""
    
    # Content images (recipes, exercises, documents): base URL of the media storage
    media_base_url: str = "/media"
    media_dir: str | None = None  # Local folder served at /media (development only)
    
    # CORS (comma-separated). Native apps do not need it
    allowed_origins: str = "http://localhost:3000"
    
    # Environment
    environment: Literal["development", "staging", "production"] = "development"
    
    @property
    def cors_origins(self) -> list[str]:
        """Parse comma-separated CORS origins."""
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]
    
    @property
    def is_development(self) -> bool:
        return self.environment == "development"


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance."""
    return Settings()
