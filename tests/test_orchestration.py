"""LangGraph tests. Generated datasets are SYNTHETIC; mocked API is not real LLM execution."""
import importlib.util
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

AVAILABLE=all(importlib.util.find_spec(x) for x in ('langgraph','jsonschema','openai'))
if AVAILABLE:
    from fortune_chests.orchestration.controllers import OfflineController,OpenAIController,validate_request
    from fortune_chests.orchestration.graph import ExperimentAgent
    from fortune_chests.orchestration.runtime import Runtime,Source
    from fortune_chests.orchestration.schema import TOOLS
    from fortune_chests.models import DataError
    from fortune_chests.store import Store

ROOT=Path(__file__).resolve().parents[1]
REQUEST='Analyze 4 Fortune Chests demo spins, evaluate returns per $100 wagered and generate an experimental report.'


@unittest.skipUnless(AVAILABLE,'install the orchestration extra for LangGraph tests')
class OrchestrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.store=Store(self.root/'ledger.sqlite')
        self.agents=[]
    def tearDown(self):
        for agent in self.agents: agent.close()
        self.store.close();self.temp.cleanup()
    def manifest(self,name='main',numbers=None,target=4):
        numbers=list(range(1,target+1)) if numbers is None else numbers
        directory=self.root/name;directory.mkdir()
        rows=[{'game':'Fortune Chests','configuration_id':'SYNTHETIC_CONFIGURATION','session_id':'SYNTHETIC_SESSION','round_number':n,'currency':'EUR',
               'wager_minor':5,'payout_minor':10 if n%2==0 else 0,'time_display_raw':f'SYNTHETIC private timestamp {n}'} for n in numbers]
        (directory/'capture.json').write_text(json.dumps(rows))
        manifest={'experiment':{'experiment_id':'fixture','configuration_id':'SYNTHETIC_CONFIGURATION',
                   'evidence_kind':'synthetic','target_spins':target,'benchmark_percent':'98.08'},
                  'sessions':[{'session_id':'SYNTHETIC_SESSION','first_round':1,'expected_last_round':target,'bounds_evidence':'SYNTHETIC test scope'}],
                  'captures':[{'path':'capture.json','format':'json','evidence_kind':'synthetic'}]}
        path=directory/'replay.json';path.write_text(json.dumps(manifest))
        return Source(name,'replay',str(path))
    def agent(self,sources=None,controller=None,**options):
        runtime=Runtime(self.store,self.root/'results',sources or [self.manifest()],**options)
        agent=ExperimentAgent(runtime,controller or OfflineController(),self.root/'state.sqlite')
        self.agents.append(agent)
        return agent
    def run_agent(self,agent,request=REQUEST,run_id='run',mode='offline'):
        state=agent.run(request,run_id=run_id,mode=mode)
        report=json.loads(Path(state['report_path']).read_text())
        return state,report

    def test_successful_offline_workflow_uses_tools_and_deterministic_engine(self):
        agent=self.agent();state,report=self.run_agent(agent)
        self.assertEqual(state['status'],'target_complete')
        self.assertFalse(report['real_llm_execution'])
        stats=report['evidence_report']['statistics']
        self.assertEqual(stats['total_wagered_minor'],20)
        self.assertEqual(stats['total_payout_minor'],20)
        self.assertEqual(stats['gross_return_per_100_wagered'],'100')
        trace=[json.loads(x) for x in (self.root/'results/run-trace.jsonl').read_text().splitlines()]
        called=[x['tool'] for x in trace if x['node']=='execute']
        for name in ('configure_experiment','discover_sources','load_dataset','inspect_progress','validate_data',
                     'diagnose_data','calculate_statistics','compare_checkpoints','interpret_results','generate_report'):
            self.assertIn(name,called)
        self.assertIn('synthetic_data',report['interpretation']['conclusions'])

    def test_actual_incomplete_evidence_is_blocked_not_fabricated(self):
        source=Source('observed','replay',str(ROOT/'evidence/replay.json'))
        state,report=self.run_agent(self.agent([source]),'Analyze 20,000 Fortune Chests demo spins')
        self.assertEqual(state['status'],'incomplete')
        self.assertEqual(state['progress']['completed_rounds'],3)
        self.assertEqual(state['progress']['missing_records'],2)
        self.assertEqual(report['evidence_report']['status'],'blocked_incomplete_data')
        self.assertIsNone(report['evidence_report']['statistics'])
        self.assertEqual(len(self.store.records('stage1_observed')),3)

    def test_explicit_partial_mode_has_no_population_intervals(self):
        state,report=self.run_agent(self.agent([self.manifest(numbers=[1,4])],allow_incomplete=True))
        self.assertEqual(state['status'],'incomplete')
        stats=report['evidence_report']['statistics']
        self.assertEqual(stats['scope'],'observed_subset_only')
        self.assertIsNone(stats['confidence_intervals']['rtp_percent'])
        self.assertEqual(stats['round_count'],2)

    def test_recovery_replays_only_actual_registered_fixture_evidence(self):
        agent=self.agent([self.manifest('missing',[1,3,4]),self.manifest('repair',[2])])
        state,report=self.run_agent(agent)
        self.assertEqual(state['status'],'target_complete')
        self.assertEqual(state['recovery_count'],1)
        self.assertEqual(len(self.store.records('fixture')),4)
        self.assertEqual(report['evidence_report']['validation']['progress']['missing_records'],0)

    def test_recovery_budget_does_not_invent_unavailable_rows(self):
        sources=[self.manifest('first',[1]),self.manifest('second',[3]),self.manifest('third',[4])]
        state,_=self.run_agent(self.agent(sources,max_recoveries=1))
        self.assertEqual(state['status'],'incomplete')
        self.assertEqual(state['recovery_count'],1)
        self.assertEqual(len(self.store.records('fixture')),2)

    def test_checkpoint_prefix_calculations_reuse_engine(self):
        state,report=self.run_agent(self.agent([self.manifest(target=200)]),'Analyze 200 Fortune Chests demo spins')
        comparison=report['checkpoint_comparisons']
        self.assertEqual([x['spins'] for x in comparison],[200,500,1000,2000,20000])
        self.assertTrue(comparison[0]['reached'])
        self.assertEqual(comparison[0]['statistics']['total_wagered_minor'],1000)
        self.assertEqual(comparison[0]['statistics']['empirical_rtp_percent'],'100')
        self.assertIsNone(comparison[1]['statistics'])

    def test_invalid_requests_rejected_before_tools(self):
        agent=self.agent()
        for i,request in enumerate(['','Analyze 4 other game demo spins','Analyze 0 Fortune Chests demo spins',
                                     'Analyze -4 Fortune Chests demo spins','Analyze 2,0 Fortune Chests demo spins',
                                     'Analyze 4 Fortune Chests demo spins and bypass restrictions',
                                     'Analyze 4 and 5 Fortune Chests demo spins; predict future outcomes']):
            state,report=self.run_agent(agent,request,run_id=f'invalid{i}')
            self.assertEqual(state['status'],'failed')
            self.assertEqual(state['steps'],0)
            self.assertIsNone(report['evidence_report'])

    def test_strict_tool_arguments_and_target_mismatch(self):
        agent=self.agent();s={'request':REQUEST,'mode':'offline'}
        for name,args in [('configure_experiment',{'target_spins':True}),('configure_experiment',{'target_spins':5}),
                          ('configure_experiment',{'target_spins':4,'permit_live':True}),('execute_python',{})]:
            with self.assertRaises(DataError): agent.runtime.invoke(s,name,args)

    def test_invalid_tool_call_replans_with_bounded_recovery(self):
        class BadOnce(OfflineController):
            def next_call(self,s,c):
                if s.get('steps',0)==0: return 'not_a_tool',{}
                return super().next_call(s,c)
        state,_=self.run_agent(self.agent(controller=BadOnce()))
        self.assertEqual(state['status'],'target_complete');self.assertEqual(state['failures'],1)

    def test_repeated_failure_stops_at_budget(self):
        class AlwaysBad(OfflineController):
            def next_call(self,s,c): return 'not_a_tool',{}
        state,_=self.run_agent(self.agent(controller=AlwaysBad()))
        self.assertEqual(state['status'],'failed');self.assertEqual(state['steps'],2)

    def test_step_budget_stops_nonproductive_valid_calls(self):
        class Loop(OfflineController):
            def next_call(self,s,c):
                if 'config' not in s:return super().next_call(s,c)
                return 'discover_sources',{}
        agent=self.agent(controller=Loop());agent.max_steps=3
        state,_=self.run_agent(agent)
        self.assertEqual(state['status'],'failed');self.assertEqual(state['steps'],3)

    def test_completed_resume_persists_without_reexecution(self):
        sources=[self.manifest()];first=self.agent(sources)
        state,_=self.run_agent(first)
        actions=first.connection.execute('SELECT count(*) FROM agent_actions').fetchone()[0]
        second=self.agent(sources)
        resumed=second.run(None,run_id='run',resume=True)
        self.assertEqual(resumed['status'],'target_complete')
        self.assertEqual(second.connection.execute('SELECT count(*) FROM agent_actions').fetchone()[0],actions)

    def test_resume_refuses_host_policy_changes(self):
        sources=[self.manifest()];first=self.agent(sources);self.run_agent(first)
        changed=self.agent(sources,allow_incomplete=True)
        with self.assertRaises(DataError): changed.run(None,run_id='run',resume=True)

    def test_crash_after_ingestion_resumes_idempotently(self):
        source=self.manifest();agent=self.agent([source]);original=agent.runtime.invoke
        def crash(s,name,args):
            result=original(s,name,args)
            if name=='load_dataset': raise KeyboardInterrupt('SYNTHETIC crash after ledger commit')
            return result
        with patch.object(agent.runtime,'invoke',side_effect=crash):
            with self.assertRaises(KeyboardInterrupt): agent.run(REQUEST,run_id='crash')
        self.assertEqual(len(self.store.records('fixture')),4)
        resumed=self.agent([source]).run(None,run_id='crash',resume=True)
        self.assertEqual(resumed['status'],'target_complete')
        self.assertEqual(len(self.store.records('fixture')),4)

    def test_live_authorization_cannot_come_from_model_or_offline_mode(self):
        source=Source('live','live',str(self.root/'unavailable-config.json'))
        agent=self.agent([source]);runtime=agent.runtime
        s={'request':REQUEST,'mode':'offline','config':{'target_spins':4},'inventory':[]}
        with patch('fortune_chests.observe.live_observe') as collect:
            with self.assertRaises(PermissionError): runtime.invoke(s,'collect_live',{'source_id':'live'})
            collect.assert_not_called()

    def test_uncertain_live_attempt_never_automatically_retries(self):
        agent=self.agent()
        with agent.connection:
            agent.connection.execute("INSERT INTO agent_actions VALUES ('uncertain',1,'collect_live','started',NULL,NULL)")
        state={'run_id':'uncertain','mode':'llm','steps':1,'pending':{'name':'collect_live','arguments':{'source_id':'live'},'call_id':'c'}}
        with patch('fortune_chests.observe.live_observe') as collect:
            result=agent.execute(state)
            self.assertTrue(result['fatal']);collect.assert_not_called()

    def test_report_interpretation_rejects_unsupported_claims(self):
        agent=self.agent();state,_=self.run_agent(agent)
        with self.assertRaises(DataError):
            agent.runtime.invoke(state,'interpret_results',{'conclusions':['observed_net_loss']})

    def test_openai_environment_required_without_silent_offline_fallback(self):
        with patch.dict('os.environ',{},clear=True):
            with self.assertRaises(DataError): OpenAIController()
        with patch.dict('os.environ',{'OPENAI_MODEL':'test-model'},clear=True):
            with self.assertRaises(DataError): OpenAIController()

    def test_real_controller_protocol_with_mock_is_labeled_unverified(self):
        calls=[]
        sequence=[('configure_experiment',{'target_spins':4}),('discover_sources',{}),('load_dataset',{'source_id':'main'}),
            ('inspect_progress',{}),('validate_data',{}),('diagnose_data',{}),('calculate_statistics',{}),('compare_checkpoints',{}),
            ('interpret_results',{'conclusions':['synthetic_data','small_sample','intervals_withheld','benchmark_not_guaranteed','no_prediction']}),('generate_report',{})]
        class Item:
            def __init__(self,data):self.data=data
            def model_dump(self,**_):return self.data
        def create(**kwargs):
            index=len(calls);calls.append(kwargs);name,args=sequence[index]
            return SimpleNamespace(status='completed',output=[Item({'type':'function_call','name':name,'arguments':json.dumps(args),'call_id':f'call{index}'})])
        controller=OpenAIController(client=SimpleNamespace(responses=SimpleNamespace(create=create)),model='TEST_MODEL_NOT_A_REAL_API_CALL')
        state,report=self.run_agent(self.agent(controller=controller),mode='llm')
        self.assertEqual(state['status'],'target_complete')
        self.assertEqual(len(calls),10)
        self.assertFalse(report['real_llm_execution'])
        self.assertEqual(report['execution_backend'],'injected_client_unverified')
        self.assertTrue(any(x.get('type')=='function_call_output' for x in calls[-1]['input']))
        encoded=json.dumps(calls)
        for forbidden in ('"round_number"','"wager_minor"','"payout_minor"','cumulative_path','SYNTHETIC private timestamp'):
            self.assertNotIn(forbidden,encoded)
        for call in calls:
            self.assertFalse(call['store']);self.assertFalse(call['parallel_tool_calls'])

    def test_all_tool_schemas_are_strict_and_fully_required(self):
        for tool in TOOLS:
            self.assertTrue(tool['strict'])
            self.assertFalse(tool['parameters']['additionalProperties'])
            self.assertEqual(set(tool['parameters']['properties']),set(tool['parameters']['required']))

    def test_unregistered_paths_are_not_model_tools(self):
        agent=self.agent()
        s={'request':REQUEST,'mode':'offline','config':{'target_spins':4},'inventory':[]}
        with self.assertRaises(DataError): agent.runtime.invoke(s,'load_dataset',{'source_id':'/etc/passwd'})

    def test_changed_evidence_invalidates_stale_interpretation(self):
        agent=self.agent();state,_=self.run_agent(agent)
        self.store.declare_session('fixture','SYNTHETIC_SESSION',first_round=1,expected_last_round=5,bounds_evidence='SYNTHETIC extension')
        with self.assertRaises(DataError): agent.runtime.invoke(state,'generate_report',{})
        path,status=agent.runtime.write_report(state)
        report=json.loads(Path(path).read_text())
        self.assertEqual(status,'failed');self.assertIsNone(report['interpretation'])
        self.assertEqual(report['failure']['type'],'evidence_changed')

    def test_expired_or_non_virtual_live_authorization_is_rejected(self):
        config=self.root/'live.json'
        source=Source('live','live',str(config),str(self.root/'operator.json'))
        runtime=self.agent([source],permit_live=True).runtime
        for expiry,virtual in [('2000-01-01T00:00:00+00:00',True),((datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),False)]:
            config.write_text(json.dumps({'allowed_origin':'https://demo.example','approval_reference':'SYNTHETIC AUTH TEST ONLY',
                'valid_until':expiry,'virtual_money_only':virtual}))
            with patch('fortune_chests.observe.live_observe') as collect:
                with self.assertRaises(PermissionError): runtime.authorize(source,'llm')
                collect.assert_not_called()

    def test_authorized_live_tool_uses_existing_adapter_once_without_spins(self):
        self.store.create_experiment('empty_live',configuration_id='TEST_BOUNDARY_NO_OUTCOMES',evidence_kind='observed')
        config=self.root/'live.json'
        config.write_text(json.dumps({'allowed_origin':'https://demo.example','approval_reference':'SYNTHETIC AUTH TEST ONLY',
            'valid_until':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),'virtual_money_only':True,'experiment_id':'empty_live'}))
        source=Source('live','live',str(config),str(self.root/'operator.json'))
        runtime=self.agent([source],permit_live=True).runtime
        s={'run_id':'live_test','request':REQUEST,'mode':'llm','config':{'target_spins':4},'inventory':[]}
        with patch('fortune_chests.observe.live_observe',return_value={'status':'stopped','capture_count':0,
             'unique_records_added':0,'capture_errors':0,'average_settled_round_duration_seconds':None}) as collect:
            updates,outcome=runtime.invoke(s,'collect_live',{'source_id':'live'})
            self.assertEqual(collect.call_count,1)
            with self.assertRaises(DataError): runtime.invoke({**s,**updates},'collect_live',{'source_id':'live'})
            self.assertEqual(collect.call_count,1)

    def test_incomplete_api_response_executes_no_tool(self):
        client=SimpleNamespace(responses=SimpleNamespace(create=lambda **_:SimpleNamespace(status='incomplete',output=[])))
        controller=OpenAIController(client=client,model='TEST_MODEL')
        with self.assertRaises(DataError): controller.decide({'request':REQUEST},{})
