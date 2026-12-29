"""Точка входа FastAPI.

В dev-режиме фронтенд крутится на Vite (порт 5173) и проксирует /api на 8000.
В «продакшене» этот же процесс отдаёт собранный frontend/dist, поэтому для
проверки достаточно одной команды `uvicorn app.main:app`.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db, engine
from .engine import GameError
from .routers import analytics, automation, catalog, game

DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    with db.get_conn() as conn:
        db.init_db(conn)
    yield


app = FastAPI(
    title="От ларька до сети",
    description="Игра-симулятор магазина: закупки, продажи, автоматизация и адаптивный спрос.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(GameError)
async def game_error_handler(request: Request, exc: GameError) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={"error": {"code": exc.code, "message": exc.message, "data": exc.data}},
    )


@app.get("/api/health")
def health() -> dict:
    with db.get_conn() as conn:
        return {"ok": True, "day": engine.get_day(conn), "schema": db.SCHEMA_VERSION}


@app.get("/health")
def health_alias() -> dict:
    """Удобно для проверок и health-check платформ."""
    return health()


app.include_router(game.router)
app.include_router(catalog.router)
app.include_router(analytics.router)
app.include_router(automation.router)

if DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(DIST_DIR), html=True), name="frontend")
