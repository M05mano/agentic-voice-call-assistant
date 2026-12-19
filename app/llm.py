from __future__ import annotations

import requests


class OllamaClient:
    def __init__(self, base_url: str, model: str, timeout_seconds: int = 10) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds

    def generate(self, prompt: str) -> str:
        try:
            resp = requests.post(
                f"{self.base_url}/api/generate",
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"temperature": 0.45, "top_p": 0.9, "num_predict": 170},
                },
                timeout=self.timeout_seconds,
            )
            resp.raise_for_status()
            text = resp.json().get("response", "").strip()
            return text or "Please share the exact USB key error message you are seeing."
        except Exception:
            return (
                "I can help with USB key sign-on issues. "
                "Please tell me the device, operating system, and exact error text."
            )
