from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR / ".env.local", override=True)

from app.routes.content import router as content_router

app = FastAPI(title="EditorIA — Content Agents (LangGraph)")
app.include_router(content_router, prefix="/content")


@app.get("/")
def root() -> dict[str, str]:
    mode = os.getenv("ENV", "local")
    return {
        "status": "ok",
        "service": "editoria-langgraph",
        "env": mode,
    }
