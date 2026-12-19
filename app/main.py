"""FastAPI application. One server process, same-origin browser, no external assets."""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import __version__
from app.routes import workspace
from app.routes.chat import router
from app.transport import LocalOnly, reject
from core import flow, gateway
from core.llm_provider import local_config, mode
from rag import library

mode()
local_config()


@asynccontextmanager
async def lifespan(app):
    if os.getenv("ERP_AI_ENABLED") == "1":
        gateway.select("auto", None)
    try:
        yield
    finally:
        gateway.shutdown()


app = FastAPI(
    lifespan=lifespan,
    title="ERP AI Assistant",
    version=__version__,
    description="Read-only assistant API, not an Odoo REST API.",
    docs_url=None,
    redoc_url=None,
)
app.add_middleware(LocalOnly)
if flow.SOURCE == "postgres":
    app.include_router(router)
app.include_router(workspace.router)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if request.url.path.startswith("/api/v3/"):
        return reject(
            "Проверьте формат и длину полей. Код владельца вводите только в форме управления библиотекой.",
            422,
        )
    return reject("Проверьте запрос: текст от 1 до 1000 символов, корректный диалог и режим.", 422)


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    mode: Literal["demo", "connected"]
    database: bool
    knowledge: bool


@app.get("/health", response_model=Health)
def health_check():
    """Check the two mandatory read tools; the optional model is not contacted."""
    db = workspace.database_ready()
    kb = library.check()
    return Health(
        status="ok" if db and kb else "degraded",
        version=__version__,
        mode=mode(),
        database=db,
        knowledge=kb,
    )


FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"


@app.get("/", include_in_schema=False)
def serve_index():
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
