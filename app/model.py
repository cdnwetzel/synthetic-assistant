"""OpenAI-compatible chat client. Local endpoints only (config enforces).

Raises ModelError on any transport or shape problem; the agent layer treats
that as "model unavailable" and falls back to the deterministic router so
the demo always runs, and always says which mode answered.
"""
import httpx

from .config import Settings


class ModelError(Exception):
    pass


class ModelClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        settings.require_local()

    def chat(self, messages: list[dict], tools: list[dict] | None = None,
             max_tokens: int = 1024) -> dict:
        """Returns the message dict: {"role": "assistant", "content": ...,
        "tool_calls": [...]}. tool_calls may be absent or null."""
        payload = {
            "model": self.settings.model_name,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0,
        }
        if tools:
            payload["tools"] = [
                {"type": "function", "function": t} for t in tools
            ]
        try:
            with httpx.Client(timeout=self.settings.model_timeout_s,
                              trust_env=False) as c:
                r = c.post(
                    f"{self.settings.model_base_url}/chat/completions",
                    json=payload,
                )
                r.raise_for_status()
                data = r.json()
            return data["choices"][0]["message"]
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as e:
            raise ModelError(str(e)) from e
