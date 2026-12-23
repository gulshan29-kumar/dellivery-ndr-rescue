from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    tms_base_url: str = "https://d2fx6o52qv8n2b.cloudfront.net"
    default_tms_api_key: str = ""
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    eval_hooks_enabled: bool = False
    database_url: str = "sqlite:///./dellivery.db"


settings = Settings()
IST = ZoneInfo("Asia/Kolkata")
