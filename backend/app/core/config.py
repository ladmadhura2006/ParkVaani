from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    APP_NAME: str = "ParkVaani — AI Voice Parking & Gate Agent"
    FRONTEND_ORIGIN: str = "http://localhost:3000"

    # Security / auth (used only when the auth router is mounted)
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    MONGODB_URI: str = ""
    MONGODB_DB_NAME: str = "parkvaani"

    # Debug / maintenance toggles (disabled by default in production)
    ALLOW_DB_RESET: bool = False
    RESET_TOKEN: str = ""

    # Persistence: SQLite default for instant zero-config startup;
    # set DATABASE_URL=postgresql://... for production PostgreSQL (uses identical SQL schema).
    SQLITE_DB_PATH: str = str(BACKEND_ROOT / "parkvaani.db")
    DATABASE_URL: str = ""

    # Optional Voice / WebRTC / Pipeline Providers (runs out-of-box with local/Web Audio fallbacks)
    LIVEKIT_URL: str = ""
    LIVEKIT_API_KEY: str = ""
    LIVEKIT_API_SECRET: str = ""
    PIPECAT_ENABLED: bool = False

    DEEPGRAM_API_KEY: str = ""
    SARVAM_API_KEY: str = ""
    CARTESIA_API_KEY: str = ""
    CARTESIA_VOICE_ID: str = "a0e99841-438c-4a64-b679-ae501e7d6091"
    ELEVENLABS_API_KEY: str = ""
    ELEVENLABS_VOICE_ID: str = "21m00Tcm4TlvDq8ikWAM"

    # Optional LLM Router Keys (Tier-1 Fast Model + Tier-2 Reasoning Model)
    GEMINI_API_KEY: str = ""
    GEMINI_FAST_MODEL: str = "gemini-2.0-flash"
    GROQ_API_KEY: str = ""
    GROQ_FAST_MODEL: str = "llama-3.1-8b-instant"
    OPENAI_API_KEY: str = ""
    OPENAI_REASONING_MODEL: str = "gpt-4o-mini"

    # Optional External Security / WhatsApp Webhook
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_WHATSAPP_FROM: str = ""
    SECURITY_WHATSAPP_TO: str = ""
    SECURITY_WEBHOOK_URL: str = ""

    # Default Caller Profile for Interactive Demo
    DEFAULT_HOST_ID: str = "A-402"
    DEFAULT_CALLER_NAME: str = "Aarav Mehta"
    DEFAULT_VOICE_PIN: str = "1948"
    DEFAULT_CALLER_PHONE: str = "+91-98201-44102"

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
