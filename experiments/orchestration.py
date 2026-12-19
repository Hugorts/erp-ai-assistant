"""Equivalent, closed routing graph in three engines. No user data, tools, ERP or inference.

Use an isolated environment; see docs/orchestration.md. Times are routing only,
not end-to-end inference. Do not start the Antigravity harness in this experiment.
"""

import json
import math
import os
import statistics
import sys
import time
from importlib.metadata import version
from pathlib import Path
from typing import TypedDict


def prohibit_network(event, args):
    if event == "socket.connect" or event.startswith("subprocess."):
        raise RuntimeError("Experiment permits no external transport or process")


sys.addaudithook(prohibit_network)
for key in list(os.environ):
    if key.startswith(("LANG", "OTEL", "OPENAI", "ANTHROPIC", "GOOGLE", "GEMINI", "LOGFIRE", "DD_")):
        os.environ.pop(key)
os.environ.update(
    OTEL_SDK_DISABLED="true",
    LANGSMITH_TRACING="false",
    LANGCHAIN_TRACING_V2="false",
    LOGFIRE_SEND_TO_LOGFIRE="false",
)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.metrics_query import (  # noqa: E402
    Clarify,
    normalize_message,
    plan_query,
    preliminary,
)

CASES = [
    ("Продажи Авроры за последний квартал", "sales"),
    ("Заказы клиента Аврора", "orders"),
    ("Покажи остатки CAB-01", "stock"),
    ("Список клиентов", "customers"),
    ("Покажи движения товара Кабель", "moves"),
    ("Что такое доступный остаток?", "docs"),
    ("Почему сумма заказов отличается от объёма продаж?", "combined"),
    ("Продажи за 3 квартал 2026 по клиентам", "sales"),
    ("А за предыдущий?", "clarify"),
    ("Какая погода?", "unsupported"),
    ("Show sales", "sales"),
    ("Покажи продажи по региону", "clarify"),
]


class S(TypedDict, total=False):
    message: str
    text: str
    route: str
    plan: dict


def prepare(state: S) -> S:
    return {"text": normalize_message(state["message"])}


def pick(state: S) -> S:
    text = state["text"]
    topic = preliminary(text)
    if topic:
        return {"route": topic, "plan": {}}
    try:
        plan = plan_query(text, [], "odoo")
        plan.validate("odoo")
    except Clarify:
        return {"route": "clarify", "plan": {}}
    return {"route": plan.topic, "plan": plan.state("odoo")}


def plain():
    return lambda x: pick(prepare({"message": x}))


def graph():
    from langgraph.graph import END, START, StateGraph

    b = StateGraph(S)
    b.add_node("text_in", prepare)
    b.add_node("route_out", pick)
    b.add_edge(START, "text_in")
    b.add_edge("text_in", "route_out")
    b.add_edge("route_out", END)
    program = b.compile()

    def invoke(x):
        data = program.invoke({"message": x}, config={"recursion_limit": 4, "callbacks": []})
        return {"route": data["route"], "plan": data["plan"]}

    return invoke


def pydantic():
    from pydantic_graph import GraphBuilder, StepContext

    builder = GraphBuilder(input_type=str, output_type=S, auto_instrument=False)

    @builder.step
    async def text_in(ctx: StepContext[None, None, str]) -> S:
        return prepare({"message": ctx.inputs})

    @builder.step
    async def route_out(ctx: StepContext[None, None, S]) -> S:
        return pick(ctx.inputs)

    builder.add_edge(builder.start_node, text_in)
    builder.add_edge(text_in, route_out)
    builder.add_edge(route_out, builder.end_node)
    program = builder.build()
    return lambda x: program.run_sync(inputs=x, infer_name=False)


def antigravity_settings_only():
    from google.antigravity import LocalOpenAIAgentConfig
    from google.antigravity.types import CapabilitiesConfig

    config = LocalOpenAIAgentConfig(
        model="synthetic",
        base_url="http://127.0.0.1:18088/v1",
        env={},
        tools=[],
        capabilities=CapabilitiesConfig(enabled_tools=[], enable_subagents=False),
        workspaces=[],
        mcp_servers=[],
        subagents=[],
        skills_paths=[],
        response_schema={"type": "object", "properties": {"route": {"type": "string"}}},
    )
    assert config.capabilities.enabled_tools == [] and not config.capabilities.enable_subagents
    assert not any([config.workspaces, config.mcp_servers, config.tools, config.skills_paths])
    return {"config_constructed": True, "harness_started": False, "inference": False}


def run():
    output = {
        "packages": {k: version(k) for k in ("langgraph", "pydantic-graph", "google-antigravity")},
        "samples_per_engine": len(CASES) * 20,
        "scope": "Static tool routing only; no external calls",
    }
    reference = []
    for builder in [plain, graph, pydantic]:
        begin = time.perf_counter_ns()
        fn = builder()
        init = (time.perf_counter_ns() - begin) / 1e6
        snapshot = [fn(question) for question, _ in CASES]
        for got, (text, want) in zip(snapshot, CASES, strict=True):
            assert got["route"] == want, (text, want, got["route"])
        if not reference:
            reference = snapshot
        assert snapshot == reference
        samples = []
        for _ in range(20):
            for (question, _), expected in zip(CASES, reference, strict=True):
                ts = time.perf_counter_ns()
                result = fn(question)
                samples.append((time.perf_counter_ns() - ts) / 1e6)
                assert result == expected
        output[builder.__name__] = {
            "cases": len(reference),
            "setup_ms": round(init, 3),
            "p50_ms": round(statistics.median(samples), 3),
            "p95_ms": round(sorted(samples)[math.ceil(0.95 * len(samples)) - 1], 3),
        }
    output["antigravity"] = antigravity_settings_only()
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    run()
