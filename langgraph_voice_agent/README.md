# LangGraph Voice Agent (Independent Project)

This is a separate MVP using LangGraph workflow orchestration.
It does not depend on your existing app folder.

## What stays the same
- Twilio webhook paths are identical:
  - `POST /voice/incoming`
  - `POST /voice/speech-complete`

You can switch between old and new projects by changing only the base URL in Twilio.

## Quick Start
1. Create a new venv in this folder.
2. Install requirements:
   - `pip install -r requirements.txt`
3. Copy env file:
   - `cp .env.example .env`
4. Fill Twilio and base URL settings in `.env`.
5. Ensure Ollama is running and model is pulled.
6. Start server:
   - `uvicorn app.main:app --host 0.0.0.0 --port 8100 --reload`
7. Expose with ngrok:
   - `ngrok http 8100`
8. In Twilio number Voice webhook, set:
   - `https://<your-ngrok-domain>/voice/incoming`

## Notes
- This version uses a LangGraph workflow with intent routing + KB retrieval + response quality gate loop.
- Reports are saved to `reports/call_report_langgraph.xlsx`.
