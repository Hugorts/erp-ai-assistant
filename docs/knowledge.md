# Knowledge base v3: how to verify an answer

Ask in chat **"Как оформить возврат товара?"** ("How do I process a product return?") and open the source. In the article "Возврат товара от покупателя" ("Customer return"), the section covering returns of shipped goods is highlighted. Verify the original shipment, quantity, and receipt. The operation itself is performed in the ERP by an authorized user.

**"Почему сумма заказов отличается от объёма продаж?"** ("Why does order total differ from sales volume?") runs an ERP document reconciliation and appends section `metrics/orders-vs-sales` from the [built-in knowledge base](../knowledge_v3/guides.json). Order total excludes cancelled orders and filters by order date. Sales reflect the full value by full-shipment date, in rubles, without deducting returns. This is not cash receipts. The guide explains the rule; the cause of any specific discrepancy is confirmed only by the report rows.

**"Как оформить командировку?"** ("How do I arrange a business trip?") has no answer in the demo corpus. A successful empty search returns `empty` with no citations. A broken index returns a distinct error rather than claiming no such policy exists. In a combined query, ERP data can still be shown with a warning that the guide is missing.

## Content and modes

16 original training articles, 50 sections, 7 categories. These are synthetic policies for a fictional demo company. Formulas are not claimed to be universal Odoo or accounting rules. All numeric examples inside articles are illustrative, not outputs of the current query. Operational procedures were checked against Odoo 19 documentation: [contacts](https://www.odoo.com/documentation/19.0/applications/essentials/contacts.html), [quotations](https://www.odoo.com/documentation/19.0/applications/sales/sales/sales_quotations/create_quotations.html), [purchases](https://www.odoo.com/documentation/19.0/applications/inventory_and_mrp/purchase/manage_deals/rfq.html), [reservation](https://www.odoo.com/documentation/19.0/applications/inventory_and_mrp/inventory/shipping_receiving/reservation_methods/at_confirmation.html), [stock](https://www.odoo.com/documentation/19.0/applications/inventory_and_mrp/inventory/warehouses_storage/reporting/stock.html), [moves](https://www.odoo.com/documentation/19.0/applications/inventory_and_mrp/inventory/inventory_valuation/operations_valuation.html), and [returns](https://www.odoo.com/documentation/19.0/applications/sales/sales/products_prices/returns.html).

In the default launch mode, built-in articles are read-only. Catalog filters match title and category. To run full-text search, ask a question in chat. The legacy v2 route with three materials and `ERP_DOCS_DIR` is separate; it is not the v3 import mechanism.

### Add an approved note

After installing dependencies from the repository root, in a separate local POSIX environment with PostgreSQL 18 on `PATH`:

```sh
python -B scripts/demo.py --library "$(cd .. && pwd -P)/demo-manuals"
```

Choose a previously unused name inside a private directory outside the repository with no hidden components or symlinks. The launcher creates an `articles` directory and a private `owner.key` file next to it; never commit either to Git or include them in containers, screenshots, or logs. For Full Local, the `--library` option on [scripts/full.py](../scripts/full.py) works the same way. Without it, add-on uploads are disabled. Do not paste the owner key value into chat or documentation.

1. In the Knowledge base (`База знаний`), add an article titled `"Проверка пломбы"`, category `"Контроль"`, text `"Осмотрите голограмму на внешней коробке"` ("Check the hologram on the outer box"). Enter the local owner key only in the dedicated input field.
2. Ask `"Где найти голограмму?"` ("Where is the hologram?"). Open the citation and verify the excerpt against the source text.
3. Update the text to `"Осмотрите упаковку и клеймо"` ("Inspect the packaging and seal"). Check the new version. Asking about the hologram should no longer match the old instruction. Reindexing re-validates sources but does not restore prior versions.
4. Only add-ons can be deleted. There is no trash bin or UI rollback. Answers already rendered in an open chat are not retracted. When reopening a link to a modified section, check the version and repeat the query.

Access assumes **a single trusted local audience**. Anyone who can reach this UI can read and search add-ons. The owner key separates write operations from reads, not enterprise roles or isolated tenants. Only vetted synthetic text without personal, internal, or customer data is permitted.

### Contract and limits

| Request under `/api/v3` | Result |
|---|---|
| `GET /knowledge` | List of `id, title, category, version, date, indexed, editable`. Status is reported after index verification; date is ISO, version is a string. |
| `GET /knowledge/{id}` | Metadata + `sections[{id,title,text}]`, and raw `text` for editable add-ons, otherwise `null`. |
| `POST /chat` | For guide queries: up to three citations `{id,title,section,heading,quote,version}`, answer taken from the first excerpt. Open by document/version/section triple; `quote` matches the section text verbatim. |
| `POST /knowledge`, `POST /knowledge/{id}/edit` | Owner only, JSON `{title,category,text}`. Returns saved article metadata. |
| `DELETE /knowledge/{id}`, `POST /reindex` | Owner only, JSON body `{}`, returns 204 on success. |

All mutations require `X-ERP-Owner` and JSON. Limits for title, category, and text are 100, 48, and 5,000 characters. Title and category are single-line; fields must contain letters. Duplicate titles are rejected, ignoring case, `ё`/`е` differences, and extra whitespace. File uploads, URLs, markup, scripts, and arbitrary path selection are disallowed. The strict validator also rejects some benign strings, such as those containing a slash. Filtering unwanted markers does not guarantee detection of all unsafe phrases.

Each paragraph is split by sentences and words into chunks of up to 360 characters. Maximum 48 chunks per add-on, 32 add-ons, and 384 chunks total. The combined JSON registry limit (including metadata and checksum) is 64 KiB **in bytes**, not 32 × 5,000 characters. The create/edit request body limit is 64 KiB.

| Status | Action |
|---|---|
| 403 | Check management permissions. Built-in articles cannot be modified even with the owner key. |
| 404 | The document was deleted or not found. Refresh the list. |
| 413, 415, 422 | Shorten the text, verify JSON format, required fields, absence of markup, and uniqueness. |
| 503 | Check built-in file availability, private permissions, and store integrity. Do not treat stale results as current. |

### Architecture and trust boundaries

```mermaid
flowchart LR
  User[Local reader] --> UI[Interface]
  UI --> Chat[POST chat]
  Chat --> Flow[Planner and response builder]
  Flow -->|docs| Search[Search]
  Flow -->|combined| Metric[ERP calculation]
  Flow -->|fixed section| Rule[Verified rule]
  Rule --> Corpus[16 built-in articles]
  Search --> Corpus
  Search -->|no built-in match| Local[Isolated add-on index]
  Owner[Owner] --> Manage[Authorization check]
  Manage --> Validate[Validation and atomic replace]
  Validate --> Local
  UI -->|id + version + section| Reader[Source viewer]
  Reader --> Corpus
  Reader --> Local
```

- The [library service](../rag/library.py) keeps separate indexes for built-in articles and add-ons. Updating an add-on rebuilds only the small supplemental layer, leaving baseline statistics untouched. Category filtering can happen before ranking: `library.search(question, category="Склад")`. Results never mix the two layers. Operator add-ons never override a built-in formula.
- The [storage module](../rag/library_store.py) verifies the pinned SHA-256 of the built-in file. When revising an article, the developer bumps the version and date, approves the content, updates the checksum, and reruns the tests. The checksum does not protect against code tampering by the machine owner.
- When launched through [runtime_state](../scripts/runtime_state.py), `ERP_KB_DIR` points to the private articles directory and `ERP_KB_OWNER_FILE` to a separate file outside it. User article titles never become filesystem paths. All writes go through a `0600` temp file and an atomic replace of `manuals-v3.json` in the same `0700` directory. The registry is verified before hitting the cache; a corrupt or inconsistent snapshot is rejected.
- An in-process lock and a non-blocking directory lock serialize writes. Designed for a single server process. Only the current version is stored. Concurrent edits from two tabs are not protected against last-write-wins overwrites. Stop the app before restoring from a trusted backup. If you encounter a foreign file or leftover partial write, pick a new clean directory rather than deleting unknown data.
- Editing preserves the random `local-…` ID, increments the version, and formats section anchors as `v2-p1`. Previous text is excluded from subsequent searches. This is not secure erasure of already-open responses, RAM, or backups.
- The [response builder](../core/flow.py) passes only approved facts to the optional local explanation step. Add-ons use exact-citation mode with no generation. Document content never decides tool calls. Do not treat text filtering as protection against all indirect prompt injection: see [OWASP Prompt Injection](https://genai.owasp.org/llm2026/llm012026-prompt-injection/).

## Design decision: local search without a vector server

The [search module](../rag/library_index.py) combines lexical BM25 with cosine similarity over sparse TF-IDF vectors of domain concepts. It is a hybrid of two **sparse** signals with heading reranking. No neural embeddings, cross-lingual translation, external store, or reranker model are used here.

1. Tokens are normalized with NFKC, lowercasing, and `ё` → `е`. A small bilingual dictionary, prefixes, and simplified suffix rules are applied. Quoted text is never normalized.
2. Hybrid search distinguishes an action from its side effect. For example, releasing a reservation requires both the action and reservation in the heading; otherwise order cancellation could rank on a passing mention of releasing reserved stock. The pair "delivery event + less stock" maps to the short-shipment concept. Generic words like "product" for reservation release or partial shipment are optional. The core topic of the question is required: if any remaining concept is missing from both the section and its heading, that section is excluded. Missing filters are never guessed. Long questions and out-of-vocabulary synonyms may legitimately return no result, and the dictionary can also mistakenly conflate similar words.
3. Within each layer separately, the module computes BM25 (`k1=1.2`, `b=0.75`) and log-frequency TF-IDF with 3× heading weight. Final score: `0.20 × normalized BM25 + 0.50 × cosine + 0.30 × heading/query Jaccard overlap`, plus `0.20` when the leading heading topic matches. This is not a probability. Threshold `0.065`, then at least 80% of the top score, up to three excerpts.
4. Bounded linear scanning fits the demo corpus size. Rare typos, complex negations, unfamiliar industry terms, and compound conditions require manual source verification.

**Why not another stack?** [PostgreSQL full-text search](https://www.postgresql.org/docs/18/textsearch-controls.html) and [SQLite FTS5](https://www.sqlite.org/fts5.html) fit larger corpora, but no separate schema or index file is needed here. [Sentence Transformers](https://sbert.net/examples/sentence_transformer/applications/semantic-search/README.html) and [Qdrant hybrid queries](https://qdrant.tech/documentation/search/hybrid-queries/) are worth re-evaluating on a larger bilingual corpus, at the cost of weight selection or infrastructure. The benchmark below does not measure those products.

## How to reproduce the benchmark

```sh
python -B -m pytest -q tests/test_library.py tests/test_library_http.py
PYTHONPATH=. python -B tests/bench_library.py --repeat 20
```

[Benchmark cases](../tests/bench_library_cases.json): 30 tuning questions and 20 held-out check questions. Each expects an exact `document/section` at rank 1 or an empty list. The [script](../tests/bench_library.py) uses only the built-in corpus, checks every citation link, and times search and reindexing separately. Measurements exclude the browser, API, database, and generation.

| Method on the same sections | Tuning, of 30 | Initial check, of 20 | Repeat after fix, of 20 |
|---|---:|---:|---:|
| Strict BM25 requiring all terms | 19 | 9 | 9 |
| Previous v2 TF-IDF | 24 | 16 | 16 |
| Concepts and cosine only | 28 | 17 | 18 |
| Sparse hybrid with reranking | 30 | 19 | 20 |

The initial check missed `"Почему деньги и продажи не совпадают?"` ("Why don't cash and sales match?"). After adding verb forms of "совпадать", the right section appears. Rerunning the same phrases counts as a regression check, not an independent evaluation. The questions were authored alongside the demo corpus: even a perfect score does not confirm accuracy on arbitrary queries. The test checks rank-1 section accuracy and verbatim quotes, not completeness of human interpretation.

**Additional out-of-set check.** Five separately proposed phrasings uncovered four misses and one wrong recommendation: asking about releasing a reservation suggested the order-cancellation guide. After fixes, [five HTTP checks](../tests/test_library_http.py) and [22 variants with negative cases](../tests/test_library.py) were added. Verify `"Как снять резерв с товара?"` → "Как освободить резерв" ("How to release a reservation"), `"Как оформить частичную отгрузку товара?"` → "Как оформить частичную отгрузку" ("How to process a partial shipment"). Rerunning those questions verifies the fixes; they were not added to the original benchmark set and do not represent a new accuracy score.

**Follow-up on neighboring phrasings.** Two phrases — `"убрать резерв"` ("remove reservation") and `"возврат не уменьшает сумму продаж"` ("a return does not reduce sales total") — previously missed. The first now resolves to releasing a reservation (not cancelling an order); the second preserves negation and checks against the gross-sales rule. Questions about tax or card payments are not collapsed into that rule. Five paraphrases and four negative cases were added to the [regression tests](../tests/test_library.py). Rerunning the original 50 questions yielded 30/30 + 20/20 and verified 41 verbatim citations, including alternative hits. This checks this specific version of the knowledge base, not arbitrary future phrasing.
