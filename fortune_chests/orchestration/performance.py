"""Durable request accounting; unknown usage/pricing is never represented as zero."""
from datetime import datetime,timezone
from decimal import Decimal
import json
from pathlib import Path
import re
import time
import uuid

from ..models import DataError
from ..store import utcnow
from .security import redact


SCHEMA='''
CREATE TABLE IF NOT EXISTS agent_api_requests(
 id TEXT PRIMARY KEY,run_id TEXT NOT NULL,step INTEGER NOT NULL,started_at TEXT NOT NULL,
 ended_at TEXT,seconds REAL,status TEXT NOT NULL,real_api INTEGER NOT NULL,details TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agent_segments(
 id TEXT PRIMARY KEY,run_id TEXT NOT NULL,started_at TEXT NOT NULL,ended_at TEXT,seconds REAL,status TEXT NOT NULL);
'''


def usage_summary(response):
    usage=getattr(response,'usage',None)
    def get(obj,key):return obj.get(key) if isinstance(obj,dict) else getattr(obj,key,None)
    def count(value):return value if type(value) is int and value>=0 else None
    return {'input_tokens':count(get(usage,'input_tokens')),'output_tokens':count(get(usage,'output_tokens')),
            'cached_input_tokens':count(get(get(usage,'input_tokens_details'),'cached_tokens')),
            'reasoning_output_tokens':count(get(get(usage,'output_tokens_details'),'reasoning_tokens')),
            'cache_write_tokens':count(get(get(usage,'input_tokens_details'),'cache_write_tokens')),
            'cache_write_30m_tokens':count(get(get(get(usage,'input_tokens_details'),'cache_write_tokens_details'),'ttl_30m_tokens')),
            'cache_write_12h_tokens':count(get(get(get(usage,'input_tokens_details'),'cache_write_tokens_details'),'ttl_12h_tokens'))}


def pricing_file(path):
    if path is None:return None
    data=json.loads(Path(path).read_text())
    if not isinstance(data.get('models'),list) or not data['models'] or not data.get('source_url','').startswith('https://developers.openai.com/'):
        raise DataError('Pricing requires explicit model IDs and an official OpenAI source URL')
    for key in ('input_usd_per_million','cached_input_usd_per_million','output_usd_per_million', *[k for k in ('cache_write_30m_usd_per_million','cache_write_12h_usd_per_million') if k in data]):
        number=Decimal(str(data[key]))
        if not number.is_finite() or number<0:raise DataError('Invalid token price')
    if data.get('service_tier')!='default' or not data.get('verified_on'):
        raise DataError('Pricing must state verified date and default processing tier')
    return data


class Performance:
    def __init__(self,connection,pricing=None):
        self.db=connection;self.pricing=pricing
        self.db.executescript(SCHEMA)
        self.clocks={}
    def start_segment(self,run_id):
        key=uuid.uuid4().hex;self.clocks[key]=time.perf_counter()
        with self.db:self.db.execute("INSERT INTO agent_segments VALUES (?,?,?,NULL,NULL,'running')",(key,run_id,utcnow()))
        return key
    def end_segment(self,key,status):
        seconds=time.perf_counter()-self.clocks.pop(key)
        with self.db:self.db.execute('UPDATE agent_segments SET ended_at=?,seconds=?,status=? WHERE id=?',(utcnow(),seconds,status,key))
    def event(self,run_id,step,event,data):
        data=redact(data);key=data['attempt_id']
        if event=='started':
            with self.db:self.db.execute("INSERT INTO agent_api_requests VALUES (?,?,?, ?,NULL,NULL,'started',?,?)",
                (key,run_id,step,utcnow(),int(data['real_api']),json.dumps(data,sort_keys=True)))
        else:
            row=self.db.execute('SELECT details FROM agent_api_requests WHERE id=?',(key,)).fetchone()
            details={**json.loads(row[0]),**data}
            with self.db:self.db.execute('UPDATE agent_api_requests SET ended_at=?,seconds=?,status=?,details=? WHERE id=?',
                (utcnow(),data['seconds'],event,json.dumps(details,sort_keys=True),key))
    def snapshot(self,run_id):
        rows=self.db.execute('SELECT id,step,started_at,seconds,status,real_api,details FROM agent_api_requests WHERE run_id=? ORDER BY started_at,id',(run_id,)).fetchall()
        requests=[{'id':r[0],'step':r[1],'started_at':r[2],'seconds':r[3],'status':r[4],'real_api':bool(r[5]),**json.loads(r[6])} for r in rows]
        real=[r for r in requests if r['real_api']]
        usage_complete=bool(real) and all(r.get('input_tokens') is not None and r.get('output_tokens') is not None for r in real)
        def total(key):return sum(r[key] for r in real if r.get(key) is not None) if real and any(r.get(key) is not None for r in real) else None
        price=self.pricing
        cost=None;reason='No verified prices were supplied'
        if price:
            if not usage_complete:reason='Usage is unavailable for one or more real API attempts; total cost unknown'
            elif any(r.get('model_returned') not in price['models'] or r.get('service_tier') not in ('default',None) or r['input_tokens']>price.get('maximum_input_tokens',272000) for r in real):
                reason='Returned model, processing tier or context length does not match verified pricing'
            elif any(r.get('cached_input_tokens') is None for r in real):reason='Cache usage unavailable; total cost unknown'
            elif price.get('require_cache_write_usage') and any(r.get('cache_write_tokens') is None for r in real):
                reason='Cache-write usage unavailable; total cost unknown'
            else:
                value=Decimal(0)
                for r in real:
                    cached=r['cached_input_tokens'];writes=r.get('cache_write_tokens') or 0
                    ordinary=r['input_tokens']-cached-writes
                    write30=r.get('cache_write_30m_tokens');write12=r.get('cache_write_12h_tokens')
                    if writes and (write30 is None or write12 is None):
                        if price.get('default_cache_write_ttl')=='30m':write30,write12=writes,0
                        else:reason='Cache-write TTL unavailable; total cost unknown';value=None;break
                    if writes:
                        if write30+write12!=writes:raise DataError('Cache-write TTL counts disagree with total')
                        if any(k not in price for k in ('cache_write_30m_usd_per_million','cache_write_12h_usd_per_million')):
                            reason='Cache-write pricing unavailable; total cost unknown';value=None;break
                        value+=write30*Decimal(str(price['cache_write_30m_usd_per_million']))+write12*Decimal(str(price['cache_write_12h_usd_per_million']))
                    if ordinary<0:raise DataError('Reported cached usage exceeds input usage')
                    value+=ordinary*Decimal(str(price['input_usd_per_million']))+cached*Decimal(str(price['cached_input_usd_per_million']))+r['output_tokens']*Decimal(str(price['output_usd_per_million']))
                if value is not None:
                    cost=str(value/Decimal(1000000));reason='Estimate from provider-reported usage and cited token rates; not an invoice'
        segments=self.db.execute('SELECT seconds,status FROM agent_segments WHERE run_id=?',(run_id,)).fetchall()
        return {'real_api_requests':len(real),'injected_client_requests':len(requests)-len(real),
                'completed_real_responses':sum(r['status']=='completed' for r in real),
                'api_errors':sum(r['status']=='api_error' for r in real),'usage_complete':usage_complete,
                'input_tokens':total('input_tokens'),'output_tokens':total('output_tokens'),'cached_input_tokens':total('cached_input_tokens'),
                'cache_write_tokens':total('cache_write_tokens'),'cache_write_30m_tokens':total('cache_write_30m_tokens'),'cache_write_12h_tokens':total('cache_write_12h_tokens'),
                'reasoning_output_tokens':total('reasoning_output_tokens'),'estimated_api_cost_usd':cost,'cost_basis':reason,
                'pricing':price,'active_execution_seconds':sum(r[0] for r in segments if r[0] is not None),
                'unfinished_execution_segments':sum(r[1]=='running' for r in segments),
                'api_seconds':sum(r['seconds'] for r in real if r['seconds'] is not None),
                'requested_models':sorted({r['model_requested'] for r in real}),
                'returned_models':sorted({r['model_returned'] for r in real if r.get('model_returned')}),
                'requests':requests}
