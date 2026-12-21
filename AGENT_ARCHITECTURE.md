# LangGraph experiment orchestration

The project now has a functional tool-calling experiment agent. In `llm` mode an OpenAI model selects structured actions, chooses a registered data source, responds to diagnostics, decides whether registered evidence can repair gaps, and selects supported interpretations. In `offline` mode a documented deterministic controller drives the same LangGraph, schemas and tools. Offline execution is reproducible orchestration testing, **not an LLM demonstration**. Tool decisions and deterministic statistics are reproducible; audit timestamps, elapsed times and generated run metadata naturally vary.

## Run locally

Python 3.11+ is supported by the project; the recorded environment uses Python 3.14.4. From this project directory:

```bash
python3 -m venv work/agent-venv
work/agent-venv/bin/python -m pip install -e '.[orchestration,observation]'
FC_BROWSER_TESTS=1 work/agent-venv/bin/python -m unittest discover -s tests -v
```

The existing observation tests require installed Google Chrome and a working display for headed testing, with the Chromium sandbox enabled. Without `FC_BROWSER_TESTS=1`, four browser tests are skipped. Without the orchestration extra, the original standard-library workflow remains usable and the new orchestration tests are explicitly skipped.

Analyze the **actual, incomplete** captured dataset, with no API key or network calls:

```bash
work/agent-venv/bin/python -m fortune_chests.orchestration \
  'Analyze 20,000 Fortune Chests demo spins, evaluate returns per $100 wagered, compare statistical checkpoints, and generate an experimental report.' \
  --mode offline --run-id observed \
  --db work/agent-ledger.sqlite --checkpoints-db work/agent-state.sqlite \
  --output-dir work/agent-results --manifest evidence/replay.json
```

Expected exit code: **2**, because the experiment target is incomplete. A comprehensive diagnostic report is still generated. The three actual records are rounds 1,4,5; missing rounds 2,3 remain missing. Default statistics are blocked. Add `--allow-incomplete` and a new `--run-id observed-partial` to analyze only the observed subset, with prominent scope warnings and no population intervals.

Run a complete **synthetic test** workflow and its first checkpoint:

```bash
work/agent-venv/bin/python -m fortune_chests.orchestration \
  'Analyze 200 Fortune Chests demo spins and compare statistical checkpoints.' \
  --mode offline --run-id synthetic-200 \
  --db work/synthetic-ledger.sqlite --checkpoints-db work/synthetic-state.sqlite \
  --output-dir work/agent-results --manifest evidence/synthetic-agent-200/replay.json
```

Expected exit code: **0**. These generated alternating payouts test orchestration only. They do not simulate the provider or establish game RTP. Source evidence labels persist through every report.

Resume an interrupted run using the same host configuration, database paths, source registrations, options and controller mode:

```bash
work/agent-venv/bin/python -m fortune_chests.orchestration \
  --mode offline --run-id observed --resume \
  --db work/agent-ledger.sqlite --checkpoints-db work/agent-state.sqlite \
  --output-dir work/agent-results --manifest evidence/replay.json
```

An already completed graph returns its persisted result without rerunning tools; an incomplete experiment can still have a completed graph/report. To analyze newly supplied evidence after a completed graph, start a new run ID. Reuse a run ID only with `--resume`.

## Real OpenAI execution

Set `OPENAI_API_KEY` and `OPENAI_MODEL` in your environment using your normal secret mechanism. The model must support the Responses API and strict function calling. No model or key is silently selected, and there is no automatic fallback to offline mode. Then run:

```bash
work/agent-venv/bin/python -m fortune_chests.orchestration \
  'Analyze 20,000 Fortune Chests demo spins, evaluate returns per $100 wagered, compare statistical checkpoints, and generate an experimental report.' \
  --mode llm --run-id real-llm \
  --db work/llm-ledger.sqlite --checkpoints-db work/llm-state.sqlite \
  --output-dir work/llm-results --manifest evidence/replay.json
```

The SDK uses a 30-second request timeout, no automatic SDK retries, sequential tool calls, `store=false` and the selected model. The graph handles bounded replanning. Responses tool-call items and matching `function_call_output` records are preserved across turns, including encrypted reasoning items when provided. Operational traces contain action decisions, not private model reasoning.

The initial verification environment had **no OPENAI_API_KEY**; that historical check did not attempt real model execution. Subsequent real executions are preserved in REAL_LLM_VERIFICATION.md and example_results/presentation/; the browser-launched presentation run made 11 verified real requests. `example_results/orchestration/real-llm-verification.json` records this explicitly. The injected-client protocol test verifies application behavior only; its backend is `injected_client_unverified`, with `real_llm_execution=false`. A completed real Responses tool-call response increments `real_llm_calls`; choosing `--mode llm` alone never establishes real execution.

## Architecture

```mermaid
flowchart TD
    R[Natural-language request] --> G[Guard and validate scope]
    G --> D[Controller: OpenAI or explicit offline policy]
    D --> T[Schema-validated tool dispatch]
    T --> E[Existing parser, ledger, observer and statistics]
    E --> S[Aggregate tool result]
    S --> D
    D --> X[Bounded recovery or stop]
    T --> F[Validated interpretation and deterministic report]
    X --> F
    P[(LangGraph SQLite checkpoints)] --- D
    A[(Durable action receipts and traces)] --- T
```

The compiled graph has `guard`, `decide`, `execute`, `recover` and `finalize` nodes with conditional edges. `AgentState` is a TypedDict with validated configuration, aggregate evidence, pending structured calls, conversation items, budgets, provenance revision and execution identity. `ExperimentConfig` fixes the requested target, checkpoint schedule, normalization unit and authoritative source benchmark.

The request interface currently requires Fortune Chests, demo scope and one explicit numeric target of 1–20,000 spins/rounds. The supplied assignment sentence is supported. The offline controller has a deliberately limited request grammar; ambiguous counts, malformed numeric grouping and unsupported real-money/prediction/bypass requests are rejected before any tool side effect. The LLM proposes configuration through a typed tool; Python verifies that its target matches the explicit request. Unstated mechanics and configuration details cannot be supplied by the model.

The host registers sources. The model can discover and select their IDs, but cannot supply arbitrary filenames, URLs, credentials, authorization flags, SQL or executable code. `--manifest` can be repeated; its IDs are `replay_1`, `replay_2`, etc. `--existing-experiment ID` registers an existing ledger experiment. With no explicit source, the actual Stage 1 manifest is registered as `stage1`. Manifest capture paths must remain inside their registered evidence directory. Inventory is an allow-list, not a search of the user's filesystem.

| Structured tool | Existing implementation or orchestration responsibility |
|---|---|
| `configure_experiment` | Validate requested target and fixed normalization/checkpoint contract |
| `discover_sources` | List registered source IDs and live eligibility |
| `load_dataset` | Existing replay manifest/parser/SQLite ingestion or existing experiment |
| `collect_live` | Existing authorized `live_observe` workflow; observation only |
| `inspect_progress` | Existing AgentTools / Store progress and checkpoints |
| `validate_data` | Existing AgentTools / Store integrity and completeness |
| `diagnose_data` | Summarize gaps, unknown bounds, errors, goal shortfall and possible evidence repairs |
| `recover_dataset` | Replay unused registered captures for the same experiment; no invented rows |
| `calculate_statistics` | Existing deterministic analysis tool, including completeness gates |
| `compare_checkpoints` | Derived contiguous-prefix ledgers analyzed by the same engine |
| `interpret_results` | Model-selected conclusion codes checked against computed evidence |
| `generate_report` | Existing structured reporting plus orchestration context and Markdown |

All schemas set `strict=true`, disallow extra properties and require every declared argument. The dispatcher independently validates arguments with JSON Schema; model compliance is not trusted. Interpretation is intentionally constrained to supported statements. The model selects relevant conclusions, but cannot introduce numerical assertions, fabricated prose statistics or future-outcome predictions. Mandatory limitations include incomplete evidence, an unfinished requested target, synthetic evidence and withheld intervals whenever applicable. This is a conservative interpretation vocabulary rather than unrestricted report prose.

## Statistical and information boundaries

The agent reuses `AgentTools`, `Store`, `replay_manifest`, `live_observe` and the existing engine. There is no second implementation of RTP, returns, confidence intervals or drawdown. Checkpoint comparisons build temporary derived ledgers from verified contiguous prefixes at 200,500,1000,2000,20000 and call the existing engine. Unreached checkpoints have `statistics=null`. Derived rows are never labeled new observations and do not alter the source ledger.

The model sees allow-listed aggregate counts, totals, rates, payout-multiple buckets, dispersion, drawdown, intervals and limitations. It never receives individual records, timestamps, session identifiers, exact payout-frequency tables or cumulative trajectories. Full deterministic report data, including the cumulative path, remains a local artifact. Source contents and signed URLs never enter tool feedback. An evidence revision detects changes during/after analysis and rejects stale conclusions.

The source's stored configuration benchmark is authoritative: the actual evidenced demo uses 98.08%; the separate 96.08% listing remains separate. A newly registered configuration is not relabeled automatically. Return per “$100” is interpreted as normalized return per 100 wager units. The verified captures are EUR credits; no EUR/USD conversion is invented.

`--allow-incomplete` permits explicit observed-subset arithmetic; the model cannot enable it. `--assume-iid` is a separate host opt-in; the original engine retains its minimum-sample, variability, completeness and inference restrictions. No confidence interval, convergence guarantee or precision claim is invented by the agent.

A complete declared dataset can be shorter than the requested collection goal. Top-level agent status distinguishes `target_complete`, `incomplete` and `failed`; the nested evidence report retains its original source-scope/target metadata. Every report exposes both scopes. Reports and the graph can complete successfully as artifacts while the experiment goal remains incomplete; exit code 2 communicates that distinction.

## Recovery, persistence and traces

The existing ledger remains the evidence authority. LangGraph `SqliteSaver` persists graph state separately. Operational receipts and execution traces use additional `agent_*` tables in the checkpoint database. Separate SQLite connections avoid collisions between LangGraph's background checkpoint writes and trace transactions. A POSIX file lock permits one active agent per checkpoint database. Coordinate ownership of the ledger as well; do not run external ledger writers during analysis.

A durable `(run_id, step)` action receipt is recorded before execution. Completed actions reuse stored outputs on replay. If a process stops after replay ingestion but before recording its result, resumption safely re-ingests through the existing deduplicating ledger. A started-but-unfinished live action is **never retried automatically**: it stops for review of the observer's own durable captures. This does not claim distributed exactly-once execution.

Default budgets are 32 controller decisions, two recoverable action/controller failures, two evidence-repair attempts and one live observation poll. Host options cap decisions at 64, repairs at three and polls at ten. A source cannot be reused in a loop. Access failures and uncertain live attempts terminate rather than trigger alternate endpoints. Repairs must occur before analysis; changed data requires a new analysis run. Unavailable evidence remains missing, and the agent cannot clear ledger issues automatically.

Each run writes `RUN-report.json`, `RUN-report.md` and `RUN-trace.jsonl`. Trace entries show controller mode, tool name, validated arguments, aggregate outcome, recovery decisions and terminal status. Traces are also durable in SQLite during interruption. Checkpoint state can include user requests and encrypted model response items; keep runtime databases local. Evidence provenance remains in the original ledger, and local reports include source hashes, formats, locators and ingestion times.

## Authorized live integration

First prepare the isolated test browser, declared experiment, verified configuration, session mapping, History tab and operator settlement file using [OBSERVATION.md](OBSERVATION.md). Then register that environment:

```bash
work/agent-venv/bin/python -m fortune_chests.orchestration \
  'Analyze 200 Fortune Chests demo spins and report data completeness.' \
  --mode llm --run-id authorized-pilot \
  --db work/pilot.sqlite --checkpoints-db work/live-agent-state.sqlite \
  --output-dir work/live-agent-results \
  --live-config work/live-config.json --operator-state work/operator.json \
  --permit-live --live-polls 1
```

Both the host `--permit-live` flag and the existing current, scoped, virtual-money authorization are required. The model cannot grant either. Existing adapter origin/path checks, provider-response stops, conservative pacing, session rules, bonus deferrals and gap detection remain in force. Offline mode cannot initiate live observation. The agent initiates a bounded observation workflow; it does not click spin, start autoplay or operate bonus controls. Manual spins and settlement attestations are still necessary in the current adapter. A 20,000-round instruction does not override those limits or authorize bulk collection.

This stage adds autonomous planning, source selection, recovery and analysis orchestration. It does not establish autonomous game control, actual live bonus semantics, provider retention guarantees, a completed live pilot or a measured 20,000-round collection speed. No dashboard or video generation is included.

## Implementation files and references

`orchestration/schema.py` defines typed state and tool contracts; `controllers.py` implements OpenAI and offline controllers; `runtime.py` adapts existing project functionality; `graph.py` implements the persisted agent loop; `__main__.py` provides the CLI. The original modules and 59-test files retain their behavior.

API implementation follows [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling). Graph construction follows [LangGraph StateGraph](https://reference.langchain.com/python/langgraph/graph/state/StateGraph); durable graph state follows [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence). Exact tested package versions are recorded in `requirements-tested.txt`; the original offline core retains no third-party runtime dependency.

## Real verification and accounting extension

See [REAL_LLM_VERIFICATION.md](REAL_LLM_VERIFICATION.md) for the four real-model scenarios, explicit private environment-file loading, request/token accounting, verified-rate cost estimation, interruption/resumption evidence and secret-scanned packaging. The CLI now accepts `--env-file` and `--pricing-file`. Real requests are capped at 4096 output tokens by default. The provider schema omits array uniqueness as a compatibility measure; the unchanged host schema still validates uniqueness. Historical no-key results above describe the earlier stage; current verification evidence is recorded separately.


## Presentation layer

`streamlit_app.py` is the project-root entry point; `fortune_chests/dashboard.py`
is the Streamlit view. `presentation/data.py` validates registered source labels,
uses the original replay/ledger/report pipeline, checks saved results against
fresh deterministic analysis, and builds temporary prefix views through that same
engine. It adds no new statistical formulas or game-control methods.

`presentation/jobs.py` runs the existing `ExperimentAgent` on a background thread
with persistent job-local ledger/checkpoint files and the same host authorization,
request and recovery limits. The view polls sanitized trace receipts. Real versus
offline execution is explicit, and credentials stay in the host environment.
Provider registration writes normalized inputs and provenance to private work
files and uses the original parser for validation. Live source configuration is
host-owned and disabled by default.

`presentation/video.py` renders data-driven motion graphics from deterministic
cumulative paths and saved checkpoint reports. It validates source/configuration
and monetary totals before attaching an execution trace. It can replay actual,
provider or synthetic datasets without inventing missing outcomes. Its timeline
is an animation schedule, never a collection timing claim.
