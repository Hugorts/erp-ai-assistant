# Who may choose what?

**Decision, 16 Dec 2026.** The active [read pipeline](../core/flow.py) is straight-line Python with typed contracts. It is not an autonomous desktop agent. The original academic prototype investigated LangGraph. The inspected 2.0 predecessor already used direct routing. The design question for v3 is whether adding a framework improves a *bounded read job*.

## Experiment, not a feature checklist

[Same experiment](../experiments/orchestration.py): normalize each of twelve synthetic questions, choose a topic and validate the plan against the Full data vocabulary. Cases include customers, stock, orders, moves, sales, period grouping, docs, mixed evidence, English, unsupported grouping, missing context and out-of-scope text. The deterministic parser is shared. Check the expected route separately and require identical complete serialized plans. Then repeat twenty times, one process, fixed order, no ERP, inference, credentials or tools. A Python audit hook disallows socket connects and subprocesses for this probe; this is an experiment guard, not an OS sandbox.

| Invoker | Equal plans | p50 / p95, ms | Setup, ms |
|---|---:|---:|---:|
| Function call | 240/240 | 0.035 / 0.055 | <0.001 |
| LangGraph StateGraph 1.3.3 | 240/240 | 0.285 / 0.392 | 1,969.752 |
| Pydantic Graph 2.81.0 | 240/240 | 0.385 / 0.455 | 48.825 |

Warm dispatch p95 uses nearest rank. Setup includes first imports in that process; the parser was pre-imported and shared dependencies may be warm for GraphBuilder. These are **not** cold boot comparisons, model throughput or quality estimates. Equal results reflect the same code, not three independently accurate planners. At this scale the difference is small relative to ERP I/O. The decisive factor is not milliseconds: a single snapshot, explicit branch and at most one explanation need neither persistent checkpoints nor an agent loop.

To repeat, use a throwaway Python 3.13 environment **separate from the product**, outside the checkout. Optional research dependencies are not production locks. Review transitive wheels before use; upstream changes may affect timings.

```sh
python -m pip install --only-binary=:all: langgraph==1.3.3 pydantic-graph==2.81.0 pydantic-ai-slim==2.81.0 google-antigravity==0.1.24 psycopg2-binary==2.9.13
python -IB experiments/orchestration.py
```

## Candidate engines, evaluated for embedding

Versions in this table describe the reviewed releases, not a promise that a newer release has identical defaults. “Local” means the *entire data path*, not merely the SDK being installed locally. SDK licenses do not grant rights to models or hosted service plans.

| Engine / primary evidence | Backend, structured results and local models | Tools, state and control boundary | Operational trade-off |
|---|---|---|---|
| Current [Orchestrator](../core/flow.py) | Python protocol; strict request and response models, typed plan, local constrained JSON | Fixed reads, bounded session context, optional reference selection, no delegated agent | Measured above; one worker, no durable jobs. No vendor login or per-call service. |
| [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) 1.3.3, [MIT](https://github.com/langchain-ai/langgraph) | Python nodes accept a local adapter; enforce schema at node boundaries | Conditional edges, subgraphs, reducers, persistence and interruption. Give nodes only domain functions. No built-in need for remote tracing. | Actual routing tested. Good if an approval spans days. Adds serializer/checkpoint lifecycle. In-process graph needs no paid account; external providers are separate. |
| [PydanticAI](https://ai.pydantic.dev/) / [Graph](https://ai.pydantic.dev/graph/) 2.81.0, [MIT](https://github.com/pydantic/pydantic-ai) | Local compatible provider or custom model; typed dependencies and validated output | Typed graph state, tool sets, agent delegation, explicit history. Tool grants and observability still require review. | Tested the graph, not the agent inference or Logfire. No subscription for local graph. Useful when model output has more than two evidence IDs. |
| [Google Antigravity SDK](https://antigravity.google/docs/sdk/overview/) [0.1.24](https://pypi.org/project/google-antigravity/0.1.24/), Apache-2.0 | Python 3.10+ and separate harness; [local models](https://antigravity.google/docs/sdk/local-models/) support a local OpenAI-compatible endpoint or LiteRT. Configuration exposes a response schema. | Session and native subagent support; built-in [tools](https://antigravity.google/docs/sdk/tools/) are broader than ERP needs. Disable workspaces, builtins, subagents, skills and MCP explicitly. | Alpha API. Local settings object tested only; no harness or model call, no billing assumption. A future adapter must bind an ephemeral model key and run under a dedicated OS identity with deny-by-default egress. Hosted routes require explicit authorization. |
| [OpenAI Codex SDK](https://developers.openai.com/codex/sdk/) [0.177.4](https://pypi.org/project/openai-codex/0.177.4/), Apache-2.0 | Python-side client, Codex runtime and protocol, thread/turn lifecycle; not a drop-in inference server. Local runtime execution does not itself imply offline inference. | Multi-turn state, schemas, tools and permissions are harness concerns. Files and shell are not needed for reporting. | Not invoked. [Authentication](https://developers.openai.com/codex/auth/) and usage limits depend on provider and account. No login reuse, subscription workaround or quota assumptions. Unnecessary runtime authority. |
| [Codex harness in a managed agent environment](https://developers.openai.com/api/docs/guides/agents/) | Remote orchestration is architecturally distinct from a local Python SDK and a local model. | Sessions, hosted tools and delegated execution incur an external trust boundary. | Not tested or enabled. Requires permission to send data, explicit service access and a cost decision. Not eligible as fallback. |
| [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) [0.27.0](https://pypi.org/project/openai-agents/0.27.0/), MIT | Python runner, model adapters and Pydantic outputs. Verify schema and tool behavior per local provider. | Sessions, handoffs, tool filters, guardrails. No shell is required. Review [tracing](https://developers.openai.com/api/docs/guides/agents/integrations-observability) independently of provider choice. | Not invoked. Local adapter does not authorize external tracing. Hosted API requires approved authentication and separate pricing. No measured latency claim. |

**Antigravity feasibility.** The local configuration actually instantiated with an empty environment, no tools/skills/workspaces/MCP/subagents and a restricted result schema. The separate harness was intentionally not launched: construction does not prove its traffic, its behavior with the pinned ephemeral key, absence of hidden telemetry or equivalence of built-in permission filters. A future proof must first isolate the process, observe egress, restrict it to a synthetic typed tool, run the same control set and compare wall time, memory and reliability. No SDK runtime is bundled for this path.

## Interaction contracts

| Caller → callee | Input | Output and prohibition |
|---|---|---|
| `workspace.chat → Orchestrator.run` | Question, up to 10 validated contexts, cancellation event | `Result` and a new context only after complete validation. No transcript replay, shell or client-selected data source. |
| `metrics_query → metrics` | Topic, period, aggregation, known filter names | One validated `Plan` or an explicit clarification. A missing required filter never means “all” by policy. |
| `metrics → snapshot` | Operator-selected source, **no query text** | Bounded projected rows. Quick uses fixed SQL and Full uses an authenticated local ORM read. No SQL or navigation from a model. |
| `flow → library` | Read-only text retrieval or fixed rule ID | Citation with section, exact quote and version. No model invocation over owner additions. |
| `flow → gateway.generate` | Question and numbered whole facts, stop event | Local schema-constrained choice of one or two evidence IDs. Only a verified ID can contribute text. A rejected response yields facts, not an unmarked guess. |

```mermaid
flowchart TD
    q[Question] --> parser[Normalize and validate business intent]
    parser -->|unknown condition| clarify[Clarify or decline]
    parser -->|bounded read| source[Local ORM or fixed SQL]
    parser -->|instruction| doc[Lookup exact sections]
    source --> arithmetic[Compute and check the report]
    arithmetic -->|mixed| doc
    doc --> result[Validate evidence and links]
    arithmetic --> result
    result --> allowed{Eligible and model ready?}
    allowed -->|no| bare[Return deterministic evidence]
    allowed -->|yes| model[One local inference slot]
    model --> check{Only allowed IDs?}
    check -->|no| bare
    check -->|yes| verified[Compose explanation from existing facts]
```

Full local inference is a **curator of evidence**, not the authority for prices, periods or SQL. For example, the server can calculate a document's share from the displayed rows or identify a nonzero order-versus-shipment difference. A model selects which observations to surface. The UI distinguishes the explanation, the primary answer and the source. It does not expose private reasoning. If a conversation requires a new aggregate, add it to the [metric contract](metrics.md) and its control set first. See [model trials](models.md) for hardware constraints and the decision against speculative model routing.


Only a real decision qualifies as model-generated. If a valid result has exactly one supplemental claim, the API can return it explicitly as a deterministic note without calling the model. With no supplemental claims the original answer stands alone. With two or more eligible alternatives the model can select a focus (and optionally a second distinct claim). Neither the system nor an evaluation should count forced choices or unavailable providers as successful inference.
