# Metrics and query semantics

The v3 workspace uses a small named-measure registry over the [two reporting contracts](data-model.md).
It does **not** translate a question into SQL. A Russian or English phrase selects a typed plan;
numbers, currency, dates, source IDs, table cells and chart points are computed without a model.
Labels and explanatory text are in Russian in both cases.

## Read path

```mermaid
flowchart LR
    Q[Question] --> R{Intent}
    R -->|procedure| K[Knowledge search]
    R -->|unknown condition| C[Clarify or decline]
    R -->|analytics| P[Resolve prior selectors and dates]
    P --> V{Allowed combination?}
    V -->|no| C
    V -->|yes| S[Bounded snapshot]
    S --> A[Filter at the measure grain]
    A --> G[Group and aggregate]
    G --> T[Typed result with evidence]
    T --> U[Table, chart, export]
    K --> U
```

- [Planner](../core/metrics_query.py): `CATALOG` declares permitted filters, dimensions and measures by report. `Plan` also carries periods, comparison mode, ranking and amount threshold. An unsupported combination must not silently become a company-wide result.
- [Calendar](../core/metrics_periods.py): normalizes day, month, quarter, year, explicit intervals and relative periods. Period boundaries are inclusive.
- [Executor](../core/metrics.py): applies the validated plan to a [snapshot](../database/snapshot.py). One analytical turn reads one source once. Comparison, grouping and drill-down use the same formulas. It does not construct links or ingest arbitrary field expressions.
- [Orchestration](../core/flow.py): the combined route can add an exact citation from the order-versus-sales rule. The optional local model works **after** facts have been selected.

### Why use a small registry?

The distinction between measures, dimensions, joins and policies follows the design idea behind
[Cube's data model](https://docs.cube.dev/reference/data-modeling/cube). A full BI server is not
a dependency. For two tiny, isolated, fixed datasets the registry makes formulas, access and tests
auditable without a second service. The trade-off is that each new measure, language pattern or
dimension needs code, explicit evidence and regression tests. This is not a scalable warehouse query
planner, a multilingual free-form agent or a general Odoo integration.

## Measure dictionary

```text
eligible = selected orders whose state is not cancelled
gross    = selected fully shipped orders, counted once each on the final shipment date
free     = on_hand − reserved, within a single unit
```

| Report | Population and calculation | Dimensions in addition to detail |
|---|---|---|
| `orders` | Documents by `ordered_on`. Count = distinct order numbers, including selected cancellations. Amount = sum of eligible amounts. Mean = eligible amount ÷ eligible distinct count. Original and included amounts appear separately in detail. | Customer, city, status, day, month, quarter, year; product in Full only |
| `sales` | Count = distinct gross orders by `sold_on`. Amount = sum of gross order amounts. Mean = amount ÷ distinct count. **Not** cash, invoices, net revenue or profit. | Customer, city, day, month, quarter, year; product in Full only |
| `customers` | Count of selected customer records. Counts and sales amounts on each row are lifetime figures. No-activity customers remain visible. A zero from the source is different from no customer row. | City |
| `stock` | Current physical, reserved and free quantities. Sum only within an explicit unit. A site with cables and plugs produces separate rows in metres and pieces; its stock is not a single scalar. | SKU/product or warehouse, always partitioned by unit |
| `moves` | Posted movements by `moved_on`. Count = distinct `document`, not movement lines. Volume = sum of positive quantities for a single operation type and unit. Returns are physical receipts from customers, not credits. A transfer is counted once. | Product, operation, day, month, quarter, year; for receipts/returns destination warehouse, for shipments origin warehouse |
| `combined` | Eligible order sum **minus** sale sum. Select each side on its own date. Join the two sets by order number only **after** selection. Keep keys missing on either side. | Order detail; customer, city, document, date or Full product constraints |
| `compare` | Earlier period first, then later period. Difference = later − earlier. Percent = 100 × difference ÷ earlier, omitted if earlier = 0. No delta when a period has no observations. | Two non-overlapping order or sales periods for one measure; no simultaneous grouping or ranking |

The stock definition follows the concept of *Free to Use* in the
[Odoo 19 stock report](https://www.odoo.com/documentation/19.0/applications/inventory_and_mrp/inventory/warehouses_storage/reporting/stock.html).
The gross sales rule is **this demo's choice**, not a universal definition of Odoo revenue.

**Avoiding double counts.** Full uses `lines[].amount` only when grouping by product or filtering
by SKU/product. At that grain the mean is the amount for the selected lines divided by distinct
orders containing those lines. Product revenue adds up; counts and means across products do **not**.
Two lines in one order can reference the same Odoo record without adding its header amount twice.
Quick cannot allocate an order total to products. Requesting this breakdown asks for clarification
instead of using current prices or movement quantities as a proxy.

**Nulls and precision.** All money calculations use decimal arithmetic. Mean and percentage are
rounded to two decimal places, ties away from zero. No eligible denominator means no average.
An order without a sale within the period has a null sales cell in reconciliation; the missing side
contributes nothing to that order's signed difference. A completely missing side prevents a total
difference. An empty selection never becomes a made-up zero series.

## Asking questions

Both demos use a fixed reference date for reproducible relative periods. The date appears as a
filter, separate from the real UTC `retrieved_at`. No period means all available records, except
for stock, which is always a current snapshot. “Last” means a **completed** calendar period.

| Profile | Demo clock | Last month | Last quarter |
|---|---|---|---|
| Quick | 1 April 2026 | March 2026 | January–March 2026 |
| Full | 1 October 2026 | September 2026 | July–September 2026 |

A month without a year uses the year from an explicit paired date or the year of an unambiguous
preceding period in a follow-up. Otherwise the demo year is used for a new report. A named month,
day or quarter followed by «этого года» / “of this year” uses the demo year explicitly. A follow-up
to a period spanning several years asks for an explicit year. A previous full month or quarter uses
calendar boundaries, including leap years. A custom range steps back by its inclusive day count.
Follow-ups like `А за предыдущий?` and `А в предыдущем квартале?` reuse the active scope.
`Сравни эти периоды` checks the same measure, customer/product filters and threshold and sorts
the periods chronologically. `Сравни эти два квартала` additionally checks that both periods are
full calendar quarters. The response names both actual intervals, including an automatically calculated
previous interval. Comparing twice does not add the first comparison's rows.

| Try in chat | Expected behaviour |
|---|---|
| `Продажи Авроры за последний квартал` → `А за предыдущий?` → `Сравни эти периоды` | In Full: 105,300 ₽ for Q3, 62,300 ₽ for Q2, then +43,000 ₽ (+69.02%). Quick has no Q4 2025 observations: do not infer 100% growth. |
| `За счёт каких заказов изменилась сумма?` → `Открой самый крупный заказ` | After the Full Аврора comparison, eight signed contributions sum to the delta. `SO-1026` is the maximum by face amount, 46,500 ₽. No causal claim about demand. This is a read of an existing comparison; `Измени сумму заказа` remains unsupported. |
| `Сравни продажи за 01.03.2026–07.03.2026 и 08.03.2026–14.03.2026` | Quick: 16,800 ₽ versus 13,800 ₽. Difference −3,000 ₽. |
| `Покажи продажи за март 2026` → `А по клиентам?` → `А для Аврора?` → `А по заказам?` | Keeps March, changes grouping, narrows the customer, then returns detail. `А для всех клиентов?` clears the customer selector. |
| `Доступный остаток кабеля по складам` | Quick: 90 m + 60 m. Full: 755 m + 205 m. Open the source of each row to check its quant in Full. |
| `Сколько светильников доступно на каждом складе?` | Full: 79 pieces at Основной, 16 at Северный. “Each warehouse” requests warehouse grouping, not a grand total replacing the locations. |
| `Почему сумма заказов отличается от объёма продаж за июль 2026?` | In Full, a June order shipped in July. The order-level difference is negative, not unfulfilled demand. The rules citation explains the two dates. |
| `Average order value`, `Sales by customer`, `Show sales for Q3 2026 by month`, `How many orders were cancelled?` | English patterns use the same formulas as Russian. |
| `Топ-2 позиций по продажам`, `Самый крупный клиент по сумме заказов`, `Продажи свыше 4 200 рублей` | A ranked product or customer remains the ranked entity; the word “order” in the measure does not change it to a document ranking. Thresholds apply to individual order amounts, not the aggregate of a group. |
| `Заказы на 2100 рублей`, `Продажи в июле за два года` | Clarify the amount comparator or give two explicit July periods. The amount is not a year, and the multi-year constraint is not discarded. For a single year, use `Заказы за 2026 год`. |
| `Сколько заказов отменили в августе 2026?` | Full: one cancelled order **placed** in August. The data does not expose a cancellation timestamp; it is not a count of cancellation events by date. |
| `Заказы с 25.09.2026 по 30.09.2026 включительно` | Full: four orders, 15,260 ₽. Both endpoints are included. |
| `Сумма отгрузок` | The movement report only has document counts and physical quantities, not a monetary amount. The assistant asks to choose a supported measure. |
| `Продажи по регионам со скидкой`, `Остатки за март` | Unsupported dimensions or past balances: clarification without a wider report. |

Supported filters are exact names or codes from the demo, cities, SKU, warehouse, state,
movement kind, movement document, order, date and selected numeric conditions. The planner
recognizes grammatical variants, not arbitrary business vocabulary. One value per filter and
one grouping at a time. A new complete question starts a report; short compatible follow-ups
reuse context. An unresolved turn stores only a clarification marker, not a broadened plan. A
partial follow-up or ambiguous ranking after that marker must name the intended scope again.
Different sessions and profiles do not share plans. The reference clock and
selector vocabulary are demo configuration, not automatic production discovery.

## Result contract and failure modes

- `rows` contains display strings. `analysis.values` has the same cells before locale formatting:
  strings, JSON numbers or null. Use the latter for sorting and CSV export. Currency is `RUB`
  where applicable. KPI and chart units are carried on each point; mixed physical units do not
  produce a shared numeric axis. Tables have explicit money headers or a unit column.
- `analysis.row_sources[i]` indexes `analysis.records` for row `i`. A grouping can reference many
  objects; one object can support multiple product groups. Quick has an empty list per row.
- Charts use numeric aggregates, never HTML or formatted strings. A detail time series groups all
  selected documents by **observed** business dates; omitted dates are not interpolated as zero.
  Reconciliation bars represent the two complete populations above the document-level table.
  No chart is produced for one point, over 48 points, a missing plotted amount or a mixed-unit axis.
- Four concurrent reads per process, 250 ms queue budget. A snapshot above 2,000 rows per array
  is refused. A result above 500 rows or 1,000 distinct records asks for a narrower query. There
  is no silent truncation. Source failure raises `DataUnavailable`; it is not replaced by a different
  demo, stale values or an empty table.
- `status=empty` means no matching rows or an incomplete comparison. `clarify` means a selector or
  combination was not usable. `unsupported` covers recognized writes and unsupported tasks.
  Check the period and applied filters in the source panel before interpreting an answer.

## Verification

Run from the repository root with its development dependencies. The [76-case development set](../tests/bench_metrics.json)
contains expected route, status, plan constraints, first KPI, row count and chart type, plus context
where needed. It is not a held-out accuracy estimate. Additional tests cover unknown filters, invalid
dates, incompatible units, calendar boundaries, discrepancies, source failure and record lineage.

```sh
# Offline parser and synthetic-unit tests, no services
python -B -m pytest -q tests/test_metrics.py tests/test_metrics_benchmark.py

# Isolated live Quick database, including the 76 end-to-end report calculations
python -B scripts/demo.py --test

# With the isolated Odoo scenario already running: v3 API via TestClient + live ORM
ERP_SOURCE=odoo ERP_AI_ENABLED=0 ERP_TEST_METRICS_ODOO=1 \
  python -B -m pytest -q tests/test_metrics_odoo.py
```

The Odoo test verifies readback and ID-to-model mapping, not browser permissions or visual rendering.
Browser E2E and independent release evaluation are separate checks.
