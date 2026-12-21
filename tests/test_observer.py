"""All generated game values below are SYNTHETIC test fixtures."""
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import importlib.util
import fcntl
import json
import os
from pathlib import Path
import tempfile
import unittest

from fortune_chests.live import Authorization
from fortune_chests.models import DataError
from fortune_chests.observer import (ObserverRunner, OperatorState, Snapshot,
    PlaywrightHistorySource, ObservationPaused, read_operator_state)
from fortune_chests.observe import fixture_server, launch_chrome, operator_mark
from fortune_chests.store import Store, utcnow


ROOT = Path(__file__).resolve().parents[1]


def synthetic_html(numbers, payouts=None, session="TEST_SESSION"):
    payouts = payouts or [0] * len(numbers)
    header = '<table id="table"><tr>' + ''.join('<th>'+h+'</th>' for h in ['GAME','CURRENCY','SESSION','TIME','ROUNDS','BET','WIN','REPLAY']) + '</tr>'
    rows = []
    for i, (n, p) in enumerate(zip(numbers, payouts)):
        merged = ''.join(f'<td rowspan="{len(numbers)}">{v}</td>' for v in ['Fortune Chests','EUR',session]) if i == 0 else ''
        rows.append('<tr>'+merged+f'<td>SYNTHETIC time {n}</td><td>{n}</td><td>0,05 €</td><td>{p//100},{p%100:02} €</td><td>Replay</td></tr>')
    return header+''.join(rows)+'</table>'


def state(n=1, phase="ready", session="TEST_SESSION"):
    return OperatorState(session, 'synthetic_fixture', phase, n, n if phase == 'ready' else max(0,n-1), 'SYNTHETIC operator test attestation')


class FakeSource:
    mode = "local_fixture"
    def __init__(self, html):
        self.html = html
        self.calls = 0
    def capture(self, st):
        self.calls += 1
        return Snapshot(self.html, st, utcnow(), .02)


class ObserverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name)/'ledger.sqlite')
        self.store.create_experiment('test', configuration_id='synthetic_fixture', evidence_kind='synthetic')
        self.store.declare_session('test','TEST_SESSION',first_round=1,expected_last_round=1,bounds_evidence='SYNTHETIC bounds')
    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()
    def runner(self, **kwargs):
        return ObserverRunner(self.store,'test',mode='local_fixture',min_interval_seconds=0,**kwargs)
    def accept(self, runner, html, st=None):
        return runner.accept(Snapshot(html,st or state(),utcnow(),.02))

    def test_incremental_duplicates_and_raw_provenance(self):
        r=self.runner()
        self.assertEqual(self.accept(r,synthetic_html([1]))['inserted'],1)
        self.assertEqual(self.accept(r,synthetic_html([1]))['duplicates'],1)
        self.assertEqual(self.accept(r,synthetic_html([2,1]),state(2))['inserted'],1)
        self.assertEqual(self.store.progress('test')['completed_rounds'],2)
        raw=self.store.db.execute("SELECT content FROM sources WHERE locator='observer_raw_capture'").fetchone()[0]
        self.assertIn('rowspan',raw)
        self.assertIn('raw_source:',self.store.provenance(self.store.records('test')[0]['id'])[0]['locator'])

    def test_missing_round_pauses_without_reconstruction(self):
        r=self.runner()
        result=r.run(FakeSource(synthetic_html([3])),lambda:state(3),max_polls=2)
        self.assertEqual(result['status'],'paused')
        self.assertEqual(result['progress']['missing_records'],2)
        self.assertEqual(len(self.store.records('test')),1)
        self.assertIsNone(result['estimated_remaining_seconds'])

    def test_second_observer_cannot_collect_concurrently(self):
        path = self.store.db.execute('PRAGMA database_list').fetchone()[2]
        with open(path + '.observer.lock', 'a') as lease:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            source = FakeSource(synthetic_html([1]))
            result = self.runner().run(source, lambda: state(), max_polls=1)
            self.assertEqual(result['status'], 'paused')
            self.assertEqual(source.calls, 0)

    def test_bonus_defers_then_explicit_settlement_commits(self):
        self.accept(self.runner(),synthetic_html([1]))
        source=FakeSource(synthetic_html([2,1],[20,0]))
        pending=self.runner().run(source,lambda:state(2,'bonus'),max_polls=1)
        self.assertEqual(source.calls,0)
        self.assertEqual(len(self.store.records('test')),1)
        self.assertFalse(pending['progress']['coverage_complete'])
        completed=self.runner().run(source,lambda:state(2),max_polls=1)
        self.assertTrue(completed['progress']['coverage_complete'])
        self.assertEqual(self.store.records('test')[1]['payout_minor'],20)
        self.assertEqual(completed['progress']['unresolved_extraction_errors'],0)

    def test_unknown_phase_not_inferred_ready(self):
        result=self.runner().run(FakeSource(synthetic_html([1])),lambda:state(1,'unknown'),max_polls=1)
        self.assertEqual(len(self.store.records('test')),0)
        self.assertEqual(result['progress']['unresolved_extraction_errors'],1)

    def test_session_change_pauses_until_declared(self):
        result=self.runner().run(FakeSource(synthetic_html([1],session='OTHER')),lambda:state(session='OTHER'),max_polls=1)
        self.assertEqual(result['status'],'paused')
        self.assertEqual(len(self.store.records('test')),0)
        self.store.declare_session('test','OTHER',first_round=1,expected_last_round=1,bounds_evidence='SYNTHETIC verified new session')
        result=self.runner().run(FakeSource(synthetic_html([1],session='OTHER')),lambda:state(session='OTHER'),max_polls=1)
        self.assertEqual(result['unique_records_added'],1)

    def test_configuration_change_cannot_mix(self):
        st=replace(state(),configuration_id='other_configuration')
        result=self.runner().run(FakeSource(synthetic_html([1])),lambda:st,max_polls=1)
        self.assertEqual(result['status'],'paused')
        self.assertEqual(len(self.store.records('test')),0)

    def test_unknown_session_blocks_previously_complete_report(self):
        self.accept(self.runner(), synthetic_html([1]))
        self.assertTrue(self.store.progress('test')['coverage_complete'])
        result = self.runner().run(FakeSource(''), lambda: state(session='UNDECLARED'), max_polls=1)
        self.assertEqual(result['status'], 'paused')
        self.assertFalse(result['progress']['coverage_complete'])
        self.assertEqual(result['capture_errors'], 1)

    def test_unreadable_operator_file_blocks_complete_report(self):
        self.accept(self.runner(), synthetic_html([1]))
        def invalid():
            raise ValueError('private malformed content must not be logged')
        result = self.runner().run(FakeSource(''), invalid, max_polls=1)
        self.assertEqual(result['status'], 'paused')
        self.assertFalse(result['progress']['coverage_complete'])
        self.assertEqual(result['capture_errors'], 1)

    def test_incomplete_row_quarantined(self):
        bad=synthetic_html([1]).replace('<td>0,05 €</td>','')
        result=self.runner().run(FakeSource(bad),lambda:state(),max_polls=1)
        self.assertEqual(result['capture_errors'],1)
        self.assertFalse(self.store.validate('test')['valid_complete_sample'])
        self.assertEqual(len(self.store.records('test')),0)

    def test_conflicting_history_cannot_overwrite(self):
        self.accept(self.runner(),synthetic_html([1]))
        result=self.runner().run(FakeSource(synthetic_html([1],[999])),lambda:state(),max_polls=1)
        self.assertEqual(result['status'],'paused')
        self.assertEqual(self.store.records('test')[0]['payout_minor'],0)

    def test_recover_crash_after_commit_before_cursor(self):
        old=self.runner()
        capture=self.accept(old,synthetic_html([1]))
        with self.store.db:
            self.store.db.execute("UPDATE observer_captures SET status='processing',outcome_json=NULL WHERE id=?",(capture['capture_id'],))
        recovered=self.runner().recover()
        self.assertEqual(recovered[0]['duplicates'],1)
        self.assertEqual(len(self.store.records('test')),1)
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM observer_captures WHERE status='processing'").fetchone()[0],0)

    def test_interrupt_and_resume_no_duplicate_rounds(self):
        class Interrupt(FakeSource):
            def capture(self,st):
                if self.calls: raise KeyboardInterrupt
                return super().capture(st)
        result=self.runner().run(Interrupt(synthetic_html([1])),lambda:state(),max_polls=3)
        self.assertEqual(result['status'],'interrupted')
        resumed=self.runner().run(FakeSource(synthetic_html([1])),lambda:state(),max_polls=1)
        self.assertEqual(resumed['duplicate_records'],1)
        self.assertEqual(resumed['progress']['completed_rounds'],1)

    def test_capture_failure_logged_and_blocks_completeness(self):
        self.accept(self.runner(),synthetic_html([1]))
        class Failed(FakeSource):
            def capture(self,st): raise TimeoutError('secret URL?sign=do-not-log')
        log=Path(self.tmp.name)/'ops.jsonl'
        result=self.runner(log_path=log).run(Failed(''),lambda:state(),max_polls=1)
        self.assertEqual(result['capture_errors'],1)
        self.assertFalse(result['progress']['coverage_complete'])
        self.assertNotIn('sign=',log.read_text())
        self.assertTrue(all(json.loads(line)['event'] for line in log.read_text().splitlines()))

    def test_operator_state_change_during_capture_discards(self):
        calls=[]
        def provider():
            calls.append(1)
            return state() if len(calls)==1 else state(2,'in_progress')
        result=self.runner().run(FakeSource(synthetic_html([1])),provider,max_polls=1)
        self.assertEqual(result['status'],'paused')
        self.assertEqual(len(self.store.records('test')),0)

    def test_fixture_metrics_never_claim_game_timing_or_eta(self):
        st=replace(state(),round_durations={'1':3.0})
        result=self.runner().run(FakeSource(synthetic_html([1])),lambda:st,max_polls=1)
        self.assertEqual(result['extraction_latency_seconds_mean'],.02)
        self.assertIsNone(result['average_settled_round_duration_seconds'])
        self.assertIsNone(result['estimated_remaining_seconds'])

    def test_invalid_operator_counter_and_unsafe_rate_rejected(self):
        with self.assertRaises(DataError): replace(state(),settled_through_round=2).validate()
        with self.assertRaises(DataError): ObserverRunner(self.store,'test',mode='live',min_interval_seconds=.1)

    def test_marking_is_atomic_and_does_not_initiate_spins(self):
        path=Path(self.tmp.name)/'operator.json'
        path.write_text(json.dumps(asdict(state())))
        operator_mark(path,'start',2,'SYNTHETIC before manual spin')
        self.assertEqual(read_operator_state(path).phase,'in_progress')
        operator_mark(path,'bonus',2,'SYNTHETIC bonus displayed')
        self.assertEqual(read_operator_state(path).phase,'bonus')
        operator_mark(path,'settled',2,'SYNTHETIC final ready confirmation')
        result=read_operator_state(path)
        self.assertEqual(result.settled_through_round,2)
        self.assertIn('2',result.round_durations)


@unittest.skipUnless(os.environ.get('FC_BROWSER_TESTS') == '1','set FC_BROWSER_TESTS=1 for real Playwright browser tests')
class RealPlaywrightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.p=sync_playwright().start()
        cls.browser=launch_chrome(cls.p,headed=True)
    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.p.stop()
    def make_source(self,page,base):
        return PlaywrightHistorySource(page,authorization=Authorization(base,'LOCAL FIXTURE ONLY',datetime.now(timezone.utc)+timedelta(minutes=5)),allowed_origin=base,mode='local_fixture',refresh=True,timeout_ms=1000,stability_seconds=.01)

    def test_actual_capture_through_real_browser_and_existing_parser(self):
        from fortune_chests.history import parse_html
        with fixture_server((ROOT/'evidence/history-rounds-4-5.html').read_text()) as (base,_):
            page=self.browser.new_page()
            try:
                page.goto(base+'/historye/index.html')
                source=self.make_source(page,base)
                snapshot=source.capture(OperatorState('SESSION_A','demo_loaded_9808_v1_1','ready',5,5,'actual captured HTML replay only'))
                self.assertEqual([s.round_number for s,_ in parse_html(snapshot.html).records],[5,4])
                self.assertGreater(snapshot.extraction_seconds,0)
            finally: page.close()

    def test_rate_and_access_responses_stop_without_retry(self):
        with fixture_server(synthetic_html([1])) as (base,payload):
            page=self.browser.new_page()
            try:
                for code in [401,403,429]:
                    payload['status']=200
                    page.goto(base+'/historye/index.html')
                    source=self.make_source(page,base)
                    payload['status']=code
                    with self.assertRaises(ObservationPaused): source.capture(state())
                    self.assertEqual(source.blocked_status,code)
            finally: page.close()

    def test_wrong_path_stops(self):
        with fixture_server(synthetic_html([1])) as (base,_):
            page=self.browser.new_page()
            try:
                page.goto(base+'/unexpected')
                with self.assertRaises(ObservationPaused): self.make_source(page,base).capture(state())
            finally: page.close()

    def test_real_browser_incremental_synthetic_winner_and_bonus(self):
        with tempfile.TemporaryDirectory() as tmp, fixture_server(synthetic_html([1])) as (base,payload):
            store=Store(Path(tmp)/'ledger.sqlite')
            page=self.browser.new_page()
            try:
                store.create_experiment('browser',configuration_id='synthetic_fixture',evidence_kind='synthetic')
                store.declare_session('browser','TEST_SESSION',first_round=1,expected_last_round=1,bounds_evidence='SYNTHETIC browser test')
                page.goto(base+'/historye/index.html')
                source=self.make_source(page,base)
                def run(st):
                    return ObserverRunner(store,'browser',mode='local_fixture',min_interval_seconds=0).run(source,lambda:st,max_polls=1)
                self.assertEqual(run(state())['unique_records_added'],1)
                payload['html']=synthetic_html([2,1],[50,0])
                self.assertEqual(run(state(2,'bonus'))['unique_records_added'],0)
                result=run(state(2))
                self.assertTrue(result['progress']['coverage_complete'])
                self.assertEqual(store.records('browser')[1]['payout_minor'],50)
            finally:
                page.close()
                store.close()


if __name__ == '__main__': unittest.main()
