# Provider-supplied dataset intake

Use the existing JSON/HTML ingestion and SQLite ledger. No new collector or provider API is necessary. No provider dataset has been supplied in this stage. An authorized provider export can support statistical analysis, but cannot by itself validate browser settlement or measure live game throughput.

Obtain the original export, authorization/provenance reference, actual game/version and RTP configuration, currency/denomination, declared session bounds, and an explanation of what constitutes one **final settled paid round**. In particular, require confirmation of how bonus/free-spin payouts are included in the parent paid round and how aborted/voided rounds are represented. Do not flatten bonus child rows into additional paid spins or create outcomes for void/missing rounds. The current schema requires a positive wager per paid record; unsupported zero-wager child rows need provider reconciliation, not invented stakes.

The existing normalized JSON parser accepts a list of records with these fields:

| Field | Requirement |
|---|---|
| `configuration_id` | Exact experiment configuration identifier; immutable within an experiment |
| `game` | `Fortune Chests` |
| `session_id` | Stable full identity or a documented sanitized alias, never an unresolved abbreviation |
| `round_number` | Positive integer paid-round identity within the session |
| `currency` | `EUR` is currently supported; other currencies are rejected |
| `wager_minor` | Positive integer euro cents; never binary floating-point money |
| `payout_minor` | Nonnegative integer euro cents, including only provider-confirmed final paid-round payout |
| `time_display_raw` | Original provided time string; timezone/start/end semantics must be documented separately |

Keep the original export and transformation description as provenance. The ledger stores ingested content, SHA-256, source path, UTC ingestion time and row-level provenance. Provider settlement attestations should be retained alongside the source export and explicitly referenced in session bounds evidence. A normal parser success is not independent certification of bonus finality.

Use the existing replay-manifest structure documented in `evidence/replay.json`, but replace its experiment, configuration, sessions and capture paths with the actual provider evidence. Set `evidence_kind` to `observed` only for actual provider outcomes; keep a provider-origin statement with the export. Generated/test rows must remain `synthetic` in a separate experiment. Declare the actual intended first/last bounds; inferring bounds from available rows would conceal missing leading or trailing outcomes.

Use 98.08% only for an evidenced 98.08% configuration. A 96.08% export requires its own configuration and benchmark. Never combine the two experiments silently. The reported return per 100 wager units is dimensionless scaling, not EUR-to-USD exchange conversion.

From the project directory, with an installed project and a real manifest:

```bash
python -m fortune_chests --db work/provider.sqlite replay work/provider/replay.json
python -m fortune_chests --db work/provider.sqlite validate PROVIDER_EXPERIMENT_ID
python -m fortune_chests --db work/provider.sqlite report PROVIDER_EXPERIMENT_ID --output work/provider/report.json
python -m fortune_chests --db work/provider.sqlite export PROVIDER_EXPERIMENT_ID --format csv --output work/provider/records.csv
```

Check `valid_complete_sample` and `target_complete` explicitly; CLI success alone is not a complete-sample claim. Population intervals are withheld by default. `--assume-iid` is an explicit modeling assumption which requires a justified sampling design; it does not repair selection bias, missing records, dependence or unobserved rare tails. Repeated checkpoint intervals are not simultaneous/anytime-valid intervals.

Existing LangGraph `Source(kind='replay', reference=...)` also accepts this manifest, so the existing agent can discover, load, validate, diagnose and analyze the registered provider dataset without receiving individual rounds. Live authorization is not needed to replay a legally supplied local export, but its provenance and usage rights remain the operator's responsibility.
