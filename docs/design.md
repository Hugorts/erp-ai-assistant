# How to read and verify a report

[Architecture overview](architecture.md) · [API reference](api.md) · [Report screenshot](../assets/sales.png)

## Three workspace sections

- **Assistant (`Ассистент`).** Selecting an example fills the input field without sending the message. Enter sends the question; Shift + Enter inserts a newline. The conversation lives in tab memory. "New conversation" (`Новый диалог`) isolates the context; "Clear conversation" (`Очистить диалог`) removes the local view and requests deletion of the server session. Reloading the page hides the tab history, but does not by itself confirm immediate deletion of the server-side context.
- **Knowledge base (`База знаний`).** Filter by title or category, with index status, date, and version. Clicking a citation opens the matching section and highlights the excerpt. If the version has changed or the section is missing, repeat the search. Built-in articles are read-only. To manage local add-ons, the server must enable those operations; the owner key is required for every write. Enter only approved synthetic text.
- **Models and services (`Модели и сервисы`).** Connection check, ERP and search status, runtime profile, active model, measured latency, and metadata for the last response. Profile selection is only available when configured on the server. Model settings apply process-wide rather than per tab. The "No model" (`Без модели`) mode preserves calculations and search. No cloud provider is offered. If the local model is unavailable, the panel shows the server-known reason and a hint without exposing logs or file paths. If the reason is unknown, only the "Offline" (`Нет связи`) status is shown.

Full example flow: "Продажи Авроры за последний квартал" ("Aurora sales for the last quarter") → "А за предыдущий период?" ("And for the previous period?") → "Сравни эти периоды" ("Compare these periods") → "Какие заказы повлияли на изменение показателя?" ("Which orders drove the change?") → "Открой самый крупный заказ" ("Open the largest order"). This is an arithmetic breakdown, not an inference about demand drivers.

## Data presentation

| Context | Design decision |
|---|---|
| Manager comparing periods | Values and deltas with units, bars starting at zero, reconciliation rows. Missing data is never replaced with zero. |
| Analyst verifying a number | "Sources" (`Источники`) on a specific answer shows the formula, filters, period, source, and retrieval timestamp. Selecting a row reveals only its linked records via `row_sources`. |
| Rep locating an order | In Full, an Odoo record can be opened in a new tab when access is available. Quick never renders Odoo links. |
| Warehouse checking stock | Available quantity and reserved stock are separated. Meters and pieces are never plotted on the same axis. |
| Support looking up a rule | In a combined answer, the document excerpt is separated from the calculation. Instructions remain available even without a model. |
| New team member onboarding | Safe examples, explicit demo mode, and a reference guide requiring no knowledge of SQL or ERP field names. |

**One response, multiple views.** The client receives display `rows`, typed `analysis.values`, standalone `kpis`, and `chart.points`. Time-series points are spaced proportionally to intervals; the caption states that only intervals with data are shown. Gaps without points do not imply recorded zero-value operations. Selecting a point that aggregates multiple documents expands the group contents. In a combined report, each of the two bars drills down into the rows included in that metric.

Period, grouping, and customer controls issue new server requests within the current conversation rather than filtering rows locally. They are available on the latest eligible response. Sorting reorders the table and CSV export, not the chart chronology. CSV export includes headers and all rows using `;` as the delimiter, a decimal comma, and a UTF-8 BOM. String cells starting with a formula prefix are escaped with an apostrophe. Incomplete datasets are neither charted nor exported.

**Separation of concerns.** No arbitrary HTML, Markdown rendering, external fonts, CDNs, telemetry, or persistent browser storage. All API calls live in a single module, stay same-origin, and disallow redirects. The document policy is `no-referrer`; API requests explicitly set `same-origin` so Zen sends the proper `Origin` header. Every ERP link is validated against a fixed local model route and ID. A separate Odoo account is never passed to the model. Data and permissions are scoped to a local demo, not a multi-user platform.

## Navigation and accessibility

The grid constrains the report width rather than the table width: wide tables scroll inside their own container. On large screens, the inspection panel does not overlap the result. Below 1270 px it opens as a separate dialog; at widths up to 930 px the navigation menu behaves the same way. Dialogs close with Escape. Table headers are buttons with `aria-sort`. On the time-series chart, arrow keys, Home, End, and Enter work; a tabular view is also available. Light and dark themes, system fonts, tabular numerals, high-contrast focus outlines, and reduced-motion support require no external assets. References: [WAI tutorial on complex images](https://www.w3.org/WAI/tutorials/images/complex/) and [modal dialog pattern](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/). This is not a claim of WCAG certification.

## Interface research

Public sources reviewed on 2026-12-16. Interaction patterns and licensing terms were compared. No third-party components, screens, fonts, or templates were copied into the application.

| Reference | What applies | Usage boundary |
|---|---|---|
| [Odoo 19 Ask AI](https://www.odoo.com/documentation/19.0/applications/productivity/ai.html) | Object context and stepping from a question to a record | Separate UI; not a copy of the module or a claim of built-in Ask AI in Community. |
| [Metabase](https://www.metabase.com/docs/latest/questions/visualizations/drill-through) | Drill-through from a data point to facts instead of a second report builder | [AGPL / commercial license](https://github.com/metabase/metabase/blob/master/LICENSE.txt). No embedding needed. |
| [WrenAI](https://github.com/Canner/WrenAI) | Separating metric semantics from presentation | [Component license terms](https://github.com/Canner/WrenAI/blob/main/LICENSE); a separate SQL generation engine is unnecessary. |
| [Open WebUI](https://docs.openwebui.com/features/workspace/models/) | Showing the model and sources alongside the answer | [Branding restrictions](https://github.com/open-webui/open-webui/blob/main/LICENSE); no separate shell installed. |
| [affectUI](https://github.com/flohoeller/affectui) | Visible operation status instead of simulated chain-of-thought | Public code is MIT; [Pro terms](https://www.affectui.com/terms) do not automatically apply to all materials. |
| [BoardUI](https://www.boardui.com/) | Color tokens and compact table typography | [MIT for free parts, Pro separately](https://www.boardui.com/license). React is not introduced just for widgets. |
| [HorizonX](https://horizonx.so/explore/category/ui-ux) | Comparing screen density | [Source redistribution restrictions](https://horizonx.so/terms). No paid mockups were used. |
| [One Design](https://one.design/about) | Local processing and explicit storage boundaries | Licenses of referenced dependencies do not grant permission to copy the whole product. |
| [Libraries.dev](https://libraries.dev/terms) | Local effects libraries | MIT for published npm libraries, Pro separately. Visual effects add no information to a report. |
| [Inspora](https://www.inspora.design/terms) and [Appllama](https://appllama.io/terms) | Navigation and mobile-flow references | Catalogs do not grant permission to redistribute third-party graphics or screenshots as part of a project. |

## Verification on a local stand

Static checks run under pytest. The browser suite runs separately when Python Playwright and Chromium are installed. It expects a running isolated demo, issues real requests, and resets only the conversations it created. The built-in clipboard test intercepts the call so it does not modify the host clipboard. Requests from the test page to origins outside the local app are blocked; Odoo navigation requires a separate authenticated check.

```sh
python -B -m pytest -q tests/test_workspace_ui.py
python -B tests/test_workspace_ui_browser.py --profile quick --port 8097
python -B tests/test_workspace_ui_browser.py --profile full --port 8098
```

The port must match the running instance. Responsiveness is tested with Chromium viewports rather than physical phones.
