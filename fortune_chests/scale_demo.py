"""Reproducible synthetic scale exercise using the existing ledger and analyzer.

This toy distribution is deliberately NOT a model of Fortune Chests outcomes.
No browser, model API, or live collection is invoked.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import time

from .models import DataError, integer
from .reporting import export_records, report
from .store import CHECKPOINTS, Store, utcnow

EXPERIMENT = 'synthetic_scale'
CONFIGURATION = 'SYNTHETIC_TOY_SCALE_V1'
SESSION = 'SYNTHETIC_SCALE_SESSION'
MULTIPLIERS = (0, 1, 2, 5, 20)
WEIGHTS = (70, 10, 10, 9, 1)


def synthetic_records(count, seed):
    integer(count, 'count', 1)
    if count > 20000 or type(seed) is not int:
        raise DataError('Synthetic scale requires at most 20000 records and an integer seed')
    rng = random.Random(seed)
    return [{'game': 'Fortune Chests', 'configuration_id': CONFIGURATION,
             'session_id': SESSION, 'round_number': number, 'currency': 'EUR',
             'wager_minor': 5, 'payout_minor': 5 * rng.choices(MULTIPLIERS, weights=WEIGHTS, k=1)[0],
             'time_display_raw': f'SYNTHETIC generated row {number}; not a game timestamp'}
            for number in range(1, count + 1)]


def run_scale(output_dir, *, rounds=20000, seed=20261221, resamples=2000):
    records = synthetic_records(rounds, seed)
    # Validate inference settings before creating artifacts.
    integer(resamples, 'resamples', 100)
    if resamples > 10000:
        raise DataError('resamples must be <= 10000')
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=False)  # never overwrite another experiment
    captures = output / 'captures'
    captures.mkdir()
    events = output / 'operations.jsonl'
    def event(name, **details):
        with events.open('a') as stream:
            stream.write(json.dumps({'at': utcnow(), 'event': name, 'evidence_kind': 'synthetic', **details}) + '\n')
    started = time.perf_counter()
    store = Store(output / 'ledger.sqlite')
    checkpoints = sorted(set([n for n in CHECKPOINTS if n <= rounds] + [rounds]))
    manifest = {'experiment': {'experiment_id': EXPERIMENT, 'configuration_id': CONFIGURATION,
                'benchmark_percent': '98.08', 'evidence_kind': 'synthetic', 'target_spins': rounds},
                'sessions': [{'session_id': SESSION, 'first_round': 1, 'expected_last_round': rounds,
                              'bounds_evidence': 'SYNTHETIC generated range; no game was played.'}], 'captures': []}
    results = []
    ingestion_seconds = 0.0
    try:
        store.create_experiment(**manifest['experiment'])
        previous = 0
        for end in checkpoints:
            store.declare_session(EXPERIMENT, SESSION, first_round=1, expected_last_round=end,
                                  bounds_evidence='SYNTHETIC generated prefix; no provider settlement claim.')
            path = captures / f'rounds-{previous+1}-{end}.json'
            path.write_text(json.dumps(records[previous:end], indent=2) + '\n')
            manifest['captures'].append({'path': str(path.relative_to(output)), 'format': 'json', 'evidence_kind': 'synthetic'})
            before = time.perf_counter()
            outcome = store.ingest_file(EXPERIMENT, path, format='json', evidence_kind='synthetic')
            elapsed = time.perf_counter() - before
            ingestion_seconds += elapsed
            event('ingested', through_round=end, elapsed_seconds=elapsed,
                  source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), outcome=outcome)
            # Replaying the exact snapshot must not inflate the unique count.
            duplicate = store.ingest_file(EXPERIMENT, path, format='json', evidence_kind='synthetic')
            if len(store.records(EXPERIMENT)) != end:
                raise DataError('Synthetic replay changed the unique round count')
            event('duplicate_replay_checked', through_round=end, outcome=duplicate)
            before = time.perf_counter()
            measured = report(store, EXPERIMENT, assume_iid=True, seed=seed, resamples=resamples)
            stats = measured['statistics']
            if not measured['validation']['valid_complete_sample'] or stats is None:
                raise DataError('Synthetic checkpoint validation failed')
            path = output / f'checkpoint-{end}.json'
            path.write_text(json.dumps(measured, indent=2) + '\n')
            result = {key: stats[key] for key in ('round_count', 'evidence_kind', 'empirical_rtp_percent',
                'gross_return_per_100_wagered', 'net_return_per_100_wagered', 'total_wagered_minor',
                'total_payout_minor', 'net_profit_minor', 'sample_stddev_payout_multiple',
                'maximum_drawdown_minor', 'benchmark_percent', 'benchmark_gap_percentage_points', 'confidence_intervals')}
            result.update({'data_completeness': stats['progress']['data_completeness'],
                           'missing_records': stats['progress']['missing_records'],
                           'analysis_seconds': time.perf_counter() - before})
            results.append(result)
            event('checkpoint_validated', through_round=end, analysis_seconds=result['analysis_seconds'])
            previous = end
        (output / 'replay.json').write_text(json.dumps(manifest, indent=2) + '\n')
        export_records(store, EXPERIMENT, output / 'records.csv', format='csv')
        # The JSON export includes provenance and the full cumulative P/L path is in the final checkpoint report.
        export_records(store, EXPERIMENT, output / 'records.json', format='json')
        summary = {'generated_at': utcnow(), 'evidence_kind': 'synthetic', 'game_spins_performed': 0,
                   'experiment_id': EXPERIMENT, 'configuration_id': CONFIGURATION,
                   'benchmark_percent': '98.08', 'seed': seed, 'rounds': rounds,
                   'distribution': {'payout_multipliers': MULTIPLIERS, 'weights': WEIGHTS,
                                    'toy_expected_rtp_percent': '95',
                                    'description': 'Invented software-test distribution, NOT Fortune Chests payout rules.'},
                   'elapsed_seconds': time.perf_counter() - started,
                   'ingestion_seconds': ingestion_seconds,
                   'offline_ingestion_records_per_second': rounds / ingestion_seconds,
                   'live_records_per_second': None, 'live_estimated_remaining_seconds': None,
                   'checkpoints': results,
                   'limitations': ['All rows are synthetic; no evidence about actual game returns or volatility.',
                       '98.08% is a comparison reference, not the expectation of this toy generator.',
                       'Intervals are conditional on the independent-draw toy model and are not simultaneous checkpoint intervals.',
                       'Synthetic processing speed cannot estimate browser/game throughput.',
                       'No real game timestamps, bonus mechanics, or finality are simulated.']}
        (output / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
        event('completed', rounds=rounds, elapsed_seconds=summary['elapsed_seconds'])
        return summary
    finally:
        store.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--rounds', type=int, default=20000)
    parser.add_argument('--seed', type=int, default=20261221)
    parser.add_argument('--resamples', type=int, default=2000)
    args = parser.parse_args(argv)
    result = run_scale(**vars(args))
    print(json.dumps({key: result[key] for key in ('evidence_kind', 'rounds', 'elapsed_seconds', 'ingestion_seconds')}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
