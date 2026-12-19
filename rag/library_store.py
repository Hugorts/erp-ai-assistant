"""Data-only corpus and bounded single-owner additions. No path supplied by a caller."""

import hashlib
import json
import os
import re
import stat
import unicodedata
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from .document_loader import MAX_BYTES, MAX_CHARS, REPOSITORY, _directory, _read, _split, _text

GUIDES = REPOSITORY / "knowledge_v3" / "guides.json"
# Review the synthetic instructions before changing this release fingerprint.
CORPUS_SHA256 = "949ca6cd531da5c5d65f75106f5e04f078547e9dbd0b3e2c5bb327206055ea9f"
REGISTRY = "manuals-v3.json"
MAX_GUIDES = 32
MAX_SECTIONS = 384
UNAVAILABLE = "Справочник недоступен. Проверьте хранилище и пересоберите индекс."


@dataclass(frozen=True)
class Section:
    id: str
    title: str
    text: str


@dataclass(frozen=True)
class Guide:
    id: str
    title: str
    category: str
    version: str
    date: str
    sections: tuple[Section, ...]
    text: str | None = None  # Only additions have a raw editable body.

    def metadata(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "category": self.category,
            "version": self.version,
            "date": self.date,
            "indexed": True,
            "editable": self.text is not None,
        }

    def citation(self, part: Section) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "section": part.id,
            "heading": part.title,
            "quote": part.text,
            "version": self.version,
        }


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().replace("ё", "е").split())


def _plain(value: str, limit: int, *, multiline: bool = False) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= limit or not any(c.isalpha() for c in value):
        raise ValueError(f"Ожидается текст с буквами, не более {limit} символов.")
    if not multiline and any(c in value for c in "\n\r\t"):
        raise ValueError("Название и категория должны занимать одну строку.")
    try:
        # Keep the original excerpt, not a sanitized or re-rendered approximation.
        if _text(value.encode()) != value:
            raise ValueError
        if re.search(r"[\[\]{}#|]|\*\*|__|\b(?:www\.|javascript:|data:)", normalize(value)):
            raise ValueError
    except ValueError:
        raise ValueError(
            "Нужен проверенный обычный текст без разметки, ссылок и служебных данных."
        ) from None
    return value if multiline else value.strip()


def addition(doc_id: str, title: str, category: str, text: str, version: str, day: str) -> Guide:
    title = _plain(title, 100)
    category = _plain(category, 48)
    text = _plain(text, 5000, multiline=True)
    if not re.fullmatch("local-[a-f0-9]{32}", doc_id) or not re.fullmatch("[1-9][0-9]{0,8}", version):
        raise ValueError("Неверная версия документа.")
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError("Неверная дата документа.")
    sections = []
    for paragraph in re.split(r"(?:\r?\n[ \t]*){2,}", text):
        for part in _split(paragraph):
            if not any(c.isalnum() for c in part) or len(sections) >= 48:
                raise ValueError("Проверьте абзацы. Максимум 48 содержательных фрагментов.")
            number = len(sections) + 1
            sections.append(Section(f"v{version}-p{number}", f"Фрагмент {number}", part))
    if not sections:
        raise ValueError("Добавьте текст документа.")
    return Guide(doc_id, title, category, version, day, tuple(sections), text)


@lru_cache(maxsize=1)
def _parse_trusted(data: bytes) -> tuple[Guide, ...]:
    if hashlib.sha256(data).hexdigest() != CORPUS_SHA256:
        raise ValueError("Unexpected corpus")
    guides = []
    for item in json.loads(data):
        sections = tuple(Section(**s) for s in item.pop("sections"))
        if any(len(s.text) > MAX_CHARS for s in sections):
            raise ValueError("Oversized section")
        guides.append(Guide(**item, sections=sections))
    return tuple(guides)


def _trusted() -> tuple[Guide, ...]:
    if GUIDES.parent.is_symlink():
        raise ValueError("Linked corpus")
    info = GUIDES.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_BYTES:
        raise ValueError("Invalid fixture")
    with GUIDES.open("rb") as stream:
        return _parse_trusted(stream.read(MAX_BYTES + 1).replace(b"\r\n", b"\n"))


def _encode(guides: tuple[Guide, ...]) -> bytes:
    if len(guides) > MAX_GUIDES or sum(len(g.sections) for g in guides) > MAX_SECTIONS:
        raise ValueError("Достигнут лимит документов или разделов.")
    items = [
        dict(doc_id=g.id, title=g.title, category=g.category, text=g.text, version=g.version, day=g.date)
        for g in guides
    ]
    content = json.dumps(items, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    fingerprint = hashlib.sha256(content).hexdigest().encode()
    result = b'{"sha256":"' + fingerprint + b'","guides":' + content + b"}\n"
    if len(result) > MAX_BYTES:
        raise ValueError("Локальная библиотека превышает 64 КиБ. Сократите текст или число дополнений.")
    return result


@lru_cache(maxsize=1)
def _decode(data: bytes) -> tuple[Guide, ...]:
    # Require the canonical format and checksum. This detects accidental corruption,
    # not a malicious operator with write access to this account.
    records = json.loads(data)["guides"]
    if not isinstance(records, list) or len(records) > MAX_GUIDES:
        raise ValueError("Invalid registry")
    guides = tuple(addition(**record) for record in records)
    if _encode(guides) != data:
        raise ValueError("Invalid registry format or digest")
    return guides


def distinct(guides: tuple[Guide, ...]) -> None:
    if len({g.id for g in guides}) != len(guides) or len({normalize(g.title) for g in guides}) != len(
        guides
    ):
        raise ValueError("Документ с таким названием уже есть. Отредактируйте его или выберите другое имя.")


def _private(info: os.stat_result) -> None:
    if info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("The additions store must be private")


def _read_additions(fd: int) -> tuple[Guide, ...]:
    import fcntl

    _private(os.fstat(fd))
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    found = False
    with os.scandir(fd) as entries:
        for entry in entries:
            if entry.name == ".DS_Store":
                continue
            if entry.name != REGISTRY:
                raise ValueError("Use a dedicated directory")
            _private(entry.stat(follow_symlinks=False))
            found = True
    return _decode(_read(fd, REGISTRY, MAX_BYTES)) if found else ()


@contextmanager
def session(*, refresh: bool = False):
    """Keep the physical directory open and locked until after the atomic swap."""
    with ExitStack() as stack:
        try:
            if refresh:
                _parse_trusted.cache_clear()
                _decode.cache_clear()
            bundled = _trusted()
            location = os.getenv("ERP_KB_DIR")
            fd = None
            local = ()
            if location:
                fd = stack.enter_context(_directory(Path(location)))
                local = _read_additions(fd)
            distinct(bundled + local)
        except (OSError, KeyError, TypeError, ValueError, RecursionError, NotImplementedError, ImportError):
            raise RuntimeError(UNAVAILABLE) from None
        yield fd, bundled, local


def persist(fd: int, guides: tuple[Guide, ...]) -> None:
    data = _encode(guides)
    temporary = f"pending-{uuid4().hex}"
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        writer = os.open(temporary, flags, 0o600, dir_fd=fd)
        try:
            with os.fdopen(writer, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, REGISTRY, src_dir_fd=fd, dst_dir_fd=fd)
        except BaseException:
            os.unlink(temporary, dir_fd=fd)
            raise
    except (OSError, NotImplementedError):
        raise RuntimeError(UNAVAILABLE) from None
    _decode.cache_clear()
