"""Application configuration, loaded from environment variables or a .env file."""

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRET = "dev-only-insecure-secret-change-me"


class Settings(BaseSettings):
    """Central settings object. Values in .env override the defaults below."""

    app_name: str = "Online Shop"
    environment: str = "development"
    # Local SQLite fallback so the app and CI still start without a .env file.
    # The real Neon URL comes from .env locally and from Secret Manager in the cloud.
    database_url: str = "sqlite:///./local.db"

    # MongoDB Atlas: carts, reviews and events (local default so tests and CI start without .env)
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db_name: str = "online_shop"

    # Google Cloud Storage bucket for product images (unstructured data)
    gcs_bucket_name: str = ""

    # Google Pub/Sub: the app announces new orders here for the cloud functions
    gcp_project_id: str = ""
    pubsub_order_topic: str = ""

    # Auth Settings
    jwt_secret_key: str = DEFAULT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    # Google OAuth (Sign in with Google)
    google_client_id: str = ""
    google_client_secret: str = ""
    # Signs the short-lived session cookie used during the OAuth handshake
    session_secret_key: str = DEFAULT_SECRET
    # Secure cookies are only sent over HTTPS: off locally, on in production
    cookie_secure: bool = False

    model_config = SettingsConfigDict(env_file=".env", str_strip_whitespace=True)

    @model_validator(mode="after")
    def refuse_default_secret_in_production(self) -> "Settings":
        """Fail fast rather than run in production with a guessable signing key."""
        if self.environment == "production" and DEFAULT_SECRET in (
            self.jwt_secret_key,
            self.session_secret_key,
        ):
            raise ValueError("JWT_SECRET_KEY and SESSION_SECRET_KEY must be set in production")
        return self


settings = Settings()
