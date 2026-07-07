"""Configuração centralizada do LLM (texto) para todos os agentes de conteúdo."""

from __future__ import annotations

import os

from langchain_openai import ChatOpenAI

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

DEFAULT_MODEL = "anthropic/claude-sonnet-4.6"


def get_llm(
    model: str = DEFAULT_MODEL,
    temperature: float = 0,
    timeout: int = 60,
) -> ChatOpenAI:
    """Retorna instância do LLM configurada para OpenRouter."""
    api_key = os.environ.get("OPENROUTER_API_KEY", "")

    if not api_key:
        raise ValueError(
            "OPENROUTER_API_KEY não configurada. "
            "Adicione ao .env.local ou variáveis de ambiente."
        )

    return ChatOpenAI(
        model=model,
        temperature=temperature,
        timeout=timeout,
        api_key=api_key,
        base_url=OPENROUTER_BASE_URL,
    )
