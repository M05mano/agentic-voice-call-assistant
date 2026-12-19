from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TypedDict

from langgraph.graph import END, StateGraph

try:
    from langgraph.checkpoint.memory import MemorySaver
except Exception:  # pragma: no cover
    MemorySaver = None

from app.kb import KnowledgeBase
from app.llm import OllamaClient


@dataclass(frozen=True)
class AgentResult:
    text: str
    axial_code: str
    axial_description: str
    next_action: str
    next_prompt: str


class GraphState(TypedDict, total=False):
    query: str
    history: list[str]
    pending_queries: list[str]
    is_first_turn: bool

    intent: str
    axial_code: str
    axial_description: str

    kb_snippets: list[str]
    response: str
    revision_count: int

    wants_callback: bool

    turn_count: int
    last_intent: str
    last_bridge_text: str
    last_bridge_turn: int

    next_action: str
    next_prompt: str
    last_next_prompt: str
    last_opening_prefix: str


AXIAL_DESCRIPTIONS = {
    "AX01": "USB key not detected by device",
    "AX02": "PIN, certificate, or credential failure",
    "AX03": "New sign-on device request or product understanding query",
    "AX04": "Operating system or browser compatibility issue",
    "AX05": "General or out-of-scope request",
}

AX03_INTRO_PREFIXES: tuple[str, ...] = (
    "Absolutely. ",
    "Happy to walk you through it. ",
    "Good question. ",
    "Sure, here is the quick view. ",
)

FOLLOW_UP_PROMPTS: tuple[str, ...] = (
    "Does that answer your question, or would you like help with anything else?",
    "Would you like to ask another question?",
    "Can I help with anything else today?",
    "Any other question I can help with?",
)

TROUBLESHOOT_FOLLOW_UP_PROMPTS: tuple[str, ...] = (
    "Would you like to try the next step, or ask another question?",
    "Does that help, or should we run one more check?",
    "Can I help with anything else today?",
    "Would you like to continue troubleshooting, or ask something else?",
)

CALLBACK_DETAIL_PROMPTS: tuple[str, ...] = (
    "Please share your name, company, and preferred callback time window.",
    "Sure, please tell me your name, company, and the best time window for a callback.",
)

WRAP_UP_PROMPTS: tuple[str, ...] = (
    "Would you like anything else, or should I wrap up this call?",
    "Do you have any other question, or should I close this call now?",
)

OPENING_PREFIXES: dict[str, tuple[str, ...]] = {
    "AX01": ("I can help with that. ", "Got it. ", "Understood. "),
    "AX02": ("I understand. ", "Got it. ", "I can help with that. "),
    "AX03": ("Absolutely. ", "Sure. ", "Happy to help. "),
    "AX04": ("Got it. ", "Understood. ", "I can help with that. "),
    "AX05": ("Sure. ", "Understood. ", "I can help with that. "),
}

FOLLOWUP_TAIL_MARKERS: tuple[str, ...] = (
    "anything else",
    "another question",
    "does that answer",
    "can i help with",
    "would you like to ask",
    "would you like help with",
    "is there something else",
)


def _contains_any(text: str, words: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(word in lowered for word in words)


def _is_followup_query(text: str) -> bool:
    normalized = " ".join(text.lower().split())
    prefixes = (
        "and ",
        "also ",
        "what about",
        "how about",
        "tell me more",
        "can you elaborate",
        "more on that",
        "on that",
    )
    if any(normalized.startswith(prefix) for prefix in prefixes):
        return True
    tokens = normalized.split()
    if len(tokens) <= 6 and any(token in {"that", "this", "same", "again"} for token in tokens):
        return True
    return False


def _wants_callback(text: str) -> bool:
    normalized = text.lower()
    keywords = (
        "schedule a callback",
        "schedule callback",
        "call me back",
        "callback",
        "follow up",
        "follow-up",
    )
    return any(k in normalized for k in keywords)


def _declines_callback(text: str) -> bool:
    normalized = " ".join(text.lower().split())
    negatives = (
        "no callback",
        "no thanks",
        "not now",
        "maybe later",
        "nope",
        "that's all",
        "thats all",
    )
    return any(k in normalized for k in negatives)


class LangGraphAgent:
    def __init__(self, kb: KnowledgeBase, llm: OllamaClient, max_turns: int = 8) -> None:
        self.kb = kb
        self.llm = llm
        self.max_turns = max_turns
        self.memory = MemorySaver() if MemorySaver else None
        self.graph = self._build_graph()

    def _update_turn_context(self, state: GraphState) -> GraphState:
        turn_count = int(state.get("turn_count") or 0) + 1
        return {"turn_count": turn_count, "revision_count": 0}

    def _prepare_next_turn(self, state: GraphState) -> GraphState:
        pending = list(state.get("pending_queries") or [])
        if not pending:
            return {}

        next_query = pending[0].strip()
        rest = pending[1:]

        history = list(state.get("history") or [])
        prior_query = (state.get("query") or "").strip()
        prior_response = (state.get("response") or "").strip()
        if prior_query:
            history.append(f"User: {prior_query}")
        if prior_response:
            history.append(f"Agent: {prior_response}")

        return {
            "query": next_query,
            "pending_queries": rest,
            "history": history,
        }

    def _route_intent(self, state: GraphState) -> GraphState:
        query = state["query"].lower()
        wants_callback = _wants_callback(query) and not _declines_callback(query)

        if _contains_any(query, ("usb key", "not detected", "not recognized", "not seeing", "port")):
            code = "AX01"
        elif _contains_any(
            query,
            (
                "pin",
                "forgot",
                "locked",
                "lockout",
                "authentication failed",
                "sign-on fails",
                "sign in fails",
                "cannot sign in",
                "failed",
                "credential",
            ),
        ):
            code = "AX02"
        elif _contains_any(
            query,
            (
                "overview",
                "services",
                "onboarding",
                "pilot",
                "trial",
                "poc",
                "proof of concept",
                "set up",
                "setup",
                "rollout",
                "pricing",
                "quote",
                "xsignon",
                "benefits",
                "compliance",
                "azure ad",
                "hybrid",
            ),
        ):
            code = "AX03"
        elif _contains_any(
            query,
            (
                "windows",
                "mac",
                "linux",
                "browser",
                "vpn",
                "compatibility",
                "cloud app",
                "safari",
                "chrome",
                "edge",
            ),
        ):
            code = "AX04"
        else:
            code = "AX05"

        return {
            "intent": code,
            "axial_code": code,
            "axial_description": AXIAL_DESCRIPTIONS[code],
            "wants_callback": wants_callback,
        }

    def _retrieve_kb(self, state: GraphState) -> GraphState:
        query = (state.get("query") or "").strip()
        history = list(state.get("history") or [])
        retrieval_query = query

        # Add nearby caller context for short/follow-up questions so retrieval stays on-topic.
        if query and (_is_followup_query(query) or len(query.split()) <= 7):
            previous_caller_query = ""
            for line in reversed(history):
                if line.lower().startswith("caller:"):
                    previous_caller_query = line.split(":", 1)[1].strip()
                    break
            if previous_caller_query and previous_caller_query.lower() != query.lower():
                retrieval_query = f"{query}\nprevious caller context: {previous_caller_query}"

        intent = (state.get("intent") or "").strip()
        if intent == "AX03":
            retrieval_query = f"{retrieval_query}\nfocus: product overview onboarding pilot setup rollout services"

        top_k = 3 if state.get("is_first_turn") else 4
        chunks = self.kb.retrieve(retrieval_query, k=top_k)
        snippets = [chunk.text for chunk in chunks]
        return {"kb_snippets": snippets}

    def _dedupe_adjacent_sentences(self, text: str) -> str:
        parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if p.strip()]
        out: list[str] = []
        last_norm = ""
        for part in parts:
            norm = re.sub(r"[^a-z0-9]+", "", part.lower())
            if norm and norm == last_norm:
                continue
            out.append(part)
            last_norm = norm
        return " ".join(out).strip() or (text or "").strip()

    def _kb_grounded_answer(
        self,
        state: GraphState,
        *,
        intent_guidance: str,
        fallback: str,
        temperature: float = 0.2,
        max_tokens: int = 190,
    ) -> GraphState:
        snippets = state.get("kb_snippets", [])
        if not snippets:
            return {"response": fallback}
        effective_max_tokens = min(max_tokens, 130) if state.get("is_first_turn") else min(max_tokens, 160)

        context = "\n\n".join(snippets[:3])
        prompt = f"""You are a conversational phone assistant for XSignOn.
Intent guidance: {intent_guidance}

Rules:
- Answer in 2-4 short, natural sentences.
- Use only the provided context and caller question.
- Do not mention "knowledge base", "internal notes", or "as an AI".
- Do not end the answer with a follow-up question.
- Keep tone warm, clear, and human. Use contractions when natural.
- Avoid repetitive phrasing.
- If context is insufficient, say you will arrange a callback from a service representative.

Context:
{context}

Caller question:
{state['query']}
"""
        try:
            text = self.llm.generate(prompt, temperature=temperature, max_tokens=effective_max_tokens).strip()
        except Exception:
            text = ""

        if not text:
            text = fallback
        text = self._dedupe_adjacent_sentences(text)
        return {"response": text}

    def _strip_embedded_followup_tail(self, response: str) -> str:
        text = (response or "").strip()
        if not text:
            return text

        # Remove trailing follow-up questions so we don't double-ask after next_prompt.
        parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text) if p.strip()]
        while parts:
            candidate = parts[-1].lower()
            if "?" in parts[-1] and any(marker in candidate for marker in FOLLOWUP_TAIL_MARKERS):
                parts.pop()
                continue
            break

        cleaned = " ".join(parts).strip()
        return cleaned or text

    def _starts_with_conversational_prefix(self, response: str) -> bool:
        lowered = (response or "").strip().lower()
        prefixes = (
            "got it",
            "understood",
            "i understand",
            "i can help with that",
            "sure",
            "absolutely",
            "happy to help",
            "makes sense",
            "good follow-up",
            "sorry",
        )
        return any(lowered.startswith(prefix) for prefix in prefixes)

    def _maybe_add_opening_prefix(self, state: GraphState, response: str) -> dict[str, str]:
        text = (response or "").strip()
        if not text:
            return {}
        if self._starts_with_conversational_prefix(text):
            return {}

        axial_code = state.get("axial_code") or "AX05"
        turn_count = int(state.get("turn_count") or 1)
        options = OPENING_PREFIXES.get(axial_code, OPENING_PREFIXES["AX05"])
        idx = turn_count % len(options)
        prefix = options[idx]
        last_prefix = (state.get("last_opening_prefix") or "").strip()
        if prefix == last_prefix:
            prefix = options[(idx + 1) % len(options)]

        # Keep fallback apology messages direct.
        if text.lower().startswith("sorry, i do not have an answer"):
            return {}

        return {
            "response": f"{prefix}{text}",
            "last_opening_prefix": prefix,
        }

    def _ax01_answer(self, state: GraphState) -> GraphState:
        return self._kb_grounded_answer(
            state,
            intent_guidance="USB key detection troubleshooting and first checks.",
            fallback=(
                "I can help with that. Please unplug and reconnect the USB key, then try a different USB port. "
                "After that, tell me if your device now detects the key."
            ),
        )

    def _ax02_answer(self, state: GraphState) -> GraphState:
        q = state["query"].lower()
        if _contains_any(q, ("lockout", "locked", "unlock")):
            fallback = (
                "Sure, here is the lockout check. First, confirm in your identity admin console whether the account is "
                "currently locked. If it is locked, perform one unlock action or wait for the lockout window, then retry "
                "a single PIN attempt. If it fails again, share the exact error text and timestamp and I can guide the next step."
            )
        else:
            fallback = (
                "Understood. Please confirm the exact sign-in error and retry the PIN carefully once. If there were repeated "
                "attempts, your account may be temporarily locked. Do you want guidance for a lockout check next?"
            )
        return self._kb_grounded_answer(
            state,
            intent_guidance="PIN reset, lockout handling, and credential failure troubleshooting.",
            fallback=fallback,
        )

    def _ax03_answer(self, state: GraphState) -> GraphState:
        q = state["query"].lower()

        if _contains_any(q, ("pricing", "price", "cost", "quote")):
            return {
                "response": (
                    "I cannot provide pricing details on this line, but I can schedule a callback with our sales team so "
                    "you get exact pricing and package options."
                )
            }

        if _contains_any(q, ("azure ad", "hybrid")):
            return {
                "response": (
                    "Yes, XSignOn supports Azure Active Directory and hybrid identity environments. A typical onboarding path "
                    "is a scoped pilot first, then policy validation, then broader rollout."
                )
            }

        if "pilot" in q and _contains_any(q, ("how long", "timeline", "duration")):
            return {
                "response": (
                    "Pilot timelines depend on environment complexity, but the usual path is a short scoped pilot with a small "
                    "user group, then validation and scale once policy checks pass."
                )
            }

        if "pilot" in q and _contains_any(
            q,
            (
                "setup",
                "set up",
                "set-up",
                "start",
                "begin",
                "initiate",
                "kick off",
                "kickoff",
                "run",
            ),
        ):
            return {
                "response": (
                    "Yes, absolutely. We can start a pilot right away. Share your target user group size, systems in scope, "
                    "and timeline, and I can log this for onboarding follow-up and callback scheduling."
                )
            }

        if ("request" in q and _contains_any(q, ("key", "keys", "device", "devices"))) or (
            "pilot" in q and any(ch.isdigit() for ch in q)
        ):
            return {
                "response": (
                    "Absolutely, we can start that request. Please share your target user count, systems in scope, and rollout "
                    "timeline, and I can capture it for onboarding follow-up."
                )
            }

        if _contains_any(q, ("services", "onboarding", "rollout")):
            return {
                "response": (
                    "We provide onboarding design, pilot execution, policy tuning, admin enablement, and rollout support across "
                    "endpoints, VPN, and hybrid identity environments."
                )
            }

        if _contains_any(q, ("compliance", "audit", "benefits")):
            return {
                "response": (
                    "XSignOn improves compliance posture by enforcing stronger authentication policy, reducing password risk, "
                    "and giving clearer audit visibility across workforce sign-in flows."
                )
            }

        return self._kb_grounded_answer(
            state,
            intent_guidance="Warm product overview, onboarding services, rollout path, and value proposition.",
            fallback=(
                "XSignOn helps organizations deliver safer sign-in with hardware-backed authentication, reduced password risk, "
                "and stronger compliance visibility. Most teams start with a short pilot and then scale."
            ),
            temperature=0.25,
            max_tokens=210,
        )

    def _ax04_answer(self, state: GraphState) -> GraphState:
        q = state["query"].lower()
        if _contains_any(q, ("browser", "chrome", "edge", "firefox", "safari")):
            fallback = (
                "For web sign-in flows, Chrome and Edge are the most common supported paths. Firefox or Safari support "
                "can depend on policy and connector setup. Share your browser version and target app, and I can confirm quickly."
            )
        else:
            fallback = (
                "Yes, that setup is commonly supported. The next check is to verify USB key middleware is active on the endpoint, "
                "confirm the target authentication policy is mapped correctly, and run one guided sign-in test. "
                "If anything fails in that test, I can troubleshoot it step by step."
            )
        return self._kb_grounded_answer(
            state,
            intent_guidance="OS, browser, VPN, and compatibility guidance with practical next checks.",
            fallback=fallback,
        )

    def _ax05_draft(self, state: GraphState) -> GraphState:
        q = state["query"].lower()

        if _contains_any(q, ("contact", "phone", "email")):
            return {
                "response": (
                    "You can reach XSignOn at info@xsignon.com or call 469-897-9393. If you want, I can also capture your "
                    "details now for a follow-up."
                )
            }

        if _contains_any(q, ("qualify", "qualification", "triage")):
            return {
                "response": (
                    "Before escalation, ask which system they are signing into, the exact error text, what key type they are using, "
                    "and whether this worked before or never worked."
                )
            }

        if _contains_any(q, ("escalation", "escalate", "evidence", "collect", "capture")):
            return {
                "response": (
                    "For escalation, capture the caller phone number, affected platform, exact error message, key type or model, "
                    "and the last known successful sign-in time."
                )
            }

        if _contains_any(q, ("worked yesterday", "failed today", "stopped working", "used to work", "worked before")):
            return {
                "response": (
                    "If it worked before and failed recently, first confirm whether this is one user or multiple users, then reinsert "
                    "the key, retry once, and capture the exact error text and time of failure so we can isolate whether this is "
                    "device, credential, or policy related."
                )
            }

        snippets = state.get("kb_snippets", [])
        if not snippets:
            return {
                "response": (
                    "Sorry, I do not have an answer for that query right now. I will make sure you get a callback from one of "
                    "our service representatives. Thank you for calling."
                )
            }

        context = "\n\n".join(snippets[:2])
        prompt = f"""You are a phone support assistant for XSignOn.
Answer naturally in 2-4 short sentences using only this context.
Keep tone warm and conversational. Use contractions when natural.
Avoid repetitive phrasing and do not end with a follow-up question.
Never mention 'knowledge base' or 'internal notes'.

Context:
{context}

Caller question:
{state['query']}
"""
        max_tokens = 130 if state.get("is_first_turn") else 160
        try:
            text = self.llm.generate(prompt, temperature=0.25, max_tokens=max_tokens)
        except Exception:
            text = snippets[0]

        text = text.strip()
        if not text:
            text = (
                "Sorry, I do not have an answer for that query right now. I will make sure you get a callback from one "
                "of our service representatives. Thank you for calling."
            )
        text = self._dedupe_adjacent_sentences(text)
        return {"response": text}

    def _quality_gate(self, state: GraphState) -> str:
        text = (state.get("response") or "").lower()
        revision_count = int(state.get("revision_count") or 0)
        if ("knowledge base" in text or "as an ai" in text or len(text) > 560) and revision_count < 1:
            return "rewrite"
        return "done"

    def _rewrite_answer(self, state: GraphState) -> GraphState:
        text = state.get("response") or ""
        text = text.replace("knowledge base", "notes")
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) > 420:
            text = text[:420].rsplit(" ", 1)[0] + "."
        return {"response": text, "revision_count": int(state.get("revision_count") or 0) + 1}

    def _apply_continuity(self, state: GraphState) -> GraphState:
        response = (state.get("response") or "").strip()
        if not response:
            return {}

        turn_count = int(state.get("turn_count") or 1)
        axial_code = state.get("axial_code") or "AX05"
        last_intent = state.get("last_intent") or ""
        last_bridge_turn = int(state.get("last_bridge_turn") or 0)
        last_bridge_text = state.get("last_bridge_text") or ""
        query = state.get("query") or ""

        bridge = ""
        if last_intent and axial_code != last_intent and turn_count - last_bridge_turn >= 3:
            options = ("Got it, switching gears. ", "Understood, moving to that. ")
            bridge = options[(turn_count // 2) % len(options)]
        elif last_intent and axial_code == last_intent and _is_followup_query(query) and turn_count - last_bridge_turn >= 4:
            options = ("Good follow-up. ", "Makes sense. ")
            bridge = options[(turn_count // 3) % len(options)]

        if bridge and bridge == last_bridge_text:
            if bridge in ("Got it, switching gears. ", "Understood, moving to that. "):
                bridge = "Understood, moving to that. " if bridge.startswith("Got") else "Got it, switching gears. "
            elif bridge in ("Good follow-up. ", "Makes sense. "):
                bridge = "Makes sense. " if bridge.startswith("Good") else "Good follow-up. "

        updates: GraphState = {}

        if bridge:
            if bridge.startswith("Understood") and response.startswith("Understood. "):
                response = response[len("Understood. ") :].lstrip()
            if bridge.startswith("Got it") and response.startswith("Got it. "):
                response = response[len("Got it. ") :].lstrip()
            if axial_code == "AX03":
                for prefix in AX03_INTRO_PREFIXES:
                    if response.startswith(prefix):
                        response = response[len(prefix) :].lstrip()
                        break
            response = f"{bridge}{response}".strip()
            updates["last_bridge_text"] = bridge
            updates["last_bridge_turn"] = turn_count

        opener_updates = self._maybe_add_opening_prefix(state, response)
        if opener_updates:
            response = opener_updates["response"]
            updates.update(opener_updates)

        if updates or response != (state.get("response") or "").strip():
            updates["response"] = response
            return updates

        return {}

    def _dialogue_manager(self, state: GraphState) -> GraphState:
        axial_code = state.get("axial_code") or "AX05"
        response = (state.get("response") or "").strip()
        cleaned_response = self._strip_embedded_followup_tail(response)
        turn_count = int(state.get("turn_count") or 1)
        response_update: GraphState = {}
        if cleaned_response and cleaned_response != response:
            response_update["response"] = cleaned_response

        if state.get("wants_callback"):
            idx = turn_count % len(CALLBACK_DETAIL_PROMPTS)
            prompt = CALLBACK_DETAIL_PROMPTS[idx]
            last_prompt = (state.get("last_next_prompt") or "").strip()
            if prompt == last_prompt:
                prompt = CALLBACK_DETAIL_PROMPTS[(idx + 1) % len(CALLBACK_DETAIL_PROMPTS)]
            out: GraphState = {
                "response": "Absolutely.",
                "next_action": "request_callback_details",
                "next_prompt": prompt,
                "last_intent": "AX03",
                "last_next_prompt": prompt,
            }
            return out

        if "service representatives" in cleaned_response.lower():
            out: GraphState = {
                "next_action": "end_call",
                "next_prompt": "",
                "last_intent": axial_code,
            }
            out.update(response_update)
            return out

        if turn_count >= self.max_turns:
            idx = turn_count % len(WRAP_UP_PROMPTS)
            prompt = WRAP_UP_PROMPTS[idx]
            last_prompt = (state.get("last_next_prompt") or "").strip()
            if prompt == last_prompt:
                prompt = WRAP_UP_PROMPTS[(idx + 1) % len(WRAP_UP_PROMPTS)]
            out: GraphState = {
                "next_action": "continue",
                "next_prompt": prompt,
                "last_intent": axial_code,
                "last_next_prompt": prompt,
            }
            out.update(response_update)
            return out

        pool = TROUBLESHOOT_FOLLOW_UP_PROMPTS if axial_code in {"AX01", "AX02", "AX04"} else FOLLOW_UP_PROMPTS
        idx = turn_count % len(pool)
        prompt = pool[idx]
        last_prompt = (state.get("last_next_prompt") or "").strip()
        if prompt == last_prompt:
            prompt = pool[(idx + 1) % len(pool)]

        out: GraphState = {
            "next_action": "continue",
            "next_prompt": prompt,
            "last_intent": axial_code,
            "last_next_prompt": prompt,
        }
        out.update(response_update)
        return out

    def _post_dialogue_route(self, state: GraphState) -> str:
        if (state.get("next_action") or "").strip() != "continue":
            return "end"
        if int(state.get("turn_count") or 1) >= self.max_turns:
            return "end"
        pending = state.get("pending_queries") or []
        if pending:
            return "loop"
        return "end"

    def _build_graph(self):
        graph = StateGraph(GraphState)

        graph.add_node("update_turn_context", self._update_turn_context)
        graph.add_node("route_intent", self._route_intent)
        graph.add_node("retrieve_kb", self._retrieve_kb)

        graph.add_node("ax01_answer", self._ax01_answer)
        graph.add_node("ax02_answer", self._ax02_answer)
        graph.add_node("ax03_answer", self._ax03_answer)
        graph.add_node("ax04_answer", self._ax04_answer)
        graph.add_node("ax05_draft", self._ax05_draft)

        graph.add_node("rewrite_answer", self._rewrite_answer)
        graph.add_node("apply_continuity", self._apply_continuity)
        graph.add_node("dialogue_manager", self._dialogue_manager)
        graph.add_node("prepare_next_turn", self._prepare_next_turn)

        graph.set_entry_point("update_turn_context")
        graph.add_edge("update_turn_context", "route_intent")

        def route(state: GraphState) -> str:
            return state.get("intent", "AX05")

        graph.add_edge("route_intent", "retrieve_kb")
        graph.add_conditional_edges(
            "retrieve_kb",
            route,
            {
                "AX01": "ax01_answer",
                "AX02": "ax02_answer",
                "AX03": "ax03_answer",
                "AX04": "ax04_answer",
                "AX05": "ax05_draft",
            },
        )

        graph.add_edge("ax01_answer", "apply_continuity")
        graph.add_edge("ax02_answer", "apply_continuity")
        graph.add_edge("ax03_answer", "apply_continuity")
        graph.add_edge("ax04_answer", "apply_continuity")

        graph.add_conditional_edges(
            "ax05_draft",
            self._quality_gate,
            {
                "rewrite": "rewrite_answer",
                "done": "apply_continuity",
            },
        )
        graph.add_conditional_edges(
            "rewrite_answer",
            self._quality_gate,
            {
                "rewrite": "rewrite_answer",
                "done": "apply_continuity",
            },
        )

        graph.add_edge("apply_continuity", "dialogue_manager")
        graph.add_conditional_edges(
            "dialogue_manager",
            self._post_dialogue_route,
            {
                "loop": "prepare_next_turn",
                "end": END,
            },
        )
        graph.add_edge("prepare_next_turn", "update_turn_context")

        if self.memory is not None:
            return graph.compile(checkpointer=self.memory)
        return graph.compile()

    def answer(
        self,
        query: str,
        history: list[str] | None = None,
        session_id: str = "default",
        pending_queries: list[str] | None = None,
        is_first_turn: bool = False,
    ) -> AgentResult:
        state: GraphState = {
            "query": query,
            "history": history or [],
            "pending_queries": pending_queries or [],
            "is_first_turn": is_first_turn,
            "revision_count": 0,
        }

        config = None
        if self.memory is not None:
            config = {"configurable": {"thread_id": session_id or "default"}}

        out = self.graph.invoke(state, config=config) if config else self.graph.invoke(state)

        return AgentResult(
            text=(out.get("response") or "").strip(),
            axial_code=out.get("axial_code") or "AX05",
            axial_description=out.get("axial_description") or AXIAL_DESCRIPTIONS["AX05"],
            next_action=(out.get("next_action") or "continue").strip(),
            next_prompt=(out.get("next_prompt") or "Would you like help with anything else?").strip(),
        )
