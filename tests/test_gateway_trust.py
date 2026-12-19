"""Local trust boundary: pinned build, private registry and no inherited credentials."""

import json
from unittest.mock import patch

import pytest

from core import gateway as g
from core import gateway_provider as gp


@pytest.mark.parametrize(
    "version,ok",
    [
        ("version: 0.9.0 (build 12110, commit cd959bae9)\nbuilt with AppleClang", True),
        ("version: 0.9.0 (build 12110, commit 000000000)", False),
        ("version: 0.9.1 (build 12110, commit cd959bae9)", False),
        ("version: unsupported", False),
    ],
)
def test_runtime_pinned(version, ok):
    with patch.object(gp.subprocess, "check_output", return_value=version) as check:
        assert gp.runtime_compatible() is ok
        assert check.call_args.args[0] == [str(gp.RUNTIME), "--version"]
        assert set(check.call_args.kwargs["env"]) == {"HOME", "PATH", "LANG"}


def test_only_registered_process_has_access(tmp_path, monkeypatch):
    weight = tmp_path / "test.gguf"
    weight.write_bytes(b"GGUFdata")
    monkeypatch.setenv("ERP_DB_PASSWORD", "unrelated")
    monkeypatch.setenv("HTTP_PROXY", "unrelated")
    with (
        patch.object(gp.socket, "socket"),
        patch.object(gp, "runtime_compatible", return_value=True),
        patch.object(gp.subprocess, "Popen") as run,
    ):
        obj = gp.LlamaCpp(weight)
        obj.start()
        args = run.call_args.args[0]
        for k, v in (
            ("--host", "127.0.0.1"),
            ("--port", "18088"),
            ("--api-key-file", "/dev/stdin"),
            ("--parallel", "1"),
        ):
            assert args[args.index(k) + 1] == v
        for flag in (
            "--offline",
            "--no-agent",
            "--no-ui",
            "--no-slots",
            "--no-context-shift",
            "--no-cache-prompt",
            "--no-mmproj",
        ):
            assert flag in args
        assert set(run.call_args.kwargs["env"]) == {"HOME", "PATH", "LANG"}
        assert "--api-key" not in args and obj._key not in args


def test_single_candidate_does_not_repeat():
    req, facts = g.explanation("q", ["alpha", "beta"])
    assert req.schema["properties"]["also"]["enum"] == ["-"]
    assert g.compose({"focus": "A", "also": "A"}, facts) is None


def test_registry_no_alias_via_hard_link(tmp_path, monkeypatch):
    weight = tmp_path / "m.gguf"
    weight.write_bytes(b"GGUFdata")
    original = tmp_path / "models.json"
    original.write_text(
        json.dumps({"provider": "llama.cpp", "models": {"m": str(weight)}, "auto": "m", "light": "m"})
    )
    original.chmod(0o600)
    second = tmp_path / "other.json"
    second.hardlink_to(original)
    monkeypatch.setenv("ERP_AI_ENABLED", "1")
    monkeypatch.setenv("ERP_AI_CONFIG", str(second))
    assert gp.catalog() is None


@pytest.mark.parametrize("pressure", [2, 4, 0])
def test_preflight_refuses_non_normal_pressure(pressure):
    with patch.object(gp, "memory", return_value=(pressure, 120)):
        with pytest.raises(OSError):
            gp.Guard()


def test_missing_memory_telemetry_is_not_assumed_safe(monkeypatch):
    monkeypatch.setattr(gp.sys, "platform", "darwin")
    with patch.object(gp.subprocess, "check_output", return_value="1\nunavailable"):
        with pytest.raises(ValueError):
            gp.Guard()


@pytest.mark.parametrize(
    "swap,seconds,safe", [(100, 34, True), (100, 35, False), (170, 4, True), (170, 5, False)]
)
def test_memory_warning_budget(swap, seconds, safe):
    with (
        patch.object(gp, "memory", side_effect=[(1, 100), (2, swap), (2, swap)]),
        patch.object(gp.time, "monotonic", side_effect=[1, 1, 1 + seconds]),
    ):
        guard = gp.Guard()
        assert guard.safe()
        assert guard.safe() is safe
