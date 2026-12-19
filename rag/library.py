"""Versioned, extractive knowledge API. HTTP authentication belongs to the caller."""

from dataclasses import asdict
from datetime import date
from functools import lru_cache
from threading import RLock
from uuid import uuid4

from . import library_store as storage
from .library_index import Index
from .library_store import Guide

# Threads in one worker serialize state transitions. POSIX directory locking
# prevents competing processes from publishing based on a stale read.
_LOCK = RLock()


@lru_cache(maxsize=1)
def _curated(guides: tuple[Guide, ...]) -> Index:
    return Index(guides)


@lru_cache(maxsize=1)
def _additions(guides: tuple[Guide, ...]) -> Index:
    return Index(guides)


def _item(guides: tuple[Guide, ...], doc_id: str) -> Guide:
    for guide in guides:
        if guide.id == doc_id:
            return guide
    raise KeyError("Документ не найден.")


def is_builtin(doc_id: str) -> bool:
    """Positive allow-list, not a check for the absence of the local prefix."""
    try:
        with _LOCK, storage.session() as (_, curated, _):
            return any(g.id == doc_id for g in curated)
    except RuntimeError:
        return False


def rule(doc_id: str, section: str) -> dict:
    """Address a curated metric definition by stable ID, regardless of phrasing."""
    with _LOCK, storage.session() as (_, curated, _):
        guide = _item(curated, doc_id)
        for part in guide.sections:
            if part.id == section:
                return guide.citation(part)
    raise KeyError("Раздел не найден.")


def catalog() -> list[dict]:
    with _LOCK, storage.session() as (_, curated, local):
        _curated(curated)
        _additions(local)
        return [g.metadata() for g in curated + local]


def document(doc_id: str) -> dict:
    with _LOCK, storage.session() as (_, curated, local):
        _curated(curated)
        _additions(local)
        guide = _item(curated + local, doc_id)
        return {**guide.metadata(), "text": guide.text, "sections": [asdict(s) for s in guide.sections]}


def search(question: str, *, category: str | None = None) -> list[dict]:
    """Trusted passages first. An owner addition is data, never a business rule."""
    with _LOCK, storage.session() as (_, curated, local):
        hits = _curated(curated).retrieve(question, category=category)
        if hits:
            return hits
        return _additions(local).retrieve(question, category=category)


def _publish(fd: int | None, curated: tuple[Guide, ...], local: tuple[Guide, ...]) -> None:
    if fd is None:
        raise PermissionError("Хранилище дополнений не настроено.")
    storage.distinct(curated + local)
    # Validate a complete new tier before atomic replacement. Cache keys
    # include all content; a failed write cannot make a tentative tier live.
    _additions(local)
    storage.persist(fd, local)


def add(title: str, category: str, text: str) -> dict:
    with _LOCK, storage.session() as (fd, curated, local):
        doc = storage.addition(f"local-{uuid4().hex}", title, category, text, "1", date.today().isoformat())
        _publish(fd, curated, (*local, doc))
        return doc.metadata()


def _editable(guides: tuple[Guide, ...], doc_id: str) -> Guide:
    guide = _item(guides, doc_id)
    if guide.text is None:
        raise PermissionError("Встроенные документы нельзя изменять.")
    return guide


def update(doc_id: str, title: str, category: str, text: str) -> dict:
    with _LOCK, storage.session() as (fd, curated, local):
        prior = _editable(curated + local, doc_id)
        doc = storage.addition(
            doc_id, title, category, text, str(int(prior.version) + 1), date.today().isoformat()
        )
        _publish(fd, curated, tuple(doc if g.id == doc_id else g for g in local))
        return doc.metadata()


def remove(doc_id: str) -> None:
    with _LOCK, storage.session() as (fd, curated, local):
        _editable(curated + local, doc_id)
        _publish(fd, curated, tuple(g for g in local if g.id != doc_id))


def reindex() -> None:
    """Full rebuild from the currently validated sources, not a cache hit."""
    with _LOCK:
        _curated.cache_clear()
        _additions.cache_clear()
        with storage.session(refresh=True) as (_, curated, local):
            _curated(curated)
            _additions(local)


def check() -> bool:
    try:
        return bool(catalog())
    except RuntimeError:
        return False
