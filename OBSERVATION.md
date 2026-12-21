# History observation adapter

The existing offline implementation and original 37 tests are preserved. The optional adapter uses Playwright to read the verified `table#table` on an already open History page. It has no spin, autoplay, bonus-selection or game-control methods. Use only an authorized virtual-money environment.

## Install and run local validation

From the project root:

```bash
python3 -m venv work/venv
work/venv/bin/python -m pip install -e '.[observation]'
# These commands use installed Google Chrome, headed, with Chromium sandbox enabled.
FC_BROWSER_TESTS=1 work/venv/bin/python -m unittest discover -s tests -v
work/venv/bin/python -m fortune_chests.observe local-pilot \
  --db work/adapter-local.sqlite --output work/adapter-local-pilot.json
```

The local pilot deliberately exits **2** (`paused`): the actual captured evidence contains rounds 1,4,5 and lacks 2,3. It reads the real captured HTML through a local HTTP server and Chrome, detects two repeated rows and preserves the gap. It does not contact the game or produce new outcomes. JSON, JSONL and a screenshot are saved next to the chosen output. The ordinary standard-library test command still works without Playwright and skips four browser tests:

```bash
python3 -m unittest discover -s tests -v
```

Browser tests include explicitly synthetic winning and bonus-phase examples. These demonstrate handling, not the provider's actual bonus representation.

## Authorized live manual pilot

Use a dedicated Chrome test profile, not your daily browser. Start it with a loopback-only debugging port; keep Chrome's sandbox and normal TLS verification enabled:

```bash
google-chrome --user-data-dir="$PWD/work/manual-chrome" \
  --remote-debugging-address=127.0.0.1 --remote-debugging-port=9223 \
  https://endorphina.com/games/fortune-chests/play
```

Manually enter the demo. Before spinning, verify its virtual-money status, loaded RTP/version and session. Preserve screenshots. Open its own History interface manually. Copy that exact History tab URL into a **private** `work/live-config.json`; signed/session URLs are not shareable evidence. The adapter attaches to the existing tab; it does not generate URLs, click menus or navigate the game. A template (placeholders must be replaced from actual evidence):

```json
{
  "cdp_endpoint": "http://127.0.0.1:9223",
  "allowed_origin": "https://demo.endorphina.network",
  "history_url": "COPY_EXACT_ALREADY_OPEN_HISTORY_URL",
  "approval_reference": "ACTUAL_ENVIRONMENT_OWNER_AUTHORIZATION_REFERENCE",
  "valid_until": "REPLACE_WITH_AUTHORIZATION_EXPIRY_ISO8601_WITH_TIMEZONE",
  "virtual_money_only": true,
  "experiment_id": "manual_pilot",
  "refresh_history": true,
  "min_interval_seconds": 10,
  "session_map": {"EXACT_ABBREVIATED_DISPLAY": "VERIFIED_FULL_SESSION_ID"},
  "log_path": "work/live-operations.jsonl"
}
```

Omit `session_map` if the display contains full identifiers. Match the environment's approved rate; 10 seconds is this pilot's conservative default, not a provider-published limit. The code rejects intervals below five seconds. Reloading History is explicit and must be permitted; `false` reads the current DOM without asserting that it refreshes itself.

Initialize a separate experiment and declare the intended session range. The following uses placeholders, not observed data:

```bash
python3 -m fortune_chests --db work/pilot.sqlite init manual_pilot \
  --configuration-id VERIFIED_LOADED_CONFIGURATION --benchmark-percent 98.08 --evidence-kind observed
python3 -m fortune_chests --db work/pilot.sqlite session manual_pilot VERIFIED_FULL_SESSION_ID \
  --first-round 1 --bounds-evidence 'Actual session-start/Statistics evidence reference'
```

Use first round 1 only for a genuinely new, verified session. If intentionally studying a later range, explicitly record its start and exclusions. Session changes require declaration and a verified display mapping. Configuration changes require a separate experiment; 98.08% is only the previously evidenced configuration, not an assertion about a newly loaded demo.

Create private `work/operator.json` before the first spin:

```json
{
  "session_id": "VERIFIED_FULL_SESSION_ID",
  "configuration_id": "VERIFIED_LOADED_CONFIGURATION",
  "phase": "unknown",
  "latest_paid_round": 0,
  "settled_through_round": 0,
  "evidence": "Actual initial state screenshot/reference",
  "round_durations": {}
}
```

A human must attest settlement because the History DOM has no verified bonus-finality signal. For each pilot round, mark `start` immediately before manually clicking spin, complete any bonus manually, then mark `settled` only once the final result is stable and all bonus activity has ended. The commands update metadata only:

```bash
python3 -m fortune_chests.observe mark work/operator.json start --round 1 --evidence 'Before manual paid round 1'
# Manually click spin and wait for full settlement; do not spin again yet.
python3 -m fortune_chests.observe mark work/operator.json bonus --round 1 --evidence 'Only if a bonus is actually displayed'
python3 -m fortune_chests.observe mark work/operator.json settled --round 1 --evidence 'Actual final-ready evidence reference'
work/venv/bin/python -m fortune_chests.observe observe-live \
  --config work/live-config.json --operator-state work/operator.json \
  --db work/pilot.sqlite --output work/pilot-run.json --max-polls 1
```

The `bonus` line is conditional, not a required action or claim that a bonus occurred. Inspect the result and coverage after each single round, then repeat sequentially for at least three rounds. A longer bounded observer run can remain active while a human updates the state file; polling is persisted and paced across restarts. At most one observer run may hold a database file lock (POSIX/Linux). In-process `accept`/`recover` are lower-level methods and require exclusive caller ownership; use `run` for operational collection. Other direct ledger writers must not run concurrently with a pilot.

`start` to `settled` measures a human-bracketed interval, including input/confirmation delays. It is **not game-engine animation time**. No duration is inferred from ingestion timestamps or History's unverified display timezone. Repeating `settled` for an already timed round should not be used to retime it.

## Persistence, validation and recovery

Raw table outerHTML is stored with SHA-256, capture time, extraction latency and operator state. The unchanged HTML parser expands merged cells and parses exact money. All rows are validated before projecting them into the existing JSON ingestion path. The normalized source locator references the raw source/capture. Canonical identity remains `(experiment, full session, round number)`; repeated windows deduplicate, conflicting outcomes never overwrite originals.

Capture persistence precedes parsing and insertion. A crash between round commit and capture completion is recovered idempotently from `processing` captures. SIGINT/SIGTERM request graceful stop; an in-flight browser call is allowed to finish or reach its timeout. Resume with the same database/config/state and exact currently open History tab. Recovery is ledger recovery, not a promise that a provider session or signed URL survives reload. Stale running records become `abandoned`; their unmeasured crash tail is not added to active time.

Unknown/in-progress/bonus phases defer ingestion and create unresolved issues. An explicit later settled capture resolves only phase deferrals through its attested counter. Parse failures, conflicting duplicates, source/state mismatches and browser errors remain auditable and require explicit review/resolution. A session/configuration rejection creates an unresolved issue in the old experiment, preventing a silent complete report. Missing leading, interior and trailing rounds remain missing; stop spins immediately on a gap. Recovery cannot retrieve records already evicted by the provider.

HTTP 401/403/429 responses on the History origin latch a pause. There is no automatic retry, alternate endpoint, challenge handling or safeguard bypass. A changed page origin/path, unstable table, absent table, state change during capture or invalid record also pauses. Reopening an authorized page after review is an operator action. This boundary does not inspect private game state or use undocumented game APIs.

## Metrics and interpretation

`observer_*` tables add runs, captures, events, deferrals, pacing and optional timings without changing the original ledger tables. JSONL events omit signed URLs, raw HTML and browser exception strings; the SQLite/raw evidence may contain session identifiers and replay URLs and must be kept private. Export sanitized observations separately. Counters distinguish unique additions, duplicates, errors and deferrals. Progress uses the existing coverage checks and contiguous checkpoints at 200,500,1000,2000,20000.

Throughput is unique additions divided by active observer-run seconds. Between-command idle time is excluded, so do not sum one-poll rates into an experiment-wide speed claim. A conditional ETA is emitted only for a successfully stopped **single live run** with at least three new rounds, three attested timings, complete declared scope and committed captures. It extrapolates that manual workflow; it does not predict an autonomous collector. Fixture runs always suppress settled-round timing and ETA. Three rounds suffice for an operational smoke test, not an RTP estimate or stable production throughput.

Before 20,000 rounds: validate actual winning/bonus History semantics, retention across sufficient windows, session/reload behavior and reconciliation against Statistics. One manually initiated round followed by a committed capture avoids known shallow-window eviction; bulk collection remains outside this implementation stage.
