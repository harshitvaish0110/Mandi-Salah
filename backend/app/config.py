"""Settings loaded from backend/.env. Secrets never leave this object; don't log it."""
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND / ".env", extra="ignore")

    anthropic_api_key: str = ""
    claude_model: str = "claude-opus-5-5"
    # used when ANTHROPIC_API_KEY is empty: any OpenAI-compatible chat API. Gemini by default (free tier); for Grok
    # set LLM_BASE_URL=https://api.x.ai/v1 and LLM_MODEL to a Grok model
    llm_api_key: str = Field("", validation_alias=AliasChoices("LLM_API_KEY", "GEMINI_API_KEY"))
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    # the lite model: ~1.3 s for these jobs; the larger flash models timed out on the free tier (4 Dec 2026)
    llm_model: str = "gemini-flash-lite-latest"
    # on a rate limit (Groq counts its free limits per model), the same question goes to this smaller model
    llm_fallback_model: str = "openai/gpt-oss-20b"
    # voice notes: Groq's Whisper (free tier: 7,200 audio seconds an hour), on the LLM key unless STT_API_KEY is set,
    # so the LLM can move to another provider (OpenAI has no whisper-large-v3) while voice notes stay on Groq
    stt_api_key: str = ""
    stt_base_url: str = ""
    stt_model: str = "whisper-large-v3"

    datagov_api_key: str = ""
    ceda_api_key: str = ""

    bhashini_user_id: str = ""
    bhashini_api_key: str = ""

    wa_phone_number_id: str = ""
    wa_access_token: str = ""
    wa_app_secret: str = ""
    wa_verify_token: str = ""
    wa_graph_version: str = "v26.0"

    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""
    # Google's Hindi WaveNet voice (a Twilio "Neural" voice, billed per 100 characters); "Polly.Aditi" is the basic one
    twilio_voice: str = "Google.hi-IN-Wavenet-E"

    textbee_api_key: str = ""
    textbee_device_id: str = ""
    textbee_webhook_secret: str = ""   # the secret given when the webhook was registered

    telegram_bot_token: str = ""       # from @BotFather; the webhook secret is derived from it

    public_base_url: str = ""
    # where answer links point; on Render it defaults to the service's own address, which serves the web app too
    frontend_url: str = Field("", validation_alias=AliasChoices("FRONTEND_URL", "RENDER_EXTERNAL_URL"))

    data_dir: Path = BACKEND / "data"
    db_path: Path = BACKEND / "data" / "mandi.db"


settings = Settings()
