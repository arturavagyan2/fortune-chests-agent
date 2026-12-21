# Experimental results and collection status — 21 December 2026

## Actual virtual-money pilot

The fresh, manually initiated pilot contains **1 validated History records** in a separate experiment/configuration, with 100% coverage of its declared settled scope and 0 missing records. The next requested checkpoint is 200 rounds; it is not reached. The historical three-row dataset remains separate and incomplete (rounds 1, 4, 5; two missing; 60% declared-scope coverage). No bulk collection was started.

The loaded Chrome rules were visually rechecked: 98.08% theoretical RTP, version 1.1, excluding the optional risk game. Evidence: `example_results/pilot-20261221/direct/loaded-rtp-9808.png`. The public listing’s 96.08% configuration is not included. No risk/gamble action was used.

| Metric | Fresh observed pilot |
|---|---:|
| Validated rounds | 1 |
| Total wagered (EUR) | 0.05 |
| Total payout (EUR) | 0 |
| Net P/L (EUR) | -0.05 |
| Empirical RTP / gross return per 100 wager units | 0% / 0 |
| Net return per 100 wager units | -100 |
| Sample standard deviation of payout multiple | None |
| Maximum drawdown (EUR) | 0.05 |
| Population confidence interval | Withheld |

The first manual losing round was reconciled across the user’s settlement report, History round 1 (EUR 0.05 bet, EUR 0.00 win), Statistics (one round, EUR 0.05 staked, EUR 0.00 won, EUR -0.05 net) and EUR 9,999.95 displayed balance. This verifies a losing paid round only. Actual winning/bonus representation and finality are still unverified. The sample does not estimate long-run RTP or the game’s volatility classification. A single record cannot estimate sample standard deviation.

The first live adapter extraction took **0.809065465 seconds**, including History reload and stable-table reads. It initially rejected an unrelated game’s History row. The raw capture was preserved. The adapter now audits/excludes exact other-game rows while continuing to reject unexpected sessions, counters, malformed selected-game rows and conflicting outcomes. An explicitly reviewed recovery reprocessed the original capture with its original timestamp; it did not reconstruct an outcome. The initial error, review, recovery and resolved historical issue remain auditable.

Actual settled-round duration, sustained end-to-end throughput and live ETA are currently withheld. Round 1 was not timed. Prompt-to-confirmation timers for subsequent manual rounds, if completed, include human delays and must not be labeled engine animation time. The displayed three-minute playtime includes idle/inspection time. One-poll adapter rates exclude the manual waiting interval and cannot justify a 20,000-spin estimate.

## Checkpoint practicality

| Target | Observed checkpoint reached? | Current live ETA | Gate |
|---|---|---|---|
| 200 | No | Unmeasured | Verify actual win/bonus finality, safe History capture cadence and Statistics reconciliation before collecting this checkpoint. |
| 500 | No | Unmeasured | Validate each preceding checkpoint with no gaps/conflicts and measure sustained inclusive throughput first. |
| 1,000 | No | Unmeasured | Validate each preceding checkpoint with no gaps/conflicts and measure sustained inclusive throughput first. |
| 2,000 | No | Unmeasured | Validate each preceding checkpoint with no gaps/conflicts and measure sustained inclusive throughput first. |
| 20,000 | No | Unmeasured | Validate each preceding checkpoint with no gaps/conflicts and measure sustained inclusive throughput first. |

All targets are supported by the ledger/checkpoint/statistical software. Feasibility of obtaining complete live datasets remains conditional. The History view is shallow, so scraping only at the end is unsafe. The observer has no spin/autoplay/bonus-control methods; environment authorization alone does not supply a reliable settlement signal or bulk controller. No restriction, rate limit or safeguard was bypassed.

## Reproducible synthetic software experiment

An explicitly synthetic, seeded independent-draw toy distribution exercised all five checkpoints. Payout multiples 0, 1, 2, 5 and 20 have weights 70, 10, 10, 9 and 1. Its expected RTP is **95%**, not the game’s 98.08% reference; these invented test rules are not provider mechanics. All generated rows and reports are labeled synthetic and kept in `SYNTHETIC_TOY_SCALE_V1`, separate from observed experiments.

| Synthetic rounds | Coverage | Empirical RTP / gross per $100 | Net per $100 | 95% conditional RTP interval | Sample SD (payout multiple) | Cumulative P/L (EUR) |
|---:|---:|---:|---:|---|---:|---:|
| 200 | 100% | 95.5 | -4.5 | 64.5000%–130.5000% | 2.406644 | -0.45 |
| 500 | 100% | 99.6 | -0.4 | 79.0000%–121.8050% | 2.434716 | -0.1 |
| 1,000 | 100% | 104.1 | 4.1 | 88.3975%–121.6000% | 2.677403 | 2.05 |
| 2,000 | 100% | 101.15 | 1.15 | 90.9488%–112.9000% | 2.609362 | 1.15 |
| 20,000 | 100% | 94.955 | -5.045 | 91.6445%–98.4303% | 2.452999 | -50.45 |

The measured run took **34.711039 seconds**, including analysis and exports. Ingestion alone took 1.481070 seconds. Duplicate snapshot replays did not increase unique counts; all five scopes had zero missing records. These measurements concern offline processing, not browser/game throughput. The final synthetic maximum drawdown was EUR 55.45.

The 2,000-resample paired bootstrap intervals and Wilson rate intervals apply only under the explicit toy independent-draw assumption. Checkpoint intervals are not simultaneous/anytime-valid. No interval here is evidence of Fortune Chests returns. The empirical gap from 98.08% is descriptive; convergence to 98.08% is not expected from a toy generator with 95% expectation.

Gross and net return per $100 mean proportional returns for 100 wager units. EUR demo credits were not converted to USD. Exact money is retained as integer cents; LLM arithmetic was not used.

## Stored evidence and reproduction

- `example_results/pilot-20261221/live/`: sanitized actual observations, replay manifest, SQLite copy, CSV/JSON exports, cumulative P/L, coverage report, original capture UTC timestamps/SHA-256 references and operational log. Full identities, signed URLs, original live ledger and raw screenshots remain in excluded private `work/pilot-20261221-direct/`.

- `example_results/pilot-20261221/local-replay.json`: headed Chrome replay of prior captured History. It correctly pauses for old missing rounds 2 and 3. It is not a new live observation.

- `example_results/synthetic-scale-20261221/`: all 20,000 explicitly synthetic records, replayable batches, SQLite ledger, operations timestamps, exports and complete checkpoint reports including cumulative P/L paths.

- `evidence/provider-datasets/README.md`: intake requirements for an authorized provider export using existing parsers/replay/agent tools. No provider dataset has been supplied. Final paid-round/bonus semantics and true configuration must be attested before statistical interpretation.

From the project directory, use the installed project Python (on this workstation `/home/artur/Documents/Codex/2026-12-19/stage-1-research-and-technical-feasibility-2/work/adapter-venv/bin/python`):

```bash
python -m fortune_chests --db work/replay-pilot.sqlite replay example_results/pilot-20261221/live/replay.json
python -m fortune_chests --db work/replay-pilot.sqlite validate pilot_20261221_observed
python -m fortune_chests --db work/replay-pilot.sqlite report pilot_20261221_observed --output work/pilot-report.json
python -m fortune_chests.scale_demo --output-dir work/synthetic-scale-new --rounds 20000 --seed 20261221 --resamples 2000
python -m fortune_chests --db work/replay-scale.sqlite replay example_results/synthetic-scale-20261221/replay.json
FC_BROWSER_TESTS=1 python -m unittest discover -s tests -v
```

The live pilot used the private workspace helper `work/pilot_host_20261221.py` from the workspace root, a directly owned headed Chrome context, and existing `PlaywrightHistorySource` / `ObserverRunner` / `Store` components. Its only commands inspect, capture or observe; all paid spins are manual. Portable live attachment instructions remain in `OBSERVATION.md`. Check the selected browser/page identity before attaching; never substitute unrelated browser sessions.

## Verification and remaining blockers

**113 tests passed in 19.115 seconds, zero skips**, including headed Chromium fixture tests. All original 105 tests remain byte-for-byte unchanged. Four new synthetic scale tests and four mixed-game History regression tests were added. Full log: `example_results/pilot-20261221-tests.txt`.

Remaining live blockers are observed winning and bonus finality, sufficiently many human-attested timed rounds, sustained throughput, retention under collection load, and recovery across a real provider session interruption. No 200/500/1,000/2,000/20,000-round live checkpoint is claimed complete. No dashboard, video, bulk live spins or new real LLM API calls were initiated in this stage.
