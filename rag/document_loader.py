"""Small, bounded document sources. Paths come only from the operator."""

import os
import re
import stat
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
DEMO = REPOSITORY / "knowledge_base"
DEMO_FILES = ("sales.md", "customers.md", "inventory.md")
MAX_BYTES = 64 * 1024
MAX_TOTAL = 512 * 1024
MAX_FILES = 32
MAX_ENTRIES = 128
MAX_PASSAGES = 2048
MAX_CHARS = 360

# Reject obvious metadata, links, secrets and instruction markers rather
# than rewriting them into a misleading "quote". Not an access-control filter.
_UNSUITABLE = re.compile(
    r"[<>/@\\`]|\]\(|^[ \t]*(?:---|\+\+\+|~~~)|\S{160}|(?:\d{1,3}\.){3}\d{1,3}"
    r"|\b(?:localhost|authorization|bearer|cookies?|passw(?:or)?d|secret|token|api[ _-]?key"
    r"|private key|access key|парол\w*|токен\w*|ключ доступа|секрет\w*)\b"
    r"|\b(?:system|assistant|developer|tool|user|система|ассистент)\s*:"
    r"|\b(?:ignore|disregard|forget|игнорир\w*|проигнорир\w*|забуд\w*)\b"
    r"|(?:system|системн\w*)\s+(?:prompt|instructions?|промпт|инструкци\w*)",
    re.IGNORECASE | re.MULTILINE,
)
_HEADING = re.compile(r"^(#{1,6})[ \t]+([^\r\n]+)", re.MULTILINE)


@dataclass(frozen=True)
class Passage:
    title: str
    heading: str
    body: str


def _text(data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise ValueError("File too large")
    text = data.decode("utf-8-sig")
    if any(not c.isprintable() and c not in "\r\n\t" and unicodedata.category(c) != "Zs" for c in text):
        raise ValueError("Unsupported control characters")
    if _UNSUITABLE.search(unicodedata.normalize("NFKC", text)):
        raise ValueError("Use reviewed plain text only")
    return text


def demo_texts() -> tuple[str, ...]:
    if DEMO.is_symlink():
        raise ValueError("Linked demo folder")
    texts = []
    for name in DEMO_FILES:
        path = DEMO / name
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_BYTES:
            raise ValueError("Invalid fixture")
        with path.open("rb") as stream:
            texts.append(_text(stream.read(MAX_BYTES + 1)))
    return tuple(texts)


@contextmanager
def _directory(location: Path):
    if (
        os.name != "posix"
        or not location.is_absolute()
        or any(p.startswith(".") for p in location.parts)
        or location in REPOSITORY.parents
        or location.is_relative_to(REPOSITORY)
        or location == Path.home()
        or len(location.parts) < 2
    ):
        raise ValueError("Choose a dedicated physical directory outside the checkout")
    # Walk from the filesystem root with no-follow at *each* component.
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    fd = os.open(location.anchor, flags)
    try:
        repo_info = REPOSITORY.stat()
        for component in location.parts[1:]:
            child = os.open(component, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            if os.path.samestat(repo_info, os.fstat(fd)):
                raise ValueError("Inside checkout")
        if os.fstat(fd).st_mode & 0o022:
            raise ValueError("Directory writable by others")
        yield fd
    finally:
        os.close(fd)


def _read(fd: int, name: str, remaining: int) -> bytes:
    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or info.st_mode & 0o022
        or info.st_size > min(MAX_BYTES, remaining)
    ):
        raise ValueError("Unsafe or oversized document")
    file_fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    try:
        if not os.path.samestat(info, os.fstat(file_fd)):
            raise ValueError("File replaced during import")
        data = os.read(file_fd, info.st_size + 1)
        if len(data) != info.st_size or os.fstat(file_fd).st_ctime_ns != info.st_ctime_ns:
            raise ValueError("File changed during import")
        return data
    finally:
        os.close(file_fd)


def local_texts() -> tuple[str, ...]:
    mode = os.getenv("ERP_MODE", "demo")
    if mode not in {"demo", "connected"}:
        raise ValueError("Unknown mode")
    raw = os.getenv("ERP_DOCS_DIR")
    if mode == "demo" or not raw:
        return ()
    with _directory(Path(raw)) as fd:
        names = []
        with os.scandir(fd) as entries:
            for n, entry in enumerate(entries, start=1):
                if n > MAX_ENTRIES:
                    raise ValueError("Too many directory entries")
                if not entry.name.startswith(".") and entry.name.lower().endswith((".txt", ".md")):
                    names.append(entry.name)
        if not 1 <= len(names) <= MAX_FILES:
            raise ValueError("Invalid document count")
        texts = []
        remaining = MAX_TOTAL
        for name in sorted(names):
            data = _read(fd, name, remaining)
            texts.append(_text(data))
            remaining -= len(data)
        return tuple(texts)


def _split(section: str):
    """Prefer paragraph, sentence and word boundaries. Never paraphrase."""
    start = 0
    while start < len(section):
        end = start + MAX_CHARS
        if end < len(section):
            for boundary in ("\n\n", "\n", ". ", "! ", "? ", " "):
                cut = section.rfind(boundary, start, end)
                if cut > start:
                    end = cut + 1
                    break
        if part := section[start:end].strip():
            yield part
        start = end


def passages(texts: tuple[str, ...], *, local: bool) -> list[Passage]:
    results = []
    for number, text in enumerate(texts, start=1):
        previous = len(results)
        label = f"Локальный документ {number:02d}" if local else "Демо"
        chapter = heading = ""
        start = 0
        for marker in [*_HEADING.finditer(text), None]:
            end = marker.start() if marker else len(text)
            title = " · ".join(x for x in (label, chapter, heading) if x)
            for part in _split(text[start:end]):
                if len(results) >= MAX_PASSAGES:
                    raise ValueError("Too many passages")
                results.append(Passage(title, heading or chapter, part))
            if marker:
                caption = marker[2].strip()[:80]
                if marker[1] == "#":
                    chapter, heading = caption, ""
                else:
                    heading = caption
                start = marker.end()
        if len(results) == previous:
            raise ValueError("Document without body")
    return results
