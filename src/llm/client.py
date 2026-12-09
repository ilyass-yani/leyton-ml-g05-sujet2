"""Small OpenAI-compatible JSON chat client with a disk response cache."""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path


class LLMError(RuntimeError):
    """Raised when an LLM request fails or returns unusable output."""


@dataclass(frozen=True)
class ChatCompletion:
    content: str
    input_tokens: int = 0
    output_tokens: int = 0
    cached: bool = False


class OpenAICompatibleClient:
    """Call a JSON-mode chat completion endpoint and cache exact requests."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        cache_dir: str | Path = ".cache/llm",
        timeout: float = 90,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.getenv("LLM_API_KEY")
        self.model = model if model is not None else os.getenv("LLM_MODEL")
        self.base_url = (
            base_url
            if base_url is not None
            else os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
        ).rstrip("/")
        self.cache_dir = Path(cache_dir)
        self.timeout = timeout
        if not self.api_key or not self.model:
            raise LLMError("LLM_API_KEY and LLM_MODEL must be configured")

    def complete_json(self, system_prompt: str, user_prompt: str) -> ChatCompletion:
        request_payload = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        cache_key = hashlib.sha256(
            json.dumps(request_payload, sort_keys=True, ensure_ascii=True).encode(
                "utf-8"
            )
        ).hexdigest()
        cache_path = self.cache_dir / f"{cache_key}.json"
        if cache_path.exists():
            try:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                return ChatCompletion(
                    content=cached["content"],
                    input_tokens=cached.get("input_tokens", 0),
                    output_tokens=cached.get("output_tokens", 0),
                    cached=True,
                )
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError) as error:
                raise LLMError(f"Invalid LLM cache {cache_path}: {error}") from error

        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(request_payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise LLMError(f"LLM endpoint returned HTTP {error.code}") from error
        except urllib.error.URLError as error:
            raise LLMError(f"LLM endpoint request failed: {error.reason}") from error
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise LLMError("LLM endpoint returned invalid JSON") from error

        try:
            content = payload["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise TypeError("completion content is not a string")
            usage = payload.get("usage") or {}
            completion = ChatCompletion(
                content=content,
                input_tokens=int(usage.get("prompt_tokens", 0)),
                output_tokens=int(usage.get("completion_tokens", 0)),
            )
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise LLMError(f"Unexpected LLM response shape: {error}") from error

        self.cache_dir.mkdir(parents=True, exist_ok=True)
        try:
            cache_path.write_text(
                json.dumps(
                    {
                        "content": completion.content,
                        "input_tokens": completion.input_tokens,
                        "output_tokens": completion.output_tokens,
                    },
                    ensure_ascii=True,
                ),
                encoding="utf-8",
            )
        except OSError as error:
            raise LLMError(f"Unable to write LLM cache {cache_path}: {error}") from error
        return completion
