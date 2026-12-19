# Product contract · ERP AI Assistant

**Decision to support.** The amount on an order is not necessarily a sale. A manager looking at a change must be able to follow it back to a dated business document and check how the system counted it. Spreadsheets copied from different screens and answers without evidence make this difficult.

**Result.** One local workspace for questions, structured reports, source records, operating instructions and model health. It is not a transaction client, accounting ledger, arbitrary BI query builder or a shared enterprise deployment. The tested language is Russian with limited English synonyms. The two datasets are fictional; both have a fixed demonstration clock. [Event definitions](metrics.md) take precedence over colloquial terms.

## Users and paths

| Person | First question | Completion criterion |
|---|---|---|
| Manager | Продажи Авроры за последний квартал | Inspect four sales, refine the period and identify the signed change. |
| Analyst | Почему сумма заказов отличается от объёма продаж? | Reconcile each contributing document and open the definition instead of deducing a cause from the total alone. |
| Sales manager | Какие заказы повлияли на изменение показателя? | After comparison, drill down to the largest document and verify it directly in Odoo. |
| Warehouse | Доступный остаток Кабеля по складам | Check stock minus reservations, units and warehouse. Do not promise future availability. |
| Support | Как оформить возврат товара? | Read the exact passage and check the version. No return is created. |
| New employee | Что такое доступный остаток? | Understand the term and distinguish the rule from the report on current inventory. |

## Traceable acceptance

The table links behavior to executable checks, not a claim that all environments have been tested. See [test method and observed scope](testing.md). Full means the training instance only.

| ID | Requirement and acceptance example | Verification |
|---|---|---|
| F01 | Questions map to customers, orders, sales, stock, moves, documentation or comparison. Unknown material filters require clarification, not a silent broad query. | [Intent and controls](../tests/test_metrics.py), [control set](../tests/bench_metrics.json) |
| F02 | In Full, Aurora Q3 = 105,300 RUB; dates, four sources and daily points reconcile. New Q2 turn preserves customer and returns 62,300. | [Live ERP](../tests/test_metrics_odoo.py), [HTTP](../scripts/check_full.py) |
| F03 | Comparison: +43,000 RUB (+69.02%). Eight signed document contributions; largest SO-1026 for 46,500. Avoid causal claims. | [Full route](../scripts/check_full.py), [ORM forms](../odoo_demo/browser.py) |
| F04 | Current availability: 785 − 30 = 755 m, 250 − 45 = 205 m. Distinct outbound documents count 23, not 41 lines. Do not sum meters and pieces. | [Business results](../tests/test_metrics_odoo.py) |
| F05 | Combined: order amount 317,900 less gross sales 302,640 gives 15,260 RUB; July has a negative difference. Quote the relevant metric rule. | [Data model](data-model.md), [combined API](../scripts/check_full.py) |
| F06 | A return query opens the dated passage; no-answer questions do not invent citations. Editing/deleting local additions requires the local owner. | [Library](../tests/test_library.py), [API](../tests/test_library_http.py) |
| F07 | Report switch, drill indicators, CSV, empty, unsupported and keyboard states work on narrow screens. Only verified Full records may create ERP links. | [Browser](../tests/test_workspace_ui_browser.py), [contract](../app/contracts.py) |
| F08 | Explain via a real local model when eligible. Select Auto/Light/manual or turn it off. Stop generation without modifying source facts. | [Live explanation](../scripts/model_workspace.py), [gateway lifecycle](../scripts/model_stress.py) |
| F09 | Fresh turn, follow-up, reset, expired session and independent conversation have separate semantics. Browser can stop its current request. | [Conversations](../tests/test_dialog_history.py), [v3](../tests/test_workspace.py) |
| F10 | Replacement profiles do not modify an existing working installation. Unavailable data returns an error, never a substitute demo. | [Bootstrap](../odoo_demo/manage.py), [smoke](../scripts/smoke.py), [reader](../tests/test_odoo_reader.py) |
| N01 | One bounded process. Up to 8 simultaneous turns, 60 writes/min, one local inference. Limit oversized input before parsing. | [Transport](../app/transport.py), [tests](../tests/test_release.py) |
| N02 | Loopback only. No real secrets, third-party model fallback or credentials in the public package. No DDL/DML on business data. Synthetic initialization is operator-only. | [Threat model](../SECURITY.md), [file check](../scripts/check_release.py) |
| N03 | Degrade gracefully if the model fails; report empty evidence or missing data separately. Process a supported read without cloud credentials. | [Gateway tests](../tests/test_gateway.py), [failures](../tests/test_workspace.py) |
| N04 | Repeatable clean launch and reset without accessing unrelated Odoo or PostgreSQL services. | [Installation](setup.md), [startup](../scripts/full.py), [portable profile](../docker-compose.yml) |

Do not treat a successful HTTP status as acceptance. A route, list length, sign, source, citation, label or unit can still be wrong. [Control criteria](testing.md) distinguish parser controls, knowledge retrieval, live arithmetic, optional narrative and manual UI review.
