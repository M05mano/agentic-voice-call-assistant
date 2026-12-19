from __future__ import annotations

import hashlib
import re
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from twilio.request_validator import RequestValidator
from twilio.twiml.voice_response import Dial, Gather, VoiceResponse

from app.agent import VoiceSupportAgent
from app.audio import PiperSynthesizer, Transcriber, download_recording
from app.axial import axial_by_code, classify_axial_code, is_product_overview_request, is_usb_signon_related
from app.config import settings
from app.kb import KnowledgeBase
from app.llm import OllamaClient
from app.reporting import ExcelReporter
from app.state import InMemoryCallStore

app = FastAPI(title="Agentic Voice Call Answering")

audio_root = Path("./audio")
audio_root.mkdir(parents=True, exist_ok=True)
app.mount("/audio", StaticFiles(directory=str(audio_root)), name="audio")

call_store = InMemoryCallStore()
kb = KnowledgeBase(settings.knowledge_base_dir)
llm = OllamaClient(
    settings.ollama_url,
    settings.ollama_model,
    timeout_seconds=settings.llm_timeout_seconds,
)
agent = VoiceSupportAgent(kb, llm)
reporter = ExcelReporter(settings.report_file_path)
transcriber = Transcriber(settings.whisper_model)
synthesizer = PiperSynthesizer(settings.piper_model_path, audio_dir=str(audio_root))


def _audio_url(path: Path) -> str:
    return f"{settings.public_base_url}/audio/{path.name}"


def _synth_url(text: str, key_prefix: str) -> str:
    key = f"{key_prefix}:{hashlib.sha1(text.encode('utf-8')).hexdigest()}"
    wav = synthesizer.synthesize(text=text, cache_key=key)
    return _audio_url(wav)


def _humanize_for_speech(text: str) -> str:
    cleaned = " ".join((text or "").replace("\n", " ").split())
    cleaned = cleaned.replace(" - ", ", ")
    # Protect product name before generic sign-on normalization.
    product_token = "__XSIGNON__"
    xsignon_email_token = "__XSIGNON_EMAIL__"
    xsignon_domain_token = "__XSIGNON_DOMAIN__"
    signon_device_token = "__SIGNON_DEVICE__"
    usb_signon_token = "__USB_SIGNON__"
    cleaned = re.sub(r"\binfo@xsignon\.com\b", xsignon_email_token, cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bxsignon\.com\b", xsignon_domain_token, cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bx[\s\-]*sign[\s\-]*on\b", product_token, cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bsign[\s\-]*on device\b", signon_device_token, cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bUSB key sign[\s\-]*on\b", usb_signon_token, cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.replace("sign-on", "sign in")
    cleaned = cleaned.replace("sign on", "sign in")
    cleaned = cleaned.replace(product_token, "ecks sign on")
    cleaned = cleaned.replace(xsignon_email_token, "info at x sign on dot com")
    cleaned = cleaned.replace(xsignon_domain_token, "x sign on dot com")
    cleaned = cleaned.replace(signon_device_token, "sign on device")
    cleaned = cleaned.replace(usb_signon_token, "USB key sign on")
    # Expand common acronyms into natural spoken forms.
    cleaned = re.sub(r"\bUSB\b", "you ess bee", cleaned)
    cleaned = re.sub(r"\bMFA\b", "em eff ay", cleaned)
    cleaned = re.sub(r"\bVPN\b", "vee pee en", cleaned)
    cleaned = cleaned.replace("Azure AD", "Azure Active Directory")
    cleaned = cleaned.replace("AX01", "issue type one")
    cleaned = cleaned.replace("AX02", "issue type two")
    cleaned = cleaned.replace("AX03", "issue type three")
    cleaned = cleaned.replace("AX04", "issue type four")
    cleaned = cleaned.replace("AX05", "issue type five")
    return cleaned


def _speech_chunks(text: str) -> list[str]:
    # Preserve coherent delivery; split only when the text is long enough to risk rushed output.
    if len(text) <= 360:
        return [text]

    sentences = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text) if p.strip()]
    if not sentences:
        return [text]

    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        candidate = sentence if not current else f"{current} {sentence}"
        if len(candidate) <= 360:
            current = candidate
            continue
        if current:
            chunks.append(current)
        current = sentence

    if current:
        chunks.append(current)

    return chunks if chunks else [text]


def _append_speech(container: VoiceResponse | Gather, text: str, key_prefix: str) -> None:
    spoken = _humanize_for_speech(text)
    # twilio_say is the most reliable for call playback in quick MVP testing.
    if settings.tts_mode == "twilio_say":
        for chunk in _speech_chunks(spoken):
            container.say(chunk, voice=settings.twilio_tts_voice, language=settings.twilio_tts_language)
        return

    # piper_audio mode: prefer local open-source TTS; fall back to Twilio Say if playback fails.
    try:
        for idx, chunk in enumerate(_speech_chunks(spoken), start=1):
            container.play(_synth_url(chunk, f"{key_prefix}:{idx}"))
    except Exception:
        for chunk in _speech_chunks(spoken):
            container.say(chunk, voice=settings.twilio_tts_voice, language=settings.twilio_tts_language)


def _listen_prompt(response: VoiceResponse, prompt_text: str, call_sid: str) -> None:
    gather = Gather(
        input="speech",
        action="/voice/speech-complete",
        method="POST",
        speech_timeout="auto",
        language="en-US",
        action_on_empty_result=True,
        hints="xsignon,x sign on,ecks sign on,product overview,services,onboarding,usb key,security key,callback",
    )
    _append_speech(gather, prompt_text, f"prompt:{call_sid}")
    response.append(gather)


def _append_report(
    *,
    call_sid: str,
    caller_phone: str,
    axial_code: str,
    axial_description: str,
    caller_transcript: str,
    routed_to_user: bool,
) -> None:
    reporter.append_row(
        call_sid=call_sid,
        caller_phone=caller_phone,
        user_phone=settings.user_phone_number,
        axial_code=axial_code,
        axial_description=axial_description,
        caller_transcript=caller_transcript,
        routed_to_user=routed_to_user,
    )


CALLBACK_INTENT_KEYWORDS: tuple[str, ...] = (
    "schedule a callback",
    "schedule callback",
    "call me back",
    "callback",
    "follow up",
    "follow-up",
    "have someone call",
    "sales call",
)


def _wants_callback(text: str) -> bool:
    normalized = text.lower()
    return any(keyword in normalized for keyword in CALLBACK_INTENT_KEYWORDS)


AFFIRMATIVE_CALLBACK_WORDS: tuple[str, ...] = (
    "yes",
    "yeah",
    "sure",
    "please do",
    "okay",
    "ok",
    "sounds good",
    "go ahead",
)


def _is_affirmative_callback_response(text: str) -> bool:
    normalized = " ".join(text.lower().split())
    return any(token in normalized for token in AFFIRMATIVE_CALLBACK_WORDS)


NEGATIVE_CALLBACK_WORDS: tuple[str, ...] = (
    "no",
    "no thanks",
    "not now",
    "maybe later",
    "nope",
    "that's all",
    "thats all",
    "not needed",
    "no callback",
)


def _declines_callback(text: str) -> bool:
    normalized = " ".join(text.lower().split())
    return any(token in normalized for token in NEGATIVE_CALLBACK_WORDS)


ERROR_INTENT_KEYWORDS: tuple[str, ...] = (
    "error",
    "fails",
    "failed",
    "failure",
    "issue",
    "problem",
    "not working",
    "does not work",
    "can't",
    "cannot",
    "stuck",
)


def _mentions_error(text: str) -> bool:
    normalized = " ".join(text.lower().split())
    return any(token in normalized for token in ERROR_INTENT_KEYWORDS)


END_CALL_WORDS: tuple[str, ...] = (
    "that's all",
    "thats all",
    "that is all",
    "no that's all",
    "no thats all",
    "no that is all",
    "nothing else",
    "all good",
    "goodbye",
    "bye",
    "you can end the call",
    "end the call",
)


CONTINUE_WORDS: tuple[str, ...] = (
    "continue",
    "one more",
    "i have another",
    "yes",
    "yeah",
    "sure",
    "go ahead",
)


def _wants_to_end_call(text: str) -> bool:
    normalized = " ".join(text.lower().split())
    return any(token in normalized for token in END_CALL_WORDS)


def _wants_to_continue(text: str) -> bool:
    normalized = " ".join(text.lower().split())
    return any(token in normalized for token in CONTINUE_WORDS)


SUMMARY_INTENT_KEYWORDS: tuple[str, ...] = (
    "summarize what you logged",
    "summarize what was logged",
    "summarize the call",
    "what did you log",
    "what have you logged",
    "summary of this call",
    "summarize this call",
)


def _wants_call_summary(text: str) -> bool:
    normalized = " ".join(text.lower().split())
    return any(token in normalized for token in SUMMARY_INTENT_KEYWORDS)


FOLLOW_UP_PREFIXES: tuple[str, ...] = (
    "and ",
    "also ",
    "what about",
    "how about",
    "tell me more",
    "can you explain more",
    "can you elaborate",
    "more on that",
    "on that",
)


def _is_followup_query(text: str) -> bool:
    normalized = " ".join(text.lower().split())
    if any(normalized.startswith(prefix) for prefix in FOLLOW_UP_PREFIXES):
        return True
    tokens = normalized.split()
    if len(tokens) <= 6 and any(token in {"that", "this", "same", "again"} for token in tokens):
        return True
    return False


def _conversation_bridge(context, axial_code: str, transcript: str) -> str:
    if context.turns <= 1:
        return ""
    if context.last_axial_code and context.last_axial_code != axial_code:
        # Topic-shift bridge: occasional and varied, not every turn.
        if context.turns - context.last_bridge_turn < 3:
            return ""
        options = ("Got it, switching gears. ", "Understood, moving to that. ")
        candidate = options[(context.turns // 2) % len(options)]
        if candidate == context.last_bridge_text:
            candidate = options[(options.index(candidate) + 1) % len(options)]
        context.last_bridge_text = candidate
        context.last_bridge_turn = context.turns
        return candidate
    if context.last_axial_code and context.last_axial_code == axial_code and _is_followup_query(transcript):
        # Same-topic bridge: sparse to avoid repetitive cadence.
        if context.turns - context.last_bridge_turn < 4:
            return ""
        options = ("Good follow-up. ", "Makes sense. ")
        candidate = options[(context.turns // 3) % len(options)]
        if candidate == context.last_bridge_text:
            candidate = options[(options.index(candidate) + 1) % len(options)]
        context.last_bridge_text = candidate
        context.last_bridge_turn = context.turns
        return candidate
    return ""


AX03_INTRO_PREFIXES: tuple[str, ...] = (
    "Absolutely. ",
    "Happy to walk you through it. ",
    "Good question. ",
    "Sure, here is the quick view. ",
)


def _dedupe_answer_intro(answer: str, axial_code: str, bridge: str) -> str:
    if bridge.startswith("Understood") and answer.startswith("Understood. "):
        answer = answer[len("Understood. ") :].lstrip()
    if bridge.startswith("Got it") and answer.startswith("Got it. "):
        answer = answer[len("Got it. ") :].lstrip()
    if not bridge or axial_code != "AX03":
        return answer
    for prefix in AX03_INTRO_PREFIXES:
        if answer.startswith(prefix):
            return answer[len(prefix) :].strip()
    return answer


def _next_prompt_text(context, axial_code: str) -> str:
    if context.callback_requested or context.awaiting_callback_details:
        return "Please share your callback details when you are ready."
    if context.callback_offered:
        return "What would you like help with next?"
    if axial_code == "AX03":
        return "I can also help with onboarding, pilot planning, or callback scheduling. What would you like next?"
    if axial_code in {"AX01", "AX02", "AX04"}:
        return "Would you like to run the next troubleshooting step, or ask another question?"
    return "Would you like help with anything else?"


def _declines_callback_only(text: str) -> bool:
    normalized = " ".join(text.lower().split())
    if not _declines_callback(normalized):
        return False
    # If caller declines callback but also asks a concrete question, do not short-circuit the response.
    continuation_markers = (
        "just",
        "also",
        "and",
        "but",
        "explain",
        "overview",
        "service",
        "compatib",
        "usb",
        "pin",
        "compliance",
        "?",
    )
    return not any(marker in normalized for marker in continuation_markers)


def _no_kb_fallback_response() -> str:
    return (
        "Sorry, I do not have an answer for that query right now. I will make sure you get a callback from one of "
        "our service representatives. Thank you for calling."
    )


def _ax05_kb_faq_answer(transcript: str) -> str:
    normalized = " ".join(transcript.lower().split())

    if any(token in normalized for token in ("pricing", "price", "cost", "quote")):
        return (
            "I cannot provide pricing details on this line, but I can schedule a callback with our sales team so "
            "you get exact pricing and package options."
        )

    if any(
        token in normalized
        for token in ("worked yesterday", "failed today", "stopped working", "used to work", "worked before")
    ):
        return (
            "If it worked before and failed recently, first confirm whether this is one user or multiple users, then "
            "reinsert the key, retry once, and capture the exact error text and time of failure so we can isolate "
            "whether this is device, credential, or policy related."
        )

    if any(token in normalized for token in ("contact", "phone", "email")):
        return (
            "You can reach XSignOn at info@xsignon.com or call 469-897-9393. If you want, I can also capture your "
            "details now for a follow-up."
        )

    if any(token in normalized for token in ("qualify", "qualification", "triage")):
        return (
            "Before escalation, ask which system they are signing into, the exact error text, what key type they are using, "
            "and whether this worked before or never worked."
        )

    if any(token in normalized for token in ("escalation", "escalate", "evidence", "collect", "capture")):
        return (
            "For escalation, capture the caller phone number, affected platform, exact error message, key type or model, "
            "and the last known successful sign-in time."
        )

    if any(
        token in normalized
        for token in (
            "supported environments",
            "do you support",
            "environment",
            "environments",
            "azure ad",
            "hybrid directory",
            "hybrid directories",
            "passwordless",
            "fido2",
        )
    ):
        return (
            "XSignOn is positioned for Windows and Linux endpoints, Azure AD and hybrid directory environments, and "
            "VPN or workforce sign-in channels with hardware-backed authentication support."
        )

    return ""


def _kb_grounded_answer(chunks) -> str:
    if not chunks:
        return ""

    def clean(text: str) -> str:
        lines = (text or "").splitlines()
        kept: list[str] = []
        for raw in lines:
            line = raw.strip()
            if not line:
                continue
            if line.startswith("#"):
                continue
            line = re.sub(r"^\d+\)\s*", "", line)
            line = re.sub(r"^[-*]\s*", "", line)
            line = line.strip().strip('"')
            lower = line.lower()
            if not line:
                continue
            if lower.startswith(
                (
                    "when caller asks",
                    "use these in order",
                    "ask in this order",
                    "template",
                    "mvp test question coverage",
                )
            ):
                continue
            if line.endswith(":") and len(line.split()) <= 8:
                continue
            kept.append(line)
            if len(kept) >= 2:
                break
        return " ".join(kept).strip()

    parts: list[str] = []
    for chunk in chunks[:2]:
        snippet = clean(getattr(chunk, "text", ""))
        if not snippet:
            continue
        parts.append(snippet)
        if len(" ".join(parts)) >= 280:
            break

    if not parts:
        return ""

    combined = " ".join(parts)
    if len(combined) > 420:
        combined = combined[:420].rsplit(" ", 1)[0] + "."
    return f"Here is what I can share right now: {combined}"


def _call_summary_response(context) -> str:
    topic = context.last_axial_description or "general inquiry"
    callback_state = (
        "Callback requested."
        if context.callback_requested or context.awaiting_callback_details
        else "No callback requested yet."
    )
    return (
        f"I have logged your call under {topic}. I also saved your most recent request notes and phone number for "
        f"follow-up. {callback_state}"
    )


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

    # Fallback for proxy/host-header differences.
    if validator.validate(str(request.url), params, signature):
        return

    raise HTTPException(status_code=403, detail="Invalid Twilio signature")


def _ax03_sales_answer(transcript: str, turn: int) -> str:
    normalized = transcript.lower()
    intros = (
        "Absolutely.",
        "Happy to walk you through it.",
        "Good question.",
        "Sure, here is the quick view.",
    )
    intro = intros[(max(turn, 1) - 1) % len(intros)]

    if any(token in normalized for token in ("azure ad", "hybrid identity", "hybrid directory", "hybrid directories")):
        return (
            f"{intro} Yes, XSignOn supports Azure Active Directory and hybrid identity environments. "
            "A typical onboarding path is a scoped pilot first, then policy validation, then broader rollout."
        )

    if "pilot" in normalized and any(token in normalized for token in ("how long", "timeline", "duration")):
        return (
            f"{intro} Pilot timelines depend on environment complexity, but the usual path is a short scoped pilot "
            "with a small user group, then validation and scale once policy checks pass."
        )

    if ("request" in normalized and any(token in normalized for token in ("key", "keys", "device", "devices"))) or (
        "pilot" in normalized and any(ch.isdigit() for ch in normalized)
    ):
        return (
            f"{intro} Absolutely, we can start that request. Please share your target user count, systems in scope, "
            "and rollout timeline, and I can capture it for onboarding follow-up."
        )

    if any(token in normalized for token in ("sample", "device request", "new device", "quote", "pricing", "buy")):
        return (
            f"{intro} For a new sign-on device request, we usually start with your team size, target systems, and "
            "security policy baseline, then provide a pilot-ready recommendation with rollout steps."
        )

    if any(token in normalized for token in ("service", "services", "support", "onboarding", "implementation")):
        return (
            f"{intro} We provide onboarding design, pilot execution, policy tuning, admin enablement, and rollout "
            "support across endpoints, VPN, and hybrid identity environments."
        )
    if any(token in normalized for token in ("compliance", "audit", "benefit", "benefits")):
        return (
            f"{intro} XSignOn improves compliance posture by enforcing stronger authentication policy, reducing password "
            "risk, and giving cleaner audit visibility across workforce sign-in flows."
        )

    return (
        f"{intro} XSignOn helps organizations deliver safer sign-in with hardware-backed authentication, reduced "
        "password risk, and stronger compliance visibility. Most teams start with a short pilot and then scale."
    )


def _ax04_compatibility_answer(transcript: str) -> str:
    normalized = transcript.lower()

    has_os = any(
        token in normalized
        for token in ("windows 11", "windows 10", "windows", "macos", "mac os", "linux", "ubuntu")
    )
    has_target = any(
        token in normalized
        for token in ("vpn", "windows login", "cloud app", "entra", "azure ad", "okta")
    )
    has_browser = any(token in normalized for token in ("chrome", "edge", "firefox", "safari"))
    has_error = _mentions_error(transcript)
    asks_browser_support = "browser" in normalized or any(
        token in normalized for token in ("chrome", "edge", "firefox", "safari")
    )

    if asks_browser_support:
        response = (
            "For web sign-in flows, Chrome and Edge are the most common supported paths. Firefox or Safari support "
            "can depend on policy and connector setup."
        )
        if has_target:
            response += " Share your browser version and target app, and I can confirm quickly."
        else:
            response += " Tell me whether this is cloud app, VPN, or Windows login so I can confirm quickly."
        return response

    if has_os and has_target:
        response = (
            "Yes, that setup is commonly supported. The next check is to verify USB key middleware is active on the endpoint, "
            "confirm the target authentication policy is mapped correctly, and run one guided sign-in test."
        )
        if has_error:
            response += " Please share the exact error text and I can give the precise fix."
        elif not has_browser and "cloud app" in normalized:
            response += " If this is a web flow, tell me the browser name and version so I can narrow it further."
        else:
            response += " If anything fails in that test, I can troubleshoot it step by step."
        return response

    missing: list[str] = []
    if not has_os:
        missing.append("operating system and version")
    if not has_target:
        missing.append("target sign-in system (VPN, Windows login, or cloud app)")
    if not missing:
        return (
            "This looks like a compatibility path. Please share the exact error text on the next attempt and I will give "
            "the exact next check."
        )

    joined = " and ".join(missing)
    return f"Understood. Please confirm your {joined}, and I will give the exact next check."


def _ax02_pin_answer(transcript: str) -> str:
    normalized = transcript.lower()

    if any(token in normalized for token in ("lockout", "locked", "unlock", "account locked")):
        return (
            "Sure, here is the lockout check. First, confirm in your identity admin console whether the account is "
            "currently locked. If it is locked, perform one unlock action or wait for the lockout window, then retry "
            "a single PIN attempt. If it fails again, share the exact error text and timestamp and I can guide the next step."
        )

    if any(token in normalized for token in ("forgot pin", "reset pin", "pin reset")):
        return (
            "Understood. For PIN reset, validate user identity in your admin workflow, reset the credential once, and "
            "have the user set a new PIN on next sign-in. Then run one clean login test and share any exact error text."
        )

    return (
        "Understood. Please confirm the exact sign-on error and retry the PIN carefully once. "
        "If there were repeated attempts, your account may be temporarily locked. "
        "Do you want guidance for a lockout check next?"
    )


def _fast_answer(transcript: str, axial_code: str, turn: int = 1) -> str:
    if axial_code == "AX01":
        return (
            "I can help with that. Please unplug and reconnect the USB key, then try a different USB port. "
            "After that, tell me if your device now detects the key."
        )
    if axial_code == "AX02":
        return _ax02_pin_answer(transcript)
    if axial_code == "AX03":
        if settings.sales_persona_mode:
            return _ax03_sales_answer(transcript, turn)
        return (
            "XSignOn helps organizations modernize sign-in with hardware-backed security, stronger MFA, and clearer "
            "audit visibility. Most teams use it for employee login, endpoint and VPN access, and hybrid identity "
            "environments. A typical start is a short pilot, then a guided rollout once policies are validated."
        )
    if axial_code == "AX04":
        return _ax04_compatibility_answer(transcript)
    # AX05 and unknown cases can use LLM if enabled.
    return (
        "Thanks for sharing that. Please tell me the exact error text and which system you are signing into "
        "so I can give the next troubleshooting step."
    )


def _handle_user_transcript(context, response: VoiceResponse, call_sid: str, caller_phone: str, transcript: str) -> str:
    context.turns += 1
    context.transcripts.append(f"Caller: {transcript}")
    declined_callback_in_turn = _declines_callback(transcript)

    if context.close_confirmation_pending:
        if _wants_to_end_call(transcript):
            _append_speech(
                response,
                "Perfect. Thanks for calling. I have logged this interaction, and our team can follow up if needed.",
                f"closing-confirmed:{call_sid}:{context.turns}",
            )
            response.hangup()
            call_store.delete(call_sid)
            return str(response)
        # If caller continues with any question, clear close confirmation and proceed normally.
        context.close_confirmation_pending = False

    if context.awaiting_callback_details:
        context.awaiting_callback_details = False
        context.callback_requested = True
        context.callback_offered = False
        _append_report(
            call_sid=call_sid,
            caller_phone=caller_phone,
            axial_code="AX03",
            axial_description="New sign-on device request or product understanding query",
            caller_transcript=transcript,
            routed_to_user=False,
        )
        _append_speech(
            response,
            "Perfect, I have your callback details. Our onboarding team will reach out in your requested window, "
            "and you should hear back from the company soon.",
            f"callback-confirm:{call_sid}:{context.turns}",
        )
        response.hangup()
        call_store.delete(call_sid)
        return str(response)

    if context.callback_offered and _declines_callback_only(transcript):
        context.callback_offered = False
        _append_speech(
            response,
            "No problem at all. If you want a callback later, I can set it up anytime. What else can I help you with?",
            f"callback-declined:{call_sid}:{context.turns}",
        )
        _listen_prompt(response, "What else can I help you with right now?", call_sid)
        return str(response)

    if _wants_call_summary(transcript):
        answer = _call_summary_response(context)
        context.transcripts.append(f"Agent: {answer}")
        _append_report(
            call_sid=call_sid,
            caller_phone=caller_phone,
            axial_code=context.last_axial_code or "AX05",
            axial_description=context.last_axial_description or "General or out-of-scope request",
            caller_transcript=transcript,
            routed_to_user=False,
        )
        _append_speech(response, answer, f"summary:{call_sid}:{context.turns}")
        _listen_prompt(response, "Would you like help with anything else?", call_sid)
        return str(response)

    axial = classify_axial_code(transcript)
    if is_product_overview_request(transcript):
        axial = axial_by_code("AX03")
    else:
        normalized_intent = " ".join(transcript.lower().split())
        if axial.code == "AX05" and is_usb_signon_related(transcript):
            if any(
                token in normalized_intent
                for token in (
                    "pin",
                    "forgot",
                    "fails",
                    "failed",
                    "cannot",
                    "can't",
                    "unable",
                    "locked",
                    "lockout",
                    "attempt",
                    "tries",
                    "credential",
                    "authentication",
                )
            ):
                axial = axial_by_code("AX02")
    if axial.code == "AX05" and context.last_axial_code in {"AX01", "AX02", "AX03", "AX04"} and _is_followup_query(transcript):
        # Preserve conversational continuity for short follow-up questions.
        axial = axial_by_code(context.last_axial_code)

    if (
        (_wants_callback(transcript) and not declined_callback_in_turn)
        or (context.callback_offered and _is_affirmative_callback_response(transcript))
    ):
        context.callback_requested = True
        context.awaiting_callback_details = True
        context.callback_offered = False
        _append_report(
            call_sid=call_sid,
            caller_phone=caller_phone,
            axial_code=axial.code,
            axial_description=axial.description,
            caller_transcript=transcript,
            routed_to_user=False,
        )
        _listen_prompt(
            response,
            "Absolutely. Please share your name, company, and your preferred callback time window.",
            call_sid,
        )
        return str(response)

    if context.callback_offered:
        # User continued with another question instead of answering callback prompt.
        context.callback_offered = False

    kb_chunks = kb.retrieve(transcript, k=2)

    route_enabled = bool(settings.route_back_phone_number)
    should_route = (
        route_enabled
        and is_usb_signon_related(transcript)
        and axial.code in {"AX01", "AX02", "AX04"}
    )
    if should_route:
        _append_report(
            call_sid=call_sid,
            caller_phone=caller_phone,
            axial_code=axial.code,
            axial_description=axial.description,
            caller_transcript=transcript,
            routed_to_user=True,
        )
        _append_speech(
            response,
            "This sounds like a support issue that needs live help. I am connecting you to the owner now.",
            f"transfer-msg:{call_sid}:{context.turns}",
        )
        dial = Dial(
            action="/voice/transfer-status",
            method="POST",
            timeout=settings.transfer_retry_timeout_seconds,
        )
        dial.number(settings.route_back_phone_number)
        response.append(dial)
        return str(response)

    end_call_after_answer = False

    if axial.code in {"AX01", "AX02", "AX03", "AX04"}:
        # Keep common support/product responses deterministic and conversational.
        answer = _fast_answer(transcript, axial.code, context.turns)
    else:
        # AX05: answer from KB if relevant; otherwise use callback fallback.
        answer = _ax05_kb_faq_answer(transcript)
        if not answer:
            answer = _kb_grounded_answer(kb_chunks)
        if not answer:
            answer = _no_kb_fallback_response()
            context.callback_requested = False
            end_call_after_answer = True

    bridge = _conversation_bridge(context, axial.code, transcript)
    answer = _dedupe_answer_intro(answer, axial.code, bridge)
    if bridge:
        answer = f"{bridge}{answer}"

    context.last_axial_code = axial.code
    context.last_axial_description = axial.description

    if (
        axial.code == "AX03"
        and not context.callback_requested
        and not context.awaiting_callback_details
        and not declined_callback_in_turn
        and context.callback_offer_count == 0
    ):
        callback_line = "If you want, I can also schedule a callback with our onboarding team."
        if settings.sales_persona_mode:
            callback_line = (
                "If you want, I can schedule a callback right now and you should hear back from the company soon."
            )
        answer = f"{answer} {callback_line}"
        context.callback_offered = True
        context.callback_offer_count += 1

    context.transcripts.append(f"Agent: {answer}")
    _append_report(
        call_sid=call_sid,
        caller_phone=caller_phone,
        axial_code=axial.code,
        axial_description=axial.description,
        caller_transcript=transcript,
        routed_to_user=False,
    )
    _append_speech(response, answer, f"answer:{call_sid}:{context.turns}")

    if axial.code == "AX05" and end_call_after_answer:
        response.hangup()
        call_store.delete(call_sid)
        return str(response)

    if (
        context.turns >= settings.max_agent_turns
        and not context.awaiting_callback_details
        and context.close_offer_count == 0
    ):
        context.close_confirmation_pending = True
        context.close_offer_count += 1
        _listen_prompt(
            response,
            "Would you like anything else, or should I wrap up this call?",
            call_sid,
        )
        return str(response)

    _listen_prompt(response, _next_prompt_text(context, axial.code), call_sid)
    return str(response)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/voice/incoming", response_class=PlainTextResponse)
async def incoming_call(
    request: Request,
    CallSid: str = Form(...),
    From: str = Form(...),
) -> str:
    await _validate_twilio_webhook(request)
    context = call_store.get_or_create(CallSid, From)
    response = VoiceResponse()

    if settings.inbound_mode in {"ai_first", "carrier_no_answer_forward"}:
        _listen_prompt(
            response,
            "Hi, this is the support assistant. I can help with USB key support, product overview, or onboarding questions. What can I help you with today?",
            context.call_sid,
        )
        return str(response)

    # direct_twilio mode
    dial = Dial(
        action="/voice/dial-status",
        method="POST",
        timeout=settings.user_ring_timeout_seconds,
    )
    dial.number(settings.user_phone_number)
    response.append(dial)
    _listen_prompt(
        response,
        "I could not connect to the owner right now. Please tell me your USB key sign-on issue.",
        context.call_sid,
    )
    return str(response)


@app.post("/voice/dial-status", response_class=PlainTextResponse)
async def dial_status(
    request: Request,
    CallSid: str = Form(...),
    From: str = Form(...),
    DialCallStatus: str = Form(...),
) -> str:
    await _validate_twilio_webhook(request)
    context = call_store.get_or_create(CallSid, From)
    response = VoiceResponse()
    if DialCallStatus == "completed":
        response.hangup()
        call_store.delete(CallSid)
        return str(response)

    _listen_prompt(
        response,
        "The owner is unavailable. I can help with USB key sign-on support. Please describe the issue.",
        context.call_sid,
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
            "I did not catch that. Please say your request again in one short sentence.",
            CallSid,
        )
        return str(response)

    return _handle_user_transcript(context, response, CallSid, From, transcript)


@app.post("/voice/recording-complete", response_class=PlainTextResponse)
async def recording_complete(
    request: Request,
    CallSid: str = Form(...),
    From: str = Form(...),
    RecordingUrl: str = Form(...),
    RecordingDuration: str = Form("0"),
) -> str:
    await _validate_twilio_webhook(request)
    context = call_store.get_or_create(CallSid, From)
    response = VoiceResponse()

    try:
        wav_path = download_recording(
            RecordingUrl,
            out_dir=Path("./recordings"),
            auth=(settings.twilio_account_sid, settings.twilio_auth_token),
        )
        transcript = transcriber.transcribe_file(wav_path).strip()
    except Exception:
        _append_speech(
            response,
            "I hit a technical issue processing that message. Please call again in a moment.",
            f"processing-error:{CallSid}",
        )
        response.hangup()
        call_store.delete(CallSid)
        return str(response)

    if not transcript:
        try:
            duration_seconds = int(float(RecordingDuration))
        except ValueError:
            duration_seconds = 0
        if duration_seconds <= 1:
            _listen_prompt(
                response,
                "I did not catch your voice. Please speak after the beep for at least three seconds.",
                CallSid,
            )
        else:
            _listen_prompt(
                response,
                "I could not transcribe that clearly. Please speak slowly and include the exact error text.",
                CallSid,
            )
        return str(response)

    return _handle_user_transcript(context, response, CallSid, From, transcript)


@app.post("/voice/transfer-status", response_class=PlainTextResponse)
async def transfer_status(
    request: Request,
    CallSid: str = Form(...),
    From: str = Form(...),
    DialCallStatus: str = Form(...),
) -> str:
    await _validate_twilio_webhook(request)
    context = call_store.get_or_create(CallSid, From)
    response = VoiceResponse()
    if DialCallStatus == "completed":
        response.hangup()
        call_store.delete(CallSid)
        return str(response)

    _listen_prompt(
        response,
        "I could not connect you right now. Please share your exact USB key error for callback.",
        context.call_sid,
    )
    return str(response)
