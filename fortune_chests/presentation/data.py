"""Registered sources and deterministic presentation views. No browser control."""
from dataclasses import dataclass, asdict
import csv
from contextlib import closing
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import uuid

from ..models import DataError, integer
from ..replay import replay_manifest
from ..reporting import report
from ..store import CHECKPOINTS, Store
from ..orchestration.security import credential_found, redact

PROJECT = Path(__file__).resolve().parents[2]
ORIGINS = {'observed': 'OBSERVED DEMO', 'provider': 'PROVIDER-SUPPLIED', 'synthetic': 'SYNTHETIC EXPERIMENT'}

@dataclass(frozen=True)
class Dataset:
    key: str
    label: str
    origin: str
    manifest: str = ''
    report_path: str = ''
    ledger: str = ''
    experiment_id: str = ''
    checkpoint_dir: str = ''
    provenance_reference: str = ''
    live_config: str = ''
    operator_state: str = ''

    def validate(self):
        if self.origin not in ORIGINS or not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', self.key):
            raise DataError('Invalid registered source')
        if self.origin == 'provider' and not self.provenance_reference.strip():
            raise DataError('Provider sources require a provenance reference')
        if bool(self.live_config) != bool(self.operator_state):
            raise DataError('Live source requires both configuration and operator settlement state')
        if not self.manifest and not (self.ledger and self.experiment_id):
            raise DataError('Source requires a manifest or a ledger and experiment identity')
        return self


def registered_sources():
    scale = PROJECT/'example_results/synthetic-scale-20261221'
    pilot = PROJECT/'example_results/pilot-20261221/live'
    sources = [Dataset('synthetic_scale', '20,000 records · synthetic scale study', 'synthetic',
        str(scale/'replay.json'), str(scale/'checkpoint-20000.json'), checkpoint_dir=str(scale)),
        Dataset('pilot', '1 round · observed demo pilot', 'observed', str(pilot/'replay.json'), str(pilot/'report.json')),
        Dataset('historical', '3 rounds · observed incomplete capture', 'observed', str(PROJECT/'evidence/replay.json')),
        Dataset('synthetic_200', '200 records · synthetic agent fixture', 'synthetic', str(PROJECT/'evidence/synthetic-agent-200/replay.json'))]
    registry = os.environ.get('FC_SOURCE_REGISTRY')
    if registry:
        sources += [Dataset(**entry) for entry in json.loads(Path(registry).read_text())]
    for source in sources: source.validate()
    if len({s.key for s in sources}) != len(sources): raise DataError('Duplicate registry keys')
    return sources


def load_bundle(source, cache_dir, *, allow_incomplete=False):
    source.validate()
    path = Path(source.ledger) if source.ledger else Path(cache_dir)/f'{source.key}.sqlite'
    store = Store(path)
    try:
        if source.manifest:
            manifest = json.loads(Path(source.manifest).read_text())
            for c in manifest['captures']:
                if not (Path(source.manifest).parent/c['path']).resolve().is_relative_to(Path(source.manifest).parent.resolve()):
                    raise DataError('Capture path escapes the registered source directory')
            replay_manifest(store, source.manifest)
            exp_id = manifest['experiment']['experiment_id']
        else: exp_id = source.experiment_id
        exp = store.experiment(exp_id)
        if (exp['evidence_kind'] == 'synthetic') != (source.origin == 'synthetic'):
            raise DataError('Source provenance label disagrees with ledger evidence kind')
        measured = report(store, exp_id, allow_incomplete=allow_incomplete)
        if source.report_path:
            saved = json.loads(Path(source.report_path).read_text())
            saved = saved.get('evidence_report', saved)
            ss = saved.get('statistics')
            if ss and (ss['configuration_id'] != exp['configuration_id'] or ss['benchmark_percent'] != exp['benchmark_percent'] or
                       ss['round_count'] != len(store.records(exp_id)) or ss['evidence_kind'] != exp['evidence_kind']):
                raise DataError('Saved report does not match the registered ledger')
            fresh=measured.get('statistics')
            if ss and fresh:
                comparable=set(fresh)-{'confidence_intervals','progress','warnings'}
                if any(ss.get(k)!=fresh[k] for k in comparable):
                    raise DataError('Saved statistical values disagree with the deterministic ledger analysis')
            # Prefer saved, already-computed intervals; never hide incomplete-sample gates.
            if ss and measured['validation']['valid_complete_sample'] and saved['validation']['valid_complete_sample']:
                measured = saved
        checkpoints = {}
        if source.checkpoint_dir:
            for count in CHECKPOINTS:
                file = Path(source.checkpoint_dir)/f'checkpoint-{count}.json'
                if file.exists():
                    cp = json.loads(file.read_text())
                    if cp['statistics']['configuration_id'] != exp['configuration_id']: raise DataError('Mixed checkpoint configurations')
                    checkpoints[count] = cp
        return {'source': asdict(source), 'experiment': exp, 'report': measured,
                'records': store.records(exp_id), 'checkpoints': checkpoints}
    finally: store.close()


def prefix_view(bundle, count):
    integer(count, 'replay position')
    n = len(bundle['records'])
    if count > n: raise DataError('Replay position exceeds actual records')
    if count == n: return bundle['report']
    # A prefix before unresolved gaps cannot turn incomplete source evidence into a complete experiment.
    if not bundle['report']['validation']['valid_complete_sample']:
        raise DataError('Prefix replay is disabled for incomplete datasets')
    if count in bundle['checkpoints']: return bundle['checkpoints'][count]
    if not count: return None
    exp = bundle['experiment']; rows = bundle['records'][:count]
    store = Store(':memory:')
    try:
        store.create_experiment(exp['id'],configuration_id=exp['configuration_id'],benchmark_percent=exp['benchmark_percent'],
                                evidence_kind=exp['evidence_kind'],target_spins=exp['target_spins'])
        sessions = {}
        for r in rows: sessions.setdefault(r['session_id'], []).append(r['round_number'])
        for session, numbers in sessions.items():
            store.declare_session(exp['id'],session,first_round=min(numbers),expected_last_round=max(numbers),
                bounds_evidence='Presentation prefix of a separately verified complete source; not new collection.')
        normalized = [{**{k:r[k] for k in ('game','session_id','round_number','currency','wager_minor','payout_minor','time_display_raw')},
                       'configuration_id':exp['configuration_id']} for r in rows]
        store.ingest_text(exp['id'],json.dumps(normalized),locator='presentation_prefix',format='json',evidence_kind=exp['evidence_kind'])
        return report(store,exp['id'])
    finally: store.close()


def public_result(bundle, measured):
    result={'origin':ORIGINS[bundle['source']['origin']], 'provenance_reference':bundle['source']['provenance_reference'],
            'experiment':bundle['experiment'], 'report':measured,
            'note':'Presentation replay is not live collection. Return per $100 is normalized, not EUR/USD conversion.'}
    value=redact(result)
    # Signed provider/browser URLs are never part of a public download.
    text=json.dumps(value,indent=2)
    return re.sub(r'https?://[^\s"<>]*(?:sign=|sign%3D)[^\s"<>]*','[PRIVATE SIGNED URL]',text)


def records_csv(bundle):
    fields=('game','session_id','round_number','currency','wager_minor','payout_minor','time_display_raw')
    stream=io.StringIO();writer=csv.DictWriter(stream,fieldnames=[*fields,'configuration_id','evidence_kind','origin'])
    writer.writeheader()
    for r in bundle['records']:
        row={k:r[k] for k in fields}
        row.update(configuration_id=bundle['experiment']['configuration_id'],evidence_kind=bundle['experiment']['evidence_kind'],origin=ORIGINS[bundle['source']['origin']])
        writer.writerow({k:"'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v for k,v in row.items()})
    return re.sub(r'https?://[^\s"<>]*(?:sign=|sign%3D)[^\s"<>]*','[PRIVATE SIGNED URL]',redact(stream.getvalue()))


def register_provider(content, *, output_dir, configuration_id, benchmark_percent, first_round,
                      last_round, session_id, reference, final_settlement_confirmed):
    from ..history import parse_json
    if not final_settlement_confirmed or not reference.strip(): raise DataError('Provider provenance and final paid-round attestation are required')
    integer(first_round,'first_round',1);integer(last_round,'last_round',first_round)
    if credential_found([content, configuration_id, session_id, reference]): raise DataError('Credential material rejected')
    text=content.decode('utf-8') if isinstance(content,bytes) else content
    parsed=parse_json(text,configuration_id=configuration_id)
    if parsed.issues or parsed.skipped_rows or not parsed.records: raise DataError('Provider export has invalid or unsupported rows')
    if any(s.session_id!=session_id or not first_round<=s.round_number<=last_round for s,_ in parsed.records):
        raise DataError('Provider identities or declared bounds disagree with exported rows')
    identity='provider_'+uuid.uuid4().hex[:12]
    folder=Path(output_dir)/identity;folder.mkdir(parents=True,exist_ok=False)
    (folder/'capture.json').write_text(text)
    manifest={'experiment':{'experiment_id':identity,'configuration_id':configuration_id,'benchmark_percent':benchmark_percent,
                          'evidence_kind':'observed','target_spins':last_round-first_round+1},
              'sessions':[{'session_id':session_id,'first_round':first_round,'expected_last_round':last_round,
                           'bounds_evidence':'Provider supplied: '+reference}],
              'captures':[{'path':'capture.json','format':'json','evidence_kind':'observed'}]}
    (folder/'replay.json').write_text(json.dumps(manifest,indent=2))
    source=Dataset(identity,'Provider export · '+configuration_id,'provider',str(folder/'replay.json'),provenance_reference=reference)
    load_bundle(source,folder/'validation')
    return source


def trace_events(path):
    if not path or not Path(path).exists(): return []
    return [redact(json.loads(line)) for line in Path(path).read_text().splitlines() if line.strip()]


def job_events(path,run_id):
    if not Path(path).exists(): return []
    with closing(sqlite3.connect(f'file:{Path(path).resolve()}?mode=ro',uri=True,timeout=2)) as db:
        return [redact({'at':at,'node':node,**json.loads(details)}) for at,node,details in db.execute(
            'SELECT at,node,details FROM agent_traces WHERE run_id=? ORDER BY id',(run_id,))]
