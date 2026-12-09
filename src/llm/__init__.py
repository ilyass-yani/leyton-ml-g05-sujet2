"""Optional, cached OpenAI-compatible language model integration."""

from .client import ChatCompletion, LLMError, OpenAICompatibleClient

__all__ = ["ChatCompletion", "LLMError", "OpenAICompatibleClient"]
