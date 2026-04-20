from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_ENV: str = "dev"
    APP_DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"
    APP_NAME: str = "Meeting Intelligence"

    DATABASE_URL: str
    REDIS_URL: str

    TELEGRAM_BOT_TOKEN: str
    TELEGRAM_WEBHOOK_SECRET: str
    INTERNAL_API_KEY: str

    GEMINI_API_KEY: str
    GEMINI_MODEL: str = "gemini-2.5-flash"
    BOT_API_BASE_URL: str = "http://api:8000"
    DASHBOARD_BASE_URL: str = "http://localhost:8000"
    MAX_TRANSCRIPT_PREVIEW_CHARS: int = 500

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
