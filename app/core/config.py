from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional


class Settings(BaseSettings):
    APP_NAME: str = "eSusu"
    APP_ENV: str = "development"

    # Database
    DATABASE_URL: str 

    DATABASE_DIRECT_URL: str

    # Supabase (Auth and Storage)
    SUPABASE_URL: str
    SUPABASE_SERVICE_KEY: str
    SUPABASE_ANON_KEY: str
    SUPABASE_JWT_SECRET: str
    SUPABASE_STORAGE_BUCKET: str = "kyc-documents"

    # CORS
    ALLOWED_ORIGINS: list[str] = ["http://localhost:3000", "https://esusu.app"]

    # Arkesel SMS
    ARKESEL_API_KEY: str
    ARKESEL_SENDER_ID: str = "eSusu"

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )


settings = Settings()
