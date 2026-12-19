# Agentic Voice Call MVP (Twilio + Open Source Models)

This project handles inbound calls with an AI voice assistant for USB key sign-on support.

Modes:
- `ai_first` (recommended quick MVP): call goes directly to AI.
- `direct_twilio`: ring user first, then AI on no-answer.
- `carrier_no_answer_forward`: carrier forwards unanswered calls, AI handles forwarded call.

All call turns are logged to an Excel file with one axial code per turn (5-code taxonomy max).

## Stack

- Telephony: Twilio webhooks
- STT: `faster-whisper`
- LLM: Ollama (`llama3.2:3b` default for lower latency)
- TTS: Piper CLI
- API: FastAPI
- Report: Excel (`openpyxl`)

## 10-minute setup (AI-first)

1. Twilio:
   - Create trial account and get a US voice-capable number.
2. Local project:
   - `python3 -m venv .venv`
   - `source .venv/bin/activate`
   - `pip install -r requirements.txt`
3. Local models:
   - `ollama pull llama3.2:3b`
   - `ollama serve`
   - Install Piper and download a `.onnx` voice.
4. Env:
   - `cp .env.example .env`
   - Set `INBOUND_MODE=ai_first`
   - Set Twilio creds and `TWILIO_PHONE_NUMBER` in `+1XXXXXXXXXX` format.
   - Set `PIPER_MODEL_PATH`.
   - Keep `ROUTE_BACK_PHONE_NUMBER=` empty if you do not want live transfer now.
5. Run API:
   - `uvicorn app.main:app --host 0.0.0.0 --port 8000`
6. Expose API:
   - `ngrok http 8000`
   - Copy HTTPS URL and set `PUBLIC_BASE_URL=<that URL>` in `.env`, then restart API.
7. Twilio webhook:
   - Voice webhook URL: `POST https://<ngrok-domain>/voice/incoming`
8. Test call:
   - Call your Twilio number.
   - Check report: `./reports/call_report.xlsx`

## Report Columns

- `timestamp_utc`
- `call_sid`
- `caller_phone`
- `user_phone`
- `axial_code`
- `axial_description`
- `caller_transcript`
- `routed_to_user`

## Notes

- Free trial constraints apply on Twilio.
- Keep `uvicorn` and `ngrok` running during tests.
- Stop `ngrok` to close public access after testing.

## Webhook Security

This project validates Twilio webhook signatures on all `/voice/*` routes.

- Keep `TWILIO_VALIDATE_SIGNATURE=true` (recommended/default).
- Validation uses `X-Twilio-Signature` and your `TWILIO_AUTH_TOKEN`.
- If a request is not signed by Twilio, the API returns `403`.
- Set `TWILIO_VALIDATE_SIGNATURE=false` only for temporary local debugging with manual tools like `curl`.

## Latency Tuning

For faster and more stable responses in MVP calls:

- `TTS_MODE=twilio_say` (most reliable playback)
- `WHISPER_MODEL=tiny.en` (faster STT)
- `OLLAMA_MODEL=llama3.2:3b` (faster generation)
- `LLM_TIMEOUT_SECONDS=10` (prevents long hangs)
- `FAST_RESPONSE_MODE=true` (template-driven conversational responses)
- `RECORD_MAX_LENGTH_SECONDS=20` (shorter recordings, faster turn processing)
