# Architecture decision records

The scope is an offline, single-workstation demonstration with synthetic records. Each accepted decision below names a failure it prevents and a reason to revisit it.

### 01 · Separate the demo profiles

Quick uses a disposable PostgreSQL 18 cluster. Full uses a private Odoo 19 training enterprise. Portable takes Quick into Compose. A hidden fallback between them would show believable but unrelated numbers. Every result names its source and refuses synthetic ERP URLs. Revisit only when fixtures and production have explicitly segregated accounts and audit trails. [Deployment](setup.md).

### 02 · Read a bounded ERP projection, not arbitrary tools

Fixed ORM projection over one local signed endpoint instead of arbitrary SQL, an all-method RPC client, or requiring an external plan. The Odoo user has limited access, the assistant has no viewer password, and hyperlinks require an independent session. No endpoint gives the model a write capability. Cost: each change to this contract needs a versioned module and fixture checks. A high-volume implementation would need scoped, paginated server-side reports with snapshot semantics. [Contract](odoo.md).

### 03 · Code defines metrics

Natural language maps to a small validated plan; the deterministic layer chooses event date, measure and unit. A model-generated aggregation cannot be trusted merely because JSON parses. This narrows language coverage but makes mistakes testable. Missing records, zero and mixed units are different cases. Add a comparison only alongside control data and a no-data test. [Definitions](metrics.md).

### 04 · Keep orchestration finite

The academic work experimented with LangGraph. Version 2 already did not depend on it. Version 3 keeps an interface and runs one short workflow without persistent agents, cloud accounts or desktop tools. Three routing implementations had the same plans on the control cases. Reconsider checkpoints if long-lived approval or interrupted jobs become necessary. [Experiment](orchestration.md).

### 05 · Use a single local inference lease

The model chooses useful facts from evidence. It does not write new numeric claims. A versioned llama.cpp adapter uses local approved weights, structured output, cancellation, timeout, idle unload, memory guard and one inference slot. Report delivery is independent from model success. Extra models remain opt-in, not a simultaneous ensemble. Reconsider when controlled tests show a useful improvement for comparable memory and trust. [Measurements](models.md).

### 06 · Return the passage, not a plausible manual

A curated local index, ranking and exact versioned quotes fit the small corpus. No external vector infrastructure or implicit upload. The mixed computation uses a fixed definition; a lexical match does not establish a causal explanation for a transaction. Raise corpus limits only after adding authority rules, incremental indexing and access control. [Knowledge](knowledge.md).

### 07 · Share one typed result between visualizations

Display rows are not parsed back into numbers. Table sort, chart and drill-down use typed values and explicit source indices. A mixed-unit graph is more misleading than no graph. Simple local web components avoid a separate BI application and third-party scripts. Reconsider a chart library for more complex interactions only after checking keyboard behavior and offline loading. [UI](design.md).

### 08 · No implicit production boundary

Publishing source code is not hosting a demo. Keep loopback-only ports; do not address real tenants, use operator cookies, deploy secrets or enable browser origins to solve installation problems. A hosted edition requires a new identity, per-user ownership, isolated runtime, data-retention policy and a fresh review. [Threat model](../SECURITY.md).
