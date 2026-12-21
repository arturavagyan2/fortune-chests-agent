# Measured real OpenAI verification — 21 December 2026

All four scenarios passed using the direct OpenAI Responses backend and configured `gpt-6.2-sol`. No offline fallback, injected model client, source substitution or game spins were used.

| Scenario | Result | API requests | Input | Output | Cache writes (30m) | Active seconds | Estimated USD |
|---|---|---:|---:|---:|---:|---:|---:|
| synthetic-200 | passed | 11 | 24668 | 194 | 18727 | 21.249 | 0.0606395 |
| observed-incomplete | passed | 10 | 20818 | 193 | 15208 | 15.574 | 0.05117 |
| insufficient-20000 | passed | 10 | 17698 | 189 | 12088 | 14.934 | 0.04333 |
| interrupted-recovery | passed | 11 | 24624 | 194 | 18695 | 19.308 | 0.0605355 |



Total: 42 API requests; 87808 input tokens (including 64718 cache-write tokens); 770 output tokens; zero cache reads and reasoning tokens. Summed active time 71.066 seconds; estimated API cost $0.2156750. Cache writes are a subset of input, not additional tokens. Zero API errors.

## Verified behavior

The complete synthetic fixture retained 200 unique synthetic records and reached the 200-round checkpoint. The fixture has 100% empirical RTP and zero net return; these are test data results, not game observations. The registered benchmark remained 98.08%.

The observed fixture retained only captured rounds 1, 4 and 5, with two missing records within known bounds (60% coverage). The five-round request explicitly allowed subset analysis: EUR 0.15 wager, EUR 0 payout, and EUR 0.15 loss for those three observations. This is insufficient evidence to characterize the game. The 20,000-round request remained incomplete; full-sample statistics were blocked. No records were invented.

The recovery scenario deliberately interrupted after committing the dataset and before recording the action receipt. A fresh real controller resumed the saved graph; the ledger remained at 200 unique synthetic records. This demonstrates the tested interruption boundary, not every possible crash point.

Two real tool calls failed host validation because analysis was requested before diagnosis (synthetic-200 and interrupted-recovery). Both were rejected with `Diagnose evidence before analysis`; the LLM then called diagnosis and retried successfully within the request budget. There were no API errors.

## Actual tool invocation sequences

- **synthetic-200:** configure_experiment → discover_sources → load_dataset → inspect_progress → validate_data → calculate_statistics [rejected] → diagnose_data → calculate_statistics → compare_checkpoints → interpret_results → generate_report

- **observed-incomplete:** configure_experiment → discover_sources → load_dataset → inspect_progress → validate_data → diagnose_data → calculate_statistics → compare_checkpoints → interpret_results → generate_report

- **insufficient-20000:** configure_experiment → discover_sources → load_dataset → inspect_progress → validate_data → diagnose_data → calculate_statistics → compare_checkpoints → interpret_results → generate_report

- **interrupted-recovery:** configure_experiment → discover_sources → load_dataset → inspect_progress → validate_data → calculate_statistics [rejected] → diagnose_data → calculate_statistics → compare_checkpoints → interpret_results → generate_report

## Commands

Run from `outputs/fortune_chests_agent` in this workspace. Choose a fresh run prefix for another billed run:

```bash
/home/artur/Documents/Codex/2026-12-19/stage-1-research-and-technical-feasibility-2/work/adapter-venv/bin/python -m fortune_chests.orchestration.verify \
  --env-file work/openai.env \
  --pricing-file evidence/openai-gpt-6.2-sol-pricing-2026-12-21.json \
  --output-dir example_results/real_llm_verification \
  --private-dir work/real-llm-verification \
  --run-prefix verify-20261221

FC_BROWSER_TESTS=1 /home/artur/Documents/Codex/2026-12-19/stage-1-research-and-technical-feasibility-2/work/adapter-venv/bin/python -m unittest discover -s tests -v
```

## Limits and evidence

105 automated tests passed in 7.518 seconds, zero skips, including the four headed Chromium local-fixture tests. All 100 previously passing tests remain unchanged; five cache-write accounting tests were added.

Each scenario has a sanitized `*-trace.md`, structured `*-trace.jsonl`, `*-performance.json`, report and independently checked verification JSON alongside this document. Aggregate counters and exact tool sequences are in `aggregate-performance.json`. Persistent private ledgers and graph checkpoints remain under excluded `work/`.

Population confidence intervals remain withheld: the host did not affirm an IID sampling assumption, and observed evidence is incomplete. No large real dataset, live bonus settlement, bulk collection throughput, or new live pilot was verified in this stage. The tested model may behave differently on other requests; runtime validation and request budgets remain necessary.

Cost is a token-rate estimate, not an invoice: [official model pricing](https://developers.openai.com/api/docs/pricing) and [prompt-cache charging](https://developers.openai.com/api/docs/guides/prompt-caching). Rates and verification date are preserved in the pricing evidence file. Ordinary input, cache reads and cache writes are charged separately without double counting.
