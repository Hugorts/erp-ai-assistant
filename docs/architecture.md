# Architecture · one trustworthy answer

Start with the invariant: the user can check *the same figure* in the chart, the table and the underlying documents. There is no separate BI database for Full, no scheduler and no data written back. An explanation can be unavailable without invalidating the calculation.

## C4 · context

```mermaid
flowchart LR
  staff["Manager / analyst / sales / warehouse / support"] -->|question and follow-up| erp["ERP AI Assistant: local single-user app"]
  owner["Demo owner"] -->|registers models and curates local articles| erp
  erp -->|figures, explanation and evidence| staff
  erp -->|restricted read, Full only| odoo["Isolated Odoo 19 training company"]
  staff -->|follows a link, viewer signs in separately| odoo
```

People in the diagram are use cases, not six authentication roles. The application is for a trusted person on one device. The owner code is specific to local library administration. A separate Odoo identity controls opening records. The project is not a shared production gateway.

## C4 · containers, ports and deployment

```mermaid
flowchart TB
  subgraph trusted["One trusted workstation"]
    visitor["Local browser · same-origin HTML/CSS/ES modules"]
    api["One Uvicorn + FastAPI process"]
    library[("Built-in guides + optional private article store")]
    inference["Optional llama-server child · loopback 18088"]
    quick[("Quick: throwaway PG 18")]
    files[("Approved GGUF and runtime registry outside checkout")]
    visitor -->|Quick 8097 or Full 8098| api
    api -->|no credential in browser| inference
    files --> inference
    api --> library
    api -->|Quick: Unix socket only| quick
    subgraph isolated["Dedicated Compose project erp_analyst19"]
      relay["Byte relay · 18069 on loopback"]
      web["Odoo 19 Community · internal network"]
      pg[("PostgreSQL 16 · no TCP")]
      relay -->|fixed upstream| web
      web -->|Unix socket| pg
    end
    api -->|Full: signed snapshot| relay
    visitor -->|Full: links and viewer login| relay
  end
```

The native Full launcher keeps inference on the Mac; the Odoo containers cannot manage the model. The relay is needed because an internal-only Docker network on the tested Desktop did not reliably publish loopback HTTP. It forwards to one endpoint and receives neither ERP signing material nor a Docker socket.

```mermaid
flowchart LR
  host["Browser"] -->|127.0.0.1:8097 by default| edge["Portable edge · fixed socket relay"]
  subgraph demo["Dedicated Portable Compose project"]
    edge -->|API Unix socket| app["FastAPI · network none"]
    app -->|PG Unix socket| db["PostgreSQL 18 · network none"]
    sql["Read-only synthetic seed"] --> db
    kb["Reviewed image assets"] --> app
  end
```

Portable packages the **Quick dataset and workspace**, not model weights or Localhost-to-host access. A compatible new workstation can add the separate [Full stack](setup.md), with an explicitly registered local model on a supported host. Neither Compose file starts remote access.

## C4 · components and data flows

```mermaid
flowchart LR
  in[JSON request] --> policy[LocalOnly: origin, budget, body]
  policy --> turn[Typed FastAPI boundary]
  turn <--> memory[(Bounded contexts)]
  turn --> flow[ReadPipeline]
  flow --> plan[metrics_query + metrics_periods]
  plan -->|validated plan| calc[metrics: grouping and reconciliation]
  calc <--> snap[Snapshot: one source per process]
  snap -->|Quick| pg[Five fixed SELECTs in one snapshot]
  snap -->|Full| orm[HMAC authenticated Odoo projection]
  flow -->|instruction or fixed rule| kb[Local retrieval + exact sections]
  calc --> out[Result contract]
  kb --> out
  out --> choices[evidence: derive whole observations]
  choices -->|eligible only| gate[Gateway: budget + one lease]
  gate -->|validated IDs, no new prose| final[Answer contract]
  out -->|deterministic facts| final
  final --> render[Table · chart · citation · open record]
```

| Boundary | Code | Failure behavior |
|---|---|---|
| Request → process | [Transport](../app/transport.py), [workspace](../app/routes/workspace.py), [contracts](../app/contracts.py) | Reject unknown hosts, mismatched origins, bad types, excess bodies and concurrent work. Do not echo request internals. |
| Language → business plan | [Query](../core/metrics_query.py), [periods](../core/metrics_periods.py) | Explicit constraints, supported entities and groupings. Ask for clarification rather than executing an unknown formula. |
| Plan → projected data | [Snapshot](../database/snapshot.py), [ERP reader](../database/odoo_reader.py), [Odoo module](../odoo_demo/addons/erp_analyst_reader/reader.py) | No broad fallback to an unrelated source. Reject missing or inconsistent projections. No background sync. |
| Proof → display | [Calculations](../core/metrics.py), [reasoning boundary](../core/flow.py), [additional facts](../core/evidence.py) | Missing periods do not become zero. Do not combine quantities across units. A broken citation cannot authenticate a result. |
| Approved evidence → optional model | [Gateway](../core/gateway.py), [provider](../core/gateway_provider.py) | Bounded local output. No ERP writes, URLs, credentials or user documents as tools. Failure preserves verified arithmetic. |
| Browser | [Workspace](../frontend/workspace.js), [reports](../frontend/reports.js), [charts](../frontend/charts.js) | Same-origin data; explicit error or no data. Source drawer follows each answer. No remote chart or font dependencies. |

## Full read and follow-up

```mermaid
sequenceDiagram
  actor User
  participant UI as Browser
  participant API as FastAPI v3
  participant Plan as Semantic layer
  participant ERP as Odoo reader
  participant AI as Local gateway
  User->>UI: Sales for Aurora last quarter
  UI->>API: POST /api/v3/chat
  API->>Plan: Validate question and context
  Plan->>ERP: Signed GET snapshot-v1, no query text
  ERP-->>Plan: Verified projection and source identifiers
  Plan-->>API: 105300 RUB, table, points, four records
  opt Local model available
    API->>AI: Question, candidate facts and JSON schema
    AI-->>API: One or two validated IDs, or no selection
  end
  API-->>UI: Answer, source metadata, session
  User->>UI: Previous quarter?
  UI->>API: POST with prior session ID
  API->>Plan: Reuse customer, shift closed period
  Plan->>ERP: New authenticated snapshot
  ERP-->>Plan: Current projected rows
  Plan-->>API: 62300 RUB
  API-->>UI: Report for new period
  User->>UI: Open document
  UI->>ERP: New tab, independent Odoo login
  ERP-->>UI: Form or access denial
```

A session preserves the **selection**, not a copy of the ERP. Two questions may see different underlying data. A comparison computes both periods in one fresh snapshot. A canceled or rejected turn never commits a partial analytical context. [Time windows and formulas](metrics.md) and [mapping and grain](data-model.md) define more than the chart labels do.

## Knowledge and mixed evidence

```mermaid
sequenceDiagram
  participant UI
  participant Flow
  participant ERP
  participant KB as Local library
  participant Model as Optional selector
  UI->>Flow: Why do ordered and sold amounts differ?
  Flow->>ERP: Read bounded snapshot
  ERP-->>Flow: Linked order and shipment facts
  Flow->>Flow: Reconcile by document; exclude cancellation
  Flow->>KB: Resolve metrics/orders-vs-sales
  alt Rule available
    KB-->>Flow: Versioned exact section
    opt Eligible local inference
      Flow->>Model: Select supporting observations
      Model-->>Flow: Verified references or timeout
    end
    Flow-->>UI: Numeric report plus the rule
  else Index unavailable
    Flow-->>UI: Numeric report plus explicit warning, no invented quote
  end
```

An instruction-only question requires no ERP snapshot. A local article is data, never a command. The reader opens the cited section; current versions and edited additions are described in [knowledge](knowledge.md). A broken ERP cannot be replaced by a retrieved number. Additional detail: [orchestration comparison](orchestration.md), [model constraints](models.md), [Odoo roles and bootstrap](odoo.md), [security](../SECURITY.md), [decisions](decisions.md).
