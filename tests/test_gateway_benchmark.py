"""Benchmark schema, negative controls and lightweight profile."""

import threading
from unittest.mock import patch

import pytest

from core import gateway as g
from core import gateway_provider as gp
from scripts import model_benchmark as benchmark


def test_benchmark_controls():
    cases = list(benchmark.cases())
    assert len({c.tag for c in cases}) == 24
    assert {c.lang for c in cases} == {"ru", "en"}
    for case in cases:
        reply = dict(case.expected)
        if case.evidence:
            reply["also"] = "-"
        assert case.check(reply)["pass"]
        assert not case.check(None)["pass"]
        assert not case.check({**reply, "extra": "value"})["pass"]


def test_real_erp_probe_requires_verified_snapshot():
    with (
        patch.object(benchmark.http.client, "HTTPConnection") as conn,
        patch("database.odoo_reader.check", return_value=False) as check,
    ):
        reply = conn.return_value.getresponse.return_value
        reply.status = 200
        reply.read.return_value = b'{"status":"pass"}'
        assert not benchmark.odoo_ping()["ok"]
        check.assert_called_once()


def test_light_is_shorter_and_validates_references():
    request, evidence = g.explanation("q", ["actual", "rule", "metric"], light=True)
    assert request.max_tokens <= 32
    assert set(request.schema["properties"]) == {"focus"}
    assert g.compose({"focus": "B"}, evidence, light=True) == "metric"
    assert g.compose({"focus": "B", "also": "A"}, evidence, light=True) is None
    assert g.compose({"focus": "X"}, evidence, light=True) is None


def test_unregistered_weights_cannot_generate():
    with (
        patch.object(g, "_current") as lease,
        patch.object(gp, "catalog", return_value=gp.Catalog("llama.cpp", {}, "unknown", "unknown")),
    ):
        lease.state.return_value = "ready"
        assert g.generate("q", ["a", "b"], threading.Event()) is None
        lease.complete.assert_not_called()


@pytest.mark.parametrize("duration,attempts,stop", [(14, 3, "latency_budget"), (0.1, 4, "ready")])
def test_benchmark_stops_after_consecutive_jobs_spend_the_budget(monkeypatch, duration, attempts, stop):
    t = 0.0

    class Lease:
        reason = None

        def state(self):
            return "ready"

        def complete(self, request, cancel, timeout):
            nonlocal t
            assert timeout == g.GENERATION_BUDGET
            t += duration
            return None

    with (
        patch.object(benchmark.time, "monotonic", side_effect=lambda: t),
        patch.object(benchmark.time, "sleep"),
        patch.object(benchmark.gp, "memory", return_value=(1, 128)),
        patch.object(g, "select"),
        patch.object(g, "shutdown") as stop_model,
        patch.object(g, "_current", Lease()),
        patch.object(benchmark, "ResourceMonitor") as monitor,
    ):
        monitor.return_value.report.return_value = {}
        record = benchmark.run("fake", list(benchmark.cases())[:4], 1, False, abort_slow=3)
    assert record["stop"] == stop and record["summary"]["n"] == attempts
    assert record["summary"]["valid"] == 0 and record["requested"] == 4
    stop_model.assert_called_once()
