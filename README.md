# Fortune Chests experiment agent · WIET Corp

An autonomous experiment orchestrator built with **LangGraph and structured OpenAI tool calling**, backed by deterministic Python statistics, a provenance-preserving SQLite ledger and a Streamlit dashboard. A separate explicit offline controller demonstrates the same workflow **without an API key**. The browser adapter observes authorized settled History; it does not initiate spins.

**Evidence status:** the 20,000-record demonstration is a labelled **synthetic experiment**, not 20,000 game spins. The actual demo pilot contains **one losing paid round**. Bulk real-game collection, winning/bonus settlement and sustained live throughput remain unverified. This submission demonstrates the engineering pipeline at scale; it does not establish the game's realized RTP.

![Experiment dashboard](example_results/presentation/dashboard-overview.jpg)

## Architecture

```mermaid
flowchart LR
  Request[Natural-language request] --> Graph[Typed LangGraph state / bounded recovery]
  Graph --> Controller[OpenAI structured calls OR explicit offline policy]
  Controller --> Tools[Validated deterministic tools]
  Tools --> Sources[Captured HTML / registered datasets / authorized History observer]
  Sources --> Ledger[SQLite: rounds / provenance / gaps / checkpoints]
  Ledger --> Math[Python statistics / conditional uncertainty]
  Math --> Report[Evidence-grounded report / sanitized trace]
  Report --> UI[Streamlit / downloads / reusable MP4 renderer]
  UI --> Request
```

The LLM selects tools and interprets aggregate evidence. It never performs the arithmetic, receives every spin, invents missing outcomes or predicts future random outcomes. Live observation requires separate scoped authorization; data labels and RTP configurations cannot silently mix.

## Run locally — no API key needed

Use **Python 3.14** for the verified deployment environment. The core supports Python 3.11+, but the complete pinned presentation stack was clean-installed and tested on 3.14.

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -m streamlit run streamlit_app.py --server.address 127.0.0.1
```

Open <http://127.0.0.1:8501>. Without a configured key, **Offline policy · no model calls** is selected explicitly. Existing charts, checkpoint reports, video and sanitized real-agent traces are available immediately. Select **200 records · synthetic agent fixture**, submit the request below, and inspect **Agent trace** for the new zero-API-call run. Select the 20,000-record source for the scale-study charts and replay.

> Analyze 200 Fortune Chests demo spins from the selected dataset and report evidence limitations.

For the full saved scale source:

> Analyze 20,000 Fortune Chests demo spins, evaluate returns per $100 wagered, compare statistical checkpoints, and generate an experimental report.

Offline orchestration is a deterministic policy, **not a live LLM**. Real LLM mode is separately selectable and is disabled without a key; it never silently falls back. A host may configure `OPENAI_API_KEY` and `OPENAI_MODEL` in its environment or private `work/openai.env`. Never commit that file. Do not add a paid key to an unauthenticated public demo. Actual prior real execution evidence is in [the demonstration guide](DEMO_GUIDE.md) and [sanitized traces](example_results/presentation/studio_82621ee8baf5-trace.md).

## Reproduce an offline experiment

Run from this repository root. Use fresh output directories; existing experiments are not overwritten.

```bash
.venv/bin/python -m fortune_chests.orchestration \
  'Analyze 200 Fortune Chests demo spins and compare statistical checkpoints.' \
  --mode offline --run-id submission-200 \
  --db work/submission-ledger.sqlite --checkpoints-db work/submission-state.sqlite \
  --output-dir work/submission-results --manifest evidence/synthetic-agent-200/replay.json

.venv/bin/python -m fortune_chests.scale_demo \
  --output-dir work/synthetic-scale-new --rounds 20000 --seed 20261221 --resamples 2000

.venv/bin/python -m fortune_chests --db work/scale-replay.sqlite \
  replay example_results/synthetic-scale-20261221/replay.json
.venv/bin/python -m fortune_chests --db work/scale-replay.sqlite validate synthetic_scale
```

The first command runs the actual LangGraph offline policy. The second regenerates the toy outcomes and statistics at 200, 500, 1,000, 2,000 and 20,000 records; timestamps and runtime naturally differ. The third re-ingests saved captures idempotently. Replacing the manifest with `evidence/replay.json` exposes actual missing records; the default report blocks complete-sample statistics.

## Results and mathematical interpretation

| Evidence | Records | Declared-scope completeness | Meaning |
|---|---:|---:|---|
| Actual virtual-money pilot | 1 | 100% of the one-round scope | €0.05 wager; €0 payout; the 200-round target is unfinished |
| Earlier observed capture | 3 of 5 | 60% | Rounds 2–3 missing; default statistics blocked |
| Synthetic scale experiment | 20,000 | 100% | Toy software demonstration; no game spins |

The synthetic scale study wagered **€1,000**, paid **€949.55**, and lost **€50.45**: empirical RTP **94.955%**, gross **94.955** and net **−5.045 per 100 wagered**. Its generator expectation is **95%**, separate from the **98.08% loaded-demo comparison reference**. The public **96.08%** listing is another configuration, retained separately in the evidence.

Money uses integer EUR cents. RTP is `100 × sum(payout) / sum(wager)`, not an unweighted average when stakes differ. Net return per 100 subtracts 100; “$100” is normalized wording, with **no EUR/USD conversion**. Hit rate counts payouts above zero; profitable-spin rate counts payouts above stake. Volatility means sample standard deviation of payout multiples, not the provider's classification. Drawdown starts from cumulative P/L zero and respects declared session/round order.

Intervals use a seeded paired-round bootstrap of the ratio of sums and Wilson rate intervals. They require complete evidence, enough nonconstant outcomes and an explicit IID assumption. They do not recover unseen rare tails or provide simultaneous checkpoint guarantees. Benchmark gaps are descriptive; the synthetic generator is not expected to converge to 98.08%.

![Checkpoint comparison](example_results/presentation/dashboard-checkpoints.jpg)

## Video and demonstration

The [90-second 1080p MP4](example_results/presentation/fortune_chests_synthetic_replay.mp4) is labelled **SYNTHETIC EXPERIMENT REPLAY throughout**. It is silent motion graphics, not recorded game spins or collection-speed evidence. It includes saved checkpoint statistics and measured prior real-agent execution metrics. Rendering is reusable with a subsequently authorized dataset; see [DEMO_GUIDE.md](DEMO_GUIDE.md).

## Verify and deploy

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
FC_BROWSER_TESTS=1 .venv/bin/python -m unittest discover -s tests -v
```

The four local Playwright tests additionally need Google Chrome and its sandbox-capable host environment. Without `FC_BROWSER_TESTS=1` they are explicitly skipped. Streamlit Community Cloud only needs `requirements.txt`; browser installation is unnecessary for offline review. Full verification receipts, independent metric reconciliation and dependency checks are under [submission evidence](example_results/submission/).

Follow [DEPLOYMENT.md](DEPLOYMENT.md) for Community Cloud and GitHub publication. Use repository-root `streamlit_app.py`, Python 3.14, no secrets, and the explicit offline mode. Cloud deployment and GitHub publication have been prepared but have not been performed.

## Project map and detailed documentation

- `fortune_chests/orchestration/`: typed state, tool schemas, real/offline controllers, durable graph, bounded recovery and execution accounting.
- `fortune_chests/{history,store,statistics,reporting,observer}.py`: ingestion, exact money, ledger, deterministic metrics and authorized observation.
- `fortune_chests/presentation/`, `streamlit_app.py`: dashboard views, background wrapper and reusable video renderer.
- `evidence/`, `example_results/`: sanitized captures, source/configuration evidence, synthetic datasets, reports, traces and timelapse.
- [Ingestion contract](INGESTION.md), [agent architecture](AGENT_ARCHITECTURE.md), [observation setup](OBSERVATION.md), [experimental limitations](EXPERIMENT_RESULTS.md), [submission checklist](SUBMISSION_CHECKLIST.md).
