"""Verify Auto, Light and Manual through a dedicated Full Local app.

Use only when this checkout's synthetic Odoo is running and both localhost ports
are free. Starts and stops only its own --attach Full Local. The JSONL output has
routes, verdicts and latencies, not questions, answers, links, IDs or keys.
"""

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from core import gateway as g
from core import gateway_provider as gp
from scripts.model_benchmark import odoo_ping
from scripts.model_workspace import call


def port_free(port: int) -> bool:
    with socket.socket() as test:
        test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            test.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def write(record, stream):
    record["utc"] = datetime.now(timezone.utc).isoformat()
    raw = json.dumps(record)
    print(raw, file=stream, flush=True)
    print(raw, flush=True)


def ready(app, port, profile, model):
    start = time.monotonic()
    deadline = start + g.LOAD_BUDGET + 15
    while app.poll() is None and time.monotonic() < deadline:
        try:
            report = call(port, "GET", "status")
        except OSError:
            time.sleep(0.2)
            continue
        if report["profile"] != "full" or report["source"] != "odoo":
            raise ValueError("Not the isolated Full Local app")
        ai = report["ai"]
        if ai["profile"] == profile:
            if ai["state"] == "offline":
                return {"state": "offline", "reason": ai.get("reason")}
            if (
                report["database"]
                and report["knowledge"]
                and ai["state"] == "ready"
                and ai["active"] == model
            ):
                return {
                    "state": "ready",
                    "active": model,
                    "ms": round(1000 * (time.monotonic() - start), 1),
                }
        time.sleep(0.15)
    return {"state": "unready"}


def probe(port, script):
    cmd = [sys.executable, "-B"]
    if script == "workspace":
        cmd += ["-m", "scripts.model_workspace", "--port", str(port)]
    else:
        cmd += ["scripts/check_full.py", "--port", str(port)]
        if script == "check_full":
            cmd.append("--require-generation")
    try:
        r = subprocess.run(cmd, cwd=gp.REPO, capture_output=True, timeout=140, text=True)
    except subprocess.TimeoutExpired:
        return {"pass": False, "error": "harness_timeout"}
    if r.returncode != 0:
        # Keep source line only so a failure remains debuggable without prompts, paths or exceptions.
        import re

        trace = [
            int(m[1]) for m in re.finditer(r'(?:model_workspace|check_full)\.py", line (\d+)', r.stderr)
        ]
        return {"pass": False, "code": r.returncode, "trace_lines": trace}
    data = json.loads(r.stdout.splitlines()[-1])
    rows = data["checks"] if script == "workspace" else data
    valid_routes = {"sales", "orders", "compare", "stock", "docs", "combined", "customers", "moves"}
    clean = []
    for row in rows:
        route = row["route"]
        if route not in valid_routes or type(row["ms"]) not in (int, float):
            raise ValueError("Unexpected result from probe")
        if script == "workspace":
            assert type(row["facts"]) is int and 0 <= row["facts"] <= 2
            clean.append({"route": route, "facts": row["facts"], "ms": row["ms"]})
        else:
            assert type(row["generated"]) is bool
            clean.append({"route": route, "generated": row["generated"], "ms": row["ms"]})
    return {"pass": True, "checks": clean}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True, help="Existing private registry")
    parser.add_argument("--output", type=Path, required=True, help="New JSONL outside the checkout")
    parser.add_argument("--port", type=int, default=18118)
    parser.add_argument("--manual", default="ministral-3b", help="Registered ID for Manual")
    parser.add_argument(
        "--profiles",
        nargs="+",
        choices=("auto", "light", "manual"),
        default=["auto", "light", "manual"],
        help="Profiles in verification order",
    )
    args = parser.parse_args()
    if not __debug__ or not 1024 <= args.port <= 65535 or args.port in (18069, gp.PORT):
        parser.error("Choose a dedicated unprivileged application port and do not use -O")
    if args.output.resolve().is_relative_to(gp.REPO):
        parser.error("Choose a new results filename outside the checkout")
    os.environ.update(ERP_AI_ENABLED="1", ERP_AI_CONFIG=str(args.config.resolve()))
    cfg = gp.catalog()
    if not cfg or ("manual" in args.profiles and args.manual not in cfg.models):
        parser.error("Valid registry and a registered Manual model required")
    if len(set(args.profiles)) != len(args.profiles):
        parser.error("Choose each profile at most once")
    if not port_free(args.port) or not port_free(gp.PORT):
        parser.error("Dedicated app or model port already occupied; no process was touched")
    if not gp.runtime_compatible() or not odoo_ping()["ok"] or gp.memory()[0] != 1:
        parser.error("Preflight failed (pinned runtime, isolated Odoo, or memory)")
    os.umask(0o077)

    def interrupted(*_):
        raise KeyboardInterrupt

    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, interrupted)
    with args.output.open("x", encoding="utf-8") as evidence:
        cmd = [
            sys.executable,
            "-B",
            "scripts/full.py",
            "--attach",
            "--port",
            str(args.port),
            "--model-config",
            str(args.config),
        ]
        app = subprocess.Popen(
            cmd, cwd=gp.REPO, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        passed = True
        try:
            models = {"auto": cfg.auto, "light": cfg.light, "manual": args.manual}
            if args.profiles[0] != "auto" and ready(app, args.port, "auto", cfg.auto)["state"] != "ready":
                raise RuntimeError("Cannot initialize the dedicated Auto process")
            for idx, profile in enumerate(args.profiles):
                model = models[profile]
                if idx != 0 or profile != "auto":
                    change = {"profile": profile}
                    if profile == "manual":
                        change["model"] = model
                    response = call(args.port, "POST", "model", change)
                    assert response["profile"] == profile
                    assert response["state"] == "offline" or response["active"] == model
                state = ready(app, args.port, profile, model)
                record = {
                    "profile": profile,
                    "requested": model,
                    "transition": state,
                    "memory_start": gp.memory(),
                }
                if state["state"] == "ready":
                    record["business"] = probe(args.port, "check_full")
                    record["grounding"] = probe(args.port, "workspace")
                elif state.get("reason") == "memory":
                    write(record, evidence)
                    passed = False
                    break
                end_state = call(args.port, "GET", "status")["ai"]
                record["end"] = {
                    k: end_state[k] for k in ("state", "reason", "active", "latency_ms") if k in end_state
                }
                if end_state["state"] == "offline" and not record.get("business", {}).get("pass"):
                    record["business_without_model"] = probe(args.port, "check_full-off")
                record["memory_end"] = gp.memory()
                passed = passed and all(
                    record.get(name, {}).get("pass") for name in ("business", "grounding")
                )
                write(record, evidence)
                if idx < len(args.profiles) - 1:
                    # Honor the actual application's rolling 60-mutation/minute budget.
                    time.sleep(60.2)
        finally:
            if app.poll() is None:
                app.terminate()
                app.wait(30)
            outcome = {
                "exit": app.returncode,
                "app_port_free": port_free(args.port),
                "model_port_free": port_free(gp.PORT),
                "attached_odoo_still_ready": odoo_ping()["ok"],
            }
            write(outcome, evidence)
        if not passed or not all(v for k, v in outcome.items() if k != "exit") or outcome["exit"] != 0:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
