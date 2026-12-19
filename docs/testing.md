# How to verify the evidence

Acceptance means reproducing a result from a known fixture, not just getting HTTP 200. This is a local release candidate. Interpret every measurement below as an observation on one 16 GiB Apple Silicon Mac, not as a guarantee for other hardware or real ERP data. No remote CI, other host or internet deployment is claimed.

## Suite map

Read [the requirement-to-test matrix](requirements.md) and [operating instructions](setup.md) first. Use a clean checkout, Python 3.13 with the hashed test dependencies, and a dedicated local test environment. Keep private state and the virtual environment outside the exported tree. Do not use Python's `-O` flag: acceptance scripts use assertions.

```sh
python -B scripts/check_release.py
python -m pip check
ruff check .
ruff format --check .
python -m pytest -q
python -B scripts/demo.py --test
PYTHONPATH=. python -B tests/bench_library.py --split all --repeat 20
```

The first pytest run skips checks that need a live source. The second runs the core and data tests on a disposable Quick PostgreSQL cluster; it requires PostgreSQL 18 tools. These counts overlap and must not be added. In a distribution archive, run `check_release.py` immediately after extraction, before creating caches. It inspects tracked paths in Git, all files otherwise.

With **only this checkout's** seeded Full demo up, use the commands below. The Odoo live flags explicitly opt into the local reader. Run the viewer and linked-record checks against a disposable synthetic session only. For the last two commands a matching local model must already be loaded.

```sh
python -B odoo_demo/manage.py verify
ERP_MODE=connected ERP_SOURCE=odoo ERP_AI_ENABLED=0 ERP_TEST_METRICS_ODOO=1 ERP_ODOO_LIVE=1 python -B -m pytest -q tests/test_odoo_reader.py tests/test_metrics_odoo.py
python -B scripts/check_full.py --port 8098
python -B scripts/check_full.py --port 8098 --require-generation
python -B -m scripts.model_workspace --port 8098
```

For an isolated browser install Playwright separately with Chromium. The real browser tests do not use a personal profile. Use the actual port. The final example assumes Portable bound a free 8097 while Quick is stopped.

```sh
python -B tests/test_workspace_ui_browser.py --port 8097 --profile quick
python -B tests/test_workspace_ui_browser.py --port 8098 --profile full
python -B scripts/smoke.py --port 8097
python -B tests/test_workspace_ui_browser.py --port 8097 --profile portable
```

The portable smoke test checks both legacy and workspace contracts. The browser test checks visible results, actions and errors. It does not open a user's Odoo login, mutate permissions, or stop a model server. Those are separate operator checks. A successful locked Quick install does **not** certify Docker, Odoo or AI readiness.

## Six acceptance journeys

Use Full for this table. It reports from an October 1, 2026 reference date. Quick and Portable intentionally have another dataset and no Odoo links. Refresh the browser or start a new conversation between unrelated journeys.

| Journey | Input and operation | Observable result |
|---|---|---|
| 1 · Customer | `Продажи Авроры за последний квартал`; compare table and chart, open a source | Four Q3 sales total 105,300 RUB; average 26,325. The chart sums to the same amount. A source resolves to the corresponding order, not a generic list or a made-up URL. |
| 2 · Dialogue | Continue: `А за предыдущий?` → `Сравни эти периоды` → `Какие заказы повлияли на изменение показателя?` → `Открой самый крупный заказ` | Q2 = 62,300 RUB, change = +43,000 (+69.02%). Eight signed contributions reconcile. Largest = SO-1026 for 46,500. Switching customer must not retain an earlier ranking. |
| 3 · Stock | `Доступный остаток Кабеля по складам`; compare values with on-hand less reserved, inspect source | 755 m + 205 m. Keep metres separate from pieces. No mixing different units to derive a company total. |
| 4 · Document | `Как оформить возврат товара?`; open the cited section, compare the excerpt | Match document identity, section and the quoted passage. A missing source or a question outside the corpus must not yield an invented policy. |
| 5 · Combined | `Почему сумма заказов отличается от объёма продаж?`; then `А за июль 2026?` | Orders 317,900 − sales 302,640 = 15,260 RUB; document differences add to this total, and the guide explains the definitions. July: 57,950 − 78,950 = −21,000. Distinguish order date from shipment date. |
| 6 · Resilience | Repeat the first turn with local generation on, then off. Use the same data and compare raw rows, not punctuation. | A disabled model produces no generated explanation; data remains 105,300 RUB. A lost provider must be identified, not hidden. If the **ERP** is unavailable, the correct result is no data response with an error, never a fallback to Quick. |

## Evaluation design and limits

- [76 analyst controls](../tests/bench_metrics.json) encode inputs, earlier turns, expected plans, values or required clarifications. These are development and regression fixtures, not a blind accuracy estimate.
- [50 guide questions](../tests/bench_library_cases.json) include answerable, ambiguous, absent and unsupported topics. The initial evaluation was separated from tuning. Re-running after inspecting errors is regression, not another blind test. See [the full retrieval comparison](knowledge.md).
- A separate reviewer chose **50 previously unseen turns** plus targeted variations. The first run exposed errors in rankings, date filters and document routing. After a fix, a case becomes a regression check. A refusal or clarification can be safe without being a successful answer. We do not collapse availability, coverage and arithmetic into one accuracy percentage.
- [Model tests](models.md) separately assess output schema, decisions and explanations. The production integration uses evidence selection, not draft SQL or free-form numbers. [The HTTP oracle](../scripts/model_workspace.py) independently verifies the explanation belongs to the available statements; silent fallback is not counted as generation.
- Browser checks cover Chromium at six viewport widths (320–1440 px), keyboard navigation, export, citation/source actions, library ownership, error states, and a separate Quick run in Zen. A simulated viewport is not a physical phone. Automated browser assertions alone do not prove every graphic is understandable.
- Synthetic database verification took place separately: links to 74 unique forms and four lists were followed in an isolated signed-in browser; five live chat-to-ERP clicks were tested across source types. A correct-looking identifier is not enough. See [Odoo's contract](odoo.md).

## Release-candidate observations

On the reviewed Mac build, standalone pytest passed 540 tests and 51 subtests; 46 required another environment. Quick passed 569 tests and 56 subtests with 17 explicit skips (11 live analytics and six live reader checks). The separate Full command above passed all 30 cases in the two files, including those 17. These runs cover the same suite from different directions, not 1,139 unique checks. Lint, formatting, dependency compatibility, schema comparisons and local Compose validation passed. Do not equate any of these results with a hosted build.

Independent browser review found incompatible next actions, notably a daily grouping on a top-clients list. After moving option validation to the typed plan, a separate review exercised 841 suggested transitions over valid sample reports: 744 returned data and 97 returned an honest empty state. The observable browser was rechecked separately, including the three identified UI failures. This is coverage of tested states, not proof about arbitrary natural language.

Examples of remaining limits: asking only “how much did we sell?” may require an explicit choice of value or units. A fragment like “by product?” cannot repair every incomplete question. Restart with `Сумма продаж за август 2026 по товарам`. For a comparison, name both periods: one date range can denote one interval versus the previous interval of the same length.

## Local workload and failure observations

Single-user design. After initial measurements the working targets for this fixture were a warm signed snapshot under 100 ms p95, a normal deterministic API reply under 300 ms p95, and a warmed E2B sales response under 2 seconds p95. These are engineering budgets, not production SLAs or admission criteria for other models. Percentiles use the observation at rank `ceil(0.95 n)`; the median is reported separately.

| Scope | Observation | Boundary |
|---|---|---|
| Dedicated Odoo bootstrap | 32.4 s | Cached images, new synthetic seed to HTTP readiness; not the time to download dependencies |
| Signed Odoo snapshot | 32 serial: median 14.59 ms, p95 20.39 ms. 32 reads at concurrency four: 40.83 / 47.96 ms | 125 rows per snapshot; no rendering, model or persistent cache |
| Stage boundaries | 32 further reads in one process, median / p95 in ms: query parsing 0.216 / 0.454, snapshot 16.179 / 20.986, grouping and chart 0.180 / 0.282, schema 0.057 / 0.094 | Same Full sales question. Assertions on ledger amount, chart sum and source count. No model or HTTP transport in this measurement. |
| Deterministic API | 27 Full turns: median 19 ms, p95 23.3 ms | Application test client, warm services; one guide turn, no browsing or model |
| E2B + live ERP | Two runs × 20 sales questions: medians 811 / 776 ms; p95 886 / 842 ms | HTTP loopback, browser open, knowledge index available. 40/40 verified explanations. One repeated input, not a broad quality estimate. |
| Four parallel callers | Two runs × 20: p95 855 / 883 ms; 11 generated, 29 deterministic | One inference slot: all 40 replies kept the correct data. These are not 40 model completions. |
| Cancellation and restart | 22 / 26 ms to acknowledge an active request's cancellation. Second Light restart: 680 ms | Observations, not a bound on worker reclamation. Entire app and model reached ready in 1.56 s in the first run with Odoo already available. |
| Resources | First run: idle app 54 MiB / 1.3% CPU and model 1,619 MiB / 1.2%. Active samples: 52 MiB / 0.9% and 1,642 MiB / 26% | Separate process snapshots; RSS may share pages. Not a GPU measurement, peak, browser-inclusive or system-wide total. Separate idle snapshots: Odoo 246 MiB, database 130 MiB, relay 13 MiB. |

On both runs the test runner stopped **only its own** generation subprocess. The API and browser reported loss and retained the exact same sales records. In the first run the model remained offline after a restart attempt; elevated memory pressure had been observed, but the cause of the restart failure was not isolated. A fresh run closed the test browser after observing fallback, checked memory headroom and recovered in Light. Do not repeatedly force a model into a machine under pressure. Keep deterministic reporting available.

Earlier isolated service-loss tests observed adapter errors for unavailable PostgreSQL (~16 ms) and Odoo (~4 s); the same data was recovered after service return. Corrupt configuration, timeouts, missing evidence, unsupported input and index errors have separate automated checks. Test substitutions of a failure condition are not evidence of a physical outage. See [the threat model and residual risks](../SECURITY.md), [startup and diagnostics](setup.md) and [the CI definition](../.github/workflows/ci.yml). CI on a hosted runner has not been executed.
