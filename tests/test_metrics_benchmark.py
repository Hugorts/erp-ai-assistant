"""Development set, not a held-out evaluation. Run scripts/demo.py --test against the Quick seed."""

import json
import os
from pathlib import Path

import pytest

from app.contracts import Result
from core import metrics
from core.metrics_query import Clarify, normalize_message, plan_query, preliminary

CASES = json.loads(Path(__file__).with_name("bench_metrics.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_planning(case):
    history = []
    for query in [*case["history"], case["question"]]:
        text = normalize_message(query)
        route = preliminary(text)
        context = {}
        if not route:
            try:
                plan = plan_query(text, history, "postgres")
                route = "compare" if plan.mode != "report" else plan.topic
                context = plan.state("postgres")
            except (Clarify, ValueError):
                route = "clarify"
        history.append(context)
    assert route == case["route"]
    assert {k: context[k] for k in case["params"]} == case["params"]


@pytest.mark.skipif(os.getenv("ERP_TEST_DATABASE") != "1", reason="requires an isolated Quick seed")
def test_complete_development_set_on_postgres():
    """Each turn reads the live database. These expectations were calculated from demo.sql by hand."""
    failures = []
    for case in CASES:
        history = []
        for query in [*case["history"], case["question"]]:
            raw, ctx = metrics.answer(query, history)
            history.append(ctx)
            result = Result.model_validate({**raw, "source": "postgres", "citations": []})
        a = result.analysis
        actual = {
            "route": result.route,
            "status": result.status,
            "params": {k: ctx.get(k) for k in case["params"]},
            "rows": len(result.rows),
            "kpi": a.kpis[0].value if a and a.kpis else None,
            "chart": a.chart.kind if a and a.chart else None,
        }
        wrong = {k: (case.get(k), v) for k, v in actual.items() if case.get(k) != v}
        if wrong:
            failures.append((case["id"], case["question"], wrong))
        if a:
            assert not a.records and all(ids == [] for ids in a.row_sources)
            if result.route in {"sales", "orders"} and ctx["metric"] == "amount" and result.status == "ok":
                col = result.columns.index(
                    ("Продажи" if result.route == "sales" else "Сумма без отмен") + ", ₽"
                )
                assert sum(r[col] or 0 for r in a.values) == a.kpis[0].value
                if a.chart:
                    assert sum(p.value for p in a.chart.points) == a.kpis[0].value
            if result.route == "combined":
                assert sum(row[4] for row in a.values) == a.kpis[2].value
            if ctx.get("mode") == "drivers":
                assert sum(row[-1] for row in a.values) == a.kpis[2].value
            if ctx.get("mode") == "compare":
                assert [p.value for p in a.chart.points] == [r[1] for r in a.values]
                assert a.values[1][1] - a.values[0][1] == a.kpis[2].value
    assert not failures, json.dumps(failures, ensure_ascii=False)
