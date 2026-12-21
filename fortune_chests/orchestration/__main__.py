import argparse
import json
import os
from pathlib import Path

from ..models import DataError
from ..store import Store
from .controllers import OfflineController,OpenAIController
from .graph import ExperimentAgent
from .runtime import Runtime,Source
from .security import load_environment,redact
from .performance import pricing_file


def main(argv=None):
    p=argparse.ArgumentParser(description='LangGraph Fortune Chests experiment orchestrator (never spins)')
    p.add_argument('request',nargs='?')
    p.add_argument('--mode',choices=['offline','llm'],default='offline')
    p.add_argument('--env-file',help='Explicit private file containing OpenAI environment settings')
    p.add_argument('--pricing-file',help='Verified token-rate metadata for estimated cost')
    p.add_argument('--db',default='work/agent-ledger.sqlite')
    p.add_argument('--checkpoints-db',default='work/agent-state.sqlite')
    p.add_argument('--output-dir',default='work/agent-results')
    p.add_argument('--run-id',required=True)
    p.add_argument('--resume',action='store_true')
    p.add_argument('--manifest',action='append',default=[])
    p.add_argument('--existing-experiment',action='append',default=[])
    p.add_argument('--live-config')
    p.add_argument('--operator-state')
    p.add_argument('--permit-live',action='store_true')
    p.add_argument('--live-polls',type=int,default=1)
    p.add_argument('--allow-incomplete',action='store_true')
    p.add_argument('--assume-iid',action='store_true')
    p.add_argument('--max-steps',type=int,default=32)
    p.add_argument('--max-recoveries',type=int,default=2)
    args=p.parse_args(argv)
    store=None;agent=None
    try:
        if args.env_file:load_environment(args.env_file)
        sources=[Source(f'replay_{i+1}','replay',str(Path(path).resolve())) for i,path in enumerate(args.manifest)]
        sources += [Source(f'existing_{i+1}','existing',exp) for i,exp in enumerate(args.existing_experiment)]
        if args.live_config:
            sources.append(Source('live_1','live',str(Path(args.live_config).resolve()),str(Path(args.operator_state).resolve()) if args.operator_state else None))
        if not sources:
            sources=[Source('stage1','replay',str(Path(__file__).resolve().parents[2]/'evidence/replay.json'))]
        store=Store(args.db)
        runtime=Runtime(store,args.output_dir,sources,allow_incomplete=args.allow_incomplete,assume_iid=args.assume_iid,
                        permit_live=args.permit_live,max_recoveries=args.max_recoveries,live_polls=args.live_polls)
        controller=OfflineController() if args.mode=='offline' else OpenAIController()
        agent=ExperimentAgent(runtime,controller,args.checkpoints_db,max_steps=args.max_steps,pricing=pricing_file(args.pricing_file))
        state=agent.run(args.request,run_id=args.run_id,mode=args.mode,resume=args.resume)
        result={k:state.get(k) for k in ('run_id','mode','status','steps','failures','recovery_count','report_path')}
        result['real_llm_execution']=state.get('real_llm_calls',0)>0
        metrics=agent.performance.snapshot(args.run_id)
        result['performance']={k:metrics[k] for k in ('requested_models','returned_models','real_api_requests','input_tokens','output_tokens','estimated_api_cost_usd','active_execution_seconds')}
        print(json.dumps(redact(result),indent=2))
        return 0 if result['status']=='target_complete' else 2
    except Exception as exc:
        print(json.dumps(redact({'status':'setup_or_runtime_failure','error_type':type(exc).__name__,
                          'reason':str(exc) if isinstance(exc,(DataError,PermissionError)) else 'Inspect local installation and registered inputs; credentials and raw errors are not logged'})))
        return 2
    finally:
        if agent: agent.close()
        if store: store.close()


if __name__=='__main__': raise SystemExit(main())
