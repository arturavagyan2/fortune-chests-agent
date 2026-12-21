# Fortune Chests experiment: target_complete

Execution: llm; real LLM execution: True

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
  "status": "complete_declared_scope",
  "validation": {
    "completed_rounds": 20000,
    "expected_rounds": 20000,
    "missing_records": 0,
    "coverage_bounds_known": true,
    "data_completeness": 1.0,
    "coverage_complete": true,
    "unresolved_extraction_errors": 0,
    "verified_prefix_rounds": 20000,
    "target_spins": 20000,
    "target_complete": true,
    "checkpoints": [
      {
        "spins": 200,
        "reached": true
      },
      {
        "spins": 500,
        "reached": true
      },
      {
        "spins": 1000,
        "reached": true
      },
      {
        "spins": 2000,
        "reached": true
      },
      {
        "spins": 20000,
        "reached": true
      }
    ],
    "evidence_kind": "synthetic"
  },
  "statistics": {
    "evidence_kind": "synthetic",
    "currency": "EUR",
    "scope": "complete_declared_ranges",
    "coverage_complete": true,
    "target_complete": true,
    "round_count": 20000,
    "total_wagered_minor": 100000,
    "total_payout_minor": 94955,
    "net_profit_minor": -5045,
    "empirical_rtp_percent": "94.955",
    "gross_return_per_100_wagered": "94.955",
    "net_return_per_100_wagered": "-5.045",
    "hit_rate": "0.29875",
    "profitable_spin_rate": "0.19945",
    "payout_multiple_distribution": {
      "zero": 14025,
      "0_to_1_exclusive": 0,
      "exactly_1": 1986,
      "1_to_5_exclusive": 2040,
      "5_to_20": 1737,
      "20_to_100": 212,
      "100_plus": 0
    },
    "sample_stddev_payout_multiple": 2.4529993187489656,
    "sample_stddev_net_profit_minor": 12.264996593744828,
    "maximum_drawdown_minor": 5545,
    "observed_subsequence_drawdown_minor": 5545,
    "benchmark_percent": "98.08",
    "benchmark_gap_percentage_points": "-3.125",
    "confidence_intervals": {
      "level": 0.95,
      "rtp_percent": [
        91.689875,
        98.34537499999999
      ],
      "hit_rate": [
        0.29244571833441274,
        0.3051315761781694
      ],
      "profitable_spin_rate": [
        0.1939700571681283,
        0.20504537570519613
      ],
      "seed": 2026,
      "resamples": 2000,
      "method": "paired round bootstrap ratio-of-sums; Wilson rate intervals",
      "assume_iid": true,
      "suppression_reason": null,
      "limitations": [
        "Conditional on the stated IID assumption and fixed collection design.",
        "Bootstrap cannot recover rare payout tails absent from the sample.",
        "Repeated checkpoint intervals are not simultaneous or anytime-valid intervals.",
        "Thirty rounds is a suppression threshold, not proof of adequate power."
      ]
    },
    "warnings": [
      "SYNTHETIC FIXTURE: these are not game observations.",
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
    "reached": true,
    "statistics": {
      "evidence_kind": "synthetic",
      "currency": "EUR",
      "scope": "complete_declared_ranges",
      "coverage_complete": true,
      "target_complete": true,
      "round_count": 200,
      "total_wagered_minor": 1000,
      "total_payout_minor": 955,
      "net_profit_minor": -45,
      "empirical_rtp_percent": "95.5",
      "gross_return_per_100_wagered": "95.5",
      "net_return_per_100_wagered": "-4.5",
      "hit_rate": "0.315",
      "profitable_spin_rate": "0.205",
      "payout_multiple_distribution": {
        "zero": 137,
        "0_to_1_exclusive": 0,
        "exactly_1": 22,
        "1_to_5_exclusive": 22,
        "5_to_20": 17,
        "20_to_100": 2,
        "100_plus": 0
      },
      "sample_stddev_payout_multiple": 2.40664386093307,
      "sample_stddev_net_profit_minor": 12.03321930466535,
      "maximum_drawdown_minor": 175,
      "observed_subsequence_drawdown_minor": 175,
      "benchmark_percent": "98.08",
      "benchmark_gap_percentage_points": "-2.58",
      "confidence_intervals": {
        "level": 0.95,
        "rtp_percent": [
          65.5,
          130.0
        ],
        "hit_rate": [
          0.2546232099022851,
          0.3823495608573036
        ],
        "profitable_spin_rate": [
          0.15486176203836208,
          0.26625698052422514
        ],
        "seed": 2026,
        "resamples": 2000,
        "method": "paired round bootstrap ratio-of-sums; Wilson rate intervals",
        "assume_iid": true,
        "suppression_reason": null,
        "limitations": [
          "Conditional on the stated IID assumption and fixed collection design.",
          "Bootstrap cannot recover rare payout tails absent from the sample.",
          "Repeated checkpoint intervals are not simultaneous or anytime-valid intervals.",
          "Thirty rounds is a suppression threshold, not proof of adequate power."
        ]
      },
      "warnings": [
        "SYNTHETIC FIXTURE: these are not game observations.",
        "Loaded benchmark is configuration metadata, not a demonstrated sample expectation guarantee.",
        "History-visible rows are not independently certified as final for bonus or interrupted rounds.",
        "Trajectory order is declared session order then round number; timestamps are not used to invent cross-session ordering.",
        "Return per 100 is currency-normalized; EUR credits were not converted to USD."
      ]
    }
  },
  {
    "spins": 500,
    "reached": true,
    "statistics": {
      "evidence_kind": "synthetic",
      "currency": "EUR",
      "scope": "complete_declared_ranges",
      "coverage_complete": true,
      "target_complete": true,
      "round_count": 500,
      "total_wagered_minor": 2500,
      "total_payout_minor": 2490,
      "net_profit_minor": -10,
      "empirical_rtp_percent": "99.6",
      "gross_return_per_100_wagered": "99.6",
      "net_return_per_100_wagered": "-0.4",
      "hit_rate": "0.314",
      "profitable_spin_rate": "0.22",
      "payout_multiple_distribution": {
        "zero": 343,
        "0_to_1_exclusive": 0,
        "exactly_1": 47,
        "1_to_5_exclusive": 58,
        "5_to_20": 47,
        "20_to_100": 5,
        "100_plus": 0
      },
      "sample_stddev_payout_multiple": 2.4347155232919344,
      "sample_stddev_net_profit_minor": 12.17357761645967,
      "maximum_drawdown_minor": 175,
      "observed_subsequence_drawdown_minor": 175,
      "benchmark_percent": "98.08",
      "benchmark_gap_percentage_points": "1.52",
      "confidence_intervals": {
        "level": 0.95,
        "rtp_percent": [
          79.4,
          123.4
        ],
        "hit_rate": [
          0.27486785583609774,
          0.35596839881559983
        ],
        "profitable_spin_rate": [
          0.18590093257162363,
          0.25836869808684565
        ],
        "seed": 2026,
        "resamples": 2000,
        "method": "paired round bootstrap ratio-of-sums; Wilson rate intervals",
        "assume_iid": true,
        "suppression_reason": null,
        "limitations": [
          "Conditional on the stated IID assumption and fixed collection design.",
          "Bootstrap cannot recover rare payout tails absent from the sample.",
          "Repeated checkpoint intervals are not simultaneous or anytime-valid intervals.",
          "Thirty rounds is a suppression threshold, not proof of adequate power."
        ]
      },
      "warnings": [
        "SYNTHETIC FIXTURE: these are not game observations.",
        "Loaded benchmark is configuration metadata, not a demonstrated sample expectation guarantee.",
        "History-visible rows are not independently certified as final for bonus or interrupted rounds.",
        "Trajectory order is declared session order then round number; timestamps are not used to invent cross-session ordering.",
        "Return per 100 is currency-normalized; EUR credits were not converted to USD."
      ]
    }
  },
  {
    "spins": 1000,
    "reached": true,
    "statistics": {
      "evidence_kind": "synthetic",
      "currency": "EUR",
      "scope": "complete_declared_ranges",
      "coverage_complete": true,
      "target_complete": true,
      "round_count": 1000,
      "total_wagered_minor": 5000,
      "total_payout_minor": 5205,
      "net_profit_minor": 205,
      "empirical_rtp_percent": "104.1",
      "gross_return_per_100_wagered": "104.1",
      "net_return_per_100_wagered": "4.1",
      "hit_rate": "0.325",
      "profitable_spin_rate": "0.218",
      "payout_multiple_distribution": {
        "zero": 675,
        "0_to_1_exclusive": 0,
        "exactly_1": 107,
        "1_to_5_exclusive": 122,
        "5_to_20": 82,
        "20_to_100": 14,
        "100_plus": 0
      },
      "sample_stddev_payout_multiple": 2.6774031238286637,
      "sample_stddev_net_profit_minor": 13.38701561914332,
      "maximum_drawdown_minor": 355,
      "observed_subsequence_drawdown_minor": 355,
      "benchmark_percent": "98.08",
      "benchmark_gap_percentage_points": "6.02",
      "confidence_intervals": {
        "level": 0.95,
        "rtp_percent": [
          87.7925,
          121.1
        ],
        "hit_rate": [
          0.296687901945411,
          0.3546514635245333
        ],
        "profitable_spin_rate": [
          0.19351481458069164,
          0.2446434772051615
        ],
        "seed": 2026,
        "resamples": 2000,
        "method": "paired round bootstrap ratio-of-sums; Wilson rate intervals",
        "assume_iid": true,
        "suppression_reason": null,
        "limitations": [
          "Conditional on the stated IID assumption and fixed collection design.",
          "Bootstrap cannot recover rare payout tails absent from the sample.",
          "Repeated checkpoint intervals are not simultaneous or anytime-valid intervals.",
          "Thirty rounds is a suppression threshold, not proof of adequate power."
        ]
      },
      "warnings": [
        "SYNTHETIC FIXTURE: these are not game observations.",
        "Loaded benchmark is configuration metadata, not a demonstrated sample expectation guarantee.",
        "History-visible rows are not independently certified as final for bonus or interrupted rounds.",
        "Trajectory order is declared session order then round number; timestamps are not used to invent cross-session ordering.",
        "Return per 100 is currency-normalized; EUR credits were not converted to USD."
      ]
    }
  },
  {
    "spins": 2000,
    "reached": true,
    "statistics": {
      "evidence_kind": "synthetic",
      "currency": "EUR",
      "scope": "complete_declared_ranges",
      "coverage_complete": true,
      "target_complete": true,
      "round_count": 2000,
      "total_wagered_minor": 10000,
      "total_payout_minor": 10115,
      "net_profit_minor": 115,
      "empirical_rtp_percent": "101.15",
      "gross_return_per_100_wagered": "101.15",
      "net_return_per_100_wagered": "1.15",
      "hit_rate": "0.318",
      "profitable_spin_rate": "0.2135",
      "payout_multiple_distribution": {
        "zero": 1364,
        "0_to_1_exclusive": 0,
        "exactly_1": 209,
        "1_to_5_exclusive": 237,
        "5_to_20": 164,
        "20_to_100": 26,
        "100_plus": 0
      },
      "sample_stddev_payout_multiple": 2.609362400293994,
      "sample_stddev_net_profit_minor": 13.04681200146997,
      "maximum_drawdown_minor": 540,
      "observed_subsequence_drawdown_minor": 540,
      "benchmark_percent": "98.08",
      "benchmark_gap_percentage_points": "3.07",
      "confidence_intervals": {
        "level": 0.95,
        "rtp_percent": [
          89.95,
          112.60125
        ],
        "hit_rate": [
          0.2979556861056527,
          0.3387421191047233
        ],
        "profitable_spin_rate": [
          0.19609908295621392,
          0.23199938513594393
        ],
        "seed": 2026,
        "resamples": 2000,
        "method": "paired round bootstrap ratio-of-sums; Wilson rate intervals",
        "assume_iid": true,
        "suppression_reason": null,
        "limitations": [
          "Conditional on the stated IID assumption and fixed collection design.",
          "Bootstrap cannot recover rare payout tails absent from the sample.",
          "Repeated checkpoint intervals are not simultaneous or anytime-valid intervals.",
          "Thirty rounds is a suppression threshold, not proof of adequate power."
        ]
      },
      "warnings": [
        "SYNTHETIC FIXTURE: these are not game observations.",
        "Loaded benchmark is configuration metadata, not a demonstrated sample expectation guarantee.",
        "History-visible rows are not independently certified as final for bonus or interrupted rounds.",
        "Trajectory order is declared session order then round number; timestamps are not used to invent cross-session ordering.",
        "Return per 100 is currency-normalized; EUR credits were not converted to USD."
      ]
    }
  },
  {
    "spins": 20000,
    "reached": true,
    "statistics": {
      "evidence_kind": "synthetic",
      "currency": "EUR",
      "scope": "complete_declared_ranges",
      "coverage_complete": true,
      "target_complete": true,
      "round_count": 20000,
      "total_wagered_minor": 100000,
      "total_payout_minor": 94955,
      "net_profit_minor": -5045,
      "empirical_rtp_percent": "94.955",
      "gross_return_per_100_wagered": "94.955",
      "net_return_per_100_wagered": "-5.045",
      "hit_rate": "0.29875",
      "profitable_spin_rate": "0.19945",
      "payout_multiple_distribution": {
        "zero": 14025,
        "0_to_1_exclusive": 0,
        "exactly_1": 1986,
        "1_to_5_exclusive": 2040,
        "5_to_20": 1737,
        "20_to_100": 212,
        "100_plus": 0
      },
      "sample_stddev_payout_multiple": 2.4529993187489656,
      "sample_stddev_net_profit_minor": 12.264996593744828,
      "maximum_drawdown_minor": 5545,
      "observed_subsequence_drawdown_minor": 5545,
      "benchmark_percent": "98.08",
      "benchmark_gap_percentage_points": "-3.125",
      "confidence_intervals": {
        "level": 0.95,
        "rtp_percent": [
          91.689875,
          98.34537499999999
        ],
        "hit_rate": [
          0.29244571833441274,
          0.3051315761781694
        ],
        "profitable_spin_rate": [
          0.1939700571681283,
          0.20504537570519613
        ],
        "seed": 2026,
        "resamples": 2000,
        "method": "paired round bootstrap ratio-of-sums; Wilson rate intervals",
        "assume_iid": true,
        "suppression_reason": null,
        "limitations": [
          "Conditional on the stated IID assumption and fixed collection design.",
          "Bootstrap cannot recover rare payout tails absent from the sample.",
          "Repeated checkpoint intervals are not simultaneous or anytime-valid intervals.",
          "Thirty rounds is a suppression threshold, not proof of adequate power."
        ]
      },
      "warnings": [
        "SYNTHETIC FIXTURE: these are not game observations.",
        "Loaded benchmark is configuration metadata, not a demonstrated sample expectation guarantee.",
        "History-visible rows are not independently certified as final for bonus or interrupted rounds.",
        "Trajectory order is declared session order then round number; timestamps are not used to invent cross-session ordering.",
        "Return per 100 is currency-normalized; EUR credits were not converted to USD."
      ]
    }
  }
]

```

## Evidence-backed interpretation

These inputs are synthetic test fixtures, not observed game outcomes.

The analyzed observations show a net loss over their explicitly reported scope.

A theoretical benchmark does not guarantee sample convergence or future returns.

The experiment describes collected outcomes and does not predict future random outcomes.

## Methodology and limitations

All arithmetic and intervals come from the existing deterministic engine.

Source benchmark is authoritative; public and loaded RTP configurations are not merged.

Return per $100 means normalized per 100 wager units; EUR observations are not converted to USD.

No individual spin or cumulative trajectory is sent to the language model.

No prediction of random future outcomes; bonus finality requires external verified settlement evidence.

Offline policy orchestration is not real LLM execution; test doubles never verify the API.

Live observation does not initiate spins and requires explicit host authorization.

History retention, actual live bonus representation and long-run collection remain separately unverified.
