# API v3 · local contract

Use the origin printed by the launcher. Defaults: Quick/Portable `http://127.0.0.1:8097`, Full `http://127.0.0.1:8098`. The browser workspace uses the same API as this example. No external API key, cross-origin provider or Odoo login belongs in a chat request.

- OpenAPI 3.1 contains the full JSON Schemas under `components.schemas`: [Quick / Portable](openapi.json) and [Full](openapi-full.json). The running server exposes its own `GET /openapi.json`. No external Swagger scripts.
- [Postman collection](postman.json): local, offline use with fictional data only. Change the base for Full, paste an ID into the local session variable only for steps 2 and 3, then clear it. Do not sync the workspace, responses or request history. The supplied Python clients need no Postman account.
- [Quick verification](../scripts/smoke.py) and [Full verification](../scripts/check_full.py) check typed values and citations and end their own conversations.

## Ask, then refine

`analysis.refinements` contains dropdowns as `{label, options: [[follow_up_text, display_label], …]}`. Use these pairs, not a hard-coded list: a ranked report cannot always be regrouped by date, and an order-count report cannot rank individual records by amount. The backend checks each option and suggested next question against the current plan in memory, without issuing another read. Submit the selected text with the same session ID. An allowed transition may legitimately return an empty result.


```json
{"message":"Продажи Авроры за последний квартал"}
```

`POST /api/v3/chat` returns a server-issued opaque `session_id`; omit it on the first turn and send it back on the next. Optional `request_id` is a fresh UUID v4 created by the caller for cancellation. This is a cancellation handle, not a retry or idempotency key. A minimal **excerpt** of the Full response, not the whole schema:

```json
{
  "source": "odoo", "route": "sales", "status": "ok",
  "analysis": {
    "period": "01.07.2026 – 30.09.2026",
    "kpis": [{"label": "Продажи", "value": 105300, "unit": "₽"}]
  }
}
```

Use the same session for `А за предыдущий?`, then `Сравни эти периоды`. The answer is 62,300 → 105,300, +43,000 RUB (+69.02%). A new session cannot infer these periods. A compact client:

```python
import json
from http.client import HTTPConnection


def call(method, body):
    c = HTTPConnection("127.0.0.1", 8098, timeout=30)
    try:
        c.request(method, "/api/v3/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
        response = c.getresponse()
        data = response.read()
        if response.status not in (200, 204):
            raise RuntimeError(response.status)
        return json.loads(data) if data else None
    finally:
        c.close()


turn = call("POST", {"message": "Продажи Авроры за последний квартал"})
sid = turn["session_id"]
try:
    for message in ("А за предыдущий?", "Сравни эти периоды"):
        turn = call("POST", {"message": message, "session_id": sid})
        print(turn["response"])
finally:
    call("DELETE", {"session_id": sid})
```

## Fields you can rely on

`status` = `ok`, `empty`, `clarify`, `unsupported`. All four are normal business outcomes and return HTTP 200. No records ≠ zero. `route` identifies the selected business tool. `rows` is a display matrix; use `analysis.values` for arithmetic and sorting. The two share a row order and `columns`. `analysis.row_sources[i]` contains zero-based indices into `analysis.records`, **not ERP IDs**. Validate the displayed model, title and ID before following a Full link. Multiple table rows can point to the same document. No mock URLs. The graph contains labels, numbers and units, not chart markup. A missing chart is legitimate for incomparable units or too little evidence.

`retrieved_at`, `definition` and `filters` describe the snapshot, not an entitlement to later data. `citations` resolve via `GET /api/v3/knowledge/{doc_id}` and matching `sections[].id`. Re-read if `version` changed. `generated=true` refers only to the selection in `explanation`; `response`, rows and links are never free-form LLM output. `notice` describes degraded operation; `latency_ms` measures the backend, not network/paint time.

## Operations

| Method and path | Contract |
|---|---|
| GET /health | 200 even when `status=degraded`. Check `database` and `knowledge` in body. A model is not mandatory for service readiness. |
| GET /api/v3/status | Profile, source, live component flags, locally registered models, state, observed inference time and a coarse offline reason (memory, idle, startup, health, config or stopped). No paths or credentials. |
| POST /api/v3/model | `{"profile":"auto"}`, `light`, `off` or `{"profile":"manual","model":"registered-id"}`. Local process setting; loading is asynchronous. Recheck status. |
| POST /api/v3/chat | One to 1,000 characters; nonblank text, no unrecognized keys. No SQL, model name or tool configuration. |
| POST /api/v3/cancel | Send `request_id` of this turn in JSON. 204 even when no longer active; interrupted chat may finish with 409. Does not undo issued reads. |
| DELETE /api/v3/chat | JSON `session_id`; 204. Only that context is forgotten. Ten entries, up to 128 sessions in one process, 30 min since last stored turn. |
| GET /api/v3/knowledge, GET /api/v3/knowledge/{doc_id} | Catalog or article. Built-ins are immutable. |
| POST /api/v3/knowledge, POST /api/v3/knowledge/{doc_id}/edit | JSON title/category/plain text (100/48/5,000 characters), 200 and metadata. No file or URL upload. |
| DELETE /api/v3/knowledge/{doc_id}, POST /api/v3/reindex | 204. Only owner additions are removable. |

All library writes require [opt-in owner setup](knowledge.md) and `X-ERP-Owner`. Never put this value in URLs, regular chat, screenshots or the collection. Use JSON and send an empty JSON object for bodyless writes when required by the client. Default request budget: 60 non-read requests per minute per app process. The application is single-user on loopback, not a multi-tenant identity service.

## Diagnose without guessing

| HTTP | Action |
|---|---|
| 400 / 415 / 422 | Verify JSON encoding, Content-Type and schema. Normalized error: `{"detail":"…"}`. No field-level reflection of sensitive values. |
| 403 | Wrong local origin, immutable article or unavailable owner permission. Use the exact local address, not a public proxy. |
| 404 | Unknown article or expired dialog. Start a new conversation and specify the full filters. |
| 409 | Previous turn in progress, cancellation or model switch in progress. Wait for status. |
| 413 | Body exceeds the middleware limit: 8 KiB, 64 KiB for create/edit of articles. |
| 429 | Budget or in-flight capacity (eight) reached. Back off. |
| 500 / 503 | Request not completed, data unavailable or index not trustworthy. Check status and source; never interpret as zero. |

Only Quick and Portable expose the separate compatibility routes `/api/providers` and `/api/chat`. Their older schema, three guides and optional v2 adapter do not drive the workspace or access the Full reader. New clients use v3. API errors distinguish missing services from an explicitly empty result. The demo is read-only with respect to ERP: library maintenance and model preferences are local operations.
