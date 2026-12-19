"""Version 2 of the original providers → chat → reset flow."""

import secrets
from threading import Lock
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

import database
from core.dialog_history import dialog_history
from core.llm_provider import local_config, mode
from core.orchestrator import EXAMPLES, process_query

router = APIRouter()
SessionID = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{43}$")]
Provider = Literal["mock", "local"]
Mode = Literal["demo", "connected"]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(..., min_length=1, max_length=1000, examples=["Покажи заказы клиента Аврора"])
    session_id: SessionID | None = None
    provider: Provider | None = None

    @field_validator("message")
    @classmethod
    def _check_message(cls, value: str):
        text = value.strip()
        if not text or any(ord(char) < 32 and char not in "\n\t\r" for char in text):
            raise ValueError("Invalid message")
        try:
            text.encode()
        except UnicodeError:
            raise ValueError("Invalid message") from None
        return text


class ClearRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: SessionID


class Source(BaseModel):
    title: str
    detail: str


class ChatResponse(BaseModel):
    response: str
    session_id: SessionID
    mode: Mode
    provider: Provider
    route: Literal["customers", "orders", "sales", "stock", "moves", "docs", "clarify", "unsupported"]
    status: Literal["ok", "empty", "clarify", "unsupported"]
    generated: bool
    columns: list[str]
    rows: list[list[str]]
    sources: list[Source]
    suggestions: list[str]


class ProviderInfo(BaseModel):
    id: Provider
    name: str


class ProvidersResponse(BaseModel):
    providers: list[ProviderInfo]
    default: Provider
    mode: Mode
    examples: list[str]


class Problem(BaseModel):
    detail: str


def error_models(*codes):
    return {code: {"model": Problem} for code in codes}


@router.get("/api/providers", response_model=ProvidersResponse)
def get_providers():
    providers = [ProviderInfo(id="mock", name="Без генерации")]
    if local_config():
        providers.append(ProviderInfo(id="local", name="Локальная модель · справка"))
    return ProvidersResponse(providers=providers, default="mock", mode=mode(), examples=EXAMPLES)


# Bounded locks serialize overlapping turns without a growing lock dictionary.
_locks = [Lock() for _ in range(64)]


def session_guard(sid: str):
    return _locks[hash(sid) % len(_locks)]


@router.post(
    "/api/chat",
    response_model=ChatResponse,
    responses=error_models(400, 403, 404, 413, 415, 422, 429, 500, 503),
)
def chat(request: ChatRequest):
    """Ask one question. Without session_id a new conversation starts."""
    active = request.provider or "mock"
    if active == "local" and not local_config():
        raise HTTPException(422, "Выбранная модель не настроена.")
    sid = request.session_id or secrets.token_urlsafe(32)
    with session_guard(sid):
        history = dialog_history.get_history(sid)
        if request.session_id and not history:
            raise HTTPException(404, "Диалог завершён. Начните новый.")
        try:
            result, term = process_query(request.message, history, active)
        except database.DataUnavailable:
            raise HTTPException(
                503, "Данные ERP временно недоступны. Справку можно искать отдельно."
            ) from None
        response = ChatResponse(session_id=sid, mode=mode(), provider=active, **result)
        # Keep one small resolution record per turn; no raw messages or result rows.
        dialog_history.add_message(sid, "user", "", route=response.route, term=term)
        return response


@router.delete("/api/chat", status_code=204, responses=error_models(400, 403, 413, 415, 422, 429))
def clear_chat(request: ClearRequest) -> Response:
    """Forget a conversation without putting its bearer token in the URL."""
    with session_guard(request.session_id):
        dialog_history.clear(request.session_id)
    return Response(status_code=204)
