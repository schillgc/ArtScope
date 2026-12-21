from __future__ import annotations

import json
import urllib.error
import urllib.request

from artscope.config import Config


class LLMClient:
    """OpenAI-compatible chat completions client using only stdlib.

    If no endpoint is configured, `available` is False and `complete` returns
    None. Callers must degrade gracefully.
    """

    def __init__(self, config: Config):
        self.config = config

    @property
    def available(self) -> bool:
        return bool(self.config.llm_base_url and self.config.enable_network)

    def complete(self, system: str, prompt: str, max_tokens: int = 600) -> str | None:
        if not self.available:
            return None
        url = self.config.llm_base_url.rstrip("/") + "/chat/completions"
        body = {
            "model": self.config.llm_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.2,
        }
        headers = {"Content-Type": "application/json"}
        if self.config.llm_api_key:
            headers["Authorization"] = f"Bearer {self.config.llm_api_key}"
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.config.request_timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            return None
        choices = data.get("choices") or []
        if not choices:
            return None
        return (choices[0].get("message") or {}).get("content")
