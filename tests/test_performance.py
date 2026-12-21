"""Synthetic accounting fixtures and credential boundary tests; never real API evidence."""
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

from fortune_chests.models import DataError
from fortune_chests.orchestration.security import redact,credential_found,load_environment,safe_package
from fortune_chests.orchestration.performance import Performance,usage_summary,pricing_file

AVAILABLE=all(importlib.util.find_spec(x) for x in ('langgraph','jsonschema','openai'))


class SecurityTests(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def test_redaction_preserves_token_counts_and_removes_known_credentials(self):
        secret='sk-'+'s'*40
        with patch.dict(os.environ,{'OPENAI_API_KEY':secret}):
            value=redact({'message':'failure '+secret,'api_key':secret,'input_tokens':20})
            self.assertNotIn(secret,json.dumps(value));self.assertEqual(value['input_tokens'],20)
    def test_explicit_environment_file_has_no_shell_execution(self):
        path=self.root/'private.env';path.write_text('OPENAI_MODEL="test-model"\nOPENAI_API_KEY="TEST_PLACEHOLDER_ONLY"\n')
        with patch.dict(os.environ,{},clear=True):
            names=load_environment(path)
            self.assertEqual(names,['OPENAI_API_KEY','OPENAI_MODEL'])
            self.assertEqual(os.environ['OPENAI_MODEL'],'test-model')
        path.write_text('OPENAI_MODEL=$(touch unexpected)\n')
        with self.assertRaises(DataError):load_environment(path)
        self.assertFalse((self.root/'unexpected').exists())
    def test_environment_file_rejects_unknown_settings(self):
        path=self.root/'private.env';path.write_text('PATH=untrusted\n')
        with self.assertRaises(DataError):load_environment(path)
    def test_safe_package_excludes_private_configuration_and_work_tree(self):
        project=self.root/'project';(project/'work').mkdir(parents=True)
        (project/'README.md').write_text('Public documentation')
        (project/'work/openai.env').write_text('OPENAI_API_KEY=PRIVATE_PLACEHOLDER')
        (project/'.env').write_text('OPENAI_API_KEY=PRIVATE_PLACEHOLDER')
        (project/'credentials.json').write_text('PRIVATE_PLACEHOLDER')
        archive=self.root/'result.zip';safe_package(project,archive)
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(z.namelist(),['project/README.md'])
    def test_packaging_rejects_credential_in_public_file_before_writing_zip(self):
        project=self.root/'project';project.mkdir()
        secret='sk-'+'z'*40
        (project/'README.md').write_text('Mistaken credential '+secret)
        archive=self.root/'result.zip'
        with self.assertRaises(DataError):safe_package(project,archive)
        self.assertFalse(archive.exists())


class PerformanceTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.pricing={'models':['TEST_MODEL'],'service_tier':'default','input_usd_per_million':'1',
            'cached_input_usd_per_million':'0.1','output_usd_per_million':'5',
            'verified_on':'SYNTHETIC_UNIT_TEST_METADATA','source_url':'https://developers.openai.com/api/docs/pricing'}
        self.metrics=Performance(self.db,self.pricing)
    def tearDown(self):self.db.close()
    def call(self,name='attempt',real=True,**overrides):
        self.metrics.event('test',1,'started',{'attempt_id':name,'real_api':real,'model_requested':'TEST_MODEL'})
        self.metrics.event('test',1,'completed',{'attempt_id':name,'seconds':.25,'model_returned':'TEST_MODEL',
            'service_tier':'default','input_tokens':1000,'cached_input_tokens':200,'output_tokens':100,'reasoning_output_tokens':20,**overrides})
    def test_cost_uses_decimal_and_separates_cached_input(self):
        self.call();result=self.metrics.snapshot('test')
        self.assertEqual(result['estimated_api_cost_usd'],'0.00132')
        self.assertEqual(result['real_api_requests'],1)
        self.assertEqual(result['input_tokens'],1000)
    def test_injected_client_is_never_real_execution_or_billed_usage(self):
        self.call(real=False);result=self.metrics.snapshot('test')
        self.assertEqual(result['real_api_requests'],0)
        self.assertEqual(result['injected_client_requests'],1)
        self.assertIsNone(result['estimated_api_cost_usd'])
    def test_api_error_counts_request_and_withholds_unknown_total_cost(self):
        self.metrics.event('test',1,'started',{'attempt_id':'failed','real_api':True,'model_requested':'TEST_MODEL'})
        self.metrics.event('test',1,'api_error',{'attempt_id':'failed','seconds':.2,'http_status':401})
        result=self.metrics.snapshot('test')
        self.assertEqual(result['real_api_requests'],1);self.assertEqual(result['api_errors'],1)
        self.assertIsNone(result['input_tokens']);self.assertIsNone(result['estimated_api_cost_usd'])
    def test_missing_usage_unknown_model_or_non_default_tier_has_no_cost(self):
        for update in ({'output_tokens':None},{'model_returned':'OTHER_MODEL'},{'service_tier':'priority'}):
            self.call(name=str(len(self.db.execute('SELECT * FROM agent_api_requests').fetchall())),**update)
            self.assertIsNone(self.metrics.snapshot('test')['estimated_api_cost_usd'])
    def test_metrics_persist_across_counter_objects(self):
        self.call();other=Performance(self.db,self.pricing)
        self.assertEqual(other.snapshot('test')['real_api_requests'],1)
    def test_incomplete_response_usage_is_preserved(self):
        self.metrics.event('test',1,'started',{'attempt_id':'incomplete','real_api':True,'model_requested':'TEST_MODEL'})
        self.metrics.event('test',1,'incomplete',{'attempt_id':'incomplete','seconds':.1,'input_tokens':1000,'cached_input_tokens':0,
            'output_tokens':200,'model_returned':'TEST_MODEL','service_tier':'default'})
        result=self.metrics.snapshot('test')
        self.assertEqual(result['completed_real_responses'],0)
        self.assertEqual(result['output_tokens'],200)
        self.assertEqual(result['estimated_api_cost_usd'],'0.002')
    def test_usage_extraction_handles_sdk_and_missing_fields(self):
        response=SimpleNamespace(usage=SimpleNamespace(input_tokens=10,output_tokens=2,
                    input_tokens_details=SimpleNamespace(cached_tokens=0),output_tokens_details=SimpleNamespace(reasoning_tokens=0)))
        self.assertEqual(usage_summary(response)['input_tokens'],10)
        self.assertIsNone(usage_summary(SimpleNamespace())['input_tokens'])
    def test_pricing_metadata_requires_verified_source_and_finite_rates(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'price.json';path.write_text(json.dumps(self.pricing))
            self.assertEqual(pricing_file(path)['models'],['TEST_MODEL'])
            path.write_text(json.dumps({**self.pricing,'input_usd_per_million':'NaN'}))
            with self.assertRaises(DataError):pricing_file(path)


@unittest.skipUnless(AVAILABLE,'install orchestration extras for real-controller accounting tests')
class ControllerAccountingTests(unittest.TestCase):
    def test_provider_schema_projection_retains_strictness_and_host_constraints(self):
        from fortune_chests.orchestration.controllers import provider_tools
        from fortune_chests.orchestration.schema import TOOLS
        projected=provider_tools()
        self.assertNotIn('uniqueItems',json.dumps(projected))
        self.assertIn('uniqueItems',json.dumps(TOOLS))
        self.assertTrue(all(t['strict'] for t in projected))
    def test_completed_mock_response_is_recorded_before_tool_parse_failure(self):
        from fortune_chests.orchestration.controllers import OpenAIController
        events=[]
        response=SimpleNamespace(status='completed',output=[],usage=SimpleNamespace(input_tokens=2,output_tokens=1))
        controller=OpenAIController(client=SimpleNamespace(responses=SimpleNamespace(create=lambda **_:response)),model='TEST_MODEL')
        controller.request_recorder=lambda state,event,data:events.append((event,data))
        with self.assertRaises(DataError):controller.decide({'request':'Analyze 200 Fortune Chests demo spins'},{})
        self.assertEqual([e[0] for e in events],['started','completed'])
        self.assertFalse(events[0][1]['real_api'])
        self.assertEqual(events[1][1]['output_tokens'],1)
    def test_credential_in_request_is_rejected_before_network(self):
        from fortune_chests.orchestration.controllers import OpenAIController
        def forbidden(**_):raise AssertionError('Network must not be called')
        controller=OpenAIController(client=SimpleNamespace(responses=SimpleNamespace(create=forbidden)),model='TEST_MODEL')
        with patch.dict(os.environ,{'OPENAI_API_KEY':'sk-'+'q'*40}):
            with self.assertRaises(DataError):controller.decide({'request':'Analyze 200 Fortune Chests demo spins '+os.environ['OPENAI_API_KEY']},{})
