# Fortune Chests experiment: incomplete

Execution: offline; real LLM execution: False

## Configuration

{
  "target_spins": 20000,
  "benchmark_percent": "98.08",
  "return_unit": 100,
  "currency_interpretation": "per 100 wager units; no EUR/USD conversion",
  "checkpoints": [
    200,
    500,
    1000,
    2000,
    20000
  ]
}

## Validation and deterministic analysis

```json

{
  "status": "blocked_incomplete_data",
  "validation": {
    "completed_rounds": 3,
    "expected_rounds": 5,
    "missing_records": 2,
    "coverage_bounds_known": true,
    "data_completeness": 0.6,
    "coverage_complete": false,
    "unresolved_extraction_errors": 0,
    "verified_prefix_rounds": 1,
    "target_spins": 20000,
    "target_complete": false,
    "checkpoints": [
      {
        "spins": 200,
        "reached": false
      },
      {
        "spins": 500,
        "reached": false
      },
      {
        "spins": 1000,
        "reached": false
      },
      {
        "spins": 2000,
        "reached": false
      },
      {
        "spins": 20000,
        "reached": false
      }
    ],
    "evidence_kind": "observed"
  },
  "statistics": null
}

```

## Checkpoint comparisons

```json

[
  {
    "spins": 200,
    "reached": false,
    "statistics": null
  },
  {
    "spins": 500,
    "reached": false,
    "statistics": null
  },
  {
    "spins": 1000,
    "reached": false,
    "statistics": null
  },
  {
    "spins": 2000,
    "reached": false,
    "statistics": null
  },
  {
    "spins": 20000,
    "reached": false,
    "statistics": null
  }
]

```

## Evidence-backed interpretation

A theoretical benchmark does not guarantee sample convergence or future returns.

The experiment describes collected outcomes and does not predict future random outcomes.

Missing records, unknown bounds or unresolved issues prevent a complete-sample claim.

The requested collection target has not been demonstrated as complete.

The available sample is too small to characterize rare outcomes reliably.

Population confidence intervals are withheld under the stated validation or modeling conditions.

## Methodology and limitations

All arithmetic and intervals come from the existing deterministic engine.

Source benchmark is authoritative; public and loaded RTP configurations are not merged.

Return per $100 means normalized per 100 wager units; EUR observations are not converted to USD.

No individual spin or cumulative trajectory is sent to the language model.

No prediction of random future outcomes; bonus finality requires external verified settlement evidence.

Offline policy orchestration is not real LLM execution; test doubles never verify the API.

Live observation does not initiate spins and requires explicit host authorization.

History retention, actual live bonus representation and long-run collection remain separately unverified.
