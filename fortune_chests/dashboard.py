"""Run: streamlit run streamlit_app.py --server.address 127.0.0.1"""
import html
import json
import os
from pathlib import Path
import time

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from fortune_chests.models import DataError
from fortune_chests.presentation.data import (PROJECT,Dataset,ORIGINS,registered_sources,load_bundle,
    prefix_view,public_result,records_csv,register_provider,trace_events,job_events)
from fortune_chests.presentation.jobs import configure_environment,start_job
from fortune_chests.orchestration.security import redact

WORK=PROJECT/'work/dashboard';WORK.mkdir(parents=True,exist_ok=True)
PURPLE='#7360DF';INK='#18233B';TEAL='#078E83';RED='#D05865'
CSS='''
<style>

.stApp{background:#F4F6FA;color:#18233B} .block-container{max-width:1440px;padding-top:2rem;padding-bottom:2rem}
[data-testid="stSidebar"]{background:#132137;color:#edf2ff;border-right:0}
[data-testid="stSidebar"] *{color:inherit} [data-testid="stSidebar"] input{color:#18233B} [data-testid="stSidebar"] button{color:#18233B!important} [data-testid="stSidebar"] [role="combobox"]{color:#18233B!important} [data-testid="stSidebar"] label{color:#EDF2FF!important}
h1,h2,h3{letter-spacing:-.04em!important;color:#18233B} h1{font-size:2.6rem!important;font-weight:750!important;padding-bottom:.25rem!important}
[data-testid="stMetric"]{background:white;border:1px solid #E4E9F1;border-radius:14px;padding:15px 12px;min-height:106px}
[data-testid="stMetricLabel"]{font-size:.65rem;color:#6C7890} [data-testid="stMetricValue"]{font-size:1.4rem;font-weight:650;color:#18233B}
button[kind="primary"],button[data-testid="stBaseButton-primary"],button[data-testid="stBaseButton-primaryFormSubmit"]{background:#7360DF!important;border:0;border-radius:9px;min-height:42px}
.stTabs [data-baseweb="tab-list"]{gap:30px;border-bottom:1px solid #DDE3EF;margin-top:12px;margin-bottom:15px}
.stTabs [aria-selected="true"]{color:#7360DF!important} .stTabs [data-baseweb="tab-highlight"]{background:#7360DF}
.card{border:1px solid #E1E7F0;border-radius:14px;background:#fff;padding:20px 24px;margin:8px 0 18px}
.eyebrow{color:#78859C;font-size:11px;font-weight:750;letter-spacing:2px;text-transform:uppercase}
.tag{display:inline-block;background:#FFF0D5;color:#925B05;padding:7px 12px;border-radius:6px;font-size:11px;letter-spacing:1px;font-weight:750}
.small{font-size:12px;color:#7C8799;line-height:1.65}.hero{display:flex;justify-content:space-between;align-items:flex-start;gap:30px}
.side-brand{font-size:24px;font-weight:800;letter-spacing:-1px}.side-rule{height:1px;background:#34415A;margin:25px 0}
.chart-label{font-size:15px;font-weight:700;margin-top:16px}
[data-testid="stAlert"]{border-radius:10px} header[data-testid="stHeader"]{background:transparent}
</style>'''

@st.cache_data(show_spinner=False,ttl=3)
def cached_bundle(source_dict,partial):return load_bundle(Dataset(**source_dict),WORK/'views',allow_incomplete=partial)
@st.cache_data(show_spinner=False,max_entries=64)
def cached_prefix(bundle,count):return prefix_view(bundle,count)

def line_chart(path,field,title,ylabel,benchmark=None):
    fig=go.Figure()
    if path:
        stride=max(1,len(path)//750);points=path[::stride]
        if points[-1] is not path[-1]:points=points+[path[-1]]
        x=[p['round_number'] for p in points]
        # Declared session order, never inferred cross-session timestamp order.
        if len({p['session_id'] for p in path})>1:x=[i*stride+1 for i in range(len(points)-1)]+[len(path)]
        values=[float(p[field])/(100 if field=='observed_cumulative_profit_minor' else 1) for p in points]
        fig.add_trace(go.Scatter(x=x,y=values,mode='lines',line=dict(color=TEAL if field=='observed_cumulative_profit_minor' else PURPLE,width=2.6),
                                 fill='tozeroy' if field=='observed_cumulative_profit_minor' else None,fillcolor='rgba(7,142,131,.07)',name=title))
    if benchmark is not None:fig.add_hline(y=float(benchmark),line_dash='dash',line_color='#9A8DDA',annotation_text=f'Reference {benchmark}%')
    if field=='observed_cumulative_profit_minor':fig.add_hline(y=0,line_color='#D9DFE9',line_width=1)
    fig.update_layout(height=300,margin=dict(l=12,r=15,t=20,b=25),paper_bgcolor='white',plot_bgcolor='white',showlegend=False,
        font=dict(family='Arial',color='#7A879E',size=11),xaxis_title='Paid round / declared order',yaxis_title=ylabel,
        xaxis=dict(showgrid=False),yaxis=dict(gridcolor='#EEF1F6',zeroline=False))
    return fig


def checkpoint_table(bundle):
    rows=[];p=bundle['report']['validation']['progress']
    for n in (200,500,1000,2000,20000):
        cp=bundle['checkpoints'].get(n);s=cp['statistics'] if cp else None
        ci=s['confidence_intervals']['rtp_percent'] if s else None
        rows.append({'Checkpoint':f'{n:,}','Status':'Verified' if p['verified_prefix_rounds']>=n and p['coverage_complete'] else 'Not reached',
                     'RTP (%)':float(s['empirical_rtp_percent']) if s else None,'Net / $100':float(s['net_return_per_100_wagered']) if s else None,
                     '95% RTP interval':f'{ci[0]:.3f}–{ci[1]:.3f}%' if ci else 'Withheld / unavailable'})
    return pd.DataFrame(rows)


def show_trace(events):
    for i,e in enumerate(events):
        if e.get('node')=='execute':
            with st.expander(f"{i+1:02d}  {e.get('tool','tool')}  ·  {e.get('decision','')}  ·  {e.get('at','')[:19]} UTC"):
                st.json({k:v for k,v in e.items() if k not in ('at','node')},expanded=False)


def main():
    st.set_page_config(page_title='Fortune Chests | WIET Experiment Studio',page_icon='◈',layout='wide')
    st.markdown(CSS,unsafe_allow_html=True)
    from dataclasses import asdict
    environment=configure_environment()
    sources=registered_sources()
    registry=WORK/'providers-registry.json'
    if registry.exists():sources += [Dataset(**x).validate() for x in json.loads(registry.read_text())]
    with st.sidebar:
        st.markdown('<div class="side-brand">◈ WIET <span style="font-weight:300">/ Lab</span></div>',unsafe_allow_html=True)
        st.markdown('<div class="small" style="color:#91A1BD">AI ENGINEERING · EXPERIMENT STUDIO</div><div class="side-rule"></div>',unsafe_allow_html=True)
        st.markdown('**Experiment workspace**')
        key=st.selectbox('Data source',[s.key for s in sources],format_func=lambda x:next(s.label for s in sources if s.key==x),key='source_choice')
        source=next(s for s in sources if s.key==key)
        st.caption(ORIGINS[source.origin])
        if st.button('Refresh evidence'):cached_bundle.clear()
        auto_refresh=st.checkbox('Watch registered ledger',value=False,disabled=not bool(source.ledger),help='Refreshes a host-registered ledger; never initiates spins.')
        partial=st.checkbox('Analyze available subset',value=False,help='Explicitly enables arithmetic on incomplete evidence. Population intervals remain withheld.')
        st.markdown('<div class="side-rule"></div>',unsafe_allow_html=True)
        st.markdown('**Agent configuration**')
        mode_label=st.selectbox('Execution mode',['Real LLM · OpenAI','Offline policy · no model calls'],index=0 if environment['key_available'] else 1)
        mode='llm' if mode_label.startswith('Real') else 'offline'
        st.caption(f"Model: {environment['model']}" if mode=='llm' else 'Deterministic offline orchestration. This is not an LLM.')
        iid=st.checkbox('Affirm IID assumption for agent run',value=False,help='Required for newly computed population intervals; does not repair missing data or unobserved rare tails.')
        permit_live=False
        if source.live_config:
            permit_live=st.checkbox('Authorized demo observation only',value=False,disabled=os.environ.get('FC_ENABLE_LIVE')!='1',help='Requires current scoped host authorization and operator settlement state. Never initiates spins.')
        st.caption('No spin controls. No future-outcome predictions. Calculations run in deterministic Python tools.')
        st.markdown('<div class="side-rule"></div><div class="small" style="color:#91A1BD">98.08% loaded demo reference<br>96.08% public listing kept separate<br>Money: integer EUR cents</div>',unsafe_allow_html=True)
    try:bundle=cached_bundle(asdict(source),partial)
    except Exception as e:
        st.error(str(e) if isinstance(e,DataError) else 'The registered source could not be loaded. Check its local manifest and ledger.');return
    full=bundle['report'];progress=full['validation']['progress'];total=len(bundle['records']);exp=bundle['experiment']
    complete=full['validation']['valid_complete_sample']
    st.markdown(f'<div class="hero"><div><div class="eyebrow">WIET CORP / TAKE-HOME AI ENGINEERING</div><h1>Fortune Chests</h1><div style="color:#748198;font-size:15px">An auditable experiment, from request to evidence.</div></div><div style="text-align:right"><span class="tag">{ORIGINS[source.origin]}</span><div class="small" style="margin-top:10px">{html.escape(exp["configuration_id"])}<br>Benchmark {exp["benchmark_percent"]}% · {"Verified scope" if complete else "Incomplete evidence"}</div></div></div>',unsafe_allow_html=True)
    if source.origin=='synthetic':st.caption('SYNTHETIC EXPERIMENT REPLAY · No game spins. Scale-study toy expectation: 95%; 98.08% is a comparison reference, not its generator expectation.' if source.key=='synthetic_scale' else 'SYNTHETIC FIXTURE · Not observed game outcomes.')
    elif source.origin=='provider':st.info('PROVIDER-SUPPLIED OUTCOMES · '+source.provenance_reference)
    else:st.caption('OBSERVED VIRTUAL-MONEY DEMO · Winning and bonus finality have not been validated in the recorded pilot.')
    with st.expander('Ask the experiment agent',expanded=True):
        with st.form('agent_request'):
            request=st.text_area('Experiment request',value='Analyze 20,000 Fortune Chests demo spins from the selected registered dataset, evaluate returns per $100 wagered, compare statistical checkpoints, and generate an evidence-grounded report.',height=82,label_visibility='collapsed')
            left,right=st.columns([3,1])
            left.caption('Real LLM execution uses structured tool calls and aggregate evidence. It never receives every spin or calculates the statistics itself.')
            active=st.session_state.get('agent_job')
            active_running=bool(active and (Path(active)/'status.json').exists() and json.loads((Path(active)/'status.json').read_text()).get('status')=='running')
            submit=right.form_submit_button('Run agent →',type='primary',disabled=active_running or mode=='llm' and not environment['key_available'],width='stretch')
        if mode=='llm' and not environment['key_available']:st.warning('Real LLM is not configured in this process. Set OPENAI_API_KEY / OPENAI_MODEL or FC_ENV_FILE. No offline fallback is used.')
        if submit:
            try:
                job=start_job(source,request,mode,WORK/'jobs',allow_incomplete=partial,assume_iid=iid,permit_live=permit_live)
                st.session_state['agent_job']=str(job);st.session_state['last_job_source']=source.key
                st.success('Agent started. Open Agent trace to follow actual tool calls.')
            except Exception as e:st.error(str(e) if isinstance(e,DataError) else 'Agent could not start; inspect private local configuration.')
    if st.session_state.get('view_source')!=source.key:
        st.session_state.update(view_source=source.key,replay_count=total,playing=False)
    tabs=st.tabs(['Experiment overview','Checkpoints','Agent trace','Evidence & downloads','90-second demonstration'])
    with tabs[0]:
        a,b,c=st.columns([1,1,4])
        if a.button('▶ Replay',disabled=not complete or not total):st.session_state.update(replay_count=0,playing=True)
        if b.button('■ Pause'):st.session_state.playing=False
        if st.session_state.playing:st.session_state['cursor_'+source.key]=st.session_state.replay_count
        count=c.slider('Replay position',0,max(1,total),value=min(st.session_state.replay_count,total),disabled=not complete,key='cursor_'+source.key)
        if st.session_state.playing:count=min(st.session_state.replay_count,total)
        else:st.session_state.replay_count=count
        try:measured=cached_prefix(bundle,count) if complete else full
        except DataError as e:st.error(str(e));measured=full
        stats=measured['statistics'] if measured else None
        shown=count if complete else total
        st.progress(shown/max(1,exp['target_spins']),text=f"{'Replayed' if not source.ledger else 'Validated'} {shown:,} / {exp['target_spins']:,} records · {progress['missing_records']} missing · No new spins")
        cards=st.columns(5)
        cards[0].metric('COMPLETED RECORDS',f'{shown:,}',delta='replay position' if shown!=total else 'validated unique records',delta_color='off')
        cards[1].metric('SOURCE COMPLETENESS',f"{100*progress['data_completeness']:.1f}%" if progress['data_completeness'] is not None else 'Unknown',delta=f"{progress['missing_records']} missing",delta_color='off')
        cards[2].metric('EMPIRICAL RTP',f"{float(stats['empirical_rtp_percent']):.3f}%" if stats else '—',delta=f"Reference {exp['benchmark_percent']}%",delta_color='off')
        cards[3].metric('GROSS / $100',f"${float(stats['gross_return_per_100_wagered']):.3f}" if stats else '—',delta='normalized wager units',delta_color='off')
        cards[4].metric('NET / $100',f"${float(stats['net_return_per_100_wagered']):+.3f}" if stats else '—',delta='payout less wager',delta_color='off')
        if not complete:st.warning('Incomplete sample: '+str(full['reason'] or 'Subset arithmetic explicitly enabled; this is not a complete experiment.'))
        path=stats['cumulative_path'] if stats else []
        cols=st.columns(2)
        with cols[0]:
            st.markdown('<div class="chart-label">Cumulative profit / loss</div>',unsafe_allow_html=True)
            st.plotly_chart(line_chart(path,'observed_cumulative_profit_minor','Cumulative P/L','EUR credits'),width='stretch',key='pnl')
        with cols[1]:
            st.markdown('<div class="chart-label">RTP convergence</div>',unsafe_allow_html=True)
            st.plotly_chart(line_chart(path,'cumulative_rtp_percent','Empirical RTP','Return (%)',exp['benchmark_percent']),width='stretch',key='rtp')
        st.caption('Display curves are downsampled; statistics use all validated records. Replay does not create new observations.')
        if stats:
            cols=st.columns(5)
            for col,label,value in zip(cols,['TOTAL WAGERED','TOTAL PAYOUT','NET P/L','HIT RATE','SAMPLE VOLATILITY'],[
                f"€{stats['total_wagered_minor']/100:,.2f}",f"€{stats['total_payout_minor']/100:,.2f}",f"€{stats['net_profit_minor']/100:+,.2f}",
                f"{100*float(stats['hit_rate']):.2f}%",f"{stats['sample_stddev_payout_multiple']:.3f}×" if stats['sample_stddev_payout_multiple'] is not None else 'Unmeasurable']):col.metric(label,value)
            left,right=st.columns([1.2,1])
            with left:
                st.markdown('##### Payout distribution')
                d=stats['payout_distribution_minor'];fig=go.Figure(go.Bar(x=[f"€{r['payout_minor']/100:.2f}" for r in d],y=[r['count'] for r in d],marker_color=PURPLE))
                fig.update_layout(height=240,margin=dict(l=10,r=10,t=10,b=20),paper_bgcolor='white',plot_bgcolor='white',yaxis=dict(gridcolor='#EEF1F6'),yaxis_title='Records',xaxis_title='Paid-round payout (EUR)');st.plotly_chart(fig,width='stretch')
            with right:
                ci=stats['confidence_intervals'];interval=ci['rtp_percent']
                st.markdown('##### Uncertainty & risk')
                st.markdown(f"**95% RTP interval:** {interval[0]:.3f}% – {interval[1]:.3f}%" if interval else '**95% RTP interval: withheld**')
                st.caption(ci.get('suppression_reason') or 'Conditional paired bootstrap under the explicitly stated IID model; intervals are not simultaneous across checkpoints.')
                st.write(f"Maximum drawdown: €{stats['maximum_drawdown_minor']/100:.2f}" if stats['maximum_drawdown_minor'] is not None else 'Full-path maximum drawdown: withheld')
                st.caption('Sample volatility is the standard deviation of payout multiples, not the provider’s volatility classification. EUR credits are not converted to USD.')
        if st.session_state.playing:
            st.session_state.replay_count=min(total,shown+max(1,total//30))
            if shown>=total:st.session_state.playing=False
            else:time.sleep(.12);st.rerun()
    with tabs[1]:
        st.subheader('Five checkpoints. One evidence trail.')
        st.caption('Saved statistics describe verified prefixes. “Not reached” never becomes a zero result.')
        st.dataframe(checkpoint_table(bundle),width='stretch',hide_index=True)
        st.caption('Checkpoint comparisons are descriptive. Repeated intervals are not simultaneous or anytime-valid. A match to the benchmark does not guarantee future returns.')
    with tabs[2]:
        st.subheader('Agent execution, made inspectable')
        jobs=sorted((WORK/'jobs').glob('*/status.json'),key=lambda p:p.stat().st_mtime,reverse=True) if (WORK/'jobs').exists() else []
        job=st.session_state.get('agent_job')
        if jobs and not job:job=str(jobs[0].parent)
        if len(jobs)>1:
            selected_job=st.selectbox('Local persisted runs',[str(p.parent) for p in jobs],format_func=lambda p:Path(p).name)
            job=selected_job
        @st.fragment(run_every=2 if job and json.loads((Path(job)/'status.json').read_text()).get('status')=='running' else None)
        def active_job():
            if not job:return
            root=Path(job);status=json.loads((root/'status.json').read_text());st.info(f"{status['mode'].upper()} · {status['status']} · {status['run_id']}")
            show_trace(job_events(root/'graph.sqlite',status['run_id']))
            if status.get('performance'):
                p=status['performance'];st.json({k:p[k] for k in ('requested_models','real_api_requests','input_tokens','output_tokens','estimated_api_cost_usd','active_execution_seconds')})
            if status.get('report_path'):
                content=Path(status['report_path']).read_text();st.download_button('Download this agent report',redact(content),file_name='agent-report.json',on_click='ignore')
        active_job()
        saved=sorted((PROJECT/'example_results').glob('presentation/*-trace.jsonl'))
        if not saved:saved=sorted((PROJECT/'example_results/real_llm_verification').glob('*-trace.jsonl'))
        if saved:
            chosen=st.selectbox('Saved execution evidence',saved,format_func=lambda p:p.stem)
            st.caption('Saved real/offline execution evidence is labelled in its report; displaying it makes no model request.')
            evidence_path=chosen.with_name(chosen.name.replace('-trace.jsonl','-report.json'))
            if evidence_path.exists():
                evidence=json.loads(evidence_path.read_text());es=(evidence.get('evidence_report') or {}).get('statistics')
                if es:st.caption(f"Saved run source: {es['evidence_kind']} · {es['round_count']:,} records · {es['configuration_id']}. Independent of the current sidebar selection.")
            show_trace(trace_events(chosen))
            performance=chosen.with_name(chosen.name.replace('-trace.jsonl','-performance.json'))
            if performance.exists():
                p=json.loads(performance.read_text());st.json({k:p.get(k) for k in ('requested_models','real_api_requests','input_tokens','output_tokens','cache_write_tokens','estimated_api_cost_usd','active_execution_seconds')})
    with tabs[3]:
        st.subheader('Provenance is part of the result')
        st.write(f"**{ORIGINS[source.origin]}** · Configuration `{exp['configuration_id']}` · RTP reference {exp['benchmark_percent']}%")
        st.json({'source_key':source.key,'origin':ORIGINS[source.origin],'reference':source.provenance_reference,
                 'validation':full['validation'],'interval_note':'Conditional intervals do not cover unseen rare tails or repair incomplete evidence.'},expanded=False)
        dl=st.columns(3)
        dl[0].download_button('↓ Experimental report · JSON',public_result(bundle,full),file_name=source.key+'-report.json',mime='application/json',on_click='ignore')
        dl[1].download_button('↓ Validated records · CSV',records_csv(bundle),file_name=source.key+'-records.csv',mime='text/csv',on_click='ignore')
        guide=PROJECT/'EXPERIMENT_RESULTS.md'
        if guide.exists():dl[2].download_button('↓ Experiment findings · Markdown',guide.read_text(),file_name='experiment-findings.md',on_click='ignore')
        with st.expander('Register an authorized provider export'):
            st.caption('Normalized JSON only; real provider outcomes stay distinct from observed demo captures and synthetic tests. This does not certify browser or bonus settlement.')
            st.caption('Host-local shared storage: do not upload confidential data to a public demonstration deployment.')
            with st.form('provider_upload'):
                upload=st.file_uploader('Normalized provider paid-round records',type=['json'])
                cfg=st.text_input('Provider configuration ID');reference=st.text_input('Provider provenance / authorization reference')
                ses=st.text_input('Full session identity or documented sanitized alias')
                c=st.columns(3);first=c[0].number_input('First expected round',min_value=1,value=1);last=c[1].number_input('Last expected round',min_value=1,value=200);benchmark=c[2].text_input('Actual configuration RTP (%)',value='98.08')
                attested=st.checkbox('Provider confirms these are final settled paid rounds including parent-round bonus payouts')
                register=st.form_submit_button('Validate and register provider data')
            if register:
                try:
                    if upload is None:raise DataError('Upload the provider normalized JSON export')
                    new=register_provider(upload.getvalue(),output_dir=WORK/'providers',configuration_id=cfg,benchmark_percent=benchmark,first_round=int(first),last_round=int(last),session_id=ses,reference=reference,final_settlement_confirmed=attested)
                    entries=json.loads(registry.read_text()) if registry.exists() else [];entries.append(asdict(new));registry.write_text(json.dumps(entries,indent=2))
                    st.success('Provider source registered separately. Select it in the sidebar. Missing rows remain missing.')
                except Exception as e:st.error(str(e) if isinstance(e,DataError) else 'Provider export failed validation; review its schema and declared scope.')
    with tabs[4]:
        st.subheader('From request to evidence in 90 seconds')
        st.caption('SYNTHETIC EXPERIMENT REPLAY throughout. Animated data reveal, not footage of game spins or a claim of live collection speed.')
        video=PROJECT/'example_results/presentation/fortune_chests_synthetic_replay.mp4'
        if video.exists():
            st.video(str(video));st.download_button('↓ Download 90-second MP4',video.read_bytes(),file_name=video.name,mime='video/mp4',on_click='ignore')
        else:st.info('Render the reusable presentation video with python -m fortune_chests.presentation.video.')
    if auto_refresh:
        time.sleep(2);st.rerun()
    st.caption('WIET CORP · Fortune Chests experiment studio | Deterministic tools · Immutable evidence · Bounded LLM orchestration')
