"""A small background wrapper around the existing durable LangGraph runner."""
import json
from contextlib import closing
import os
from pathlib import Path
import threading
import uuid

from ..models import DataError
from ..store import Store, utcnow
from ..orchestration.security import credential_found, load_environment, redact
from .data import PROJECT


def configure_environment():
    path=Path(os.environ.get('FC_ENV_FILE',PROJECT/'work/openai.env'))
    if path.is_file(): load_environment(path)
    return {'model':os.environ.get('OPENAI_MODEL','not configured'),
            'key_available':bool(os.environ.get('OPENAI_API_KEY'))}


def start_job(source,request,mode,work_dir,*,allow_incomplete=False,assume_iid=False,permit_live=False):
    from ..orchestration.controllers import validate_request
    validate_request(request)
    if credential_found(request):raise DataError('Credential material rejected before persistence')
    if mode not in ('llm','offline'):raise DataError('Select a real LLM or explicit offline mode')
    if mode=='llm' and not configure_environment()['key_available']:raise DataError('Real LLM mode requires the configured API key')
    if permit_live and mode!='llm':raise DataError('Live observation requires real LLM mode and explicit host authorization')
    if permit_live and (not source.live_config or os.environ.get('FC_ENABLE_LIVE')!='1'):
        raise DataError('Live observation requires a host-registered source and FC_ENABLE_LIVE=1')
    run_id='studio_'+uuid.uuid4().hex[:12]
    root=Path(work_dir)/run_id;root.mkdir(parents=True,exist_ok=False)
    status={'run_id':run_id,'status':'running','mode':mode,'source_key':source.key,'started_at':utcnow()}
    (root/'status.json').write_text(json.dumps(status))
    def execute():
        agent=store=None
        try:
            from ..orchestration.controllers import OpenAIController,OfflineController
            from ..orchestration.graph import ExperimentAgent
            from ..orchestration.runtime import Runtime,Source
            from ..orchestration.performance import pricing_file
            store=Store(source.ledger if permit_live else root/'ledger.sqlite')
            registered=Source('selected_dataset','live',source.live_config,source.operator_state) if permit_live else (
                Source('selected_dataset','replay',source.manifest) if source.manifest else Source('selected_dataset','existing',source.experiment_id))
            # Existing non-live ledger views are copied into a job-local ledger for a consistent snapshot.
            if not source.manifest and not permit_live:
                import sqlite3
                with closing(sqlite3.connect(f'file:{Path(source.ledger).resolve()}?mode=ro',uri=True)) as original:original.backup(store.db)
            runtime=Runtime(store,root/'results',[registered],allow_incomplete=allow_incomplete,
                            assume_iid=assume_iid,permit_live=permit_live,live_polls=1)
            pricing=PROJECT/'evidence/openai-gpt-6.2-sol-pricing-2026-12-22.json'
            agent=ExperimentAgent(runtime,OpenAIController() if mode=='llm' else OfflineController(),
                                  root/'graph.sqlite',max_steps=18,pricing=pricing_file(pricing) if pricing.exists() else None)
            result=agent.run(request,run_id=run_id,mode=mode)
            status.update(status=result['status'],report_path=result['report_path'],performance=agent.performance.snapshot(run_id))
        except Exception as exc:
            status.update(status='failed',error_type=type(exc).__name__,reason=str(exc) if isinstance(exc,DataError) else 'See sanitized execution trace; no offline fallback was used.')
        finally:
            if agent:agent.close()
            if store:store.close()
            status['ended_at']=utcnow()
            temp=root/'status.tmp';temp.write_text(json.dumps(redact(status),indent=2));temp.replace(root/'status.json')
    threading.Thread(target=execute,name=run_id,daemon=True).start()
    return root
