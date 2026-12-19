"""v3 workspace APIs. No model or client supplied ERP endpoints, SQL or filesystem paths."""

import os
import secrets
from contextlib import contextmanager
from pathlib import Path
from stat import S_ISREG
from threading import BoundedSemaphore, Event, Lock
from time import perf_counter
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Response
from fastapi import Path as Param
from pydantic import ValidationError

import database
from app.contracts import Answer, Article, Cancel, CatalogItem, Draft, LocalModel, ModelChoice, State, Turn
from app.routes.chat import ClearRequest, error_models, session_guard
from core import flow, gateway
from core.dialog_history import DialogHistory
from rag import library

router = APIRouter(
    prefix="/api/v3", responses=error_models(400, 403, 404, 409, 413, 415, 422, 429, 500, 503)
)
chats = DialogHistory()
running: dict[str, Event] = {}
lock = Lock()
slots = BoundedSemaphore(8)
model_change = Lock()
DocId = Annotated[str, Param(pattern=r"^[a-z0-9][a-z0-9-]{0,80}$")]
Owner = Annotated[str | None, Header(alias="X-ERP-Owner", max_length=128)]


def database_ready():
    if flow.SOURCE == "odoo":
        from database import odoo_reader

        return odoo_reader.check()
    return database.check()


def owner_key() -> bytes | None:
    key = os.getenv("ERP_KB_OWNER_FILE")
    directory = os.getenv("ERP_KB_DIR")
    if not key or not directory:
        return None
    try:
        path = Path(key)
        info = path.lstat()
        if (
            not path.is_absolute()
            or path != path.resolve()
            or not S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_mode & 0o077
            or info.st_uid != os.geteuid()
            or info.st_size > 128
            or path.is_relative_to(Path(__file__).resolve().parents[2])
            or path.is_relative_to(Path(directory).resolve())
        ):
            return None
        payload = path.read_bytes().strip()
        return payload if len(payload) >= 32 and payload.isascii() else None
    except (OSError, ValueError):
        return None


def require_owner(value: str | None):
    expected = owner_key()
    if not expected or not value or not secrets.compare_digest(expected, value.encode()):
        raise HTTPException(403, "Нужен код владельца этой локальной библиотеки.")


@router.get("/status", response_model=State)
def status():
    """Live capabilities only. No raw model file paths or login data."""
    profile = (
        "full" if flow.SOURCE == "odoo" else "portable" if os.getenv("ERP_PORTABLE") == "1" else "quick"
    )
    return State(
        profile=profile,
        source=flow.SOURCE,
        database=database_ready(),
        knowledge=library.check(),
        ai=gateway.status(),
        manage_knowledge=owner_key() is not None,
        examples=[
            "Продажи Авроры за последний квартал"
            if flow.SOURCE == "odoo"
            else "Продажи за март 2026 по клиентам",
            "Покажи заказы клиента Аврора",
            "Какие остатки товара Кабель?",
            "Почему сумма заказов отличается от объёма продаж?",
            "Как оформить возврат товара?",
            "Список клиентов",
        ],
    )


@router.post("/model", response_model=LocalModel)
def model(choice: ModelChoice):
    """Select a registered local model or turn off inference for the local process."""
    if not model_change.acquire(blocking=False):
        raise HTTPException(409, "Уже идёт переключение модели.")
    try:
        if gateway.status()["state"] == "busy":
            raise HTTPException(409, "Остановите генерацию перед переключением.")
        return gateway.select(choice.profile, choice.model)
    except ValueError:
        raise HTTPException(422, "Профиль или модель не настроены на этом устройстве.") from None
    except (RuntimeError, OSError):
        raise HTTPException(503, "Локальная модель не запустилась. Отчёты доступны без неё.") from None
    finally:
        model_change.release()


@contextmanager
def registered(uid: str):
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "Все места для расчётов заняты. Повторите позже.")
    stop = Event()
    try:
        with lock:
            if uid in running:
                raise HTTPException(409, "Запрос уже выполняется.")
            running[uid] = stop
        try:
            yield stop
        finally:
            with lock:
                running.pop(uid, None)
    finally:
        slots.release()


@router.post("/chat", response_model=Answer)
def chat(turn: Turn):
    """Create a conversation or use a short-lived, in-memory context."""
    start = perf_counter()
    sid = turn.session_id or secrets.token_urlsafe(32)
    uid = str(turn.request_id) if turn.request_id else secrets.token_urlsafe(24)
    with registered(uid) as stop, session_guard(sid):
        entries = chats.get_history(sid)
        if turn.session_id and not entries:
            raise HTTPException(404, "Диалог завершён. Начните новый.")
        try:
            result, ctx = flow.pipeline.run(turn.message, [e["context"] for e in entries], stop)
            answer = Answer(
                **result.model_dump(), session_id=sid, latency_ms=round((perf_counter() - start) * 1000, 1)
            )
            if stop.is_set():
                raise flow.Interrupted
            chats.add_message(sid, "user", "", context=ctx)
            return answer
        except flow.Interrupted:
            raise HTTPException(409, "Запрос остановлен.") from None
        except flow.KnowledgeUnavailable:
            raise HTTPException(503, "Индекс справки недоступен. Проверьте раздел базы знаний.") from None
        except (database.DataUnavailable, ValidationError):
            raise HTTPException(
                503, "Нельзя подтвердить данные ERP. Можно отдельно открыть справку."
            ) from None


@router.post("/cancel", status_code=204)
def cancel(item: Cancel) -> Response:
    """Cancel only the in-flight request whose opaque ID is known to the caller."""
    with lock:
        stop = running.get(str(item.request_id))
        if stop:
            stop.set()
    return Response(status_code=204)


@router.delete("/chat", status_code=204)
def reset(item: ClearRequest) -> Response:
    with session_guard(item.session_id):
        chats.clear(item.session_id)
    return Response(status_code=204)


@contextmanager
def article_errors():
    try:
        yield
    except KeyError:
        raise HTTPException(404, "Такой инструкции нет в библиотеке.") from None
    except PermissionError:
        raise HTTPException(403, "Встроенные документы нельзя изменять.") from None
    except ValueError:
        raise HTTPException(
            422, "Проверьте название, раздел и текст инструкции. Не создавайте дубликаты."
        ) from None
    except (OSError, RuntimeError):
        raise HTTPException(503, "Индекс недоступен. Проверьте локальное хранилище.") from None


@router.get("/knowledge", response_model=list[CatalogItem])
def catalog():
    with article_errors():
        return library.catalog()


@router.get("/knowledge/{doc_id}", response_model=Article)
def article(doc_id: DocId):
    with article_errors():
        return library.document(doc_id)


@router.post("/knowledge", response_model=CatalogItem)
def create_article(data: Draft, owner: Owner = None):
    require_owner(owner)
    with article_errors():
        return library.add(**data.model_dump())


@router.post("/knowledge/{doc_id}/edit", response_model=CatalogItem)
def edit_article(doc_id: DocId, data: Draft, owner: Owner = None):
    require_owner(owner)
    with article_errors():
        return library.update(doc_id, **data.model_dump())


@router.delete("/knowledge/{doc_id}", status_code=204)
def remove_article(doc_id: DocId, owner: Owner = None) -> Response:
    require_owner(owner)
    with article_errors():
        library.remove(doc_id)
    return Response(status_code=204)


@router.post("/reindex", status_code=204)
def refresh(owner: Owner = None) -> Response:
    require_owner(owner)
    with article_errors():
        library.reindex()
    return Response(status_code=204)
