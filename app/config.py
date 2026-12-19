from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    twilio_account_sid: str = os.getenv("TWILIO_ACCOUNT_SID", "")
    twilio_auth_token: str = os.getenv("TWILIO_AUTH_TOKEN", "")
    twilio_validate_signature: bool = (
        os.getenv("TWILIO_VALIDATE_SIGNATURE", "true").strip().lower() == "true"
    )
    twilio_phone_number: str = os.getenv("TWILIO_PHONE_NUMBER", "")
    user_phone_number: str = os.getenv("USER_PHONE_NUMBER", "")
    public_base_url: str = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")

    # ai_first (default), direct_twilio, carrier_no_answer_forward
    inbound_mode: str = os.getenv("INBOUND_MODE", "ai_first").strip().lower()
    route_back_phone_number: str = os.getenv("ROUTE_BACK_PHONE_NUMBER", "").strip()

    ollama_url: str = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
    whisper_model: str = os.getenv("WHISPER_MODEL", "tiny.en")
    piper_model_path: str = os.getenv("PIPER_MODEL_PATH", "")
    # twilio_say (default) or piper_audio
    tts_mode: str = os.getenv("TTS_MODE", "twilio_say").strip().lower()
    twilio_tts_voice: str = os.getenv("TWILIO_TTS_VOICE", "Polly.Joanna")
    twilio_tts_language: str = os.getenv("TWILIO_TTS_LANGUAGE", "en-US")
    llm_timeout_seconds: int = int(os.getenv("LLM_TIMEOUT_SECONDS", "10"))
    record_max_length_seconds: int = int(os.getenv("RECORD_MAX_LENGTH_SECONDS", "20"))
    record_silence_timeout_seconds: int = int(
        os.getenv("RECORD_SILENCE_TIMEOUT_SECONDS", "4")
    )
    fast_response_mode: bool = os.getenv("FAST_RESPONSE_MODE", "true").strip().lower() == "true"
    sales_persona_mode: bool = os.getenv("SALES_PERSONA_MODE", "true").strip().lower() == "true"

    user_ring_timeout_seconds: int = int(os.getenv("USER_RING_TIMEOUT_SECONDS", "20"))
    transfer_retry_timeout_seconds: int = int(
        os.getenv("TRANSFER_RETRY_TIMEOUT_SECONDS", "15")
    )
    max_agent_turns: int = int(os.getenv("MAX_AGENT_TURNS", "4"))

    report_file_path: str = os.getenv("REPORT_FILE_PATH", "./reports/call_report.xlsx")
    knowledge_base_dir: str = os.getenv("KNOWLEDGE_BASE_DIR", "./knowledge_base")


settings = Settings()
