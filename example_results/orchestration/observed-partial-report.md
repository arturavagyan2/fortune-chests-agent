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
  "status": "partial_explicitly_requested",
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
  "statistics": {
    "evidence_kind": "observed",
    "currency": "EUR",
    "scope": "observed_subset_only",
    "coverage_complete": false,
    "target_complete": false,
    "round_count": 3,
    "total_wagered_minor": 15,
    "total_payout_minor": 0,
    "net_profit_minor": -15,
    "empirical_rtp_percent": "0",
    "gross_return_per_100_wagered": "0",
    "net_return_per_100_wagered": "-100",
    "hit_rate": "0",
    "profitable_spin_rate": "0",
    "payout_multiple_distribution": {
      "zero": 3,
      "0_to_1_exclusive": 0,
      "exactly_1": 0,
      "1_to_5_exclusive": 0,
      "5_to_20": 0,
      "20_to_100": 0,
      "100_plus": 0
    },
    "sample_stddev_payout_multiple": 0.0,
    "sample_stddev_net_profit_minor": 0.0,
    "maximum_drawdown_minor": null,
    "observed_subsequence_drawdown_minor": 15,
    "benchmark_percent": "98.08",
    "benchmark_gap_percentage_points": "-98.08",
    "confidence_intervals": {
      "level": 0.95,
      "rtp_percent": null,
      "hit_rate": null,
      "profitable_spin_rate": null,
      "seed": 2026,
      "resamples": 2000,
      "method": "paired round bootstrap ratio-of-sums; Wilson rate intervals",
      "assume_iid": false,
      "suppression_reason": "incomplete coverage or unresolved extraction errors; population inference suppressed",
      "limitations": [
        "Conditional on the stated IID assumption and fixed collection design.",
        "Bootstrap cannot recover rare payout tails absent from the sample.",
        "Repeated checkpoint intervals are not simultaneous or anytime-valid intervals.",
        "Thirty rounds is a suppression threshold, not proof of adequate power."
      ]
    },
    "warnings": [
      "OBSERVED SUBSET ONLY: gaps, unknown bounds or unresolved errors; not the complete experiment.",
      "The experiment target has not been completed, even if the declared analysis scope is complete.",
      "Loaded benchmark is configuration metadata, not a demonstrated sample expectation guarantee.",
      "History-visible rows are not independently certified as final for bonus or interrupted rounds.",
      "Trajectory order is declared session order then round number; timestamps are not used to invent cross-session ordering.",
      "Return per 100 is currency-normalized; EUR credits were not converted to USD."
    ]
  }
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

The analyzed observations show a net loss over their explicitly reported scope.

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
