"""Create a private external registry of explicitly selected, trusted GGUF files."""

import argparse
import json
import os
from pathlib import Path

from core import gateway_provider as gp


def main(args=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--config", type=Path, required=True, help="New external JSON file (absolute path)")
    cli.add_argument(
        "--model", action="append", required=True, help="ID=/absolute/path/to/model.gguf; repeatable"
    )
    cli.add_argument("--auto", required=True, help="Default registered ID")
    cli.add_argument("--light", required=True, help="Low-memory registered ID")
    choice = cli.parse_args(args)
    entries = {}
    for value in choice.model:
        name, _, location = value.partition("=")
        if name in entries:
            cli.error("Duplicate model ID")
        entries[name] = location
    obj = dict(provider="llama.cpp", models=entries, auto=choice.auto, light=choice.light)
    if not gp.validate_registry(obj):
        cli.error("Invalid IDs, profiles or external GGUF files (see docs/models.md)")
    path = choice.config
    data = json.dumps(obj, ensure_ascii=False, indent=2).encode() + b"\n"
    if not path.is_absolute() or path.resolve().is_relative_to(gp.REPO) or len(data) > 16384:
        cli.error("Choose an absolute external config path; limit 16 KiB")
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
    except OSError:
        cli.error("Cannot create file. Check directory permissions or choose a new filename.")
    print("Registered:", ", ".join(entries))
    print(
        "Runtime:", gp.BUILD if gp.runtime_compatible() else "missing or incompatible; see docs/models.md"
    )


if __name__ == "__main__":
    main()
