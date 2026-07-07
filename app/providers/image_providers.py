"""Providers de geração de imagem — todos via OpenRouter Unified Image API.

Toda geração passa obrigatoriamente pelo OpenRouter (POST /api/v1/images), com a
mesma OPENROUTER_API_KEY do texto (decisão 2026-07-07). Restrito a:
  - gpt_image    → openai/gpt-image-1
  - nano_banana  → google/gemini-2.5-flash-image
Midjourney foi descartado por não ter API oficial (decisão 2026-07-07).
"""

from __future__ import annotations

import base64
import logging
import os
import uuid

import httpx

logger = logging.getLogger(__name__)

OPENROUTER_IMAGES_URL = "https://openrouter.ai/api/v1/images"
STORAGE_BUCKET = "content-images"

IMAGE_MODELS: dict[str, str] = {
    "gpt_image": "openai/gpt-image-1",
    "nano_banana": "google/gemini-2.5-flash-image",
}

# aspect_ratio aceitos por modelo na Unified Image API (catálogo /api/v1/images/models,
# consultado em 07/07/2026). gpt-image-1 NÃO expõe controle de dimensão via OpenRouter
# (só quality/background/n) — gera no tamanho default do modelo; enviar aspect_ratio
# não suportado retorna 400, por isso o campo só vai quando o modelo aceita.
MODEL_ASPECT_RATIOS: dict[str, frozenset[str]] = {
    "openai/gpt-image-1": frozenset(),
    "google/gemini-2.5-flash-image": frozenset(
        {"1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"}
    ),
}


def generate_image(provider: str, prompt: str, aspect_ratio: str) -> str:
    """Gera imagem no provider escolhido (via OpenRouter) e retorna URL pública."""
    model = IMAGE_MODELS.get(provider)
    if model is None:
        raise ValueError(f"Provider de imagem não suportado: {provider}")

    image_bytes, mime = _generate_via_openrouter(model, prompt, aspect_ratio)
    return _upload_to_storage(image_bytes, mime)


def _generate_via_openrouter(
    model: str, prompt: str, aspect_ratio: str
) -> tuple[bytes, str]:
    api_key = os.environ.get("OPENROUTER_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY não configurada")

    body: dict[str, str] = {"model": model, "prompt": prompt}
    if aspect_ratio in MODEL_ASPECT_RATIOS.get(model, frozenset()):
        body["aspect_ratio"] = aspect_ratio
    elif aspect_ratio:
        logger.warning(
            "aspect_ratio %s não suportado por %s via OpenRouter — usando default do modelo",
            aspect_ratio, model,
        )

    logger.info(
        "openrouter images: model=%s aspect=%s", model, body.get("aspect_ratio", "default")
    )
    with httpx.Client(timeout=180.0) as client:
        r = client.post(
            OPENROUTER_IMAGES_URL,
            json=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )
        r.raise_for_status()
        data = r.json()

    items = data.get("data") or []
    if not items or not items[0].get("b64_json"):
        raise RuntimeError("OpenRouter não retornou imagem na resposta")
    # media_type é omitido quando a saída é PNG (default da API)
    mime = items[0].get("media_type") or "image/png"
    return base64.b64decode(items[0]["b64_json"]), mime


def _upload_to_storage(image_bytes: bytes, mime: str) -> str:
    from supabase import create_client

    sb = create_client(
        os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    )
    ext = "png" if "png" in mime else "jpg"
    path = f"generated/{uuid.uuid4().hex}.{ext}"
    sb.storage.from_(STORAGE_BUCKET).upload(
        path, image_bytes, file_options={"content-type": mime}
    )
    return sb.storage.from_(STORAGE_BUCKET).get_public_url(path)
