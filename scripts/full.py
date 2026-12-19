#!/usr/bin/env python3
"""Full Local. Odoo runs in its own Compose project; inference stays on this host."""

import argparse
import os
import signal
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from runtime_state import enable_library

ROOT = Path(__file__).resolve().parents[1]


def management(action, quiet=False):
    return subprocess.run(
        [sys.executable, "-IB", "odoo_demo/manage.py", action],
        cwd=ROOT,
        stdout=subprocess.DEVNULL if quiet else None,
        stderr=subprocess.DEVNULL if quiet else None,
        check=not quiet,
    ).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=8098, type=int)
    parser.add_argument("--model-config", help="Private local registry produced by the model setup tool")
    parser.add_argument("--library", help="Private external directory for owner-authored synthetic guides")
    parser.add_argument(
        "--attach", action="store_true", help="Use an already running own ERP and leave it intact"
    )
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535 or args.port in {18069, 18088}:
        parser.error("Choose an unprivileged application port outside the ERP and inference ports.")
    os.umask(0o077)
    with socket.socket() as test:
        try:
            test.bind(("127.0.0.1", args.port))
        except OSError:
            parser.error("Application port occupied. Select another --port.")
    with tempfile.TemporaryDirectory(prefix="erp3-home-") as home:
        env = {
            "PATH": os.environ.get("PATH", os.defpath),
            "HOME": home,
            "LANG": "C",
            "PYTHONUTF8": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "TMPDIR": home,
            "ERP_MODE": "connected",
            "ERP_SOURCE": "odoo",
            "OTEL_SDK_DISABLED": "true",
        }
        if args.model_config:
            registry = Path(os.path.abspath(Path(args.model_config).expanduser()))
            if registry != registry.resolve() or registry.is_relative_to(ROOT):
                parser.error(
                    "The model registry belongs outside the checkout and cannot be a symbolic link."
                )
            env.update(ERP_AI_CONFIG=str(registry), ERP_AI_ENABLED="1")
        enable_library(args.library, env)
        running = management("status", quiet=True) == 0
        if args.attach and not running:
            sys.exit("This checkout's ERP is not running. Omit --attach for automatic startup.")
        if not running:
            management("start")
        try:
            child = subprocess.Popen(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(args.port),
                    "--no-access-log",
                    "--no-proxy-headers",
                    "--limit-concurrency",
                    "32",
                ],
                cwd=ROOT,
                env=env,
                start_new_session=True,
            )

            def stop(*_):
                if child.poll() is None:
                    child.terminate()

            for signum in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
                signal.signal(signum, stop)
            print(f"Full Local: http://127.0.0.1:{args.port}/ · Stop: Ctrl+C", flush=True)
            code = child.wait()
            return 0 if code in (-signal.SIGTERM, -signal.SIGINT) else code
        finally:
            if not running:
                management("stop")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, subprocess.CalledProcessError):
        sys.exit("Check Docker Desktop, available ports, the private runtime directory and model setup.")
