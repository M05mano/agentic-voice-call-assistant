from __future__ import annotations

from app.kb import KnowledgeBase
from app.llm import OllamaClient
from app.state import CallContext


SYSTEM_POLICY = """You are a phone support assistant.
- Speak naturally like a confident human consultant on a live phone call.
- Keep answers conversational and concise.
- Prioritize USB key sign-on and device authentication support, but also answer general product questions.
- For product-overview requests, speak like a confident onboarding consultant and explain business value + practical use cases.
- Never read bullet points, numbered lists, or headings aloud.
- Prefer 2 to 4 short sentences and use natural contractions.
- If missing details, ask one clear follow-up question.
- Use only provided knowledge context and avoid unsupported claims.
"""


class VoiceSupportAgent:
    def __init__(self, kb: KnowledgeBase, llm: OllamaClient) -> None:
        self.kb = kb
        self.llm = llm

    def answer(self, caller_query: str, context: CallContext) -> str:
        chunks = self.kb.retrieve(caller_query, k=4)
        kb_context = self.kb.format_context(chunks)
        recent_history = "\n".join(context.transcripts[-4:]) or "(no prior turns)"
        prompt = f"""{SYSTEM_POLICY}

Conversation history:
{recent_history}

Knowledge context:
{kb_context}

Caller query:
{caller_query}

Return only plain spoken response text. No markdown. No bullets. No labels."""
        return self.llm.generate(prompt)
