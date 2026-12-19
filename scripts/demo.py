#!/usr/bin/env python3
"""Start a disposable PostgreSQL cluster and demo API, or run the whole test suite.

This launcher never selects a pre-existing server, service file or user database.
Requires PostgreSQL 18 tools in PATH. Unix sockets only; no TCP database port.
"""

import argparse
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from runtime_state import enable_library

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ("initdb", "pg_ctl", "psql", "createdb")


def executable(name):
    candidate = shutil.which(name)
    if not candidate:
        raise SystemExit(f"{name} missing. Put PostgreSQL 18 bin first in PATH.")
    return candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8097)
    parser.add_argument("--library", help="Private directory outside the checkout for synthetic articles")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--test", action="store_true", help="Run tests against a fresh database and stop")
    mode.add_argument(
        "--connected",
        action="store_true",
        help="Optional reviewed manuals and loopback model on the synthetic database",
    )
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choose an unprivileged HTTP port")
    if not args.test:
        with socket.socket() as test:
            try:
                test.bind(("127.0.0.1", args.port))
            except OSError:
                parser.error("Application port occupied. Select another --port.")
    paths = {name: executable(name) for name in TOOLS}
    os.umask(0o077)
    base = Path(tempfile.mkdtemp(prefix="erpd-", dir="/tmp"))
    # Delete only this private scratch directory, after confirming the database stopped.
    cluster = base / "db"
    env = {
        "PATH": os.environ.get("PATH", os.defpath),
        "HOME": str(base),
        "LANG": "C",
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "TMPDIR": str(base),
        "ERP_MODE": "demo",
        "ERP_DB_HOST": str(base),
        "ERP_DB_PORT": "55432",
        "ERP_DB_NAME": "erp_demo",
        "ERP_DB_USER": "erp_reader",
    }

    if not args.test:
        enable_library(args.library, env)

    if args.connected:
        env["ERP_MODE"] = "connected"
        for key in ("ERP_DOCS_DIR", "ERP_LOCAL_MODEL", "ERP_LOCAL_PORT"):
            if key in os.environ:
                env[key] = os.environ[key]

    def pg(name, *options, capture=False):
        result = subprocess.run(
            [paths[name], *options],
            env=env,
            cwd=ROOT,
            check=True,
            start_new_session=True,
            text=True,
            stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
        )
        return result.stdout

    try:
        version = pg("initdb", "--version", capture=True)
        if not re.search(r"\b18\.", version):
            raise SystemExit("PostgreSQL 18 is required for this launcher.")
        pg(
            "initdb",
            "--username=postgres",
            "--auth-local=trust",
            "--auth-host=reject",
            "--encoding=UTF8",
            "--locale=C",
            "-D",
            str(cluster),
        )
        options = f"-h '' -k {base} -p 55432 -c unix_socket_permissions=0700"
        pg("pg_ctl", "-D", str(cluster), "-l", str(base / "db.log"), "-o", options, "-w", "start")
        dbargs = ["-h", str(base), "-p", "55432", "-U", "postgres"]
        pg("createdb", *dbargs, "erp_demo")
        pg("psql", "-X", *dbargs, "-v", "ON_ERROR_STOP=1", "-d", "erp_demo", "-f", "database/demo.sql")
        # End privileged bootstrap access before handing off to the application.
        pg("pg_ctl", "-D", str(cluster), "-m", "fast", "-w", "stop")
        (cluster / "pg_hba.conf").write_text(
            "local erp_demo erp_reader trust\nlocal all all reject\n", encoding="ascii"
        )
        pg("pg_ctl", "-D", str(cluster), "-l", str(base / "db.log"), "-o", options, "-w", "start")
        if args.test:
            env["ERP_TEST_DATABASE"] = "1"
            argv = [sys.executable, "-B", "-m", "pytest", "-q"]
        else:
            label = "Connected Mode · synthetic DB" if args.connected else "Demo Mode"
            print(
                f"\nStarting {label} at http://127.0.0.1:{args.port}/ · Wait for Uvicorn · Stop: Ctrl+C\n",
                flush=True,
            )
            argv = [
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
            ]
        child = subprocess.Popen(argv, cwd=ROOT, env=env, start_new_session=True)

        def stop(signum, frame):
            if child.poll() is None:
                child.terminate()

        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, stop)
        code = child.wait()
        return 0 if code in (-signal.SIGTERM, -signal.SIGINT) else code
    finally:
        if (cluster / "postmaster.pid").exists():
            pg("pg_ctl", "-D", str(cluster), "-m", "fast", "-w", "stop")
        if not (cluster / "postmaster.pid").exists():
            shutil.rmtree(base)


if __name__ == "__main__":
    raise SystemExit(main())
