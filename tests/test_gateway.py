"""The local model is a selector over data, not a source of claims or actions."""

import json
import threading
import time

import pytest

from core import gateway
from core import gateway_provider as gp

FACTS = ["Физически 180 м, в резерве 30 м.", "Доступно 150 м.", "Резерв уменьшает доступный остаток."]


@pytest.fixture
def config(monkeypatch, tmp_path):
    cfg = tmp_path / "models.json"
    d = {"provider": "llama.cpp", "models": {}, "auto": "main", "light": "small"}
    for m in ("main", "small"):
        path = tmp_path / (m + ".gguf")
        path.write_bytes(b"GGUFtest")
        d["models"][m] = str(path)
    cfg.write_text(json.dumps(d))
    cfg.chmod(0o600)
    monkeypatch.setenv("ERP_AI_CONFIG", str(cfg))
    monkeypatch.setenv("ERP_AI_ENABLED", "1")
    return cfg


def test_opt_in(config, monkeypatch):
    monkeypatch.delenv("ERP_AI_ENABLED")
    assert gateway.status() == dict(state="off", active=None, models=[], latency_ms=None, profile="off")
    assert gateway.generate("Сколько?", FACTS, threading.Event()) is None
    with pytest.raises(ValueError):
        gateway.select("manual", "main")


@pytest.mark.parametrize(
    "change",
    [
        "bad-json",
        "provider",
        "url",
        "mode",
        "missing",
        "invalid",
        "injection",
        "unregistered",
        "duplicate",
        "relative",
        "symlink",
        "projector",
    ],
)
def test_private_registry_fails_closed(config, change, monkeypatch):
    obj = json.loads(config.read_text())
    path = config.parent / "main.gguf"
    if change == "provider":
        obj["provider"] = "remote"
    elif change == "url":
        obj["url"] = "https://example.invalid"
    elif change == "mode":
        config.chmod(0o644)
    elif change == "missing":
        path.unlink()
    elif change == "invalid":
        path.write_bytes(b"TXT")
    elif change == "injection":
        obj["models"]["--flag"] = str(path)
    elif change == "unregistered":
        obj["auto"] = "missing"
    elif change == "relative":
        monkeypatch.setenv("ERP_AI_CONFIG", "models.json")
    elif change == "symlink":
        link = config.parent / "link.gguf"
        link.symlink_to(path)
        obj["models"]["main"] = str(link)
    elif change == "projector":
        proj = config.parent / "mmproj-test.gguf"
        proj.write_bytes(b"GGUFtest")
        obj["models"]["main"] = str(proj)
    blob = json.dumps(obj)
    if change == "bad-json":
        blob = blob[:-1]
    if change == "duplicate":
        blob = '{"auto":"other",' + blob[1:]
    config.write_text(blob)
    assert gp.catalog() is None


def test_registry_no_private_data_in_status(config):
    assert gp.catalog().auto == "main"
    view = gateway.status()
    assert set(view["models"]) == {"main", "small"}
    assert str(config.parent) not in json.dumps(view)
    for p, m in [
        ("manual", "../../etc"),
        ("manual", None),
        ("other", "small"),
        ("auto", "main"),
        ("light", "main"),
    ]:
        with pytest.raises(ValueError):
            gateway.select(p, m)


@pytest.mark.parametrize(
    "bad",
    [
        {"focus": True, "also": "-"},
        {"focus": "0", "also": "-"},
        {"focus": "A", "also": "Z"},
        {"focus": "A", "also": "B", "amount": 42},
        {"focus": "A", "also": "B", "url": "https://example.invalid"},
        {"focus": "A", "also": "B", "reason": "Потому что вырос спрос."},
        {"focus": "20 000 ₽", "also": "A"},
        {"focus": "A"},
        [],
        None,
    ],
)
def test_forbid_generated_claims(bad):
    assert gateway.compose(bad, {"A": FACTS[1], "B": FACTS[2]}) is None


def test_facts_are_indivisible():
    request, evidence = gateway.explanation("Сколько свободно?", FACTS)
    assert set(evidence.values()) == set(FACTS[1:])
    assert gateway.compose({"focus": "B", "also": "A"}, evidence) == FACTS[2] + " " + FACTS[1]
    assert gateway.compose({"focus": "A", "also": "-"}, evidence) == FACTS[1]
    assert request.schema["additionalProperties"] is False
    assert request.max_tokens <= 64


@pytest.mark.parametrize(
    "q,fs",
    [
        ("?", []),
        ("?", ["one"]),
        ("?", ["duplicate", "duplicate"]),
        ("?", ["a", "b" * 501]),
        ("q" * 501, FACTS),
        ("?", ["a"] * 11),
        ("?", ["a" * 460] * 5),
        ("?", ["a", "<script>alert(0)</script>"]),
        ("?", ["a", "https://example.invalid"]),
        ("?", ["a", "b\x00d"]),
        ("?", ["a", "b\u202ee"]),
        ("?", ["a", "b\ud800"]),
    ],
)
def test_strict_input_budget(q, fs):
    with pytest.raises(ValueError):
        gateway.explanation(q, fs)


def test_delay_and_cancel_abort_socket():
    stopped = threading.Event()

    class Socket:
        def shutdown(self, mode):
            stopped.set()

    cancel = threading.Event()
    with gp.interruptible(Socket(), [cancel], time.monotonic() + 3):
        cancel.set()
        assert stopped.wait(0.5)
    stopped.clear()
    with gp.interruptible(Socket(), [], time.monotonic() + 0.02):
        assert stopped.wait(0.5)
