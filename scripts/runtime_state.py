"""Opt-in owner state outside the repository. No values are displayed or logged."""

import os
import secrets
from pathlib import Path
from stat import S_ISDIR, S_ISREG


def private(path: Path, *, directory: bool):
    info = path.lstat()
    correct_kind = S_ISDIR(info.st_mode) if directory else S_ISREG(info.st_mode) and info.st_nlink == 1
    if path != path.resolve() or not correct_kind or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise SystemExit(
            "A private directory (0700) or owner file (0600) is required outside the checkout."
        )


def enable_library(directory: str | None, env: dict):
    if not directory:
        return
    root = Path(os.path.abspath(Path(directory).expanduser()))
    if root != root.resolve() or root.is_relative_to(Path(__file__).resolve().parents[1]):
        raise SystemExit("Provide a physical directory outside the checkout for local additions.")
    root.mkdir(mode=0o700, exist_ok=True)
    private(root, directory=True)
    books = root / "articles"
    books.mkdir(mode=0o700, exist_ok=True)
    private(books, directory=True)
    key = root / "owner.key"
    if not key.exists():
        with key.open("x", encoding="ascii") as output:
            output.write(secrets.token_urlsafe(32))
    private(key, directory=False)
    env.update(ERP_KB_DIR=str(books), ERP_KB_OWNER_FILE=str(key))
