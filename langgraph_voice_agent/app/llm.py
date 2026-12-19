from __future__ import annotations

import requests


class OllamaClient:
    def __init__(
        self,
        base_url: str,
        model: str,
        timeout_seconds: int = 12,
        keep_alive: str = "30m",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.keep_alive = keep_alive

    def generate(self, prompt: str, temperature: float = 0.3, max_tokens: int = 220) -> str:
        resp = requests.post(
            f"{self.base_url}/api/generate",
            json={
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "keep_alive": self.keep_alive,
                "options": {
                    "temperature": temperature,
                    "num_predict": max_tokens,
                },
            },
            timeout=self.timeout_seconds,
        )
        resp.raise_for_status()
        data = resp.json()
        return (data.get("response") or "").strip()

    def warmup(self) -> None:
        # Preload model weights to reduce first-response latency.
        requests.post(
            f"{self.base_url}/api/generate",
            json={
                "model": self.model,
                "prompt": "warmup",
                "stream": False,
                "keep_alive": self.keep_alive,
                "options": {
                    "temperature": 0.0,
                    "num_predict": 1,
                },
            },
            timeout=min(self.timeout_seconds, 8),
        ).raise_for_status()
