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
    public_base_url: str = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")

    inbound_mode: str = os.getenv("INBOUND_MODE", "ai_first").strip().lower()

    ollama_url: str = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
    ollama_keep_alive: str = os.getenv("OLLAMA_KEEP_ALIVE", "30m")
    enable_model_warmup: bool = os.getenv("ENABLE_MODEL_WARMUP", "true").strip().lower() == "true"
    llm_timeout_seconds: int = int(os.getenv("LLM_TIMEOUT_SECONDS", "12"))
    speech_input_timeout_seconds: int = int(os.getenv("SPEECH_INPUT_TIMEOUT_SECONDS", "8"))

    twilio_tts_voice: str = os.getenv("TWILIO_TTS_VOICE", "Polly.Joanna")
    twilio_tts_language: str = os.getenv("TWILIO_TTS_LANGUAGE", "en-US")

    report_file_path: str = os.getenv("REPORT_FILE_PATH", "./reports/call_report_langgraph.xlsx")
    knowledge_base_dir: str = os.getenv("KNOWLEDGE_BASE_DIR", "./knowledge_base")

    max_agent_turns: int = int(os.getenv("MAX_AGENT_TURNS", "8"))


settings = Settings()
