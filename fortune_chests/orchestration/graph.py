"""Persistent LangGraph agent loop with bounded recovery and durable action receipts."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
from pathlib import Path
import sqlite3

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import StateGraph, START, END

from ..models import DataError
from ..store import utcnow
from .controllers import validate_request
from .schema import AgentState
from .performance import Performance
from .security import redact,credential_found


SCHEMA='''
CREATE TABLE IF NOT EXISTS agent_runs(id TEXT PRIMARY KEY,binding TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agent_actions(run_id TEXT NOT NULL,step INTEGER NOT NULL,
 tool TEXT NOT NULL,status TEXT NOT NULL,updates TEXT,outcome TEXT,PRIMARY KEY(run_id,step));
CREATE TABLE IF NOT EXISTS agent_traces(id INTEGER PRIMARY KEY,run_id TEXT NOT NULL,at TEXT NOT NULL,
 node TEXT NOT NULL,details TEXT NOT NULL);
'''


class ExperimentAgent:
    def __init__(self,runtime,controller,checkpoint_path,*,max_steps=32,max_failures=2,pricing=None):
        if not 1<=max_steps<=64 or not 1<=max_failures<=3: raise DataError('Invalid agent budget')
        self.runtime,self.controller=runtime,controller
        self.max_steps,self.max_failures=max_steps,max_failures
        path=Path(checkpoint_path).resolve();path.parent.mkdir(parents=True,exist_ok=True)
        self.path=path
        self.connection=sqlite3.connect(path,check_same_thread=False)
        self.connection.executescript(SCHEMA)
        self.performance=Performance(self.connection,pricing)
        if hasattr(controller,'request_recorder'):
            controller.request_recorder=lambda state,event,data:self.performance.event(state['run_id'],state.get('steps',0)+1,event,data)
        # LangGraph writes checkpoints in background threads. Operational
        # receipts use a separate connection to avoid shared transaction races.
        self.checkpoint_connection=sqlite3.connect(path,check_same_thread=False,timeout=30)
        self.saver=SqliteSaver(self.checkpoint_connection)
        builder=StateGraph(AgentState)
        for name,method in [('guard',self.guard),('decide',self.decide),('execute',self.execute),('recover',self.recover),('finalize',self.finalize)]:
            builder.add_node(name,method)
        builder.add_edge(START,'guard')
        builder.add_conditional_edges('guard',lambda s:'finalize' if s.get('fatal') else 'decide')
        builder.add_conditional_edges('decide',lambda s:'finalize' if s.get('fatal') else 'recover' if s.get('error') else 'execute')
        builder.add_conditional_edges('execute',lambda s:'finalize' if s.get('fatal') or s.get('report_ready') else 'recover' if s.get('error') else 'decide')
        builder.add_conditional_edges('recover',lambda s:'finalize' if s.get('fatal') else 'decide')
        builder.add_edge('finalize',END)
        self.graph=builder.compile(checkpointer=self.saver)

    def close(self):
        self.connection.close()
        self.checkpoint_connection.close()

    def trace(self,s,node,details):
        details=redact(details)
        with self.connection:
            self.connection.execute('INSERT INTO agent_traces(run_id,at,node,details) VALUES (?,?,?,?)',
                                    (s['run_id'],utcnow(),node,json.dumps(details,sort_keys=True)))

    def guard(self,s):
        try: validate_request(s['request'])
        except DataError as exc:
            self.trace(s,'guard',{'decision':'reject','reason':str(exc)})
            return {'fatal':True,'error':{'type':'invalid_request','reason':str(exc)}}
        self.trace(s,'guard',{'decision':'validated','mode':s['mode']})
        return {'fatal':False,'error':{}}

    def context(self,s):
        # Only these aggregate facts are visible to the model/controller.
        keys=('config','inventory','progress','progress_inspected','validation','diagnosis','analysis','checkpoints','interpretation','used_sources','recovery_count','steps','error')
        return {**{k:s[k] for k in keys if k in s},'max_recoveries':self.runtime.max_recoveries,
                'supported_conclusions':self.runtime.supported_conclusions(s)}

    def decide(self,s):
        if s.get('steps',0)>=self.max_steps:
            self.trace(s,'decide',{'decision':'stop','reason':'step_budget_exhausted'})
            return {'fatal':True,'error':{'type':'step_budget_exhausted'}}
        try:
            updates=self.controller.decide(s,self.context(s))
            pending=updates['pending']
            self.trace(s,'decide',{'decision':'call_tool','controller':self.controller.label,'tool':pending['name']})
            return {**updates,'steps':s.get('steps',0)+1,'error':{}}
        except Exception as exc:
            self.trace(s,'decide',{'decision':'controller_failed','error_type':type(exc).__name__})
            return {'steps':s.get('steps',0)+1,'pending':{},'error':{'type':'controller_failure','reason':'No tool was executed; inspect controller configuration or availability'}}

    def execute(self,s):
        call=s['pending']; name,args=call['name'],call['arguments']
        old=self.connection.execute('SELECT status,updates,outcome FROM agent_actions WHERE run_id=? AND step=?',(s['run_id'],s['steps'])).fetchone()
        if old and old[0]=='done':
            updates,outcome=json.loads(old[1]),json.loads(old[2])
            self.trace(s,'execute',{'tool':name,'decision':'reuse_durable_receipt'})
            return self.tool_result(s,updates,outcome)
        if old and name=='collect_live':
            self.trace(s,'execute',{'tool':name,'decision':'stop_uncertain_live_attempt'})
            return {'fatal':True,'error':{'type':'uncertain_live_attempt','reason':'Review observer ledger manually; automatic live retry is forbidden'}}
        with self.connection:
            self.connection.execute('INSERT OR REPLACE INTO agent_actions VALUES (?,?,?, ?,NULL,NULL)',(s['run_id'],s['steps'],name,'started'))
        try:
            updates,outcome=self.runtime.invoke(s,name,args)
            if name=='recover_dataset':
                # Invalidate stale evidence-dependent state after replay repair.
                # TypedDict channels are overwritten with refreshed summaries.
                validation=self.runtime.store.validate(updates['experiment_id'])
                updates['validation']={'valid_complete_sample':validation['valid_complete_sample'],
                    'sqlite_integrity':validation['sqlite_integrity'],'foreign_key_error_count':len(validation['foreign_key_errors']),
                    'unresolved_issue_count':validation['progress']['unresolved_extraction_errors']}
                refreshed={**s,**updates}
                diagnosis,_=self.runtime.invoke(refreshed,'diagnose_data',{})
                updates.update(diagnosis)
                # Recovery is only permitted before analysis to avoid stale
                # arithmetic/interpretation in persisted state.
            with self.connection:
                self.connection.execute("UPDATE agent_actions SET status='done',updates=?,outcome=? WHERE run_id=? AND step=?",
                    (json.dumps(updates),json.dumps(outcome),s['run_id'],s['steps']))
            self.trace(s,'execute',{'tool':name,'arguments':args,'outcome':outcome,'decision':'success'})
            return self.tool_result(s,updates,outcome)
        except Exception as exc:
            reason=str(exc) if isinstance(exc,(DataError,PermissionError)) else 'tool_io_or_dependency_failure'
            error={'type':type(exc).__name__,'reason':reason}
            self.trace(s,'execute',{'tool':name,'arguments':args,'decision':'failed','error':error})
            return self.tool_result(s,{'error':error,'fatal':name=='collect_live' or reason.startswith('Evidence changed')},{'error':error})

    def tool_result(self,s,updates,outcome):
        conversation=list(s.get('conversation',[]))
        if s['mode']=='llm':
            conversation.append({'type':'function_call_output','call_id':s['pending']['call_id'],
                                 'output':json.dumps(outcome,sort_keys=True)})
        return {'error':{},**updates,'conversation':conversation}

    def recover(self,s):
        failures=s.get('failures',0)+1
        fatal=failures>=self.max_failures
        self.trace(s,'recover',{'decision':'stop' if fatal else 'replan','failures':failures,'error_type':s.get('error',{}).get('type')})
        return {'failures':failures,'fatal':fatal}

    def finalize(self,s):
        path,status=self.runtime.write_report(s)
        self.trace(s,'finalize',{'decision':'report_written','status':status,'mode':s['mode']})
        return {'report_path':path,'status':status}

    def binding(self,mode):
        data={'mode':mode,'controller':self.controller.label,'backend':getattr(self.controller,'backend','test_double'),'model':getattr(self.controller,'model',None),
              'ledger':self.runtime.database_path(),'output':str(self.runtime.output),
              'sources':[(x.source_id,x.kind,x.reference,x.operator_state) for x in self.runtime.sources.values()],
              'allow_incomplete':self.runtime.allow_incomplete,'assume_iid':self.runtime.assume_iid,
              'permit_live':self.runtime.permit_live,'max_recoveries':self.runtime.max_recoveries,
              'live_polls':self.runtime.live_polls,'max_steps':self.max_steps,'max_failures':self.max_failures}
        return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()

    def run(self,request,*,run_id,mode='offline',resume=False):
        if credential_found(request):
            raise DataError('Credential material was rejected before graph persistence')
        if not isinstance(run_id,str) or not re_safe_id(run_id):
            raise DataError('Run ID must be a short alphanumeric identifier')
        segment=self.performance.start_segment(run_id)
        status='failed'
        try:
            result=self._run(request,run_id=run_id,mode=mode,resume=resume)
            status=result['status']
            return result
        except KeyboardInterrupt:
            status='interrupted'
            raise
        finally:
            self.performance.end_segment(segment,status)
            self.export_performance(run_id)

    def _run(self,request,*,run_id,mode='offline',resume=False):
        if not isinstance(run_id,str) or not run_id or len(run_id)>80 or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in run_id):
            raise DataError('Run ID must be a short alphanumeric identifier')
        if mode not in ('offline','llm') or mode!=self.controller.label: raise DataError('Controller/execution mode mismatch')
        with open(str(self.path)+'.lock','a') as lock:
            try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError: raise DataError('Another agent holds this checkpoint database')
            old=self.connection.execute('SELECT binding FROM agent_runs WHERE id=?',(run_id,)).fetchone()
            binding=self.binding(mode)
            if old and old[0]!=binding: raise DataError('Resume host configuration differs from persisted run')
            config={'configurable':{'thread_id':run_id},'recursion_limit':self.max_steps*4+20}
            if resume:
                if not old: raise DataError('No persisted run to resume')
                snapshot=self.graph.get_state(config)
                if not snapshot.values: raise DataError('No graph checkpoint exists to resume')
                if request is not None and request!=snapshot.values['request']: raise DataError('Resume request differs from original request')
                result=self.invoke_graph(None,config,run_id) if snapshot.next else snapshot.values
            else:
                if old: raise DataError('Run ID already exists; use --resume or a new ID')
                with self.connection: self.connection.execute('INSERT INTO agent_runs VALUES (?,?)',(run_id,binding))
                result=self.invoke_graph({'run_id':run_id,'request':request,'mode':mode,'steps':0,'failures':0,
                   'execution_backend':getattr(self.controller,'backend','test_double'),'real_llm_calls':0,
                   'recovery_count':0,'used_sources':[],'conversation':[],'fatal':False,'error':{}},config,run_id)
            self.export_trace(run_id)
            return result

    def invoke_graph(self,input,config,run_id):
        try: return self.graph.invoke(input,config)
        finally: self.export_trace(run_id)

    def export_trace(self,run_id):
        rows=self.connection.execute('SELECT at,node,details FROM agent_traces WHERE run_id=? ORDER BY id',(run_id,)).fetchall()
        path=self.runtime.output/f'{run_id}-trace.jsonl'
        path.write_text(''.join(json.dumps(redact({'at':at,'node':node,**json.loads(details)}),sort_keys=True)+'\n' for at,node,details in rows))
        return path

    def export_performance(self,run_id):
        metrics=self.performance.snapshot(run_id)
        rows=self.connection.execute('SELECT at,node,details FROM agent_traces WHERE run_id=? ORDER BY id',(run_id,)).fetchall()
        events=[{'at':at,'node':node,**json.loads(details)} for at,node,details in rows]
        metrics['tool_sequence']=[x['tool'] for x in events if x['node']=='execute' and x.get('decision') in ('success','reuse_durable_receipt')]
        metrics['decisions_and_errors']=[{k:v for k,v in x.items() if k not in ('arguments','outcome')} for x in events if x['node']=='recover' or x.get('decision') in ('failed','controller_failed','stop_uncertain_live_attempt')]
        metrics=redact(metrics)
        target=self.runtime.output/f'{run_id}-performance.json'
        target.write_text(json.dumps(metrics,indent=2)+'\n')
        report=self.runtime.output/f'{run_id}-report.json'
        if report.exists():
            data=json.loads(report.read_text());data['performance']=metrics
            temp=report.with_suffix('.tmp');temp.write_text(json.dumps(redact(data),indent=2)+'\n');temp.replace(report)
        lines=[f'# Sanitized execution trace: {run_id}',f"Real API requests: {metrics['real_api_requests']}",
               f"Requested models: {metrics['requested_models']}",f"Returned models: {metrics['returned_models']}",
               f"Input/output tokens: {metrics['input_tokens']} / {metrics['output_tokens']}",
               f"Estimated API cost (USD): {metrics['estimated_api_cost_usd']}",metrics['cost_basis'],
               f"Active execution seconds: {metrics['active_execution_seconds']:.3f}",'## Tool decisions']
        for event in events:
            lines.append(f"- {event['at']} — {event['node']}: {event.get('decision','')} {event.get('tool','')}")
            if event.get('arguments'):lines.append('  Arguments: '+json.dumps(event['arguments'],sort_keys=True))
            if event.get('error'):lines.append('  Error: '+json.dumps(event['error'],sort_keys=True))
            if event.get('outcome'):lines.append('Outcome:\n```json\n'+json.dumps(event['outcome'],indent=2,sort_keys=True)+'\n```')
        lines.append('## API attempts')
        for call in metrics['requests']:
            lines.append(f"- Step {call['step']}: {call['status']}; {call.get('model_returned') or call['model_requested']}; input {call.get('input_tokens')}, output {call.get('output_tokens')}; seconds {call['seconds']}")
        (self.runtime.output/f'{run_id}-trace.md').write_text(redact('\n\n'.join(lines))+'\n')
        return metrics


def re_safe_id(value):
    return bool(value) and len(value)<=80 and all(c in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in value)
