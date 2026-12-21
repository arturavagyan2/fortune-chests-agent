"""Reusable data-grounded 90-second motion-graphics replay. Never game footage."""
import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import time
import textwrap
from PIL import Image,ImageDraw,ImageFont
import imageio_ffmpeg
from ..models import DataError
from ..store import CHECKPOINTS
from .data import PROJECT,Dataset,ORIGINS,load_bundle,trace_events
BG='#0E192C';CARD='#16253C';EDGE='#2B3B55';TEXT='#F2F5FB';MUTED='#94A5C0';MINT='#61D9B6';LILAC='#AA9CFF';AMBER='#EFCC83';PINK='#F28C9D'
W,H=1920,1080
FONTS={}
def font(size,bold=False):
    key=(size,bold)
    if key not in FONTS:
        p=Path('/usr/share/fonts/truetype/dejavu')/('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf')
        FONTS[key]=ImageFont.truetype(str(p),size) if p.exists() else ImageFont.load_default(size=size)
    return FONTS[key]

def replay_count(seconds,total):
    """Animation positions, not collection timestamps or invented records."""
    knots=[(18,0)]+[(t,n) for t,n in zip((26,34,42,50,70),CHECKPOINTS) if n<=total]
    if knots[-1][1]!=total:knots.append((70,total))
    if seconds<=18:return 0
    if seconds>=70:return total
    for (a,x),(b,y) in zip(knots,knots[1:]):
        if a<=seconds<=b:
            f=(seconds-a)/(b-a)
            return min(total,int(x+(y-x)*(f*f*(3-2*f))))
    return total

class Renderer:
    def __init__(self,bundle,*,performance=None,events=None,duration=90,request=None):
        self.request=request;self.duration=duration;self.bundle=bundle;self.stats=bundle['report']['statistics'];self.path=self.stats['cumulative_path']
        self.total=len(self.path);self.performance=performance or {};self.events=events or []
        self.origin=ORIGINS[bundle['source']['origin']]
        self.marker='SYNTHETIC EXPERIMENT REPLAY / NO GAME SPINS' if bundle['source']['origin']=='synthetic' else self.origin+' / DATA REPLAY, NOT LIVE FOOTAGE'
        if not bundle['report']['validation']['valid_complete_sample']:self.marker+=' / INCOMPLETE EVIDENCE'
        self.base=Image.new('RGB',(W,H),BG);d=ImageDraw.Draw(self.base)
        for y in range(H):d.line((0,y,W,y),fill=tuple(int(a+(b-a)*y/H) for a,b in zip((14,25,44),(21,34,55))))
    def text(self,xy,text,size=24,color=TEXT,bold=False,anchor=None):self.d.text(xy,str(text),font=font(size,bold),fill=color,anchor=anchor)
    def panel(self,box):self.d.rounded_rectangle(box,radius=18,fill=CARD,outline=EDGE,width=1)
    def eyebrow(self,xy,text):self.text(xy,text,16,MUTED,True)
    def pill(self,xy,text):
        x,y=xy;width=self.d.textlength(text,font=font(16,True))+30
        self.d.rounded_rectangle((x,y,x+width,y+35),radius=7,fill='#3B3326');self.text((x+15,y+7),text,16,AMBER,True)
    def header(self,t,chapter):
        self.text((64,43),'◈ WIET / LAB',26,TEXT,True);self.text((64,86),'FORTUNE CHESTS / AI EXPERIMENT STUDIO',14,MUTED,True)
        self.text((1854,53),chapter.upper(),17,MUTED,True,anchor='ra');self.d.line((64,126,1856,126),fill=EDGE,width=1)
        self.pill((64,145),self.marker);self.text((1856,162),f'{int(t*self.duration/90):02d} / {int(self.duration)} SEC',16,MUTED,anchor='ra')
        self.d.line((64,1028,1856,1028),fill=EDGE,width=1)
        self.text((64,1047),self.marker+' • NORMALIZED RETURNS, NOT EUR/USD CONVERSION',14,AMBER,True)
        self.d.rounded_rectangle((1390,1052,1856,1058),radius=3,fill=EDGE)
        self.d.rounded_rectangle((1390,1052,1390+466*min(1,t/90),1058),radius=3,fill=LILAC)
    def chart(self,box,n,field,title,color,benchmark=False):
        x,y,w,h=box;self.panel((x,y,x+w,y+h));self.text((x+28,y+22),title,23,TEXT,True)
        left,right,top,bottom=x+75,x+w-28,y+84,y+h-50
        samples=self.path[:n];divisor=1 if benchmark else 100
        values=[float(p[field])/divisor for p in samples]
        if benchmark:values.append(float(self.stats['benchmark_percent']))
        low,high=(min(values+[0]),max(values+[0])) if not benchmark else (min(values+[90]),max(values+[105]))
        pad=max((high-low)*.12,1);low-=pad;high+=pad
        def py(value):return bottom-(value-low)/(high-low)*(bottom-top)
        for k in range(5):
            v=low+(high-low)*k/4;yy=py(v);self.d.line((left,yy,right,yy),fill='#25354E',width=1);self.text((left-13,yy),f'{v:.0f}',14,MUTED,anchor='rm')
        if benchmark:
            yy=py(float(self.stats['benchmark_percent']))
            for xx in range(int(left),int(right),14):self.d.line((xx,yy,min(right,xx+6),yy),fill='#897ACB',width=2)
            self.text((right,yy-9),f"{self.stats['benchmark_percent']}% REFERENCE",12,LILAC,anchor='rb')
        if n:
            indices=list(range(0,n,max(1,n//700)))
            if indices[-1]!=n-1:indices.append(n-1)
            coords=[(left+i/max(1,n-1)*(right-left),py(float(samples[i][field])/divisor)) for i in indices]
            if len(coords)>1:self.d.line(coords,fill=color,width=3)
            xx,yy=coords[-1];self.d.ellipse((xx-5,yy-5,xx+5,yy+5),fill=color)
        self.text((left,bottom+17),'1' if n else '0',14,MUTED);self.text((right,bottom+17),f'{n:,} RECORDS',14,MUTED,anchor='ra')
    def cards(self,n,y=310):
        rtp=self.path[n-1]['cumulative_rtp_percent'] if n else None;pnl=self.path[n-1]['observed_cumulative_profit_minor']/100 if n else None
        vals=[(f'{n:,}','RECORDS REVEALED',TEXT),(f'{float(rtp):.3f}%' if rtp is not None else '—','EMPIRICAL RTP',LILAC),
              (f'{float(rtp):.3f}' if rtp is not None else '—','GROSS / $100',TEXT),
              (f'{Decimal(rtp)-100:+.3f}' if rtp is not None else '—','NET / $100',MINT if rtp is not None and Decimal(rtp)>=100 else PINK),
              (f'€{pnl:+,.2f}' if pnl is not None else '—','CUMULATIVE P/L',MINT if pnl is not None and pnl>=0 else PINK)]
        width=(1792-4*18)/5
        for i,(value,label,color) in enumerate(vals):
            x=64+i*(width+18);self.panel((x,y,x+width,y+122));self.text((x+23,y+21),label,14,MUTED,True);self.text((x+23,y+56),value,34,color,True)
    def draw(self,t):
        self.im=self.base.copy();self.d=ImageDraw.Draw(self.im)
        if t<8:
            self.header(t,'01 / The question');self.eyebrow((64,245),'AUTONOMOUS ORCHESTRATION. DETERMINISTIC ANALYSIS.')
            self.text((64,296),'From a question',70,TEXT,True);self.text((64,390),f'to {self.total:,} auditable records.',60,TEXT,True)
            self.text((68,515),'A bounded LLM agent. An immutable ledger.',29,MUTED);self.text((68,560),'Every claim tied to its source.',29,MUTED);self.pill((68,650),self.origin)
            self.panel((1260,265,1856,885))
            for i,(title,detail) in enumerate([('01  Request','Natural language → configuration'),('02  Evidence','Validation and provenance'),('03  Analysis','Deterministic statistical tools'),('04  Report','Results, uncertainty and trace')]):
                y=310+i*133;self.text((1294,y),title,26,LILAC,True);self.text((1294,y+46),detail,20,MUTED)
            self.text((68,875),'WIET CORP / AI ENGINEERING TAKE-HOME',18,MUTED,True)
        elif t<18:
            self.header(t,'02 / The agent');self.text((64,216),'One request. Structured tools.',48,TEXT,True)
            self.panel((64,315,1100,920));self.eyebrow((96,350),'EXPERIMENT REQUEST / REPLAY OF SAVED EXECUTION')
            request=self.request or f'Analyze {self.total:,} available Fortune Chests records, evaluate normalized returns, compare checkpoints and report evidence limitations.'
            for i,line in enumerate(textwrap.wrap(request,width=48)[:6]):self.text((96,410+i*50),line,29,TEXT,True)
            self.text((96,766),'The model calls tools; Python computes statistics.',22,MINT);self.text((96,816),'Aggregate evidence only. No per-spin prompt loop.',20,MUTED)
            self.panel((1132,315,1856,920));self.eyebrow((1164,350),'ACTUAL TOOL RECEIPTS / ANIMATED REVEAL')
            tools=[e for e in self.events if e.get('node')=='execute' and e.get('decision')=='success'][:7]
            for i,e in enumerate(tools):
                if (t-8)/10*7>i:self.text((1168,414+i*62),'✓  '+e['tool'],25,MINT if i<3 else LILAC)
            if not tools:self.text((1168,450),'No execution trace supplied.',23,MUTED)
        elif t<72:
            self.header(t,'03 / The experiment replay');n=replay_count(t,self.total)
            self.text((64,210),'Follow the evidence as it accumulates.',42,TEXT,True)
            self.text((64,269),'Animated data reveal • replay speed is independent of collection and agent execution time',20,MUTED);self.cards(n)
            self.chart((64,456,878,377),n,'observed_cumulative_profit_minor','Cumulative profit / loss · EUR',MINT)
            self.chart((964,456,892,377),n,'cumulative_rtp_percent','Empirical RTP · %',LILAC,True)
            cp=[(k,v) for k,v in self.bundle['checkpoints'].items() if k<=n];latest=max(cp,key=lambda item:item[0])[1]['statistics'] if cp else None
            self.panel((64,854,1856,1002))
            if latest:
                ci=latest['confidence_intervals']['rtp_percent'];ci_text=f'{ci[0]:.3f}%–{ci[1]:.3f}%' if ci else 'withheld'
                self.eyebrow((90,876),f"LATEST VERIFIED CHECKPOINT / {latest['round_count']:,} RECORDS")
                self.text((90,912),f"RTP {latest['empirical_rtp_percent']}%   |   95% interval {ci_text}",25,TEXT,True)
                self.text((90,959),'Conditional on the stated model. Checkpoint intervals are not simultaneous or anytime-valid.',16,MUTED)
            else:self.text((90,902),'Start at zero. No result is inferred before data is revealed.',25,MUTED)
            for i,c in enumerate(CHECKPOINTS):self.text((1350+(i%3)*155,892+(i//3)*50),('● ' if c<=n else '○ ')+f'{c:,}',19,MINT if c<=n else MUTED,True)
        else:
            self.header(t,'04 / Results and accountability');self.text((64,210),'Results with their limits attached.',44,TEXT,True);self.cards(self.total,y=293)
            if t<82:
                self.panel((64,444,1100,997));self.eyebrow((96,476),'FINAL DATASET / DETERMINISTIC STATISTICAL REPORT');ci=self.stats['confidence_intervals']['rtp_percent']
                rows=[('Total wagered',f"€{self.stats['total_wagered_minor']/100:,.2f}"),('Total payout',f"€{self.stats['total_payout_minor']/100:,.2f}"),
                      ('95% conditional RTP interval',f'{ci[0]:.3f}%–{ci[1]:.3f}%' if ci else 'Withheld'),('Sample SD / payout multiple',f"{self.stats['sample_stddev_payout_multiple']:.3f}×" if self.stats['sample_stddev_payout_multiple'] is not None else 'Not estimable'),
                      ('Maximum drawdown',f"€{self.stats['maximum_drawdown_minor']/100:.2f}" if self.stats['maximum_drawdown_minor'] is not None else 'Withheld')]
                for i,(key,value) in enumerate(rows):yy=540+i*77;self.text((96,yy),key,23,MUTED);self.text((1065,yy),value,25,TEXT,True,anchor='ra')
                self.panel((1132,444,1856,997));self.eyebrow((1164,476),'PAYOUT DISTRIBUTION / INPUT RECORD COUNTS')
                dist=self.stats['payout_distribution_minor'];max_count=max(x['count'] for x in dist)
                for i,row in enumerate(dist[:7]):
                    yy=548+i*77;self.text((1164,yy),f"€{row['payout_minor']/100:.2f}",21,MUTED);self.d.rounded_rectangle((1260,yy,1260+420*row['count']/max_count,yy+25),radius=5,fill=LILAC);self.text((1820,yy),f"{row['count']:,}",20,TEXT,anchor='ra')
            else:
                self.panel((64,444,944,997));self.eyebrow((96,476),'WHAT THIS DEMONSTRATES')
                coverage=self.stats['progress']['data_completeness']
                coverage_label=f'{100*coverage:.1f}% coverage of the declared scope' if coverage is not None else 'Unknown scope; coverage withheld'
                for i,text in enumerate([f'{self.total:,} persisted, auditable records',coverage_label,f"{len(self.bundle['checkpoints'])} saved checkpoint reports",'Replayable inputs and provenance']):self.text((96,540+i*65),'✓  '+text,25,MINT)
                self.text((96,824),'Synthetic results do not estimate game RTP.' if self.bundle['source']['origin']=='synthetic' else 'This sample does not predict future outcomes.',23,AMBER,True)
                self.text((96,876),'Provider bonus finality requires separate evidence.',21,MUTED);self.text((96,925),'No predictions. No invented observed outcomes.',21,MUTED)
                self.panel((976,444,1856,997));self.eyebrow((1008,476),'AGENT EXECUTION / MEASURED, NOT VIDEO TIME');p=self.performance
                models=', '.join(p.get('returned_models',[])) or 'No model evidence supplied'
                rows=[('Model',models),('Real API requests',str(p.get('real_api_requests','Unavailable'))),('Input / output tokens',f"{p.get('input_tokens','—')} / {p.get('output_tokens','—')}"),
                      ('Estimated API cost',('$'+str(p['estimated_api_cost_usd'])) if p.get('estimated_api_cost_usd') is not None else 'Unknown'),('Active execution',f"{p['active_execution_seconds']:.3f} seconds" if p.get('active_execution_seconds') is not None else 'Unavailable')]
                for i,(key,value) in enumerate(rows):yy=536+i*76;self.text((1008,yy),key,21,MUTED);self.text((1820,yy+29),value,22,TEXT,True,anchor='ra')
                self.text((1008,947),'Token-rate estimate, not an invoice.',17,MUTED)
        if self.bundle['experiment']['configuration_id']=='SYNTHETIC_TOY_SCALE_V1':self.text((1856,194),'TOY EXPECTATION 95% / GAME REFERENCE '+self.stats['benchmark_percent']+'%',14,AMBER,True,anchor='ra')
        return self.im

def render_video(output,*,manifest=None,report_path=None,checkpoint_dir=None,origin='synthetic',reference='',performance_path=None,trace_path=None,duration=90,fps=30):
    if duration<1 or duration>300 or fps not in (10,24,25,30):raise DataError('Use duration 1–300 seconds and fps 10/24/25/30')
    scale=PROJECT/'example_results/synthetic-scale-20261221'
    source=Dataset('video_source','Presentation dataset',origin,str(manifest or scale/'replay.json'),str(report_path or scale/'checkpoint-20000.json') if manifest is None or report_path else '',checkpoint_dir=str(checkpoint_dir or scale) if manifest is None or checkpoint_dir else '',provenance_reference=reference)
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists():raise DataError('Refusing to overwrite an existing video')
    bundle=load_bundle(source,PROJECT/'work/video-cache',allow_incomplete=True)
    if not bundle['report']['statistics'] or not bundle['records']:raise DataError('No actual input records available for replay')
    performance=json.loads(Path(performance_path).read_text()) if performance_path else {}
    events=trace_events(trace_path);request=None
    if performance_path:
        agent_report=Path(performance_path).with_name(Path(performance_path).name.replace('-performance.json','-report.json'))
        if not agent_report.exists() or not trace_path:raise DataError('Agent metrics require their matching report and trace')
        evidence=json.loads(agent_report.read_text());measured=evidence.get('evidence_report',{}).get('statistics')
        if not measured or any(measured[k]!=bundle['report']['statistics'][k] for k in ('configuration_id','round_count','total_wagered_minor','total_payout_minor','evidence_kind','benchmark_percent')):
            raise DataError('Agent execution evidence belongs to a different dataset/configuration')
        if performance.get('real_api_requests',0)>0 and not evidence.get('real_llm_execution'):raise DataError('Real execution label disagrees with agent report')
        request=evidence['request']
    renderer=Renderer(bundle,performance=performance,events=events,duration=duration,request=request)
    writer=imageio_ffmpeg.write_frames(str(output),(W,H),fps=fps,codec='libx264',pix_fmt_in='rgb24',pix_fmt_out='yuv420p',macro_block_size=1,ffmpeg_log_level='error',output_params=['-preset','fast','-crf','20','-movflags','+faststart'])
    frames=round(duration*fps);started=time.perf_counter();writer.send(None)
    try:
        for i in range(frames):
            t=i/fps;frame=renderer.draw(t*90/duration);writer.send(frame.tobytes())
            if i%fps==0 and int(t) in {0,12,26,34,42,50,70,78,88}:frame.save(output.with_name(output.stem+f'-{int(t):02d}s.jpg'),quality=94)
            if i%(fps*15)==0:print(json.dumps({'rendered_seconds':i/fps,'duration_seconds':duration}),flush=True)
    finally:writer.close()
    meta={'source_sha256':hashlib.sha256(Path(source.manifest).read_bytes()).hexdigest(),'origin':ORIGINS[origin],'evidence_kind':bundle['experiment']['evidence_kind'],'configuration_id':bundle['experiment']['configuration_id'],'record_count':len(bundle['records']),'source_coverage':bundle['report']['validation']['progress']['data_completeness'],
          'duration_seconds':duration,'fps':fps,'frame_count':frames,'width':W,'height':H,'codec':'H.264','pixel_format':'yuv420p','audio':'none (intentional silent motion graphics)','render_seconds':time.perf_counter()-started,'video_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
          'agent_performance_source':str(performance_path) if performance_path else None,'agent_trace_source':str(trace_path) if trace_path else None,'limitations':['Animated reveal of existing data, not live game footage or collection speed.','Synthetic toy expectation is not game RTP.','Statistical values come from deterministic reports and their cumulative paths.']}
    output.with_suffix('.json').write_text(json.dumps(meta,indent=2)+'\n');return meta

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True);p.add_argument('--manifest');p.add_argument('--report',dest='report_path');p.add_argument('--checkpoint-dir');p.add_argument('--origin',choices=list(ORIGINS),default='synthetic');p.add_argument('--reference',default='');p.add_argument('--agent-performance',dest='performance_path');p.add_argument('--agent-trace',dest='trace_path');p.add_argument('--duration',type=float,default=90);p.add_argument('--fps',type=int,default=30)
    result=render_video(**vars(p.parse_args(argv)));print(json.dumps(result,indent=2));return 0
if __name__=='__main__':raise SystemExit(main())
