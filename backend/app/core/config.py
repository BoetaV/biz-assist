from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    environment: str = "development"

    database_url: str = "postgresql+asyncpg://bizassist:bizassist@localhost:5432/bizassist"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30

    cors_origins: list[str] = ["http://localhost:3000"]
    frontend_url: str = "http://localhost:3000"

    # File storage: Cloudflare R2 when configured, local disk otherwise
    r2_account_id: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    r2_bucket: str = ""
    r2_public_url: str = ""
    media_dir: Path = Path("var/media")
    max_logo_bytes: int = 2 * 1024 * 1024

    timezone: str = "Africa/Johannesburg"

    # Claude (AI features). Without a key, AI features fall back to rule-based output.
    anthropic_api_key: str = ""
    claude_model: str = "claude-sonnet-5-5"  # CLAUDE.md: default for writing
    claude_fast_model: str = "claude-haiku-5-5"  # short texts (reminders)

    # WhatsApp Business Cloud API (Meta). Without a token and number id, the app falls back to
    # click-to-chat links (wa.me) that open WhatsApp on the owner's phone.
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = ""  # echoed back when Meta verifies the webhook
    whatsapp_app_secret: str = ""  # signs webhook posts (X-Hub-Signature-256)
    whatsapp_api_base: str = "https://graph.facebook.com"
    whatsapp_api_version: str = "v24.0"
    whatsapp_template_language: str = "en"  # language code the templates were approved in
    whatsapp_display_number: str = ""  # shown in the app, e.g. "+27 87 123 4567"

    # Online payments (milestone 8). Each business connects its own Yoco / PayFast account in
    # Settings, so money goes straight to them; their keys are encrypted with SECRETS_KEY.
    secrets_key: str = ""  # Fernet key; required in production (dev derives one from JWT_SECRET)
    # Public base URL Yoco / PayFast call back on. Defaults to FRONTEND_URL (it proxies /api).
    api_public_url: str = ""
    yoco_api_base: str = "https://payments.yoco.com"
    payfast_live_base: str = "https://www.payfast.co.za"
    payfast_sandbox_base: str = "https://sandbox.payfast.co.za"
    payfast_api_base: str = "https://api.payfast.co.za"

    # False: nobody new can register, except people invited to an existing team.
    signups_open: bool = True

    # Signs the QR codes on delivery notes. Falls back to JWT_SECRET; set it before printing
    # notes in production so a JWT_SECRET change never kills codes already on paper.
    qr_signing_secret: str = ""

    # Email (password resets now; reminders and reports later). Resend when a key is set;
    # without one, development logs the message instead of sending it.
    resend_api_key: str = ""
    email_from: str = "Biz-Assist <onboarding@resend.dev>"
    resend_api_base: str = "https://api.resend.com"

    # Subscription billing for Biz-Assist itself (milestone 9): the platform's own PayFast
    # merchant account, which collects the monthly plan fee. Empty = upgrades switched off.
    payfast_merchant_id: str = ""
    payfast_merchant_key: str = ""
    payfast_passphrase: str = ""  # required by PayFast for subscriptions
    # Sandbox unless told otherwise outside production.
    payfast_billing_sandbox: bool | None = None

    @field_validator("database_url")
    @classmethod
    def _use_asyncpg(cls, v: str) -> str:
        # Railway and most hosts hand out plain postgres:// URLs.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+asyncpg://" + v.removeprefix(prefix)
        return v

    @model_validator(mode="after")
    def _no_placeholder_secret_in_prod(self) -> "Settings":
        if self.is_production and self.jwt_secret.startswith("change-me"):
            raise ValueError("JWT_SECRET must be set to a real secret in production")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def cookie_secure(self) -> bool:
        return self.environment not in ("development", "test")

    @property
    def claude_enabled(self) -> bool:
        return bool(self.anthropic_api_key)

    @property
    def public_api_base(self) -> str:
        return (self.api_public_url or self.frontend_url).rstrip("/")

    @property
    def whatsapp_enabled(self) -> bool:
        return bool(self.whatsapp_token and self.whatsapp_phone_number_id)

    @property
    def email_enabled(self) -> bool:
        return bool(self.resend_api_key)

    @property
    def billing_enabled(self) -> bool:
        return bool(
            self.payfast_merchant_id and self.payfast_merchant_key and self.payfast_passphrase
        )

    @property
    def billing_sandbox(self) -> bool:
        if self.payfast_billing_sandbox is None:
            return not self.is_production
        return self.payfast_billing_sandbox

    @property
    def r2_enabled(self) -> bool:
        return bool(self.r2_bucket and self.r2_access_key_id and self.r2_secret_access_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # jwt_secret and friends come from the environment
