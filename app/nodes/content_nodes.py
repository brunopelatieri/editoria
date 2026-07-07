"""Nós do grafo LangGraph de conteúdo (blog_agent, social_agent, image_agent)."""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any, Literal

import redis
from langchain_core.messages import HumanMessage, SystemMessage

from app.constants import NETWORK_SPECS
from app.llm_config import get_llm
from app.state.content_state import ContentState

logger = logging.getLogger(__name__)

TTL_SECONDS = 48 * 3600
PROMPT_CACHE_TTL = 300


def _redis_client() -> redis.Redis:
    url = os.environ.get("REDIS_URL", "")
    if not url:
        raise RuntimeError("REDIS_URL não configurado")
    return redis.Redis.from_url(url, decode_responses=True)


def redis_content_key(thread_id: str) -> str:
    return f"content:{thread_id}"


def load_content_state(thread_id: str) -> ContentState | None:
    raw = _redis_client().get(redis_content_key(thread_id))
    if not raw:
        return None
    return json.loads(raw)


def save_content_state(state: ContentState) -> None:
    r = _redis_client()
    r.setex(
        redis_content_key(state["thread_id"]),
        TTL_SECONDS,
        json.dumps(state, default=str),
    )


def _supabase():
    from supabase import create_client

    url = os.environ["SUPABASE_URL"]
    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    return create_client(url, key)


# ---------- Prompt store (Supabase: content_prompts) ----------

_PROMPT_CACHE: dict[tuple[str, str], tuple[float, str]] = {}


def fetch_prompt(prompt_key: str, segment: str | None = None) -> str:
    """Busca raw_xml mais recente ativo em content_prompts, com cache em memória."""
    cache_key = (prompt_key, segment or "")
    cached = _PROMPT_CACHE.get(cache_key)
    if cached and (time.time() - cached[0]) < PROMPT_CACHE_TTL:
        return cached[1]

    q = (
        _supabase()
        .table("content_prompts")
        .select("raw_xml,version")
        .eq("prompt_key", prompt_key)
        .eq("active", True)
    )
    q = q.eq("segment", segment) if segment else q.is_("segment", "null")
    res = q.order("version", desc=True).limit(1).execute()

    raw_xml = str(res.data[0]["raw_xml"]) if res.data else ""
    _PROMPT_CACHE[cache_key] = (time.time(), raw_xml)
    return raw_xml


def build_system_prompt(agent_kind: str, state: ContentState) -> str:
    """Compõe master (imutável) + persona do segmento + voz da marca, em XML."""
    master = fetch_prompt(f"{agent_kind}_master")
    if not master:
        raise RuntimeError(f"Prompt master '{agent_kind}_master' não encontrado")

    persona = fetch_prompt("persona", state.get("segment") or None)
    brand_voice = (state.get("brand_voice") or "").strip()

    parts = [master]
    if persona:
        parts.append(persona)
    if brand_voice:
        parts.append(f"<brand_voice>\n{brand_voice}\n</brand_voice>")
    parts.append(f"<idioma_saida>{state.get('language', 'pt-BR')}</idioma_saida>")
    return "\n\n".join(parts)


# ---------- Roteamento ----------

EntryRoute = Literal["describe", "blog", "social", "image", "finalize"]


def route_entry(state: ContentState) -> EntryRoute:
    phase = state.get("phase", "draft")
    if phase in ("draft", "revise"):
        if (
            phase == "draft"
            and state.get("image_mode") == "describe"
            and state.get("image_url")
            and not state.get("image_context")
        ):
            return "describe"
        return "blog" if state.get("target") == "blog" else "social"
    if phase == "image":
        return "image"
    return "finalize"


def route_text_agent(state: ContentState) -> Literal["blog", "social"]:
    return "blog" if state.get("target") == "blog" else "social"


# ---------- image_agent: modo describe ----------

def describe_image(state: ContentState) -> dict[str, Any]:
    image_url = state.get("image_url", "")
    logger.info("describe_image thread=%s", state.get("thread_id"))
    llm = get_llm(temperature=0, timeout=90)
    msg = HumanMessage(
        content=[
            {
                "type": "text",
                "text": (
                    "Descreva esta imagem em detalhes para servir de contexto a um "
                    "redator: assunto, pessoas/objetos, ambiente, cores, clima "
                    "emocional, texto visível. Responda em pt-BR, sem preâmbulo."
                ),
            },
            {"type": "image_url", "image_url": {"url": image_url}},
        ]
    )
    resp = llm.invoke([msg])
    return {"image_context": str(resp.content)}


# ---------- Agentes de texto ----------

def _user_prompt(state: ContentState) -> str:
    parts = [f"<brief>\n{state.get('brief', '')}\n</brief>"]
    if state.get("image_context"):
        parts.append(
            f"<contexto_da_imagem>\n{state['image_context']}\n</contexto_da_imagem>"
        )
    if state.get("phase") == "revise" and state.get("feedback"):
        parts.append(
            "<revisao>\nO rascunho anterior foi rejeitado. Reescreva aplicando o "
            f"feedback abaixo.\n<rascunho_anterior>\n{state.get('draft', '')}\n"
            f"</rascunho_anterior>\n<feedback>\n{state['feedback']}\n</feedback>\n"
            "</revisao>"
        )
    return "\n\n".join(parts)


def blog_agent(state: ContentState) -> dict[str, Any]:
    logger.info("blog_agent thread=%s phase=%s", state.get("thread_id"), state.get("phase"))
    system = build_system_prompt("blog", state)
    llm = get_llm(temperature=0.7, timeout=180)
    out = llm.invoke([SystemMessage(content=system), HumanMessage(content=_user_prompt(state))])
    return {"draft": str(out.content), "status": "awaiting_text_approval"}


def social_agent(state: ContentState) -> dict[str, Any]:
    target = str(state.get("target", ""))
    spec = NETWORK_SPECS.get(target, {})
    logger.info("social_agent thread=%s target=%s", state.get("thread_id"), target)

    spec_xml = "\n".join(f"  <{k}>{v}</{k}>" for k, v in spec.items())
    system = (
        build_system_prompt("social", state)
        + f"\n\n<rede_alvo nome=\"{target}\">\n{spec_xml}\n</rede_alvo>"
    )
    llm = get_llm(temperature=0.8, timeout=120)
    out = llm.invoke([SystemMessage(content=system), HumanMessage(content=_user_prompt(state))])
    return {"draft": str(out.content), "status": "awaiting_text_approval"}


# ---------- image_agent: modo generate ----------

def build_image_prompt(state: ContentState) -> dict[str, Any]:
    if state.get("image_mode") != "generate":
        return {}
    logger.info("build_image_prompt thread=%s", state.get("thread_id"))

    system = build_system_prompt("image", state)
    aspect = state.get("aspect_ratio") or str(
        NETWORK_SPECS.get(str(state.get("target")), {}).get("aspect_ratio", "1:1")
    )
    user_parts = [
        f"<texto_aprovado>\n{state.get('draft', '')}\n</texto_aprovado>",
        f"<aspect_ratio>{aspect}</aspect_ratio>",
    ]
    if state.get("image_feedback"):
        user_parts.append(
            "<revisao_imagem>\nO prompt/imagem anterior foi rejeitado.\n"
            f"<prompt_anterior>\n{state.get('image_prompt', '')}\n</prompt_anterior>\n"
            f"<feedback>\n{state['image_feedback']}\n</feedback>\n</revisao_imagem>"
        )
    llm = get_llm(temperature=0.7, timeout=90)
    out = llm.invoke(
        [SystemMessage(content=system), HumanMessage(content="\n\n".join(user_parts))]
    )
    return {"image_prompt": str(out.content).strip(), "aspect_ratio": aspect}


def generate_image(state: ContentState) -> dict[str, Any]:
    if state.get("image_mode") != "generate":
        return {"status": "awaiting_image_approval"}

    from app.providers.image_providers import generate_image as provider_generate

    provider = state.get("image_provider") or os.environ.get(
        "IMAGE_PROVIDER", "nano_banana"
    )
    aspect = state.get("aspect_ratio", "1:1")
    logger.info(
        "generate_image thread=%s provider=%s aspect=%s",
        state.get("thread_id"), provider, aspect,
    )
    url = provider_generate(str(provider), state.get("image_prompt", ""), aspect)
    return {"image_result_url": url, "status": "awaiting_image_approval"}


# ---------- Finalização ----------

def finalize(state: ContentState) -> dict[str, Any]:
    image_url = state.get("image_result_url") or (
        state.get("image_url") if state.get("image_mode") in ("attach", "describe") else ""
    )
    payload = {
        "thread_id": state.get("thread_id"),
        "target": state.get("target"),
        "segment": state.get("segment"),
        "language": state.get("language", "pt-BR"),
        "content": state.get("draft", ""),
        "image_url": image_url or None,
        "image_mode": state.get("image_mode"),
        "aspect_ratio": state.get("aspect_ratio"),
    }
    logger.info("finalize thread=%s target=%s", state.get("thread_id"), state.get("target"))
    return {"final_payload": payload, "status": "ready_to_publish"}
