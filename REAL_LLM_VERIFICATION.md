# Real LLM verification and performance accounting

The real verifier runs the existing LangGraph through the configured OpenAI Responses model. It never substitutes the offline controller or an injected client. The provider endpoint must be the official HTTPS OpenAI API. Runtime credentials, conversation checkpoints and replay ledgers stay under `work/`; sanitized reports, metrics and readable traces can be placed in `example_results/`.

## Configuration

The agent reads `OPENAI_API_KEY` and `OPENAI_MODEL` from its own process environment. Exports in a separate terminal do not propagate to an already running desktop application. Either launch the agent in that terminal or provide an explicit private environment file:

```text
OPENAI_API_KEY="YOUR_PRIVATE_VALUE"
OPENAI_MODEL="YOUR_CONFIGURED_MODEL"
```

Use `work/openai.env` with owner-only permissions. This directory and environment files are excluded from Git and ZIP construction. The file parser accepts only the supported OpenAI settings; it does not execute shell expressions or automatically discover files. `OPENAI_MAX_OUTPUT_TOKENS` is optional, defaults to 4096 and is bounded between 64 and 8192. Model choice remains environment-driven. Do not put credentials in source code or experiment requests.

## Four end-to-end scenarios

From the project directory, using the virtual environment with the installed extras:

```bash
/home/artur/Documents/Codex/2026-12-19/stage-1-research-and-technical-feasibility-2/work/adapter-venv/bin/python -m fortune_chests.orchestration.verify \
  --env-file work/openai.env \
  --pricing-file evidence/openai-gpt-6.2-sol-pricing-2026-12-21.json \
  --output-dir example_results/real_llm_verification \
  --private-dir work/real-llm-verification \
  --run-prefix verify-20261221
```

On the existing workstation the provisioned executable is
`../../work/adapter-venv/bin/python`. Choose a new prefix for a new verification;
existing private scenario directories are never overwritten. A verified pricing
file can be supplied with `--pricing-file PATH`.

| Scenario | Data | Expected result |
|---|---|---|
| `synthetic-200` | Existing explicitly synthetic 200-row fixture | Complete target, deterministic statistics and 200-round checkpoint |
| `observed-incomplete` | Actual captured rounds 1,4,5; goal five rounds | Incomplete evidence, explicit subset arithmetic, withheld population intervals |
| `insufficient-20000` | Same actual evidence; goal 20,000 | Incomplete goal, default full-sample statistics blocked, no invented rows |
| `interrupted-recovery` | Existing synthetic 200-row fixture | Deliberate interruption after ingestion but before the action receipt, then resume the saved graph without duplicate rounds |

The interruption is intentionally injected as a `KeyboardInterrupt` after the real dataset commit. This tests an actual graph recovery boundary. It does not mock LLM responses or generate new game observations. Both sides of the interruption use fresh instances of the real OpenAI controller with the same model and persistent state.

The verifier gives each scenario one registered source. It checks expected record count, evidence label, absence of source switching, a bounded API request count, expected terminal status and recovery deduplication. A scenario that does not satisfy these checks is reported as failed. Authentication, access, quota or model-availability blockers do not trigger offline fallback or a replacement model.

## Performance evidence

Each scenario writes:

- `RUN-performance.json`: every API attempt, requested/returned model, provider request/response IDs, completion status, latency, token usage and estimated cost.
- `RUN-trace.md`: human-readable decisions, tool arguments, aggregate tool outcomes, errors, recovery decisions and API attempt summaries.
- `RUN-trace.jsonl`: structured operational events.
- `RUN-report.json` / `.md`: the existing deterministic report with experiment context. JSON also includes performance metadata.
- `RUN-verification.json`: independently checked scenario outcome.

`verification-summary.json` and `VERIFICATION.md` summarize the scenario set. A startup/configuration failure is returned explicitly rather than creating fabricated scenario results.

API request accounting is persisted before network dispatch. Provider usage is saved before validating the returned tool call, so incomplete responses and malformed calls retain their reported cost/usage. API errors count as attempted requests; missing usage remains unknown, not zero. Injected clients are counted separately and never billed or labeled real verification. Successful real tool-call responses remain distinct from merely selecting LLM mode.

Active execution time sums measured process segments across interruption/resumption and excludes between-process waiting. API latency is tracked separately. A killed process can leave an unfinished segment or request; its unknown tail is not reconstructed. Durable request accounting can therefore identify billable responses even if a graph checkpoint was not committed afterward. Consult provider billing for the final invoice.

All scenarios have a controller budget of 18 decisions, the existing bounded failure/recovery controls, 30-second SDK request timeouts and no automatic SDK retries. Requests and output-token limits do not scale with the number of spins. Only fixed-size aggregate results and the five statistical checkpoints are supplied to the LLM. No per-spin requests, row records, cumulative trajectories or hidden model reasoning are written to public traces.

## Estimated API cost

Cost is calculated deterministically from provider usage:

`((input - cached_input - cache_writes) × input_rate + cached_input × cached_rate + writes_30m × write_30m_rate + writes_12h × write_12h_rate + output × output_rate) / 1,000,000`.

For the verified `gpt-6.2-sol` standard short-context configuration, the rates per million tokens are $2 ordinary input, $0.10 cache reads, $2.50 cache writes with 30-minute TTL, $5 cache writes with 12-hour TTL, and $10 output. Input/read/write counts are disjoint. The request omits TTL and uses the documented 30-minute default; provider TTL detail is preferred when present. Unknown required cache-write usage withholds the estimate. The public pricing evidence is `evidence/openai-gpt-6.2-sol-pricing-2026-12-21.json`.

The pricing JSON must specify `models` (explicit accepted requested/resolved IDs), `input_usd_per_million`, `cached_input_usd_per_million`, `output_usd_per_million`, `service_tier: "default"`, `verified_on`, and an official `source_url`. Optional `maximum_input_tokens` restricts the verified context band. The client requests default processing explicitly. A mismatched model/tier/context, missing cache usage, missing prices or unknown usage yields a null total cost with a reason. Reasoning tokens are included in provider output-token usage and are not charged a second time.

Rates must be checked against the configured model on [official OpenAI pricing](https://developers.openai.com/api/docs/pricing). No invented test price is used for a real run. Estimates exclude taxes, contractual adjustments and any charges not represented by the cited model-token rates.

## Secret-safe delivery

The Git exclusions cover environment files, private work directories and key/certificate files. `security.safe_package` uses a deliverable-directory allow-list, excludes environment/key/private-work files and rejects known credential bytes and API-key patterns before writing the archive. It also excludes nested ZIPs and generated caches. Public traces redact sensitive fields and known environment secrets; controller errors never emit raw SDK exception bodies. Real verification requests containing credential material are rejected before graph persistence or model invocation.

All earlier tests are preserved. The additional tests cover usage accounting, cached-token cost arithmetic, incomplete responses, API failures, persistence, safe environment loading, redaction and packaging rejection. The full test log for this stage is `example_results/real-llm-tests.txt`.
