# ERP AI Assistant

A local AI assistant for ERP analytics and handbook lookup on top of Odoo 19. Users ask a business question in Russian, get a calculation traced down to Odoo source documents, and read the exact rule from the handbook. Numbers are calculated by application code, not by the language model, so the LLM cannot modify ERP data or invent figures.

[Русская версия](README.md) | [Quick start](#quick-start) | [Documentation](#documentation)

Stack: `Python 3.13`, `FastAPI`, `Pydantic`, `PostgreSQL`, `Odoo 19 ORM`, `llama.cpp` (Gemma 4), exact-quote knowledge search, `Docker Compose`, `HTML / CSS / JS`, `pytest`.

![Sales report, chart and links to Odoo records](assets/sales.png)

## Problem solved

When a manager sees a gap between total orders and total sales, a single KPI does not explain it. In the sample data, orders exceed sales by ₽15,260 because orders use the order date while sales use the completed shipment date.

The assistant reconciles orders and shipments, displays each document's contribution, links to the corresponding record in a synthetic Odoo 19 company, and attaches the verbatim rule from the handbook. When a local LLM is enabled, it only selects helpful observations from precomputed facts. It never calculates totals, generates arbitrary SQL, or creates links.

Key capabilities:
- compare periods for a customer and drill down to the largest order.
- separate physical stock, reservations, and available quantity by unit (pieces and meters are never summed).
- inspect an interactive chart, sort the table, export CSV, and trace every row back to its source.
- retrieve verbatim handbook quotes with article title and version, or combine a rule with a report.
- switch local models or turn generation off without losing numbers or links.

## My role

This project started as my 2026 bachelor's thesis on an Odoo assistant, where I explored `FastAPI`, `LangGraph`, `Text-to-SQL`, and `RAG / ChromaDB`. After graduation I reworked the idea into a verifiable local MVP.

- Product and analysis: problem statement, MVP scope, user scenarios (sales, period comparisons, inventory and reservations, procedure lookup), metric definitions, acceptance criteria, and LLM guardrails.
- Architectural decisions: moved away from open-ended SQL generation to deterministic calculations, isolated units of measure, restricted Odoo 19 access to read-only, and ensured graceful degradation when the model is off.
- Implementation and checks: application code, the Odoo reader add-on, automated tests, and documentation were built in an AI-assisted workflow against my requirements and verification scenarios.

## Architecture

The web client and `FastAPI` backend run on the same local origin. A business-rule layer parses the question and validates the period, filters, and grouping. The app then reads a single consistent snapshot and computes the report. The local knowledge index returns exact article fragments, and the optional local model runs last to select ready-made observations.

```mermaid
flowchart LR
  q["User question"] --> v["Validated plan"]
  v --> r["Read-only ERP"]
  v --> k["Local knowledge"]
  r --> f["Verified facts"]
  k --> f
  f --> m["Optional local model"]
  f --> ui["Report, chart and links"]
  m -->|"approved observations only"| ui
```

Detailed C4 diagrams and sequence flows are available in [Architecture](docs/architecture.md).

## Launch profiles

| Profile | Contents | Model and ERP links |
|---|---|---|
| Portable | Quick dataset packaged in three Docker Compose containers | No model and no Odoo links. No host Python or database needed. |
| Quick | Disposable synthetic PostgreSQL 18 over Unix socket | No model and no Odoo links. |
| Full Local | Dedicated Odoo 19 Community instance and PostgreSQL 16 | Live read-only Odoo forms and optional local Gemma 4 via `llama.cpp`. |

## End-to-end scenario (Full Local)

The synthetic Aurora company uses 1 October 2026 as its reference date.

1. `Продажи Авроры за последний квартал` returns 4 sales in July–September totaling ₽105,300.
2. `А за предыдущий?` returns ₽62,300 for April–June. `Сравни эти периоды` shows +₽43,000 (+69.02%).
3. `Какие заказы повлияли на изменение показателя?` lists 8 signed document contributions behind the difference.
4. `Открой самый крупный заказ` opens `SO-1026` from Sources so you can verify ₽46,500 inside Odoo (login instructions are in [docs/odoo.md](docs/odoo.md)).
5. `Доступный остаток Кабеля по складам` shows `785 - 30 = 755 m` and `250 - 45 = 205 m`. `Как оформить возврат товара?` opens the exact handbook quote.
6. Disable the model in Models and Services and repeat a question to confirm all figures and links stay unchanged.

| [Compare periods](assets/compare.png) | [Order vs. sales reconciliation](assets/combined.png) |
|---|---|
| ![Compare periods](assets/compare.png) | ![Order vs. sales reconciliation](assets/combined.png) |

Other views: [Stock](assets/stock.png) | [Knowledge library](assets/library.png) | [Models](assets/models.png)

## Quick start

The easiest way to try the app is the Portable profile in Docker Compose (use an unused project name).

```sh
docker compose --env-file /dev/null -p erp_analyst_try3 up --wait --wait-timeout 180 --build
```

Open [127.0.0.1:8097](http://127.0.0.1:8097/) and ask `Покажи заказы клиента Аврора`, then `А продажи?`. In this dataset you get 3 orders totaling ₽26,100 and 2 sales totaling ₽22,500.

Stop the containers:

```sh
docker compose --env-file /dev/null -p erp_analyst_try3 stop
```

Running without Docker is covered in [docs/setup.md](docs/setup.md). Live Odoo 19 and local model setup are in [docs/odoo.md](docs/odoo.md) and [docs/models.md](docs/models.md).

## Verification

For a running Portable or Quick demo:

```sh
python3 -B scripts/smoke.py
```

In a development environment (see [docs/setup.md](docs/setup.md)):

```sh
python -B scripts/demo.py --test
ruff check --no-cache .
ruff format --check --no-cache .
```

For a running Full Local stand with a loaded model, run `python -B scripts/check_full.py --require-generation`. Omit the flag to test deterministic mode without generation. Details are in [docs/testing.md](docs/testing.md).

## Documentation

All links below point to English documentation and English diagrams.

| Area | Files |
|---|---|
| Product and UI | [Requirements and acceptance](docs/requirements.md) \| [Workspace design](docs/design.md) |
| Architecture | [C4 and sequence diagrams](docs/architecture.md) \| [ADRs](docs/decisions.md) \| [Orchestration comparison](docs/orchestration.md) |
| Data and ERP | [Metric rules](docs/metrics.md) \| [Data model](docs/data-model.md) \| [Odoo 19 integration](docs/odoo.md) |
| Knowledge and models | [Knowledge base](docs/knowledge.md) \| [Local models](docs/models.md) |
| API and contracts | [API reference](docs/api.md) \| [OpenAPI JSON](docs/openapi-full.json) \| [Postman collection](docs/postman.json) |
| Operations and rights | [Setup and diagnostics](docs/setup.md) \| [Testing](docs/testing.md) \| [Security](SECURITY.md) \| [Changelog](CHANGELOG.md) \| [Dependencies](docs/components.md) |

## Scope and license

This is a single-user local demo using synthetic data only. It binds to loopback and is not meant for production databases or public hosting.

Application code is licensed under [MIT](LICENSE). The `odoo_demo/addons/erp_analyst_reader` add-on for Odoo 19 Community is licensed under `LGPL-3`.
