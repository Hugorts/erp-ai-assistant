"""Opt-in acceptance test against the actual, isolated Full Local gateway."""

import http.client
import json
import socket
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from core import gateway as gw
from core import gateway_provider as gp

Q = "Почему сумма заказов отличается от продаж?"
FACTS = [
    "Разница: 3 600 ₽.",
    "Подтверждённый, но не отгруженный заказ не входит в продажи.",
    "Период: март 2026.",
]


def wait(state):
    until = time.monotonic() + gw.LOAD_BUDGET + 1
    while gw.status()["state"] != state:
        if time.monotonic() > until:
            raise RuntimeError("Unexpected gateway state")
        time.sleep(0.025)


def activate(profile):
    deadline = time.monotonic() + 30
    while gp.memory()[0] != 1 and time.monotonic() < deadline:
        time.sleep(1)
    if gp.memory()[0] != 1:
        raise RuntimeError("Not enough memory headroom")
    gw.select(profile)
    wait("ready")


def exercise():
    checks = {}
    with socket.socket() as test:
        test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        test.bind((gp.HOST, gp.PORT))
        test.listen(1)
        gw.select("auto")
        wait("offline")
        checks["conflict_closed"] = test.getsockname() == (gp.HOST, gp.PORT)
    activate("auto")
    conn = http.client.HTTPConnection(gp.HOST, gp.PORT, timeout=2)
    try:
        conn.request("GET", "/v1/models")
        checks["auth_required"] = conn.getresponse().status == 401
    finally:
        conn.close()
    with ThreadPoolExecutor(max_workers=8) as pool:
        active = pool.submit(gw.generate, Q, FACTS, threading.Event())
        wait("busy")
        blocked = list(pool.map(lambda _: gw.generate(Q, FACTS, threading.Event()), range(7)))
        checks["one_of_eight"] = all(x is None for x in blocked) and bool(active.result())
        cancel = threading.Event()
        pending = pool.submit(gw.generate, Q, FACTS, cancel)
        wait("busy")
        time.sleep(0.08)
        start = time.monotonic()
        cancel.set()
        checks["cancelled"] = pending.result(timeout=2) is None
        checks["cancel_ms"] = round((time.monotonic() - start) * 1000, 1)
    req, _ = gw.explanation(Q, FACTS)
    checks["timeout"] = gw._current.complete(req, threading.Event(), 0.02) is None
    checks["recovery"] = bool(gw.generate(Q, FACTS, threading.Event()))
    time.sleep(3)
    pid = gw._current.provider.process.pid
    rss, cpu = subprocess.check_output(
        ["/bin/ps", "-p", str(pid), "-o", "rss=,%cpu="], env={"LC_ALL": "C"}, text=True
    ).split()
    checks["idle_rss_mib"] = round(int(rss) / 1024, 1)
    checks["idle_cpu_pct"] = float(cpu)
    gw._current.provider.stop()  # only this test's exact Popen; never search by PID/name
    wait("offline")
    checks["loss_fallback"] = gw.generate(Q, FACTS, threading.Event()) is None
    activate("auto")
    checks["restart"] = bool(gw.generate(Q, FACTS, threading.Event()))
    gw.select("light")
    wait("ready")
    checks["light"] = gw.generate(Q, FACTS, threading.Event()) in FACTS[1:]
    gw.select("off")
    checks["off"] = gw.status()["state"] == "off" and gw.generate(Q, FACTS, threading.Event()) is None
    print(json.dumps(checks))
    if any(v is False for v in checks.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        exercise()
    finally:
        gw.shutdown()
