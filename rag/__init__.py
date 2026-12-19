"""Public contract for local, extractive documentation search."""

from functools import lru_cache

from .document_loader import demo_texts, local_texts, passages
from .embeddings import Index


@lru_cache(maxsize=2)
def _index(texts: tuple[str, ...], local: bool) -> Index:
    return Index(passages(texts, local=local))


def _sources() -> tuple[tuple[str, Index], ...]:
    local = local_texts()
    demo = ("Из демо-инструкции", _index(demo_texts(), False))
    if local:
        return ("Из локальной инструкции", _index(local, True)), demo
    return (demo,)


def check() -> bool:
    """A failed import disables search; never serve a stale snapshot."""
    try:
        return bool(_sources())
    except (OSError, ValueError, NotImplementedError):
        return False


def _empty(message: str) -> dict:
    return {"response": message, "columns": [], "rows": [], "sources": [], "status": "empty"}


def search(question: str) -> dict:
    """No file selection, model invocation or command execution via question."""
    if not isinstance(question, str) or not 1 <= len(question) <= 1024:
        return _empty("Задайте короткий вопрос о работе в ERP.")
    try:
        indexes = _sources()
    except (OSError, ValueError, NotImplementedError):
        return _empty("Справочник недоступен. Проверьте настройки и формат документов.")
    for label, index in indexes:
        if best := index.best(question):
            return {
                "response": f"{label}:\n{best.body}",
                "columns": [],
                "rows": [],
                "sources": [{"title": best.title, "detail": best.body}],
                "status": "ok",
            }
    return _empty("В справочнике нет подходящего фрагмента. Уточните операцию или термин.")
