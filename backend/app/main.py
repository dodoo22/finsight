"""FastAPI application entry point.

    uv run uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import ai, companies, data, lab, meta, paper, screening, strategies, user
from app.config import get_settings
from app.data.seed import ensure_seeded


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_seeded()
    yield


app = FastAPI(title="FinSight 個人化財報分析 API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (meta.router, companies.router, strategies.router, screening.router, ai.router, user.router, data.router, paper.router, lab.router):
    app.include_router(r)


@app.get("/api/health")
def health():
    return {"status": "ok"}
