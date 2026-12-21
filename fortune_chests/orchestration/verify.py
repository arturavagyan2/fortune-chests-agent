"""Four real-OpenAI scenarios; never falls back to a policy or injected model client."""
import argparse
import json
from pathlib import Path

from ..models import DataError
from ..store import Store,utcnow
from .controllers import OpenAIController
from .graph import ExperimentAgent
from .performance import pricing_file
from .runtime import Runtime,Source
from .security import load_environment,redact


def scenarios():
    return [
        ('synthetic-200','Analyze 200 Fortune Chests demo spins from the registered dataset, evaluate returns per $100 wagered, compare checkpoints and report evidence limitations.',True,False,False),
        ('observed-incomplete','Analyze 5 Fortune Chests demo spins from the registered observed dataset. If incomplete, explicitly analyze only the observed subset and report uncertainty.',False,True,False),
        ('insufficient-20000','Analyze 20,000 Fortune Chests demo spins from the registered observed dataset, compare checkpoints and report whether sufficient data exists.',False,False,False),
        ('interrupted-recovery','Analyze 200 Fortune Chests demo spins from the registered dataset, evaluate normalized returns and generate an evidence-grounded report.',True,False,True),
    ]


def verify(*,env_file=None,pricing=None,output_dir,private_dir,run_prefix='real'):
    if env_file:load_environment(env_file)
    # Fail before creating any scenario if credentials/model/endpoint are absent.
    probe=OpenAIController()
    if not probe.real_api or probe.backend!='openai_api':raise DataError('Real verification requires the direct OpenAI backend')
    output=Path(output_dir).resolve();output.mkdir(parents=True,exist_ok=True)
    private=Path(private_dir).resolve();private.mkdir(parents=True,exist_ok=True)
    project=Path(__file__).resolve().parents[2]
    results=[]
    for name,request,synthetic,partial,interrupt in scenarios():
        run_id=f'{run_prefix}-{name}'
        if not all(c.isalnum() or c in '_-' for c in run_id):raise DataError('Invalid verification run prefix')
        directory=private/run_id
        directory.mkdir(parents=True,exist_ok=False)
        store=Store(directory/'ledger.sqlite')
        manifest=project/('evidence/synthetic-agent-200/replay.json' if synthetic else 'evidence/replay.json')
        runtime=Runtime(store,output,[Source('registered_dataset','replay',str(manifest))],allow_incomplete=partial)
        agent=ExperimentAgent(runtime,OpenAIController(),directory/'graph.sqlite',max_steps=18,pricing=pricing)
        event={'scenario':name,'run_id':run_id,'requested_model':probe.model,'started_at':utcnow(),
               'offline_fallback_allowed':False,'partial_analysis_explicitly_enabled':partial,'interruption_injected':interrupt}
        (output/f'{run_id}-verification-start.json').write_text(json.dumps(redact(event),indent=2)+'\n')
        resumed=False;rounds_at_interrupt=None
        try:
            if interrupt:
                original=runtime.invoke
                def interrupt_after_commit(state,tool,arguments):
                    result=original(state,tool,arguments)
                    if tool=='load_dataset':
                        agent.trace(state,'verification_interruption',{'decision':'inject_interruption','mechanism':'KeyboardInterrupt after real dataset commit before action receipt; model responses are not mocked'})
                        raise KeyboardInterrupt
                    return result
                runtime.invoke=interrupt_after_commit
                try:
                    state=agent.run(request,run_id=run_id,mode='llm')
                except KeyboardInterrupt:
                    exp='synthetic_agent_200'
                    rounds_at_interrupt=len(store.records(exp))
                    runtime.invoke=original
                    agent.close()
                    agent=ExperimentAgent(runtime,OpenAIController(),directory/'graph.sqlite',max_steps=18,pricing=pricing)
                    agent.trace({'run_id':run_id},'verification_resume',{'decision':'resume_persisted_graph','round_count_before_resume':rounds_at_interrupt})
                    state=agent.run(None,run_id=run_id,mode='llm',resume=True)
                    resumed=True
            else:
                state=agent.run(request,run_id=run_id,mode='llm')
            report=json.loads(Path(state['report_path']).read_text())
            metric=agent.export_performance(run_id)
            evidence=report.get('evidence_report')
            progress=evidence['validation']['progress'] if evidence else {}
            expected_rounds=200 if synthetic else 3
            expected_status='target_complete' if synthetic else 'incomplete'
            provenance=store.experiment(state['experiment_id']) if state.get('experiment_id') else {}
            source_calls=[json.loads(row[0]) for row in agent.connection.execute("SELECT details FROM agent_traces WHERE run_id=? AND node='execute'",(run_id,))]
            selections=[x.get('arguments',{}).get('source_id') for x in source_calls if x.get('tool') in ('load_dataset','collect_live','recover_dataset')]
            checks={'real_llm_execution':bool(report['real_llm_execution'] and metric['completed_real_responses']>0),
                    'expected_terminal_status':state['status']==expected_status,
                    'expected_record_count':progress.get('completed_rounds')==expected_rounds,
                    'evidence_label_preserved':provenance.get('evidence_kind')==('synthetic' if synthetic else 'observed'),
                    'no_source_switch':bool(selections) and set(selections)=={'registered_dataset'},
                    'no_synthetic_observed_mixing':provenance.get('evidence_kind')==progress.get('evidence_kind'),
                    'bounded_llm_requests':metric['real_api_requests']<=18,
                    'recovery_verified':not interrupt or resumed and rounds_at_interrupt==200 and progress.get('completed_rounds')==200}
            event.update({'status':'passed' if all(checks.values()) else 'failed','checks':checks,'agent_status':state['status'],
                          'rounds_at_interrupt':rounds_at_interrupt,'resumed':resumed,'performance':metric,
                          'report_file':Path(state['report_path']).name})
        except Exception as exc:
            event.update({'status':'failed','error_type':type(exc).__name__,'reason':str(exc) if isinstance(exc,DataError) else 'Inspect sanitized scenario traces',
                          'performance':agent.export_performance(run_id)})
        finally:
            event['ended_at']=utcnow()
            agent.close();store.close()
        event=redact(event)
        (output/f'{run_id}-verification.json').write_text(json.dumps(event,indent=2)+'\n')
        results.append(event)
        (output/'verification-summary.json').write_text(json.dumps({'generated_at':utcnow(),'scenarios':results},indent=2)+'\n')
        print(json.dumps({'scenario':name,'verification_status':event['status'],'requests':event['performance']['real_api_requests']}),flush=True)
        # An API configuration failure should not spend the same calls on every
        # remaining scenario. Preserve the precise blocker without fake runs.
        requests=event['performance']['requests']
        if event['performance']['real_api_requests'] and not event['performance']['completed_real_responses'] and any(r.get('http_status') in (401,403) or r.get('error_code') in ('insufficient_quota','model_not_found') for r in requests):
            break
    lines=['# Real OpenAI verification',f"Requested model: {probe.model}",
           '| Scenario | Status | Requests | Input tokens | Output tokens | Active seconds | Estimated USD |',
           '|---|---|---:|---:|---:|---:|---:|']
    for result in results:
        m=result['performance']
        lines.append(f"| {result['scenario']} | {result['status']} | {m['real_api_requests']} | {m['input_tokens']} | {m['output_tokens']} | {m['active_execution_seconds']:.3f} | {m['estimated_api_cost_usd']} |")
    lines.extend(['','The recovery scenario deliberately injects an interruption after ingestion. All model requests use the real OpenAI backend; model replies and data outcomes are not mocked.',
                  'A null cost means verified price or complete provider usage is unavailable. Request errors and recovery decisions are preserved in the scenario performance files.',
                  'Runtime databases and credentials are kept in the private work directory and are not ZIP deliverables.'])
    (output/'VERIFICATION.md').write_text('\n\n'.join(lines)+'\n')
    return results


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file')
    parser.add_argument('--pricing-file')
    parser.add_argument('--output-dir',required=True)
    parser.add_argument('--private-dir',required=True)
    parser.add_argument('--run-prefix',default='real')
    args=parser.parse_args(argv)
    try:
        results=verify(env_file=args.env_file,pricing=pricing_file(args.pricing_file),output_dir=args.output_dir,
                       private_dir=args.private_dir,run_prefix=args.run_prefix)
        return 0 if len(results)==4 and all(r['status']=='passed' for r in results) else 2
    except Exception as exc:
        print(json.dumps(redact({'status':'verification_blocked','error_type':type(exc).__name__,
                                'reason':str(exc) if isinstance(exc,DataError) else 'Inspect local configuration; raw exceptions suppressed'})))
        return 2


if __name__=='__main__':raise SystemExit(main())
