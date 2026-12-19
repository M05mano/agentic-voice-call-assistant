from __future__ import annotations

import re

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import PlainTextResponse
from twilio.request_validator import RequestValidator
from twilio.twiml.voice_response import Gather, VoiceResponse

from app.config import settings
from app.kb import KnowledgeBase
from app.llm import OllamaClient
from app.reporting import ExcelReporter
from app.state import InMemoryCallStore
from app.workflow import LangGraphAgent

app = FastAPI(title="LangGraph Voice Agent MVP")

kb = KnowledgeBase(settings.knowledge_base_dir)
llm = OllamaClient(
    settings.ollama_url,
    settings.ollama_model,
    settings.llm_timeout_seconds,
    settings.ollama_keep_alive,
)
agent = LangGraphAgent(kb, llm, max_turns=settings.max_agent_turns)
reporter = ExcelReporter(settings.report_file_path)
call_store = InMemoryCallStore()


@app.on_event("startup")
async def startup_warmup() -> None:
    if not settings.enable_model_warmup:
        return
    try:
        llm.warmup()
    except Exception:
        # Keep service available even if warmup fails.
        return


def _humanize_for_speech(text: str) -> str:
    cleaned = " ".join((text or "").replace("\n", " ").split())
    cleaned = re.sub(r"\binfo@xsignon\.com\b", "info at x sign on dot com", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bxsignon\.com\b", "x sign on dot com", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bx[\s\-]*sign[\s\-]*on\b", "ecks sign on", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.replace("USB", "you ess bee")
    cleaned = cleaned.replace("VPN", "vee pee en")
    cleaned = cleaned.replace("MFA", "em eff ay")
    cleaned = cleaned.replace("Azure AD", "Azure Active Directory")
    return cleaned


def _say(response: VoiceResponse | Gather, text: str) -> None:
    response.say(_humanize_for_speech(text), voice=settings.twilio_tts_voice, language=settings.twilio_tts_language)


def _listen_prompt(response: VoiceResponse, prompt_text: str) -> None:
    gather = Gather(
        input="speech",
        action="/voice/speech-complete",
        method="POST",
        timeout=settings.speech_input_timeout_seconds,
        speech_timeout="auto",
        language="en-US",
        action_on_empty_result=True,
        hints="xsignon,x sign on,product overview,services,onboarding,usb key,security key,callback,pin,lockout,vpn,browser",
    )
    _say(gather, prompt_text)
    response.append(gather)


async def _validate_twilio_webhook(request: Request) -> None:
    if not settings.twilio_validate_signature:
        return
    if not settings.twilio_auth_token:
        raise HTTPException(status_code=500, detail="Twilio auth token not configured")

    signature = request.headers.get("X-Twilio-Signature", "").strip()
    if not signature:
        raise HTTPException(status_code=403, detail="Missing Twilio signature")

    form = await request.form()
    params = {key: str(value) for key, value in form.items()}

    if settings.public_base_url:
        query = f"?{request.url.query}" if request.url.query else ""
        url = f"{settings.public_base_url}{request.url.path}{query}"
    else:
        url = str(request.url)

    validator = RequestValidator(settings.twilio_auth_token)
    if validator.validate(url, params, signature):
        return

    if validator.validate(str(request.url), params, signature):
        return

    raise HTTPException(status_code=403, detail="Invalid Twilio signature")


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/voice/incoming", response_class=PlainTextResponse)
async def incoming_call(request: Request, CallSid: str = Form(...), From: str = Form(...)) -> str:
    await _validate_twilio_webhook(request)
    call_store.get_or_create(CallSid, From)
    response = VoiceResponse()
    _listen_prompt(
        response,
        "Hi, this is the XSignOn assistant. I can help with USB key sign-in support, product overview, or onboarding questions. What can I help you with today?",
    )
    return str(response)


@app.post("/voice/speech-complete", response_class=PlainTextResponse)
async def speech_complete(
    request: Request,
    CallSid: str = Form(...),
    From: str = Form(...),
    SpeechResult: str = Form(""),
) -> str:
    await _validate_twilio_webhook(request)
    context = call_store.get_or_create(CallSid, From)
    response = VoiceResponse()

    transcript = (SpeechResult or "").strip()
    if not transcript:
        _listen_prompt(
            response,
            "Take your time. I did not catch that clearly. Please say your question again in one sentence.",
        )
        return str(response)

    context.turns += 1
    context.transcripts.append(f"Caller: {transcript}")

    if context.awaiting_callback_details:
        context.awaiting_callback_details = False
        context.callback_requested = True
        reporter.append_row(
            call_sid=CallSid,
            caller_phone=From,
            axial_code="AX03",
            axial_description="New sign-on device request or product understanding query",
            caller_transcript=transcript,
        )
        _say(
            response,
            "Perfect, I have your callback details. Our team will reach out in your requested time window. Thank you for calling.",
        )
        response.hangup()
        call_store.delete(CallSid)
        return str(response)

    result = agent.answer(
        transcript,
        context.transcripts[-6:],
        session_id=CallSid,
        is_first_turn=context.turns <= 1,
    )
    context.transcripts.append(f"Agent: {result.text}")

    reporter.append_row(
        call_sid=CallSid,
        caller_phone=From,
        axial_code=result.axial_code,
        axial_description=result.axial_description,
        caller_transcript=transcript,
    )

    if result.text:
        _say(response, result.text)

    if result.next_action == "request_callback_details":
        context.awaiting_callback_details = True
        _listen_prompt(
            response,
            result.next_prompt or "Please share your name, company, and preferred callback time window.",
        )
        return str(response)

    if result.next_action == "end_call":
        response.hangup()
        call_store.delete(CallSid)
        return str(response)

    _listen_prompt(response, result.next_prompt or "Would you like help with anything else?")
    return str(response)
