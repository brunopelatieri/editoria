"""Endpoints REST do fluxo de conteúdo (fases com aprovação humana)."""

from __future__ import annotations

import logging
import uuid
from functools import lru_cache
from typing import Any

from fastapi import APIRouter

from app.constants import NETWORK_SPECS
from app.graphs.content_graph import build_content_graph
from app.nodes import content_nodes as cn
from app.state.content_state import (
    ContentApproveImageRequest,
    ContentApproveTextRequest,
    ContentDraftResponse,
    ContentFinalResponse,
    ContentImageResponse,
    ContentReviseImageRequest,
    ContentReviseRequest,
    ContentStartRequest,
    ContentState,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["content"])

FALLBACK_MSG = "Houve um problema técnico. Tente novamente em instantes."


@lru_cache(maxsize=1)
def _compiled_graph():  # pragma: no cover - cache singleton
    return build_content_graph()


@router.get("/health")
async def content_health() -> dict[str, Any]:
    """Diagnóstico: Redis ping + leitura mínima no Supabase (sem segredos no JSON)."""
    problems: list[str] = []
    try:
        cn._redis_client().ping()
    except Exception as e:
        problems.append(f"redis: {e!s}")
    try:
        cn._supabase().table("content_prompts").select("id").limit(1).execute()
    except Exception as e:
        problems.append(f"supabase: {e!s}")
    return {"ok": len(problems) == 0, "problems": problems}


@router.post("/start", response_model=ContentDraftResponse)
async def content_start(body: ContentStartRequest) -> ContentDraftResponse:
    thread_id = uuid.uuid4().hex
    try:
        aspect = body.aspect_ratio or str(
            NETWORK_SPECS.get(body.target, {}).get("aspect_ratio", "1:1")
        )
        state: ContentState = {
            "thread_id": thread_id,
            "brief": body.brief,
            "segment": body.segment,
            "target": body.target,
            "language": body.language,
            "brand_voice": body.brand_voice,
            "image_mode": body.image_mode,
            "image_provider": body.image_provider,  # type: ignore[typeddict-item]
            "image_url": body.image_url or "",
            "aspect_ratio": aspect,
            "phase": "draft",
            "status": "drafting",
        }
        out: ContentState = _compiled_graph().invoke(state)  # type: ignore[assignment]
        cn.save_content_state(out)
        return ContentDraftResponse(
            thread_id=thread_id,
            status=str(out.get("status", "")),
            draft=str(out.get("draft", "")),
            image_context=str(out.get("image_context", "")),
        )
    except Exception:
        logger.exception("content_start falhou")
        return ContentDraftResponse(thread_id=thread_id, status="error", error=FALLBACK_MSG)


@router.post("/revise", response_model=ContentDraftResponse)
async def content_revise(body: ContentReviseRequest) -> ContentDraftResponse:
    state = cn.load_content_state(body.thread_id)
    if state is None:
        return ContentDraftResponse(
            thread_id=body.thread_id, status="error", error="Sessão não encontrada ou expirada."
        )
    try:
        state["phase"] = "revise"
        state["feedback"] = body.feedback
        out: ContentState = _compiled_graph().invoke(state)  # type: ignore[assignment]
        cn.save_content_state(out)
        return ContentDraftResponse(
            thread_id=body.thread_id,
            status=str(out.get("status", "")),
            draft=str(out.get("draft", "")),
            image_context=str(out.get("image_context", "")),
        )
    except Exception:
        logger.exception("content_revise falhou")
        return ContentDraftResponse(thread_id=body.thread_id, status="error", error=FALLBACK_MSG)


@router.post("/approve-text")
async def content_approve_text(body: ContentApproveTextRequest) -> Any:
    """Aprova o texto. Se image_mode=generate → gera imagem; senão finaliza."""
    state = cn.load_content_state(body.thread_id)
    if state is None:
        return ContentFinalResponse(
            thread_id=body.thread_id, status="error", error="Sessão não encontrada ou expirada."
        )
    try:
        if state.get("image_mode") == "generate":
            state["phase"] = "image"
            out: ContentState = _compiled_graph().invoke(state)  # type: ignore[assignment]
            cn.save_content_state(out)
            return ContentImageResponse(
                thread_id=body.thread_id,
                status=str(out.get("status", "")),
                image_prompt=str(out.get("image_prompt", "")),
                image_url=str(out.get("image_result_url", "")),
            )
        state["phase"] = "finalize"
        out = _compiled_graph().invoke(state)  # type: ignore[assignment]
        cn.save_content_state(out)
        return ContentFinalResponse(
            thread_id=body.thread_id,
            status=str(out.get("status", "")),
            payload=dict(out.get("final_payload") or {}),
        )
    except Exception:
        logger.exception("content_approve_text falhou")
        return ContentFinalResponse(thread_id=body.thread_id, status="error", error=FALLBACK_MSG)


@router.post("/revise-image", response_model=ContentImageResponse)
async def content_revise_image(body: ContentReviseImageRequest) -> ContentImageResponse:
    state = cn.load_content_state(body.thread_id)
    if state is None:
        return ContentImageResponse(
            thread_id=body.thread_id, status="error", error="Sessão não encontrada ou expirada."
        )
    try:
        state["phase"] = "image"
        state["image_feedback"] = body.feedback
        out: ContentState = _compiled_graph().invoke(state)  # type: ignore[assignment]
        cn.save_content_state(out)
        return ContentImageResponse(
            thread_id=body.thread_id,
            status=str(out.get("status", "")),
            image_prompt=str(out.get("image_prompt", "")),
            image_url=str(out.get("image_result_url", "")),
        )
    except Exception:
        logger.exception("content_revise_image falhou")
        return ContentImageResponse(thread_id=body.thread_id, status="error", error=FALLBACK_MSG)


@router.post("/approve-image", response_model=ContentFinalResponse)
async def content_approve_image(body: ContentApproveImageRequest) -> ContentFinalResponse:
    state = cn.load_content_state(body.thread_id)
    if state is None:
        return ContentFinalResponse(
            thread_id=body.thread_id, status="error", error="Sessão não encontrada ou expirada."
        )
    try:
        state["phase"] = "finalize"
        out: ContentState = _compiled_graph().invoke(state)  # type: ignore[assignment]
        cn.save_content_state(out)
        return ContentFinalResponse(
            thread_id=body.thread_id,
            status=str(out.get("status", "")),
            payload=dict(out.get("final_payload") or {}),
        )
    except Exception:
        logger.exception("content_approve_image falhou")
        return ContentFinalResponse(thread_id=body.thread_id, status="error", error=FALLBACK_MSG)


@router.get("/result/{thread_id}", response_model=ContentFinalResponse)
async def content_result(thread_id: str) -> ContentFinalResponse:
    """Consulta estado atual (polling do React / pickup do n8n)."""
    state = cn.load_content_state(thread_id)
    if state is None:
        return ContentFinalResponse(
            thread_id=thread_id, status="error", error="Sessão não encontrada ou expirada."
        )
    return ContentFinalResponse(
        thread_id=thread_id,
        status=str(state.get("status", "")),
        payload=dict(state.get("final_payload") or {}),
    )
