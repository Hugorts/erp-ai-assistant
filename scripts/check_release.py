"""Offline release hygiene for a clean tracked tree or unpacked public archive.

Complements a dedicated, redacted secrets scanner. Never prints file contents.
"""

import ast
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree

root = Path(__file__).resolve().parents[1]
if (root / ".git").is_dir():
    relpaths = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")
    paths = [root / p for p in relpaths if p]
else:
    paths = [p for p in root.rglob("*") if p.is_file()]
links = 0
errors = []
for path in sorted(paths):
    rel = str(path.relative_to(root))
    try:
        assert path.resolve().is_relative_to(root) and not path.is_symlink() and path.is_file()
        assert path.stat().st_size <= 24 * 1024**2
        assert path.name != ".env" and path.suffix not in {
            ".bak",
            ".pem",
            ".key",
            ".tar",
            ".zip",
            ".dump",
            ".db",
            ".log",
            ".gguf",
            ".pyc",
            ".onnx",
        }
        if path.suffix in {".mp4", ".png"}:
            assert rel.startswith("assets/")
            continue
        body = path.read_text("utf-8")
        assert "\x00" not in body
        assert not re.search(r"/(?:Users|home)/[^/\s]+/|[A-Za-z]:\\\\Users\\\\", body)
        assert not re.search(r"(?i)(?:https?|postgresql|postgres)://[^\s/:]+:[^\s/]+@", body)
        if path.suffix == ".py":
            ast.parse(body)
        elif path.suffix == ".json":
            json.loads(body)
        elif path.suffix in {".xml", ".svg"}:
            ElementTree.fromstring(body)
        elif path.suffix == ".md":
            assert body.count(chr(96) * 3) % 2 == 0
            for href in re.findall(r"\]\(([^)]+)\)", body):
                if href.startswith(("https://", "http://127.0.0.1:")):
                    continue
                target = href.partition("#")[0]
                if not target:
                    continue
                destination = (path.parent / unquote(target)).resolve()
                assert destination.is_relative_to(root) and destination.exists()
                links += 1
    except (AssertionError, ValueError, UnicodeError, OSError, SyntaxError, ElementTree.ParseError):
        errors.append(rel)
if errors:
    raise SystemExit("Check file policy, syntax or missing links: " + ", ".join(errors))
print(f"Release hygiene: {len(paths)} files and {links} relative links.")
