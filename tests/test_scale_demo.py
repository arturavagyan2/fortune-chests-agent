"""Synthetic scale tests; no browser or provider outcomes are generated."""
import json
from pathlib import Path
import tempfile
import unittest

from fortune_chests.models import DataError
from fortune_chests.replay import replay_manifest
from fortune_chests.scale_demo import CONFIGURATION, EXPERIMENT, run_scale, synthetic_records
from fortune_chests.store import Store

class SyntheticScaleTests(unittest.TestCase):
    def test_seed_and_scope_are_explicit(self):
        rows=synthetic_records(100,7)
        self.assertEqual(rows,synthetic_records(100,7))
        self.assertNotEqual(rows,synthetic_records(100,8))
        self.assertEqual([r['round_number'] for r in rows],list(range(1,101)))
        self.assertTrue(all(r['configuration_id']==CONFIGURATION and 'SYNTHETIC' in r['time_display_raw'] for r in rows))
    def test_invalid_scale_is_rejected(self):
        for n in (0,-1,20001,True):
            with self.assertRaises(DataError):synthetic_records(n,1)
        with self.assertRaises(DataError):synthetic_records(5,'1')
    def test_checkpoint_replay_exports_and_configuration_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'scale'
            summary=run_scale(root,rounds=500,seed=7,resamples=100)
            self.assertEqual([r['round_count'] for r in summary['checkpoints']],[200,500])
            self.assertTrue(all(r['data_completeness']==1 for r in summary['checkpoints']))
            self.assertIsNone(summary['live_records_per_second'])
            store=Store(Path(d)/'replay.sqlite')
            try:
                replay_manifest(store,root/'replay.json');replay_manifest(store,root/'replay.json')
                self.assertEqual(len(store.records(EXPERIMENT)),500)
                self.assertEqual(store.experiment(EXPERIMENT)['evidence_kind'],'synthetic')
                self.assertEqual(store.experiment(EXPERIMENT)['benchmark_percent'],'98.08')
            finally:store.close()
            exported=json.loads((root/'records.json').read_text())
            self.assertEqual(len(exported['records']),500)
            self.assertTrue(all(r['evidence_kind']=='synthetic' for r in exported['records']))
            self.assertTrue((root/'operations.jsonl').read_text().strip())
            with self.assertRaises(FileExistsError):run_scale(root,rounds=200,resamples=100)
    def test_inference_settings_rejected_before_writing(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'scale'
            with self.assertRaises(DataError):run_scale(root,rounds=200,resamples=10001)
            self.assertFalse(root.exists())
