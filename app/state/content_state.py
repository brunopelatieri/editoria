"""Estado do grafo de conteúdo e modelos de request/response da API."""

from __future__ import annotations

from typing import Any, Literal, Optional, TypedDict

from pydantic import BaseModel, Field

Target = Literal["blog", "facebook", "instagram", "x", "linkedin", "tiktok"]
ImageMode = Literal["generate", "describe", "attach", "none"]
ImageProvider = Literal["gpt_image", "nano_banana"]
Phase = Literal["draft", "revise", "image", "finalize"]
Status = Literal[
    "drafting",
    "awaiting_text_approval",
    "awaiting_image_approval",
    "ready_to_publish",
    "error",
]


class ContentState(TypedDict, total=False):
    thread_id: str
    brief: str
    segment: str
    target: Target
    language: str
    brand_voice: str

    image_mode: ImageMode
    image_provider: ImageProvider
    image_url: str          # url informada pelo usuário (modes describe/attach)
    image_context: str      # descrição gerada pelo LLM (mode describe)
    aspect_ratio: str

    phase: Phase
    feedback: str           # feedback humano para revisão de texto
    image_feedback: str     # feedback humano para regenerar imagem

    draft: str              # texto gerado (markdown p/ blog, copy p/ social)
    image_prompt: str       # prompt construído para o provider de imagem
    image_result_url: str   # url pública da imagem gerada (Supabase Storage)

    status: Status
    final_payload: dict[str, Any]


# ---------- API models ----------


class ContentStartRequest(BaseModel):
    brief: str
    segment: str = "generico"
    target: Target
    language: str = "pt-BR"
    brand_voice: str = ""
    image_mode: ImageMode = "none"
    image_provider: Optional[ImageProvider] = None
    image_url: Optional[str] = None
    aspect_ratio: Optional[str] = None


class ContentDraftResponse(BaseModel):
    thread_id: str
    status: str
    draft: str = ""
    image_context: str = ""
    error: str = ""


class ContentReviseRequest(BaseModel):
    thread_id: str
    feedback: str


class ContentApproveTextRequest(BaseModel):
    thread_id: str


class ContentImageResponse(BaseModel):
    thread_id: str
    status: str
    image_prompt: str = ""
    image_url: str = ""
    error: str = ""


class ContentReviseImageRequest(BaseModel):
    thread_id: str
    feedback: str


class ContentApproveImageRequest(BaseModel):
    thread_id: str


class ContentFinalResponse(BaseModel):
    thread_id: str
    status: str
    payload: dict[str, Any] = Field(default_factory=dict)
    error: str = ""
