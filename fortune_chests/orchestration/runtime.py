"""Host-owned tools: data and arithmetic remain in the existing implementation."""
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from ..agent import AgentTools
from ..live import Authorization
from ..models import DataError, IncompleteDataError
from ..replay import replay_manifest
from ..store import CHECKPOINTS, Store
from .controllers import explicit_target
from .schema import CONCLUSIONS, SCHEMAS


@dataclass(frozen=True)
class Source:
    source_id: str
    kind: str
    reference: str  # host-provided manifest path or existing experiment ID
    operator_state: str | None = None
    def experiment(self):
        if self.kind=='existing': return self.reference
        data=json.loads(Path(self.reference).read_text())
        return data['experiment']['experiment_id'] if self.kind=='replay' else data['experiment_id']


def aggregate_progress(p):
    keys=('completed_rounds','expected_rounds','missing_records','coverage_bounds_known','data_completeness',
          'coverage_complete','unresolved_extraction_errors','verified_prefix_rounds','target_spins','target_complete','checkpoints','evidence_kind')
    return {k:p[k] for k in keys}


def aggregate_statistics(stats):
    if stats is None: return None
    # Explicit allow-list: never send cumulative trajectories, identifiers,
    # timestamps, exact payout-frequency tables or individual spin records.
    keys=('evidence_kind','currency','scope','coverage_complete','target_complete','round_count','total_wagered_minor',
          'total_payout_minor','net_profit_minor','empirical_rtp_percent','gross_return_per_100_wagered',
          'net_return_per_100_wagered','hit_rate','profitable_spin_rate','payout_multiple_distribution',
          'sample_stddev_payout_multiple','sample_stddev_net_profit_minor','maximum_drawdown_minor',
          'observed_subsequence_drawdown_minor','benchmark_percent','benchmark_gap_percentage_points','confidence_intervals','warnings')
    return {k:stats[k] for k in keys}


class Runtime:
    def __init__(self,store,output_dir,sources,*,allow_incomplete=False,assume_iid=False,permit_live=False,max_recoveries=2,live_polls=1):
        self.store=store
        self.output=Path(output_dir).resolve()
        self.output.mkdir(parents=True,exist_ok=True)
        self.sources={s.source_id:s for s in sources}
        if len(self.sources)!=len(sources): raise DataError('Duplicate source identifiers')
        if any(s.kind not in ('replay','existing','live') for s in sources): raise DataError('Unsupported source kind')
        if not 0<=max_recoveries<=3 or not 1<=live_polls<=10: raise DataError('Invalid recovery/poll budget')
        self.allow_incomplete,self.assume_iid,self.permit_live=allow_incomplete,assume_iid,permit_live
        self.max_recoveries,self.live_polls=max_recoveries,live_polls
        self.base=AgentTools(store)

    def source_metadata(self,mode):
        result=[]
        for source in self.sources.values():
            allowed=False
            if source.kind=='live':
                try: self.authorize(source,mode); allowed=True
                except (DataError,PermissionError,OSError,ValueError,KeyError): pass
            result.append({'source_id':source.source_id,'kind':source.kind,'live_authorized':allowed})
        return result

    def authorize(self,source,mode):
        if source.kind!='live' or mode!='llm' or not self.permit_live:
            raise PermissionError('Live observation requires llm mode and explicit host --permit-live')
        config=json.loads(Path(source.reference).read_text())
        Authorization(config['allowed_origin'],config['approval_reference'],datetime.fromisoformat(config['valid_until']),config.get('virtual_money_only',False)).require()
        if not source.operator_state: raise DataError('Live observation requires operator settlement state')
        return config

    def _replay(self,source):
        path=Path(source.reference).resolve()
        manifest=json.loads(path.read_text())
        for capture in manifest['captures']:
            if not (path.parent/capture['path']).resolve().is_relative_to(path.parent):
                raise DataError('Capture path escapes registered evidence directory')
        return replay_manifest(self.store,path)

    def supported_conclusions(self,s):
        result=['benchmark_not_guaranteed','no_prediction']
        p=s.get('progress',{})
        if not p.get('coverage_complete'): result.append('incomplete_evidence')
        if not (p.get('coverage_complete') and p.get('verified_prefix_rounds',0)>=s.get('config',{}).get('target_spins',20000)):
            result.append('target_unfinished')
        if p.get('completed_rounds',0)<200: result.append('small_sample')
        if p.get('evidence_kind')=='synthetic': result.append('synthetic_data')
        stats=s.get('analysis',{}).get('statistics')
        if stats:
            if stats['net_profit_minor']<0: result.append('observed_net_loss')
            if stats['net_profit_minor']>0: result.append('observed_net_gain')
        if not stats or stats['confidence_intervals']['suppression_reason'] is not None:
            result.append('intervals_withheld')
        return result

    def revision(self,exp):
        digest=hashlib.sha256()
        queries=[('SELECT * FROM experiments WHERE id=?',(exp,)),
                 ('SELECT * FROM sessions WHERE experiment_id=? ORDER BY ordinal',(exp,)),
                 ('SELECT * FROM rounds WHERE experiment_id=? ORDER BY id',(exp,)),
                 ('SELECT i.* FROM issues i JOIN sources s ON s.id=i.source_id WHERE s.experiment_id=? ORDER BY i.id',(exp,))]
        for query,params in queries:
            for row in self.store.db.execute(query,params): digest.update(json.dumps(dict(row),sort_keys=True).encode())
        return digest.hexdigest()

    def invoke(self,s,name,args):
        if name not in SCHEMAS: raise DataError('Unknown orchestration tool')
        errors=list(Draft202012Validator(SCHEMAS[name]['parameters']).iter_errors(args))
        if errors: raise DataError('Tool arguments do not satisfy the strict schema')
        if name=='configure_experiment':
            if s.get('config'): raise DataError('Configuration is immutable after validation')
            if args['target_spins']!=explicit_target(s['request']): raise DataError('Proposed target differs from explicit user request')
            cfg={'target_spins':args['target_spins'],'benchmark_percent':'source_authoritative',
                 'return_unit':100,'currency_interpretation':'per 100 wager units; no EUR/USD conversion',
                 'checkpoints':list(CHECKPOINTS)}
            return {'config':cfg},{'configuration':cfg}
        if not s.get('config'): raise DataError('Configure experiment before other tools')
        if name=='discover_sources':
            inventory=self.source_metadata(s['mode'])
            return {'inventory':inventory},{'sources':inventory}
        if name in ('load_dataset','recover_dataset','collect_live'):
            if 'inventory' not in s: raise DataError('Discover sources before choosing a source')
            source=self.sources.get(args['source_id'])
            if not source: raise DataError('Unregistered source')
            used=s.get('used_sources',[])
            if source.source_id in used: raise DataError('Source already used; no repeated observation or replay loops')
            if name=='recover_dataset':
                if 'analysis' in s: raise DataError('Recovery must precede analysis; start a new run to analyze changed evidence')
                if not s.get('experiment_id') or s.get('recovery_count',0)>=self.max_recoveries: raise DataError('Recovery budget exhausted or no loaded experiment')
                if source.kind!='replay' or source.experiment()!=s['experiment_id']: raise DataError('Recovery must use replay evidence for the same experiment')
            elif s.get('experiment_id'): raise DataError('An experiment is already selected')
            if name=='collect_live':
                config=self.authorize(source,s['mode'])
                from ..observe import live_observe
                # Marking an attempt is persisted by the graph before executing
                # side effects; crash recovery must not retry live automatically.
                result=live_observe(source.reference,source.operator_state,self.database_path(),
                                    self.output/f"{s['run_id']}-observer-private.json",max_polls=self.live_polls)
                exp=config['experiment_id']
                collection={'status':result['status'],'capture_count':result['capture_count'],
                            'unique_records_added':result['unique_records_added'],'capture_errors':result['capture_errors'],
                            'average_settled_round_duration_seconds':result['average_settled_round_duration_seconds']}
            else:
                if source.kind=='live': raise PermissionError('Use collect_live for an explicitly authorized live source')
                result=self._replay(source) if source.kind=='replay' else None
                exp=source.experiment()
                self.store.experiment(exp)
                collection={'status':'dataset_loaded'}
            config=dict(s['config']);config['benchmark_percent']=self.store.experiment(exp)['benchmark_percent']
            updates={'experiment_id':exp,'source_id':source.source_id,'used_sources':used+[source.source_id],
                     'config':config,'progress':aggregate_progress(self.store.progress(exp))}
            if name=='recover_dataset': updates['recovery_count']=s.get('recovery_count',0)+1
            return updates,{'collection':collection,'progress':updates['progress'],'benchmark_percent':config['benchmark_percent']}
        if not s.get('experiment_id'): raise DataError('Load data or initiate authorized observation first')
        exp=s['experiment_id']
        if name=='inspect_progress':
            p=aggregate_progress(self.base.invoke(name,{'experiment_id':exp}))
            return {'progress':p,'progress_inspected':True},{'progress':p}
        if name=='validate_data':
            v=self.base.invoke(name,{'experiment_id':exp})
            summary={'valid_complete_sample':v['valid_complete_sample'],'sqlite_integrity':v['sqlite_integrity'],
                     'foreign_key_error_count':len(v['foreign_key_errors']),'unresolved_issue_count':v['progress']['unresolved_extraction_errors']}
            return {'validation':summary,'progress':aggregate_progress(v['progress'])},{'validation':summary}
        if 'validation' not in s: raise DataError('Validate data before diagnosis, analysis or reporting')
        if name=='diagnose_data':
            p=self.store.progress(exp)
            repair=[x.source_id for x in self.sources.values() if x.kind=='replay' and x.source_id not in s.get('used_sources',[]) and x.experiment()==exp]
            diagnosis={'missing_records':p['missing_records'],'unknown_scope_bounds':not p['coverage_bounds_known'],
                       'unresolved_issues':p['unresolved_extraction_errors'],
                       'target_shortfall':max(0,s['config']['target_spins']-p['verified_prefix_rounds']),
                       'repair_sources':repair,'repair_policy':'Only actual registered captures can fill gaps; no assumptions or issue auto-resolution.'}
            return {'diagnosis':diagnosis},{'diagnosis':diagnosis}
        if name=='calculate_statistics':
            if 'diagnosis' not in s: raise DataError('Diagnose evidence before analysis')
            before=self.revision(exp)
            try:
                stats=self.base.invoke('calculate_statistics',{'experiment_id':exp,'allow_incomplete':self.allow_incomplete,'assume_iid':self.assume_iid})
                status='complete_declared_scope' if stats['coverage_complete'] else 'partial_explicitly_requested'
            except IncompleteDataError:
                stats,status=None,'blocked_incomplete_data'
            result={'status':status,'statistics':aggregate_statistics(stats)}
            after=self.revision(exp)
            if before!=after: raise DataError('Evidence changed during analysis; restart rather than report stale conclusions')
            return {'analysis':result,'analysis_revision':after},{'analysis':result}
        if name in ('compare_checkpoints','interpret_results','generate_report') and s.get('analysis_revision')!=self.revision(exp):
            raise DataError('Evidence changed after analysis; restart rather than report stale conclusions')
        if name=='compare_checkpoints':
            if 'analysis' not in s: raise DataError('Calculate statistics before checkpoint comparison')
            comparisons=self.checkpoint_statistics(exp)
            return {'checkpoints':comparisons},{'checkpoints':comparisons}
        if name=='interpret_results':
            if 'checkpoints' not in s: raise DataError('Compare checkpoints before interpretation')
            supported=self.supported_conclusions(s)
            if not set(args['conclusions'])<=set(supported): raise DataError('Interpretation contains conclusions unsupported by tool evidence')
            required={'no_prediction','benchmark_not_guaranteed'}
            if 'target_unfinished' in supported: required.add('target_unfinished')
            if 'intervals_withheld' in supported: required.add('intervals_withheld')
            if not s['validation']['valid_complete_sample']: required.add('incomplete_evidence')
            if s['progress']['evidence_kind']=='synthetic': required.add('synthetic_data')
            if not required<=set(args['conclusions']): raise DataError('Interpretation omitted mandatory evidence limitations')
            result={'conclusions':args['conclusions'],'statements':[CONCLUSIONS[x] for x in args['conclusions']]}
            return {'interpretation':result},{'interpretation':result}
        if name=='generate_report':
            if not s.get('progress_inspected'): raise DataError('Inspect progress explicitly before final report')
            if 'interpretation' not in s: raise DataError('Evidence-backed interpretation required before final report')
            return {'report_ready':True},{'ready':True,'numeric_authority':'existing deterministic engine'}
        raise DataError('Unsupported tool')

    def database_path(self):
        path=self.store.db.execute('PRAGMA database_list').fetchone()[2]
        if not path: raise DataError('Live workflow requires a persistent ledger')
        return path

    def checkpoint_statistics(self,exp):
        p=self.store.progress(exp)
        records=self.store.records(exp)
        metadata=self.store.experiment(exp)
        results=[]
        for checkpoint in CHECKPOINTS:
            reached=next(x['reached'] for x in p['checkpoints'] if x['spins']==checkpoint)
            if not reached:
                results.append({'spins':checkpoint,'reached':False,'statistics':None})
                continue
            # Derived ledger delegates every calculation to the original engine.
            subset=records[:checkpoint]
            view=Store(':memory:')
            try:
                view.create_experiment('prefix',configuration_id=metadata['configuration_id'],benchmark_percent=metadata['benchmark_percent'],
                    evidence_kind=metadata['evidence_kind'],target_spins=checkpoint)
                sessions={}
                for record in subset: sessions.setdefault(record['session_id'],[]).append(record)
                for session,rows in sessions.items():
                    view.declare_session('prefix',session,first_round=rows[0]['round_number'],expected_last_round=rows[-1]['round_number'],
                        bounds_evidence='Derived verified contiguous prefix of original ledger; no invented records')
                data=[{**{k:v for k,v in r.items() if k not in ('id','experiment_id')},'configuration_id':metadata['configuration_id']} for r in subset]
                ingested=view.ingest_text('prefix',json.dumps(data),locator='derived_verified_prefix',format='json',evidence_kind=metadata['evidence_kind'])
                if ingested['errors'] or len(view.records('prefix'))!=checkpoint:
                    raise DataError('Derived checkpoint failed validation; no statistics emitted')
                stats=AgentTools(view).invoke('calculate_statistics',{'experiment_id':'prefix','assume_iid':self.assume_iid})
                results.append({'spins':checkpoint,'reached':True,'statistics':aggregate_statistics(stats)})
            finally: view.close()
        return results

    def write_report(self,s):
        report=None
        if s.get('experiment_id'):
            report=self.base.invoke('generate_report',{'experiment_id':s['experiment_id'],'allow_incomplete':self.allow_incomplete,'assume_iid':self.assume_iid})
        status='failed'
        changed=bool(s.get('analysis_revision') and s.get('experiment_id') and s['analysis_revision']!=self.revision(s['experiment_id']))
        if s.get('report_ready') and not changed:
            fresh=report['validation']
            status='target_complete' if fresh['valid_complete_sample'] and fresh['progress']['verified_prefix_rounds']>=s['config']['target_spins'] else 'incomplete'
        artifact={'execution_mode':s['mode'],'execution_backend':s.get('execution_backend'),'real_llm_execution':s.get('real_llm_calls',0)>0,'real_llm_calls':s.get('real_llm_calls',0),'run_id':s['run_id'],
                  'status':status,'request':s['request'],'configuration':s.get('config'),
                  'evidence_report':report,'checkpoint_comparisons':s.get('checkpoints',[]),
                  'interpretation':s.get('interpretation') if s.get('report_ready') and not changed else None, 'recovery_count':s.get('recovery_count',0),
                  'failure':{'type':'evidence_changed'} if changed else s.get('error') if status=='failed' else None,
                  'source_provenance':[dict(r) for r in self.store.db.execute('SELECT sha256,format,locator,ingested_at FROM sources WHERE experiment_id=? ORDER BY id',(s['experiment_id'],))] if s.get('experiment_id') else [],
                  'methodology':['All arithmetic and intervals come from the existing deterministic engine.',
                   'Source benchmark is authoritative; public and loaded RTP configurations are not merged.',
                   'Return per $100 means normalized per 100 wager units; EUR observations are not converted to USD.',
                   'No individual spin or cumulative trajectory is sent to the language model.',
                   'No prediction of random future outcomes; bonus finality requires external verified settlement evidence.',
                   'Offline policy orchestration is not real LLM execution; test doubles never verify the API.'],
                  'limits':['Live observation does not initiate spins and requires explicit host authorization.',
                   'History retention, actual live bonus representation and long-run collection remain separately unverified.']}
        target=self.output/f"{s['run_id']}-report.json"
        temp=target.with_suffix('.tmp');temp.write_text(json.dumps(artifact,indent=2));temp.replace(target)
        md=[f"# Fortune Chests experiment: {status}",f"Execution: {s['mode']}; real LLM execution: {artifact['real_llm_execution']}",
            '## Configuration',json.dumps(s.get('config'),indent=2),'## Validation and deterministic analysis',
            '```json',json.dumps({'status':report['status'],'validation':aggregate_progress(report['validation']['progress']),
                                'statistics':aggregate_statistics(report['statistics'])} if report else None,indent=2),'```',
            '## Checkpoint comparisons','```json',json.dumps(s.get('checkpoints',[]),indent=2),'```',
            '## Evidence-backed interpretation',*((artifact['interpretation'] or {}).get('statements',[])),
            '## Methodology and limitations',*artifact['methodology'],*artifact['limits']]
        target.with_suffix('.md').write_text('\n\n'.join(md)+'\n')
        return str(target),status
