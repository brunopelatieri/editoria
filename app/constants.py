"""Constantes do domínio de conteúdo: redes suportadas, limites e aspect ratios."""

from __future__ import annotations

from typing import Any

TARGETS = ["blog", "facebook", "instagram", "x", "linkedin", "tiktok"]

IMAGE_MODES = ["generate", "describe", "attach", "none"]

IMAGE_PROVIDERS = ["gpt_image", "nano_banana"]

# Especificação por rede — injetada no prompt do social_agent como contexto,
# nunca duplicada em agentes separados.
NETWORK_SPECS: dict[str, dict[str, Any]] = {
    "blog": {
        "label": "Blog",
        "aspect_ratio": "4:5",
        "words_min": 1000,
        "words_max": 1500,
        "format": "markdown",
    },
    "facebook": {
        "label": "Facebook",
        "aspect_ratio": "4:5",
        "char_limit": 63206,
        "char_ideal": "80–250",
        "hashtags": "1–3",
        "tone": "conversacional, próximo",
    },
    "instagram": {
        "label": "Instagram",
        "aspect_ratio": "4:5",
        "char_limit": 2200,
        "char_ideal": "125–300 (primeiras 125 aparecem sem 'ver mais')",
        "hashtags": "3–5",
        "tone": "visual-first, direto, emoji com moderação",
    },
    "x": {
        "label": "X (Twitter)",
        "aspect_ratio": "16:9",
        "char_limit": 280,
        "char_ideal": "até 280 (hard limit)",
        "hashtags": "1–2",
        "tone": "conciso, opinativo, gancho forte",
    },
    "linkedin": {
        "label": "LinkedIn",
        "aspect_ratio": "16:9",
        "char_limit": 3000,
        "char_ideal": "600–1300 (primeiras ~210 aparecem antes do 'ver mais')",
        "hashtags": "3–5",
        "tone": "formal-profissional, autoridade, sem clickbait",
    },
    "tiktok": {
        "label": "TikTok",
        "aspect_ratio": "9:16",
        "char_limit": 2200,
        "char_ideal": "100–150",
        "hashtags": "3–5",
        "tone": "coloquial, jovem, gancho nos 3 primeiros segundos (roteiro)",
    },
}
