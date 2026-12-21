"""Presentation regressions. Synthetic fixtures, no real model/network calls."""
from dataclasses import replace
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from fortune_chests.models import DataError
from fortune_chests.presentation.data import Dataset,PROJECT,registered_sources,load_bundle,prefix_view,public_result,records_csv,register_provider

class PresentationDataTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def bundle(self,index=3,partial=False):return load_bundle(registered_sources()[index],self.root,allow_incomplete=partial)
    def test_provenance_cannot_relabel_synthetic_as_observed(self):
        source=replace(registered_sources()[3],origin='observed')
        with self.assertRaises(DataError):load_bundle(source,self.root)
    def test_observed_gap_blocks_default_stats_and_prefix_replay(self):
        bundle=self.bundle(2)
        self.assertEqual(bundle['report']['validation']['progress']['missing_records'],2)
        self.assertIsNone(bundle['report']['statistics'])
        with self.assertRaises(DataError):prefix_view(bundle,1)
        subset=self.bundle(2,True)
        self.assertEqual(subset['report']['statistics']['round_count'],3)
        self.assertIsNone(subset['report']['statistics']['confidence_intervals']['rtp_percent'])
    def test_zero_and_valid_prefix_never_invent_records(self):
        bundle=self.bundle()
        self.assertIsNone(prefix_view(bundle,0))
        self.assertEqual(prefix_view(bundle,50)['statistics']['round_count'],50)
        self.assertFalse(prefix_view(bundle,50)['statistics']['target_complete'])
        for bad in (-1,201,True):
            with self.assertRaises(DataError):prefix_view(bundle,bad)
    def test_exports_carry_provenance_and_configuration(self):
        b=self.bundle();value=json.loads(public_result(b,b['report']))
        self.assertEqual(value['origin'],'SYNTHETIC EXPERIMENT')
        self.assertIn('synthetic',records_csv(b))
        self.assertIn('configuration_id',records_csv(b).splitlines()[0])
    def test_provider_registration_requires_attestation_and_reference(self):
        raw=(PROJECT/'evidence/synthetic-agent-200/capture.json').read_bytes()
        args=dict(output_dir=self.root,configuration_id='SYNTHETIC_AGENT_200',benchmark_percent='98.08',first_round=1,last_round=200,session_id='SYNTHETIC_AGENT_SESSION',reference='SYNTHETIC PROVIDER REGISTRATION TEST ONLY',final_settlement_confirmed=False)
        with self.assertRaises(DataError):register_provider(raw,**args)
        args['final_settlement_confirmed']=True;args['reference']=''
        with self.assertRaises(DataError):register_provider(raw,**args)
    def test_provider_wrapper_is_separate_and_does_not_fill_gaps(self):
        # Generated input is exclusively a unit fixture; the registration path itself is under test.
        rows=json.loads((PROJECT/'evidence/synthetic-agent-200/capture.json').read_text())
        source=register_provider(json.dumps(rows[:1]),output_dir=self.root,configuration_id='SYNTHETIC_AGENT_200',benchmark_percent='96.08',first_round=1,last_round=2,session_id='SYNTHETIC_AGENT_SESSION',reference='SYNTHETIC PROVIDER INTAKE UNIT FIXTURE; not actual supplied outcomes',final_settlement_confirmed=True)
        b=load_bundle(source,self.root/'views')
        self.assertEqual(source.origin,'provider');self.assertEqual(b['experiment']['benchmark_percent'],'96.08')
        self.assertEqual(b['report']['validation']['progress']['missing_records'],1)
        self.assertIsNone(b['report']['statistics'])
    def test_saved_report_wrong_configuration_is_rejected(self):
        for field,value in (('configuration_id','OTHER'),('total_payout_minor',999999)):
            b=self.bundle();fake=self.root/'wrong.json';data=b['report'];data['statistics'][field]=value;fake.write_text(json.dumps(data))
            with self.assertRaises(DataError):load_bundle(replace(registered_sources()[3],report_path=str(fake)),self.root)
    def test_live_source_requires_host_operator_state(self):
        with self.assertRaises(DataError):replace(registered_sources()[3],live_config='private.json').validate()
    def test_download_redacts_configured_secret(self):
        b=self.bundle();secret='sk-'+'z'*40
        with patch.dict(os.environ,{'OPENAI_API_KEY':secret}):
            b['experiment']['test_note']=secret
            self.assertNotIn(secret,public_result(b,b['report']))

@unittest.skipUnless(importlib.util.find_spec('streamlit'),'install presentation extras')
class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from streamlit.testing.v1 import AppTest
        cls.AppTest=AppTest
    def app(self):return self.AppTest.from_file(str(PROJECT/'streamlit_app.py'),default_timeout=60).run()
    def test_dashboard_default_values_match_saved_engine_report(self):
        a=self.app();self.assertEqual(list(a.exception),[])
        values={m.label:m.value for m in a.metric}
        self.assertEqual(values['COMPLETED RECORDS'],'20,000');self.assertEqual(values['EMPIRICAL RTP'],'94.955%')
        self.assertIn('$-5.045',values['NET / $100'])
    def test_incomplete_source_never_appears_complete(self):
        a=self.app();a.selectbox(key='source_choice').select('historical').run()
        self.assertEqual(list(a.exception),[])
        values={m.label:m.value for m in a.metric};self.assertEqual(values['SOURCE COMPLETENESS'],'60.0%');self.assertEqual(values['EMPIRICAL RTP'],'—')
        self.assertTrue(a.warning)
    def test_zero_replay_has_no_rtp_or_returns(self):
        a=self.app();a.slider(key='cursor_synthetic_scale').set_value(0).run()
        self.assertEqual(list(a.exception),[])
        values={m.label:m.value for m in a.metric};self.assertEqual(values['COMPLETED RECORDS'],'0');self.assertEqual(values['EMPIRICAL RTP'],'—')
    def test_real_mode_missing_key_never_switches_to_offline(self):
        with patch.dict(os.environ,{'FC_ENV_FILE':'/nonexistent/presentation.env','OPENAI_API_KEY':''}):
            a=self.app();self.assertEqual(list(a.exception),[])
            self.assertEqual(next(s for s in a.selectbox if s.label=='Execution mode').value,'Offline policy · no model calls')
            next(s for s in a.selectbox if s.label=='Execution mode').select('Real LLM · OpenAI').run()
            modes=[s.value for s in a.selectbox if s.label=='Execution mode'];self.assertEqual(modes,['Real LLM · OpenAI'])
            self.assertTrue(next(b for b in a.button if b.label=='Run agent →').disabled)

@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ('langgraph','jsonschema','openai')),'install orchestration extras')
class WorkerTests(unittest.TestCase):
    def test_offline_background_job_reuses_existing_graph_and_reports_mode(self):
        from fortune_chests.presentation.jobs import start_job
        with tempfile.TemporaryDirectory() as d:
            root=start_job(registered_sources()[3],'Analyze 200 Fortune Chests demo spins from the selected dataset and report evidence limitations.','offline',d)
            deadline=time.monotonic()+30
            while time.monotonic()<deadline:
                data=json.loads((root/'status.json').read_text())
                if data['status']!='running':break
                time.sleep(.05)
            self.assertEqual(data['status'],'target_complete')
            result=json.loads(Path(data['report_path']).read_text());self.assertFalse(result['real_llm_execution'])
            self.assertEqual(data['performance']['real_api_requests'],0)
    def test_live_workflow_is_host_gated(self):
        from fortune_chests.presentation.jobs import start_job
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(DataError):start_job(registered_sources()[3],'Analyze 200 Fortune Chests demo spins.','offline',d,permit_live=True)
