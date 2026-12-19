"""Provider boundary and process lifecycle tests. No real model required."""

import io
import json
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from core import gateway as g
from core import gateway_provider as gp


def packet(delta, finish=None, *, model="demo", build=gp.BUILD):
    data = {
        "model": model,
        "system_fingerprint": build,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }
    return b"data: " + json.dumps(data).encode() + b"\n\n"


DONE = b"data: [DONE]\n"
STOP = packet({}, "stop")
TEXT = packet({"content": '{"focus":"A","also":"-"}'})


def test_stream_decodes_complete_validated_frame():
    frame = gp._sse(io.BytesIO(TEXT + STOP + DONE), "demo", time.monotonic())
    assert frame.data == dict(focus="A", also="-")
    assert frame.total_ms >= frame.first_ms >= 0


@pytest.mark.parametrize(
    "stream",
    [
        TEXT + DONE,
        TEXT + STOP,
        TEXT + packet({}, "length") + DONE,
        TEXT + STOP + TEXT + DONE,
        packet({"content": "bad json"}) + STOP + DONE,
        packet({"content": '{"focus":"A","focus":"B"}'}) + STOP + DONE,
        TEXT + packet({"tool_calls": []}) + STOP + DONE,
        TEXT + packet({"reasoning_content": "hidden"}) + STOP + DONE,
        packet({}, model="other") + TEXT + STOP + DONE,
        packet({}, build="old") + TEXT + STOP + DONE,
        b"x" * 16385,
        b":heartbeat\n" * 10000 + TEXT + STOP + DONE,
    ],
)
def test_sse_fail_closed(stream):
    with pytest.raises(ValueError):
        gp._sse(io.BytesIO(stream), "demo", time.monotonic())


def test_no_launch_on_occupied_port():
    with patch.object(gp.socket, "socket") as socket, patch.object(gp.subprocess, "Popen") as run:
        socket.return_value.__enter__.return_value.bind.side_effect = OSError
        with pytest.raises(OSError):
            gp.LlamaCpp(Path("model.gguf")).start()
        run.assert_not_called()


@pytest.mark.parametrize(
    "before,after,ok",
    [
        ((1, 100), (1, 125), True),
        ((1, 100), (4, 102), False),
        ((1, 100), (1, 485), False),
    ],
)
def test_memory_protection(monkeypatch, before, after, ok):
    with patch.object(gp, "memory", side_effect=[before, after]):
        assert gp.Guard().safe() is ok


def wait_state(state):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if g.status()["state"] == state:
            return
        time.sleep(0.005)
    pytest.fail(f"Expected {state}, got {g.status()['state']}")


class Fake:
    live = []
    stream_open = threading.Event()
    release = threading.Event()

    def __init__(self, path):
        self.path = path
        self.running = False

    def start(self):
        assert not self.live
        self.live.append(self)
        self.running = True

    def alive(self):
        return self.running

    def healthy(self):
        return self.running

    def stop(self):
        self.running = False
        self.live.remove(self)

    def complete(self, request, cancel, timeout):
        self.stream_open.set()
        while self.running and not cancel.is_set() and not self.release.wait(0.01):
            pass
        data = {"focus": "A"}
        if "also" in request.schema["properties"]:
            data["also"] = "-"
        return gp.Completion(data, 12.0, 35.0, 20)


@pytest.fixture
def local(monkeypatch):
    cfg = gp.Catalog("fake", {"m": Path("m"), "s": Path("s")}, "m", "s")
    monkeypatch.setenv("ERP_AI_ENABLED", "1")
    monkeypatch.setattr(gp, "catalog", lambda: cfg)
    monkeypatch.setitem(gp.PROVIDERS, "fake", Fake)
    monkeypatch.setattr(gp, "memory", lambda: (1, 200))
    Fake.release.clear()
    Fake.stream_open.clear()
    try:
        g.select("auto")
        wait_state("ready")
        yield
    finally:
        Fake.release.set()
        g.shutdown()
        assert not Fake.live


def test_select_lifecycle(local):
    first = Fake.live[0]
    assert g.select("manual", "m")["active"] == "m"
    assert first == Fake.live[0]
    g.select("light")
    wait_state("ready")
    assert not first.running and g.status()["active"] == "s"
    Fake.release.set()
    assert g.generate("q", ["A", "B"], threading.Event()) == "B"
    assert g.status()["latency_ms"] == 35
    assert g.select("off")["state"] == "off"
    assert g.generate("q", ["A", "B"], threading.Event()) is None


@pytest.mark.parametrize("action", ["cancel", "switch", "shutdown"])
def test_single_flight_cancel_or_switch_discards_old_result(local, action):
    cancel = threading.Event()
    results = []
    worker = threading.Thread(target=lambda: results.append(g.generate("q", ["A", "B"], cancel)))
    worker.start()
    assert Fake.stream_open.wait(2)
    assert g.status()["state"] == "busy"
    assert g.generate("q", ["A", "B"], threading.Event()) is None
    if action == "cancel":
        cancel.set()
    elif action == "switch":
        g.select("light")
    else:
        g.shutdown()
    worker.join(1)
    assert results == [None]


def test_crash_and_recovery(local):
    Fake.live[0].running = False
    assert g.status()["state"] == "offline"
    assert g.generate("q", ["A", "B"], threading.Event()) is None
    g.select("auto")
    wait_state("ready")


def test_registry_cli(tmp_path, monkeypatch):
    from scripts import model_registry

    path = tmp_path / "model.gguf"
    path.write_bytes(b"GGUFtest")
    registry = tmp_path / "catalog.json"
    args = ["--config", str(registry), "--model", f"local={path}", "--auto", "local", "--light", "local"]
    model_registry.main(args)
    monkeypatch.setenv("ERP_AI_ENABLED", "1")
    monkeypatch.setenv("ERP_AI_CONFIG", str(registry))
    assert gp.catalog() == gp.Catalog("llama.cpp", {"local": path}, "local", "local")
    with pytest.raises(SystemExit):
        model_registry.main(args)
    assert (registry.stat().st_mode & 0o777) == 0o600


def test_auto_resume_only_after_intentional_idle(local):
    first = g._current
    first.reason = "idle"
    first.close()
    assert g.status()["reason"] == "idle"
    assert g.resume_idle(threading.Event())["state"] == "ready"
    assert g._current is not first
    second = g._current
    second.reason = "memory"
    second.close()
    assert g.resume_idle(threading.Event())["reason"] == "memory"
    assert g._current is second


def test_manual_does_not_restart_spontaneously(local):
    g.select("manual", "m")
    first = g._current
    first.reason = "idle"
    first.close()
    assert g.resume_idle(threading.Event())["reason"] == "idle"
    assert g._current is first
    assert g.select("off")["state"] == "off"
    assert g.resume_idle(threading.Event())["state"] == "off"
