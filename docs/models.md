# Local model: setup and verification

**The model selects an explanation; it never calculates a metric.** SQL, ERP access, links, filters, conversation history, charts, and calculations remain in the application. Use only synthetic data for the demo. Quick and Portable do not require a model.

## Full Local on Apple Silicon

Tested setup: macOS, Apple M5, 16 GiB, CPython 3.13, [llama.cpp 0.9.0, b12110](https://github.com/ggml-org/llama.cpp/releases/tag/b12110), Gemma 4 E2B IT Q4_0. Running requires the verified Homebrew binary at the exact path below. The current Homebrew formula may install a **different** version. On a mismatch, do not symlink another build in its place; leave the LLM disabled until compatibility is verified.

1. Install dependencies from [README.en.md](../README.en.md), activate the environment, and prepare the isolated Odoo instance from this repository. Run the commands below from the repository root.
2. Check the local binary and point to the real path of an already downloaded, trusted text-only GGUF. Both the weight file and registry must live **outside the repository**. The weight path below is illustrative.

```sh
/opt/homebrew/Cellar/llama.cpp/0.9.0/bin/llama-server --version
# 0.9.0 (build 12110, commit cd959bae9)

python -B -m scripts.model_registry \
  --config "$HOME/erp-models.json" \
  --model "gemma-4-e2b=$HOME/models/gemma-4-E2B-it-Q4_0.gguf" \
  --auto gemma-4-e2b --light gemma-4-e2b

python -B scripts/full.py --model-config "$HOME/erp-models.json"
```

3. Open the URL printed in the terminal. In AI controls, wait for status `ready`. Ask **"Почему сумма заказов отличается от объёма продаж?"** ("Why does order total differ from sales volume?"). Compare the base answer, report row, knowledge-base rule, and separate model explanation. Turn the model off and repeat the question: numbers and sources remain identical, with no generation.
4. **Ctrl+C** stops both the application and the model process it spawned. To run Full without an LLM, invoke `python -B scripts/full.py` without the registry flag. An existing Open WebUI or Osaurus server is neither required nor used.

The [registry helper](../scripts/model_registry.py) creates a new JSON file with mode `0600` and refuses to overwrite an existing file. To change the list, create a new file and restart the application with it. Repeat `--model "id=/absolute/path/file.gguf"` for each allowed file. Up to 16 IDs: lowercase ASCII letters and digits, plus `.`, `-`, `_` after the first character; max 48 characters. Set `--auto` and `--light` to two registered IDs or the same one. Schema: `provider` = `llama.cpp`, `models` = map of ID → absolute path, `auto` and `light` = IDs. Server URLs, launch commands, and secrets cannot be passed through JSON.

Do not attach untrusted or unverified weights: GGUF header checks do not prove provenance or file integrity. Current single-file limit is 8 GiB. `mmproj` projectors, directories, symlinks, and files inside the checkout are rejected. If any entry is invalid, the entire registry is disabled. The code intentionally never scans disk or downloads models.

## Profiles and statuses

| Profile | Behavior | Response budget | Idle unload |
|---|---|---:|---:|
| `auto` | Uses the primary model from the registry; up to two facts | 56 tokens, 14 s | 15 min |
| `light` | Uses the `light` model; one fact only | 32 tokens, 6 s | 3 min |
| `manual` | One operator-selected allowed ID | 56 tokens, 14 s | 15 min |
| `off` | Unloads the process; regular report remains | No generation | Immediate |

`auto` does not cycle across providers or switch models per question. On the tested Mac, E2B passed all eight explanation-selection tasks and served both roles without reloading weights. `light` shortens the response and time budget even with the same ID.

[HTTP contract](openapi-full.json): `GET /api/v3/status` → `ai`, `POST /api/v3/model` accepts e.g. `{"profile":"manual","model":"gemma-4-e2b"}` or `{"profile":"off"}`. The `models` field lists only names from a valid local registry, not a guarantee that all weights fit in memory simultaneously. During loading, `active` shows the selected target. `latency_ms` is the duration of the last completed model output stream excluding ERP time; it is absent before the first response.

| Status | Action |
|---|---|
| `off` | Generation is disabled. If the list is empty, check launch flags and the registry. |
| `loading` | Wait for startup (35 s limit). Reports do not block on model startup. |
| `ready` | The process is alive and passed the check of its random alias on the local server. |
| `busy` | The single slot is occupied. A second request returns the regular report without queueing on the LLM. |
| `offline` | Check binary version, config, free port, and memory, then re-select a profile. Idle unload also transitions here. |

Do not kill an unfamiliar process occupying the port. First stop any other Full Local session or benchmark run of your own with Ctrl+C. There is no automatic retry after a failure.

## Trust boundary

```mermaid
sequenceDiagram
    participant App as ReadPipeline
    participant Gate as Model Gateway
    participant Local as llama-server
    App->>Gate: Question, answer, complete verified facts
    Gate->>Gate: Registry, readiness, limits, single slot
    Gate->>Local: JSON Schema + letter-labeled text
    Local-->>Gate: SSE until stop and DONE
    Gate->>Gate: Verify stream, JSON, labels, and no duplicates
    alt Selection valid
        Gate-->>App: Assemble text from original facts
    else Cancel, error, or unverified field
        Gate-->>App: None, no partial output
    end
```

- The [application flow](../core/flow.py) passes at most 10 sentences of up to 500 characters (2,200 total) and a question of up to 500 characters. The first sentence is the already-displayed answer. [Report details](../core/evidence.py) are computed before calling the model: for example, the largest order's share of the total, chart peak, largest-discrepancy row, or free stock after reservation. This explains the metric instead of repeating the KPI card. Table rows, connection keys, history, and user documents are never passed as separate fields. Generation is disabled for manually added articles. If there is no extra fact, no second sentence is invented.
- If there is nothing to cite, the answer omits the explanation. If there is exactly one extra fact, the app displays it labeled "No generation" (`Без генерации`) without invoking the model. Model selection is only used when choosing among two or more valid options.
- The [gateway](../core/gateway.py) expects a selection like `{"focus":"B","also":"A"}`, or `{"focus":"B"}` in `light`. A dash `-` means no second fact. Each ID is replaced with the **entire original sentence**. External text, invented numbers, new links, causal claims, or tool calls from the model are disallowed. The pick may not always be the most useful one, so the original answer and sources remain visible on screen.
- The [adapter](../core/gateway_provider.py) spawns only its own server on `127.0.0.1:18088`, passing a one-time key over stdin. One Python process, one weight instance, one in-flight request. No environment proxies, redirects, downloads, engine UI, tools, prompt logging, or cloud fallback. Provider names are registered in code; any new adapter must implement `Provider`, pass privacy review, and pass tests. Only `llama.cpp` is implemented. This is application-level defense, not an OS sandbox for an untrusted binary.
- Context size is 3,072 tokens with `mmap` and lazy loading. Files over 4 GiB run on CPU without repacking. Startup is refused under elevated memory pressure. Critical pressure, system swap growth over 256 MiB since startup, or a sustained macOS warning terminates the process. Monitoring is discrete: spikes between checks can exceed the threshold. Measurement failures disable generation.
- The stream is read inside the adapter: up to 96 KiB SSE and 16 KiB per line, verifying engine version, model ID, finish reason, and JSON structure. Cancellation aborts the socket. Nothing is streamed to chat before validation completes. See [pinned server documentation](https://github.com/ggml-org/llama.cpp/blob/cd959bae99ff4bed22bef2604f45241c09bbb8c8/tools/server/README.md) and [JSON Schema constraints](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md).

## How to reproduce the comparison

First run the [end-to-end check](../scripts/model_workspace.py) against a running Full Local instance in `auto` or `light` profile with a ready model. In the activated environment, run `python -B -m scripts.model_workspace --port 8098`, adjusting the port if needed. It sends ten questions across six dedicated sessions, compares numbers, links, and explanation text against complete report sentences, and closes only those sessions.

Stop Full Local before running the standalone benchmark: both bind the same port. For `--with-odoo`, keep this project's demo Odoo stand running separately. Run all commands from the repository root. The two env vars below are only for standalone diagnostic scripts; `full.py` sets them automatically.

```sh
python -B -m pytest -q tests/test_gateway*.py
export ERP_AI_ENABLED=1 ERP_AI_CONFIG="$HOME/erp-models.json"
python -B -m scripts.model_benchmark --models gemma-4-e2b
python -B -m scripts.model_benchmark --models gemma-4-e2b --with-odoo
python -B -m scripts.model_benchmark --light --repeat 2 --with-odoo
python -B -m scripts.model_stress
```

The [benchmark](../scripts/model_benchmark.py) runs 12 Russian and 12 English cases at temperature 0. Without `--models`, weights load sequentially in registry order. For a subset, pass e.g. `--cases P05 S01 E01 E04`. For heavy models, `--abort-slow 3` stops the run after three consecutive requests fail to finish within the normal budget. The memory guard runs independently. `--output` takes a new JSONL path outside the repository. This tests the model, not the full business logic: P01–P14 check tool, period, customer, and plan **simultaneously**. S01–S02 check choosing SQL out of four options without execution. E01–E08 evaluate primary-fact accuracy and add-on validity. Only the last task type shipped into the application.

### Results on one Mac (not an SLA)

| Model | Strict / 24 | RU / EN of 12 | Plan / 14 | SQL / 2 | Explanation / 8 | Startup, s | First token p50, ms | Response p50 / p95, ms | Peak RSS, MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Gemma 4 E4B Q4_0, CPU | 18 | 7 / 11 | 9 | 1 | 8 | 1.09 | 2,590 | 5,010 / 7,161 | 3,344 |
| Gemma 4 E2B Q4_0 | 17 | 8 / 9 | 8 | 1 | 8 | 1.09 | 135 | 708 / 811 | 1,680 |
| Ministral 3B Q4_K_M | 14 | 5 / 9 | 6 | 1 | 7 | 1.20 | 274 | 894 / 1,094 | 2,466 |

Startup is measured from launch request to confirmed model ID, without clearing the file cache. Percentiles use nearest-rank excluding load time. RSS is sampled process peak, not total unified memory or GPU usage. Timings across execution profiles compare practical configurations on this machine, not architecture quality on identical hardware.

Under concurrent Odoo and PostgreSQL checks, E2B repeated 17/24 with all 24 responses valid against the schema. Across the eight explanation tasks specifically, p50 / p95 were **456 / 508 ms**. The `light` profile passed the same eight tasks twice: 16/16 at **326 / 436 ms**. All 23/23 concurrent ERP checks (readiness and verified snapshot reads) succeeded with no swap growth observed. Model prompts in this test were pre-authored rather than derived from the polled snapshot. The [stress test](../scripts/model_stress.py) covers port conflict, authentication, concurrency, cancellation, timeout, abrupt termination, restart, and profile switching.

**Choose Gemma 4 E2B Q4_0 for the demo.** In the final rerun on the pinned build, the model again passed 24/24 schema checks and 8/8 explanation checks. Under different background load, explanation p95 rose to 1.42 s (initial run: ~0.51 s). Auto, Light, and explicit Manual on E2B each passed 12/12 Full business scenarios and 10/10 valid-phrase checks. On the return query with no separate verified add-on, the exact citation was shown without generation.

Manual switching to Ministral 3B loaded the other weight file, but under this load the memory guard unloaded it. E4B on CPU completed 24/24 requests, with a p95 of 7.16 s across the mixed set. In an aborted pilot, Qwen 7B returned zero completed streams across the first eight analytical plans. Gemma 12B loaded in 18.7 s; the first two requests spent 14 s each, and the memory guard fired on the third. These are single-machine measurements, not accuracy claims for those models in other setups; alternative weights are not recommended for regular Full Local use.

The [profile check](../scripts/model_full_profiles.py) launches its own Full instance in `--attach` mode; it requires an already running demo Odoo stand, free app and model ports, and a new external output file. Do not run it alongside another Full instance.

```sh
python -B -m scripts.model_full_profiles \
  --config "$HOME/erp-models.json" \
  --manual gemma-4-e2b --output "$HOME/erp-profile-check.jsonl"
```

The output artifact records scenario types, pass/fail outcomes, and latencies — not query contents, reports, or keys.

### Provenance

Weights and binaries are not bundled in the repository. [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/LICENSE) is MIT-licensed. Upstream model cards: [Gemma 4 E2B](https://huggingface.co/google/gemma-4-E2B-it), [E4B](https://huggingface.co/google/gemma-4-E4B-it), [12B](https://huggingface.co/google/gemma-4-12B-it), [Ministral 3B](https://huggingface.co/mistralai/Ministral-3-3B-Instruct-2512-GGUF), and [Qwen2.5-Coder 7B](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct). Verify the license and checksum of any specific file separately with its distributor.

## Why the model stopped

When status is `offline`, the API `reason` field distinguishes memory-pressure protection, idle unload, startup failure, availability error, registry problems, or process exit. It never contains paths, logs, or keys. In **Auto** mode, only after a voluntary idle unload will the next eligible analytical query trigger a reload, waiting at most five seconds for readiness. If loading takes longer, the current report is returned without an explanation. After a memory, file, or startup error, there are no automatic retries: free resources, check settings, and click Apply (`Применить`). Manual and light profiles recover only when re-selected by the user.
