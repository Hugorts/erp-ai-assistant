# ERP AI Assistant

A local AI assistant for ERP analytics and handbook lookup on top of **Odoo 19**. Ask a business question in Russian, verify the number row by row, open the exact Odoo record, and read the documented rule behind the calculation – without hallucinated figures or LLM access to ERP write operations.

[Русская версия](README.md) · [Product walkthrough (1:24)](assets/demo.mp4) · [Quick start](#quick-start)

**Stack:** `Python 3.13` · `FastAPI` · `Pydantic` · `PostgreSQL` · `Odoo 19 ORM` · `Local LLM (llama.cpp / Gemma 4)` · `Exact-quote knowledge retrieval` · `Docker Compose` · `HTML / CSS / JS` · `pytest`

![Sales report, chart and links to Odoo records](assets/sales.png)

## What problem it solves

A single KPI rarely explains what happened. A classic ERP question is: **“Why is the order total ₽15,260 higher than sales?”** Orders are counted by order date, while sales are recognized by completed shipment date.

The assistant reconciles the documents, shows each order's exact contribution, links directly to the record in a synthetic **Odoo 19** company, and attaches the verbatim rule from the handbook. An optional local LLM can select helpful observations from already verified facts, but it **never calculates totals, writes arbitrary SQL, or modifies ERP records**.

- Compare quarters for a customer and drill down to the largest order.
- Separate physical stock, reservations, and available quantity – never mixing pieces and meters.
- Inspect an interactive chart, sort the table, export CSV, and trace every row back to its source.
- Open verbatim handbook quotes with title and version, or combine a rule with a live report.
- Switch local models or turn inference off – all figures and source links stay intact.

## My role and design decisions

This project grew out of my 2026 bachelor's thesis on an AI assistant for Odoo (where I explored `FastAPI` + `LangGraph` + `Text-to-SQL` + `RAG / ChromaDB`) and evolved into a verifiable local MVP.

- **Product & analytics ownership:** problem framing, MVP scope, user scenarios (sales, period comparison, stock & reservations, procedure lookup), metric definitions, acceptance criteria, and strict LLM guardrails.
- **Architectural choices:** deliberately moved away from open-ended SQL generation to a deterministic calculation layer, strict unit isolation, read-only Odoo 19 access, and graceful degradation when the local model is disabled or unavailable.
- **Implementation:** application code, the Odoo reader add-on, automated tests, and documentation were built in an **AI-assisted** workflow against my requirements and verification scenarios.

## Architecture

A same-origin `HTML / CSS / JavaScript` client talks to a typed `FastAPI` backend. Every question passes through a business-rule layer that validates intent, periods, filters, and grouping. The app then reads a single consistent snapshot and computes the report. The local knowledge index returns exact citations, and the optional local LLM only picks observations from verified facts.

```mermaid
flowchart LR
  q[Question] --> v[Validated plan]
  v --> r[Read-only ERP]
  v --> k[Local knowledge]
  r --> f[Verified facts]
  k --> f
  f --> m[Optional local model]
  f --> ui[Report, chart and sources]
  m -->|approved observations only| ui
```

## Launch profiles

| Profile | What's inside | Model and ERP links |
|---|---|---|
| **Portable** | Same fixture as Quick packaged in three Docker Compose containers | No model and no Odoo links; zero host Python/DB setup. |
| **Quick** | Disposable synthetic PostgreSQL 18 over Unix socket | No model and no Odoo links. |
| **Full Local** | Dedicated Odoo 19 Community + PostgreSQL 16 | Live read-only Odoo forms and optional local Gemma 4 via `llama.cpp`. |

## End-to-end scenario (Full Local)

The synthetic **Aurora** company uses **1 October 2026** as its reference date:

1. **“Продажи Авроры за последний квартал”** – 4 sales in July–September totaling **₽105,300**.
2. **“А за предыдущий?”** – **₽62,300** in April–June. **“Сравни эти периоды”** – **+₽43,000 (+69.02%)**.
3. **“Какие заказы повлияли на изменение показателя?”** – 8 signed document contributions explaining the arithmetic.
4. **“Открой самый крупный заказ”** – open **SO-1026** from **Источники** and verify **₽46,500** inside Odoo (login notes in [docs/odoo.md](docs/odoo.md)).
5. **“Доступный остаток Кабеля по складам”** – verify `785 − 30 = 755 m` and `250 − 45 = 205 m`; **“Как оформить возврат товара?”** – exact handbook quote.
6. Turn the model off in **Модели и сервисы** and repeat the question – numbers and links remain identical.

| [Compare periods](assets/compare.png) | [Order vs. sales reconciliation](assets/combined.png) |
|---|---|
| ![Compare periods](assets/compare.png) | ![Order vs. sales reconciliation](assets/combined.png) |

More views: [Stock](assets/stock.png) · [Knowledge library](assets/library.png) · [Models](assets/models.png)

## Quick start

Launch the **Portable** profile in Docker Compose using an unused project name:

```sh
docker compose --env-file /dev/null -p erp_analyst_try3 up --wait --wait-timeout 180 --build
```

Open [127.0.0.1:8097](http://127.0.0.1:8097/) and ask **“Покажи заказы клиента Аврора”**, then **“А продажи?”**. In this fixture you'll see 3 orders totaling **₽26,100** and 2 sales totaling **₽22,500**. Stop the demo:

```sh
docker compose --env-file /dev/null -p erp_analyst_try3 stop
```

No Docker? Use [Quick on local PostgreSQL 18](docs/setup.md). For live Odoo 19 forms and local inference, see [docs/odoo.md](docs/odoo.md) and [docs/models.md](docs/models.md).

## Verification

- Running **Portable** or **Quick**:
  ```sh
  python3 -B scripts/smoke.py
  ```
- Local development environment ([setup guide](docs/setup.md)):
  ```sh
  python -B scripts/demo.py --test
  ruff check --no-cache .
  ruff format --check --no-cache .
  ```
- Running **Full Local** with a ready model: `python -B scripts/check_full.py --require-generation` (omit the flag to check deterministic mode). See [docs/testing.md](docs/testing.md).

## Documentation

| Area | Files |
|---|---|
| Product & UX | [Requirements and acceptance](docs/requirements.md) · [Workspace design](docs/design.md) |
| Architecture | [C4 and flow diagrams](docs/architecture.md) · [ADRs](docs/decisions.md) · [Orchestration comparison](docs/orchestration.md) |
| Data & ERP | [Metric formulas](docs/metrics.md) · [Data model](docs/data-model.md) · [Odoo 19 integration](docs/odoo.md) |
| Knowledge & AI | [Knowledge base](docs/knowledge.md) · [Local models](docs/models.md) |
| API & contracts | [API and JSON Schemas](docs/api.md) · [OpenAPI](docs/openapi-full.json) · [Postman collection](docs/postman.json) |
| Ops & rights | [Setup and diagnostics](docs/setup.md) · [Testing](docs/testing.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md) · [Dependencies](docs/components.md) |

## Scope and license

Single-user local demo on synthetic data (loopback-only, not for production databases or public hosting). Application code is licensed under [MIT](LICENSE); the `odoo_demo/addons/erp_analyst_reader` add-on for Odoo 19 Community is licensed under `LGPL-3`.
