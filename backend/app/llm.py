"""Unified LangChain ChatModel factory.

Automatically selects the best configured LLM provider:
  1. OpenRouter (OPENROUTER_API_KEY)
  2. OpenAI (OPENAI_API_KEY)
  3. Anthropic (ANTHROPIC_API_KEY)
  4. Google Gemini (GOOGLE_API_KEY)
  5. Ollama (OLLAMA_BASE_URL)
  6. None -> deterministic extractive synthesis over real retrieved evidence
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .config import settings


@dataclass(frozen=True)
class LLMSelection:
    provider: str
    model_name: str | None
    client: Any | None


def get_llm_status() -> tuple[str, str | None]:
    if settings.openrouter_api_key:
        return "openrouter", settings.openrouter_model
    if settings.openai_api_key:
        return "openai", settings.openai_model
    if settings.anthropic_api_key:
        return "anthropic", settings.anthropic_model
    if settings.google_api_key:
        return "gemini", settings.gemini_model
    if settings.ollama_base_url:
        return "ollama", settings.ollama_model
    return "extractive", None


def build_chat_model(temperature: float = 0.2) -> LLMSelection:
    """Return a configured LangChain BaseChatModel or None if no key is set."""
    if settings.openrouter_api_key:
        from langchain_openai import ChatOpenAI

        return LLMSelection(
            provider="openrouter",
            model_name=settings.openrouter_model,
            client=ChatOpenAI(
                model=settings.openrouter_model,
                api_key=settings.openrouter_api_key,
                base_url="https://openrouter.ai/api/v1",
                temperature=temperature,
                timeout=45,
                max_retries=2,
            ),
        )

    if settings.openai_api_key:
        from langchain_openai import ChatOpenAI

        return LLMSelection(
            provider="openai",
            model_name=settings.openai_model,
            client=ChatOpenAI(
                model=settings.openai_model,
                api_key=settings.openai_api_key,
                temperature=temperature,
                timeout=45,
                max_retries=2,
            ),
        )

    if settings.anthropic_api_key:
        from langchain_anthropic import ChatAnthropic

        return LLMSelection(
            provider="anthropic",
            model_name=settings.anthropic_model,
            client=ChatAnthropic(
                model=settings.anthropic_model,
                api_key=settings.anthropic_api_key,
                temperature=temperature,
                timeout=45,
                max_retries=2,
            ),
        )

    if settings.google_api_key:
        from langchain_google_genai import ChatGoogleGenerativeAI

        return LLMSelection(
            provider="gemini",
            model_name=settings.gemini_model,
            client=ChatGoogleGenerativeAI(
                model=settings.gemini_model,
                google_api_key=settings.google_api_key,
                temperature=temperature,
                timeout=45,
                max_retries=2,
            ),
        )

    if settings.ollama_base_url:
        from langchain_openai import ChatOpenAI

        base_url = settings.ollama_base_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url = f"{base_url}/v1"
        return LLMSelection(
            provider="ollama",
            model_name=settings.ollama_model,
            client=ChatOpenAI(
                model=settings.ollama_model,
                api_key="ollama",
                base_url=base_url,
                temperature=temperature,
                timeout=90,
                max_retries=1,
            ),
        )

    return LLMSelection(provider="extractive", model_name=None, client=None)
