#!/usr/bin/env python3
"""Manage only this checkout's localhost-only synthetic ERP demo."""

import argparse
import hashlib
import ipaddress
import json
import os
import re
import secrets
import socket
import stat
import subprocess
import sys
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = "erp_analyst19"
STATE = HERE.parents[1] / "internal" / "odoo19"
LABEL = "dev.erp-analyst19.owner"
OWNER = hashlib.sha256(os.fsencode(HERE)).hexdigest()[:24]
PORT = 18069


def docker(*args, capture=True, data=None, timeout=60):
    # Explicit project file and environment; no project-local .env expansion.
    environment = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
    environment.update(ERP19_OWNER=OWNER, COMPOSE_DISABLE_ENV_FILE="1")
    run = subprocess.run(
        ["docker", *args],
        env=environment,
        cwd=HERE,
        check=True,
        text=True,
        input=data,
        stdout=subprocess.PIPE if capture else None,
        timeout=timeout,
    )
    return run.stdout


def compose(*args, data=None):
    docker(
        "compose",
        "--env-file",
        os.devnull,
        "-p",
        PROJECT,
        "-f",
        str(HERE / "compose.yaml"),
        *args,
        data=data,
        capture=False,
        timeout=480,
    )


def guard():
    if os.environ.get("DOCKER_HOST") or not docker(
        "context", "inspect", "--format", '{{(index .Endpoints "docker").Host}}'
    ).strip().startswith(("unix://", "npipe://")):
        sys.exit("A local Docker Desktop / Unix-socket context is required.")
    # Stop on *any* conflicting name or Compose project label, including stopped
    # objects. A copied checkout may not take over a different project's data.
    label = f"com.docker.compose.project={PROJECT}"
    owned = set()
    for prefix, kinds in (
        (("ps", "-a"), ("web-1", "db-1", "loopback-1")),
        (("network", "ls"), ("default", "edge")),
        (("volume", "ls"), ("pg", "files", "socket")),
    ):
        kind = prefix[0]
        field = "Names" if kind == "ps" else "Name"
        separator = "-" if kind == "ps" else "_"
        expected = {PROJECT + separator + k for k in kinds}
        fmt = "{{." + field + '}}|{{.Label "' + LABEL + '"}}'
        # Docker network ls/volume ls implement Label differently on releases.
        for selector in ("name=" + PROJECT, "label=" + label):
            lines = docker(*prefix, "--filter", selector, "--format", fmt)
            for line in lines.splitlines():
                name, _, marker = line.partition("|")
                if name not in expected or marker != OWNER:
                    sys.exit("A Docker resource conflicts with this checkout; nothing changed.")
                owned.add(name)
    return owned


def preflight():
    """Never download, retag or reconfigure host resources on a normal start."""
    config = json.loads(
        docker(
            "compose",
            "--env-file",
            os.devnull,
            "-p",
            PROJECT,
            "-f",
            str(HERE / "compose.yaml"),
            "config",
            "--format",
            "json",
        )
    )
    for image in sorted({s["image"] for s in config["services"].values()}):
        try:
            docker("image", "inspect", "--format", "{{.Id}}", image)
        except subprocess.CalledProcessError:
            sys.exit(f"Missing pinned image. While online run: docker pull {image}")
    needed = {
        ipaddress.ip_network(c["subnet"]) for n in config["networks"].values() for c in n["ipam"]["config"]
    }
    names = docker("network", "ls", "--format", "{{.Name}}").splitlines()
    others = [name for name in names if name not in {PROJECT + "_default", PROJECT + "_edge"}]
    if others:
        values = docker("network", "inspect", "--format", "{{json .IPAM.Config}}", *others)
        for line in values.splitlines():
            for network in json.loads(line) or ():
                if network.get("Subnet") and any(
                    ipaddress.ip_network(network["Subnet"], strict=False).overlaps(n) for n in needed
                ):
                    sys.exit("A demo subnet overlaps an existing network. No Docker resources changed.")


def owned_port(owned):
    name = PROJECT + "-loopback-1"
    if name not in owned:
        return False
    ports = json.loads(docker("inspect", "--format", "{{json .NetworkSettings.Ports}}", name))
    return isinstance(ports, dict) and ports.get("8069/tcp") == [
        {"HostIp": "127.0.0.1", "HostPort": str(PORT)}
    ]


def checked_state(create):
    if STATE.resolve() != STATE:
        sys.exit("The private runtime path cannot be a symbolic link.")
    if not STATE.exists() and create:
        STATE.mkdir(mode=0o700, parents=True)
    s = STATE.stat()
    if not stat.S_ISDIR(s.st_mode) or s.st_mode & 0o077 or s.st_uid != os.getuid():
        sys.exit("Invalid permissions on the private Odoo state directory.")
    return STATE


def credentials(create):
    root = checked_state(create)
    result = {}
    for kind in ("reader", "viewer"):
        path = root / (kind + ".key")
        if not path.exists() and create:
            with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as out:
                out.write(secrets.token_hex(32))
        s = path.lstat()
        if (
            not stat.S_ISREG(s.st_mode)
            or s.st_mode & 0o077
            or s.st_uid != os.getuid()
            or s.st_nlink != 1
            or s.st_size != 64
        ):
            sys.exit("Private Odoo file invalid.")
        result[kind] = path.read_text()
        if not re.fullmatch("[0-9a-f]{64}", result[kind]):
            sys.exit("Private Odoo file invalid.")
    return json.dumps(result)


def healthy():
    conn = HTTPConnection("127.0.0.1", PORT, timeout=5)
    try:
        conn.request("GET", "/erp-demo/ready")
        response = conn.getresponse()
        return response.status == 200 and json.loads(response.read(1024)) == {"status": "pass"}
    except (OSError, ValueError, HTTPException):
        return False
    finally:
        conn.close()


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["start", "status", "verify", "stop", "reset"])
    parser.add_argument("--confirm")
    args = parser.parse_args()
    t0 = time.monotonic()
    owned = guard()
    if args.command == "status":
        compose("ps", "--all")
        if not owned_port(owned) or not healthy():
            sys.exit("ERP demo is not healthy.")
        credentials(False)
        print("Odoo 19 and PostgreSQL are reachable.")
        return
    if args.command == "verify":
        if not owned_port(owned) or not healthy():
            sys.exit("Start the healthy private demo first.")
        # These checks run in containers with Docker operator privileges.
        # Neither the SQL nor the shell is available to the backend or model.
        compose(
            "exec",
            "-T",
            "db",
            "psql",
            "-X",
            "-v",
            "ON_ERROR_STOP=1",
            "-d",
            PROJECT,
            data=(HERE / "audit.sql").read_text(),
        )
        compose(
            "exec",
            "-T",
            "web",
            "odoo",
            "shell",
            "-c",
            "/tmp/odoo-demo.conf",
            "-d",
            PROJECT,
            "--no-http",
            data=(HERE / "bootstrap" / "check_acl.py").read_text(),
        )
        return
    if args.command == "stop":
        if owned:
            compose("stop", "loopback", "web", "db")
        return
    if args.command == "reset":
        if args.confirm != PROJECT:
            sys.exit("This deletes the private synthetic volumes. Repeat with --confirm erp_analyst19")
        if owned:
            compose("down", "--volumes")
        print("Synthetic volumes removed. Use start to rebuild them; local keys are retained.")
        return

    if owned_port(owned) and healthy():
        credentials(False)
        print("Odoo demo already running.")
        return
    with socket.socket() as test:
        try:
            test.bind(("127.0.0.1", PORT))
        except OSError:
            sys.exit("Port 18069 is busy or the demo is unhealthy; inspect status first.")
    preflight()
    auth = credentials(create=PROJECT + "_files" not in owned)
    compose("up", "-d", "--wait", "--wait-timeout", "90", "db")
    compose("run", "--rm", "-T", "--no-deps", "web", "init", data=auth)
    compose("up", "-d", "--wait", "--wait-timeout", "120", "loopback")
    if not owned_port(guard()) or not healthy():
        sys.exit("Container started, but host health check failed.")
    print(f"Odoo ready at http://127.0.0.1:18069 ({time.monotonic() - t0:.1f}s)")


if __name__ == "__main__":
    try:
        run()
    except (subprocess.SubprocessError, OSError):
        sys.exit(
            "Local demo action failed. Check Docker, the pinned images and the private state directory."
        )
