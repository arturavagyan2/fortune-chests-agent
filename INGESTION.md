# Ingestion, experiment scope and statistics

## Verified data contract

The History table has Game, Currency, Session, Time, Rounds, Bet, Win, Replay. `rowspan` merges the first three cells. Rows are expanded before interpretation; never filter every physical row for a repeated game name. Multiple sessions are supported. Unrelated games are excluded and counted. Unexpected currencies, truncated tables, invalid values, unresolved abbreviated sessions and conflicting duplicates produce explicit errors.

Round identity is `(experiment, session_id, round_number)`; game and configuration are fixed per experiment. No native global transaction UUID was exposed. Session aliases are allowed for sanitized offline data. A truncated display such as `ABC…` requires an explicit map to the verified full identity; it is never guessed. Native time strings are preserved without inventing a timezone or interpreting them as settlement timestamps.

Money is stored in integer EUR cents. Comma-decimal parsing is the verified default; choose `--decimal-separator .` explicitly for dot-decimal captures. Grouping must be valid. No float rounding is used for ingestion or ledger totals. Other currencies are deliberately rejected until their exponent and source formatting are verified. EUR return per 100 is normalized to the wager unit; the project performs no USD conversion.

`evidence/provenance.json` identifies actual sanitized source files and their SHA-256 digests. SQLite additionally stores each exact received capture, its format, parsing context, file locator, content hash and **ingestion** time. Each accepted round references its source row(s); repeated ingestion events remain audited. Ingestion time is not represented as the original capture or gameplay time. Do not put signed demo launch URLs in shared evidence.

## Start a new scope or ingest incrementally

```bash
python3 -m fortune_chests --db work/new.sqlite init pilot --configuration-id demo_loaded_9808_v1_1 --benchmark-percent 98.08 --evidence-kind observed
python3 -m fortune_chests --db work/new.sqlite session pilot SESSION_A --first-round 1 --expected-last-round 5 --bounds-evidence "Verified Stage 1 Statistics: five paid rounds"
python3 -m fortune_chests --db work/new.sqlite ingest pilot evidence/history-rounds-4-5.html --format html --evidence-kind observed
python3 -m fortune_chests --db work/new.sqlite ingest pilot evidence/observations.json --format json --evidence-kind observed
```

Declare new sessions explicitly. First-round bounds are immutable; expected ends can be extended, not silently reduced to hide gaps. Omit an expected end only when unknown: completeness then remains unknown and default statistics are blocked. Bounds must describe the intended analysis scope; a complete 200-round checkpoint is not a completed 20,000-round experiment. Declaring a future 20,000-round range allows checkpoints to advance as its contiguous prefix arrives.

JSON observation input is a list using the fields in `evidence/observations.json`; `session_id` is also accepted in place of `session_alias`. Export JSON is a report envelope with metadata and records, not this observation input format. Every input file must be explicitly labeled observed or synthetic, and those labels cannot mix inside an experiment. This labeling is an audit control, not an automated truth detector.

Identical records are deduplicated. A conflicting duplicate is quarantined as an issue, and its original record remains unchanged. Parser/storage validation accepts good rows from a partially invalid capture but marks unresolved extraction errors. Correcting a capture does not erase the earlier issue. After investigation, an operator may acknowledge an issue using `resolve-issue EXPERIMENT ISSUE_ID --note "Evidence-backed resolution"`; this keeps its history and never fills a gap or overwrites a spin.

## Tracking and completeness

Progress includes unique validated records, declared expected count, missing ranges (including leading/trailing gaps), unresolved/historical errors, coverage fraction, contiguous verified prefix, target completion, and checkpoints at **200, 500, 1,000, 2,000, 20,000**. A checkpoint requires a sufficiently long contiguous prefix and no unresolved errors, rather than merely N unrelated records.

Elapsed wall time starts at experiment creation; processing time sums ingestion durations. Gameplay elapsed time is null because the captures do not establish it. Coverage means complete records within declared scope, **not certified bonus finality**. The live interface must supply that evidence later.

## Mathematics and uncertainty

For paid rounds with wagers W and payouts P:

- Wagered = sum(W); paid = sum(P); net = paid minus wagered.
- Empirical RTP (%) and gross return per 100 = 100 × paid / wagered.
- Net return per 100 = gross return minus 100.
- Hit rate = count(P > 0) / N; profitable-spin rate = count(P > W) / N.
- Distributions include exact monetary payout counts and payout/wager buckets: zero, (0,1), 1, (1,5), [5,20), [20,100), [100,infinity).
- Sample standard deviations (N−1 denominator) cover payout/wager multiples and net profit in cents. With fewer than two records they are null.
- Cumulative net and RTP use declared session order, then round number. Benchmark gaps are descriptive percentage-point differences, not a claim that convergence is guaranteed.
- Maximum drawdown is the greatest drop from a running peak of cumulative net, starting at zero. Incomplete data suppresses the full-path drawdown; an explicitly named observed-subsequence drawdown is available instead. No missing time points are interpolated.

Default benchmark: **98.08%**, the inspected demo configuration, excluding the optional risk game. `evidence/rtp-configurations.json` keeps the 96.08% public listing separate. The loaded rules/version are evidenced in `loaded-rtp.jpg`. Check benchmark/configuration before any future live run.

Confidence intervals are deliberately conditional. Request `--assume-iid` only when independence/identical distribution and collection design are defensible. Complete scope, no unresolved errors, at least 30 observations, and nonconstant returns are required. The deterministic seeded 95% paired-round percentile bootstrap resamples (wager,payout) pairs and calculates a **ratio of sums**, so variable wagers are weighted correctly. Hit/profitable rates use Wilson intervals under the same conditions. `--seed` and `--resamples` control reproducibility. Thirty observations is a suppression threshold, not evidence of adequate power.

Intervals cannot represent rare payouts missing from the data. Repeated checkpoint intervals are not simultaneous/anytime-valid intervals and should not drive optional stopping as if they were. Incomplete or all-zero samples return null intervals plus a reason; they do not report a reassuring [0,0] interval. Bonus state dependence and winning/bonus representation have not yet been validated in the actual evidence.

CSV includes coverage flags per record and a mandatory generated `.csv.metadata.json` companion with validation and provenance. JSON includes both in its envelope. Preserve these metadata when sharing exports. Reports always identify observed versus synthetic evidence, scope completeness and target completion.
