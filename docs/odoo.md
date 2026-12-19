# Full Local: the Odoo 19 demonstration

**What this proves.** A question can be checked against a live Odoo record. The assistant reads a
single synthetic company, not a customer's database. It cannot confirm orders, issue invoices, run
arbitrary ORM methods or accept a target server. Quick Demo is a separate PostgreSQL dataset:
identically named customers and SKUs do **not** imply identical figures.

## Start and inspect

Use the repository root, an unprivileged POSIX account, the [application environment](../README.md),
and a current local Docker Engine with Compose supporting `gw_priority`. A writable
parent directory is needed for private state next to the repository. The tested combination was
Apple Silicon, Docker Desktop Engine 29.6.1 and Compose 5.3.0. Linux, Windows and other image
architectures are not implied by that test.

1. With network access, obtain the two official images **if missing**. The launcher checks the
   pinned references, refuses implicit pulls and does not change tags.
   ```sh
   docker pull odoo:19.0@sha256:f54272f31d5f77e4146b887efb3761c98480317daf687e4b4b5e76ed8bcc08c5
   docker pull postgres:16@sha256:ca0bd484cb98bf4b24eb1010e73fb3fcbd6714d240fbc1a10eea5b7dbecb641d
   ```
2. In the application environment, run `python -B scripts/full.py` and open
   [the assistant](http://127.0.0.1:8098/). This starts and seeds Odoo if necessary. A local
   model is optional: supply the same launcher's `--model-config` with an approved local
   registry to enable inference; without it the ERP calculations still work.
3. Ask **«Продажи Авроры за последний квартал»**. At the demo cut-off this means July–September
   2026: **₽105,300**, four shipments, average **₽26,325**. Choose **Источники**, then **SO-1026**.
   The browser opens Odoo. Sign in as `analyst` with the locally generated viewer password.
   The original record should reappear after sign-in. It contains 19 lamps and 150 m of cable
   for **₽46,500**, ordered on 7 September and shipped on 11 September.
4. Ask **«Какие остатки товара Кабель?»**. For **Основной / MAIN**, Odoo should show 785 m
   on hand, 30 m reserved and **755 m** available. **Северный / NORTH** has 250, 45 and **205 m**.
5. Press **Ctrl+C** in the launcher. It stops the services it started itself. To keep Odoo running
   between assistant launches, start the stand explicitly, then pass `--attach`.

**Вход в Odoo на Mac.** Логин: `analyst`. Пароль создаётся при первом запуске и в интерфейс
ассистента не передаётся. В своём локальном терминале из корня репозитория можно скопировать
его без вывода на экран: `pbcopy < ../internal/odoo19/viewer.key`. Вставьте в поле пароля
на [странице входа](http://127.0.0.1:18069/web/login), затем очистите буфер: `pbcopy < /dev/null`.
Если буфер обмена синхронизируется или сохраняет историю, используйте локальный защищённый
способ ввода вместо этих команд. Не прикладывайте файлы ключей к отчётам.

### Operator commands

| From the repository root | Effect |
|---|---|
| `python3 -B odoo_demo/manage.py start` | Check ownership, pinned images, addresses and port; initialize synthetic volumes once, or resume them. |
| `python3 -B odoo_demo/manage.py status` | Verify this checkout owns the actual loopback binding, readiness and local credential-file permissions. |
| `python -B scripts/full.py --attach` | Attach to this already-running stand; leave it running on exit. |
| `python3 -B odoo_demo/manage.py verify` | Operator-only database reconciliation and ORM access checks. No report query uses these privileges. |
| `python3 -B odoo_demo/manage.py stop` | Stop only these services; preserve synthetic volumes. |
| `python3 -B odoo_demo/manage.py reset --confirm erp_analyst19` | **Delete only this checkout's synthetic containers, networks and volumes.** Retain local keys. Use `start` to rebuild from the event script. Close old browser sessions and start a new conversation: IDs may change. |

No tag retargeting, global cleanup, customer addons, user database dumps or shared PostgreSQL
service are required. The dedicated project is `erp_analyst19`; a hash of the physical checkout
path labels its resources. A second checkout cannot take over an existing stand. A conflicting
port, resource, remote Docker context, or overlapping Docker subnet blocks startup rather than
altering another project. Private bridges require **10.211.197.0/28** and **10.192.19.0/28**;
consider host/VPN routes separately. Use an isolated local Docker context if they are occupied.
Do not start this Compose file directly: the controller supplies ownership and bootstrap input.

## Architecture and access boundaries

```mermaid
flowchart LR
  subgraph Host["Trusted local account"]
    B["Browser · analyst"]
    A["Assistant backend · signed reader"]
  end
  subgraph Edge["Loopback binding"]
    L["TCP relay · fixed destination"]
  end
  subgraph Private["Internal Docker bridge"]
    O["Odoo 19 Community · ERP reader addon"]
  end
  P[("PostgreSQL 16 · network none")]
  B -->|"ordinary Odoo session"| L
  A -->|"GET /erp-demo/snapshot-v1"| L
  L -->|"one upstream · 8069"| O
  O -->|"private Unix socket"| P
```

- Only **127.0.0.1:18069** is published, by a small relay. On the tested engine an internal-only
  bridge accepted the declared port but never published it. The relay has one interface on the
  [internal network](https://docs.docker.com/reference/compose-file/networks/#internal) and another
  on a dedicated edge bridge with outbound IP masquerading disabled. It connects only to a literal
  Odoo address. No credentials, DB socket or Odoo data are mounted into it. This is a local workaround,
  **not** a production reverse proxy or a claim that every route on the host is air-gapped.
- Odoo itself is internal-only. PostgreSQL uses `network_mode: none` and
  [an empty TCP listener setting](https://www.postgresql.org/docs/16/runtime-config-connection.html).
  Only these two containers share the socket. PG administrator access uses local peer authentication;
  socket clients can use just the non-superuser `odoo` role for the demo and the PostgreSQL maintenance
  database required by Odoo. Trust applies only to this private socket, not to host users or TCP.
  The Odoo database role owns its synthetic database. **The assistant has no access to that role.**
- The web process, database and relay use non-root users, read-only root filesystems, no additional
  Linux capabilities, `no-new-privileges`, bounded RAM, CPU, process counts and logs. Scheduled Odoo
  jobs are disabled. Binding to [loopback](https://docs.docker.com/engine/network/port-publishing/)
  is not user isolation. The Docker operator and the local OS account are trusted.
- The one-time initializer uses the official Odoo shell **before** exposing HTTP. It randomizes the
  standard administrator password and creates two users in a dedicated group. `snapshot` has no login
  password. `analyst` opens four dedicated read-only lists and forms. Neither has administrative,
  purchase-order or invoice access. Native internal-user features outside the reporting models, such
  as account preferences, are not a general-purpose kiosk lockdown.
- Keys live outside Git and the build context in `../internal/odoo19/` (0700; individual files 0600).
  The app adapter reads only `reader.key`. `viewer.key` is for interactive login; the application
  does not send it to the browser. The initializer receives them via stdin, not command arguments,
  Compose variables or image layers. If there is a suspected leak, stop the demo, reset its synthetic
  volumes, have the owner rotate the two private files, and initialize afresh. Do not copy that
  directory into a release.

### Integration decision

| Alternative | Decision |
|---|---|
| [Official JSON-2](https://www.odoo.com/documentation/19.0/developer/reference/external_api.html) | Standard bearer keys and Odoo permissions suit general integration. Separate method calls run in separate transactions. A wide API key and multiple reads are unnecessary for this one projection. |
| Generic SQL views over Odoo | Rejected: the assistant would need separate DB access and a parallel implementation of record rules. Quick Demo has its own independent views only. |
| Limited [web controller](https://www.odoo.com/documentation/19.0/developer/reference/backend/http.html) + ORM | Selected for this self-hosted **Community** instance. One fixed request, restricted role, no model-selected methods and a consistent transaction. Do not infer access rights or API entitlement on hosted plans. |

```mermaid
sequenceDiagram
  participant A as Host adapter
  participant C as Odoo controller
  participant R as ORM under snapshot
  participant D as Private PostgreSQL
  A->>C: GET /erp-demo/snapshot-v1 · challenge + HMAC
  C->>C: Verify host, timestamp, proof and fixed database
  C->>R: Open new read-only transaction for the fixed account
  R->>D: Read only allowlisted identities and their related lines
  R->>R: Check ACLs, record rules, quantities, units and currency
  R-->>C: Five bounded collections or an error
  C-->>A: Signed payload bound to request challenge
  A->>A: Verify response, types and allowed model; build literal links
```

The [controller](../odoo_demo/addons/erp_analyst_reader/reader.py) accepts no report parameters.
The client sends a timestamp plus a 128-bit random challenge and HMAC-SHA256 proof in headers.
A challenge must be within 15 seconds of server time. The MAC covers the fixed method, path and
challenge. A separate response MAC binds the exact body to that challenge. It authenticates,
not encrypts, the data; there is no replay cache within this short interval. This is **not**
a protocol for a network deployment. Cookies and browser-origin requests are refused on the
data endpoint. `GET /erp-demo/ready` returns only readiness, not reporting data.

[Odoo ACLs and record rules](https://www.odoo.com/documentation/19.0/developer/reference/backend/security.html)
apply to **both** the service and viewer. Each snapshot rejects inactive users, superuser mode and
Odoo's Access Rights or Settings administrative roles. Before using a scoped record or related record
in a calculation, both identities must pass its read check. This includes order lines, stock moves,
storage/transfer locations, units of measurement and the currency, not just linked forms. A frozen
scope holds **IDs only**, not a copy of business facts; new records outside that seed are intentionally
excluded. SQL in the controller is limited to fixed transaction
controls: read-only, two-second statement timeout and 500 ms lock timeout. The
[host adapter](../database/odoo_reader.py) allows up to 1 MB, 500 scoped IDs per source model on
the Odoo side and up to 2,000 rows per collection. A four-second socket timeout, failed access
check, integrity error or malformed response yields `DataUnavailable`, not a zero or Quick Demo value.

## Business reconciliation

The [seed](../odoo_demo/bootstrap/seed.py) posts events in Odoo, not independent report rows.
It creates a fictitious lighting supplier and buyer companies, 4 products in 3 categories and
2 warehouses. It confirms purchases and sales, validates pickings, creates returns against original
moves and posts invoices. Historical business dates are set explicitly after the standard workflows;
creation/audit timestamps still reflect initialization. No actual payments are made. RUB only,
no tax or discount in the examples. The generic chart is not a Russian accounting localization.

| Output | Grain and source | Rule |
|---|---|---|
| `customers` | One `res.partner` buyer | Count all order states; sum shipped orders only. Маяк remains visible with zero orders. |
| `orders` | One `sale.order`, nested `sale.order.line` | Total once per order; cancelled amounts remain visible but are excluded from valid order KPIs. |
| `sales` | The same order after complete shipment | Sum completed outbound quantities by product; require exact demand. Use last shipment day, not order day or payment date. |
| `stock` | One `stock.quant` for the SKU and main storage location per site | On hand minus reserved, reconciled against posted moves. No tracked lots, packages or historical balance snapshots. |
| `moves` | One completed `stock.move` line, link to its `stock.picking` | Classify receipt, shipment, transfer or customer return by endpoint usage. Count distinct documents separately. |

Every row has a `record` with `model`, positive numeric `id`, display `name` and a locally constructed
URL. The four allowed Odoo actions are `erp-demo-customers`, `erp-demo-orders`, `erp-demo-stock`
and `erp-demo-moves`. Sales open their underlying orders. Returns are physical receipts linked to
original orders, not negative sales or credit notes. For example, SO-1018 was placed on 28 June
and shipped on 2 July; its ₽21,000 belongs to Q2 orders but Q3 sales.

| Independent control | Expected |
|---|---:|
| Valid orders incl. pending shipment | 27 · ₽317,900 |
| Fully shipped orders / posted customer invoices | 23 · ₽302,640 |
| Confirmed, awaiting shipment | 4 · ₽15,260 |
| Cancelled, excluded | 4 · ₽52,500 |
| Purchase orders and posted vendor bills | 3 · ₽415,000 |
| Аврора Q2 → Q3 sales | ₽62,300 → ₽105,300 |
| Completed warehouse documents | 3 receipts, 2 transfers, 23 shipments, 2 returns |
| Completed movement lines | 58 |

**Verification.** Use `python3 odoo_demo/manage.py verify` for the separate
[read-only SQL control](../odoo_demo/audit.sql) and role checks. It is an operator command, never
an AI tool. With test dependencies installed:

```sh
ERP_ODOO_LIVE=1 python -B -m pytest -q tests/test_odoo_reader.py tests/test_odoo_addon.py
python -B -m odoo_demo.benchmark
```

For browser verification use a separate QA environment with [Playwright](https://playwright.dev/python/docs/intro) and its Chromium binary.
The reference run used Python 3.12 and Playwright 1.49.1; these are not runtime dependencies. For a new environment use a maintained QA build and recheck it.

```sh
python3.12 -m venv ../internal/odoo-browser
../internal/odoo-browser/bin/python -m pip install playwright
../internal/odoo-browser/bin/python -m playwright install chromium
../internal/odoo-browser/bin/python -B odoo_demo/browser.py --reader-python ../.venv-erp-assistant/bin/python
```

The check uses an isolated context, only the loopback origin, and no stored login, trace or video.
It verifies the deep-link login, every distinct card, the four lists and a row click on each.

**Scope and licensing.** This is a single-user demonstration, not production SSO, tenant isolation
or a connector for arbitrary Odoo databases. No third-party database is distributed.
[Odoo 19 Community](https://www.odoo.com/documentation/19.0/legal/licenses.html) is LGPLv3.
The application repository is licensed under the [MIT License](../LICENSE), and the standalone
`odoo_demo/addons/erp_analyst_reader` add-on explicitly declares `LGPL-3` in `__manifest__.py`.
