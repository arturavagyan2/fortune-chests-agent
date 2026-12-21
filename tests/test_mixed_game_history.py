"""Synthetic regression cases for the mixed-game History observed in the live pilot."""
from pathlib import Path
import tempfile
import unittest
from fortune_chests.observer import ObserverRunner,OperatorState,Snapshot
from fortune_chests.store import Store,utcnow

HEADER='<table id="table"><tr>'+''.join('<th>'+x+'</th>' for x in ('GAME','CURRENCY','SESSION','TIME','ROUNDS','BET','WIN','REPLAY'))+'</tr>'
def row(game,session='EXPECTED',bet='0,05 €'):
    return '<tr>'+''.join('<td>'+str(x)+'</td>' for x in (game,'EUR',session,'SYNTHETIC time',1,bet,'0,00 €','Replay'))+'</tr>'

class MixedGameHistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=Store(Path(self.tmp.name)/'ledger.sqlite')
        self.store.create_experiment('test',configuration_id='synthetic',evidence_kind='synthetic',target_spins=1)
        self.store.declare_session('test','EXPECTED',first_round=1,expected_last_round=1,bounds_evidence='SYNTHETIC range')
        self.runner=ObserverRunner(self.store,'test',mode='local_fixture',min_interval_seconds=0)
    def tearDown(self):self.store.close();self.tmp.cleanup()
    def accept(self,rows):
        state=OperatorState('EXPECTED','synthetic','ready',1,1,'SYNTHETIC settled')
        return self.runner.accept(Snapshot(HEADER+rows+'</table>',state,utcnow(),.1))
    def test_other_game_is_excluded_and_audited_with_raw_provenance(self):
        result=self.accept(row('Fortune Chests')+row('OTHER SYNTHETIC GAME','OTHER'))
        self.assertEqual(result['inserted'],1)
        self.assertEqual(result['ignored_other_game_rows'],1)
        self.assertEqual(self.runner.metrics()['ignored_other_game_rows'],1)
        self.assertEqual(self.store.records('test')[0]['session_id'],'EXPECTED')
        self.assertTrue(self.store.validate('test')['valid_complete_sample'])
        self.assertIn('OTHER SYNTHETIC GAME',self.store.db.execute("SELECT content FROM sources WHERE locator='observer_raw_capture'").fetchone()[0])
    def test_other_session_of_same_game_is_not_silently_filtered(self):
        result=self.accept(row('Fortune Chests')+row('Fortune Chests','OTHER'))
        self.assertEqual(result['errors'],1)
        self.assertEqual(len(self.store.records('test')),0)
    def test_only_other_game_rows_do_not_satisfy_target(self):
        result=self.accept(row('OTHER SYNTHETIC GAME'))
        self.assertEqual(result['errors'],1)
        self.assertFalse(self.store.validate('test')['valid_complete_sample'])
    def test_invalid_selected_game_row_still_rejects_entire_capture(self):
        result=self.accept(row('Fortune Chests',bet='not money')+row('OTHER SYNTHETIC GAME'))
        self.assertEqual(result['errors'],1)
        self.assertEqual(len(self.store.records('test')),0)
