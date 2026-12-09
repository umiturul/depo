"""Uygulama ayarları. Tüm gizli değerler ortam değişkenlerinden (.env) okunur."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="APP_", extra="ignore")

    env: str = "development"  # development | test | production
    database_url: str = "postgresql+psycopg://entegre:entegre@localhost:5432/entegre"
    redis_url: str = "redis://localhost:6379/0"

    # Fernet anahtarı: erişim bilgilerini (feed URL token'ı vb.) DB'de şifreli tutmak için.
    # Üretmek için: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    master_key: str = ""
    jwt_secret: str = "dev-only-change-me"
    jwt_expire_minutes: int = 60 * 12
    cookie_secure: bool = False

    # Zamanlama (saniye)
    catalog_sync_interval: int = 15 * 60
    listing_sync_interval: int = 5 * 60
    order_poll_interval: int = 5 * 60

    # HTTP feed indirme limitleri
    feed_max_bytes: int = 200 * 1024 * 1024
    feed_timeout: float = 120.0

    # Bildirim (opsiyonel)
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    notify_webhook_url: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
