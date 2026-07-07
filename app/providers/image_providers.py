"""Providers de geração de imagem (switch via settings/env).

Restrito a providers com API oficial: gpt_image (OpenAI) e nano_banana (Gemini).
Midjourney foi descartado por não ter API oficial (decisão 2026-07-07).
"""

from __future__ import annotations

import base64
import logging
import os
import uuid

import httpx

logger = logging.getLogger(__name__)

GEMINI_IMAGE_MODEL = "gemini-2.5-flash-image"
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
STORAGE_BUCKET = "content-images"

# aspect ratios suportados nativamente pelo Gemini; gpt-image-1 usa o size mais próximo
_GPT_IMAGE_SIZES = {
    "1:1": "1024x1024",
    "16:9": "1536x1024",
    "9:16": "1024x1536",
    "4:5": "1024x1536",
    "2:3": "1024x1536",
    "3:2": "1536x1024",
}


def generate_image(provider: str, prompt: str, aspect_ratio: str) -> str:
    """Gera imagem no provider escolhido e retorna URL pública (Supabase Storage)."""
    if provider == "gpt_image":
        image_bytes, mime = _generate_gpt_image(prompt, aspect_ratio)
    elif provider == "nano_banana":
        image_bytes, mime = _generate_nano_banana(prompt, aspect_ratio)
    else:
        raise ValueError(f"Provider de imagem não suportado: {provider}")

    return _upload_to_storage(image_bytes, mime)


def _generate_gpt_image(prompt: str, aspect_ratio: str) -> tuple[bytes, str]:
    from openai import OpenAI

    size = _GPT_IMAGE_SIZES.get(aspect_ratio, "1024x1024")
    logger.info("gpt_image: gerando imagem size=%s", size)
    client = OpenAI()
    result = client.images.generate(model="gpt-image-1", prompt=prompt, size=size)
    b64 = result.data[0].b64_json
    return base64.b64decode(b64), "image/png"


def _generate_nano_banana(prompt: str, aspect_ratio: str) -> tuple[bytes, str]:
    api_key = os.environ.get("GEMINI_API_KEY", "")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY não configurada")

    logger.info("nano_banana: gerando imagem aspect=%s", aspect_ratio)
    url = f"{GEMINI_BASE_URL}/models/{GEMINI_IMAGE_MODEL}:generateContent"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"aspectRatio": aspect_ratio},
        },
    }
    with httpx.Client(timeout=120.0) as client:
        r = client.post(
            url,
            json=body,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        )
        r.raise_for_status()
        data = r.json()

    for part in data["candidates"][0]["content"]["parts"]:
        inline = part.get("inlineData") or part.get("inline_data")
        if inline and inline.get("data"):
            mime = inline.get("mimeType") or inline.get("mime_type") or "image/png"
            return base64.b64decode(inline["data"]), mime

    raise RuntimeError("Gemini não retornou imagem na resposta")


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
