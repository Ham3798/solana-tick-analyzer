#!/usr/bin/env python3
"""Ten consecutive slots; tx ordinal and BBO receipt time stay separate."""
import csv, gzip, hashlib, json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import style

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'build'
DATA = ROOT / 'data/case'
OUT = BASE / 'ten_slot_case'
PROGRAMS = ['BisonFi', 'Tessera', 'Scorch']
CORE = {'AgaveBam', 'FireBAM', 'JitoLabs', 'HarmonicAgave'}
BAM = {'AgaveBam', 'FireBAM'}

def read(p):
    with (gzip.open(p, 'rt') if p.suffix == '.gz' else p.open()) as f:
        return list(csv.DictReader(f))

def write(name, rows):
    with (OUT / name).open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    paths = [DATA / name for name in ['slots.csv', 'events.csv', 'swaps.csv',
                                       'bbo_receipts.csv', 'candidate_windows.csv']]
    selected_blocks = read(paths[0])
    selected_events = read(paths[1])
    selected_legs = read(paths[2])
    all_quotes = read(paths[3])
    candidates = read(paths[4])
    chosen = candidates[0]
    start = int(chosen['start_slot'])
    slots = set(range(start, start + 10))
    blocks = {int(row['slot']): row for row in selected_blocks}
    assert set(blocks) == slots
    assert all(row['tick'] == '' for row in selected_events)
    def x(r):
        s = int(r['slot']); n = int(blocks[s]['slot_transaction_count'])
        assert 0 <= int(r['transaction_index']) < n
        return s-start+(int(r['transaction_index'])+.5)/n
    # Do not map UTC to slots: ten slots have repeated integer-second blockTime.
    t0 = min(int(b['block_time']) for b in selected_blocks)-1
    t1 = max(int(b['block_time']) for b in selected_blocks)+1
    quotes = [r for r in all_quotes if t0*1e6 <= int(r['local_timestamp']) <= t1*1e6]
    assert quotes
    write('candidate_windows.csv', candidates)
    write('slots.csv', selected_blocks)
    write('events.csv', [{**r, 'plot_x_slot_ordinal':x(r)} for r in selected_events])
    write('swaps.csv', [{**r, 'plot_x_slot_ordinal':x(r)} for r in selected_legs])
    write('bbo_receipts.csv',quotes)
    active_programs=[program for program in PROGRAMS if any(r['program']==program for r in selected_legs)]
    chart_style = style
    chart_style.style()
    plt.rcParams.update({'axes.spines.top':False,'axes.spines.right':False,'font.size':10,'svg.fonttype':'none'})
    fig = plt.figure(figsize=(24,10+2*(len(active_programs)-1)))
    gs = fig.add_gridspec(3+len(active_programs),1,height_ratios=[1.5,.65,1.1]+[1.75]*len(active_programs),hspace=.6)
    price_ax = fig.add_subplot(gs[0]); leader_ax=fig.add_subplot(gs[1])
    event_ax=fig.add_subplot(gs[2],sharex=leader_ax)
    cost_axes = [fig.add_subplot(gs[i],sharex=leader_ax) for i in range(3,3+len(active_programs))]
    ts = np.array([int(r['local_timestamp'])/1e6-t0 for r in quotes])
    bids = np.array([float(r['bid_price']) for r in quotes]); asks=np.array([float(r['ask_price']) for r in quotes])
    price_ax.step(ts,bids,where='post',color=chart_style.TEAL,lw=1.6,label='Binance bid')
    price_ax.step(ts,asks,where='post',color=chart_style.CORAL,lw=1.6,label='Binance ask')
    price_ax.step(ts,(bids+asks)/2,where='post',color=chart_style.GREY,lw=1,ls='--',label='BBO mid')
    price_ax.set(xlim=(0,t1-t0),ylabel='SOLUSDC price')
    price_ax.ticklabel_format(axis='y',style='plain',useOffset=False)
    price_ax.legend(loc='upper left',ncol=3,fontsize=9,frameon=False)
    timeline_axes = [leader_ax,event_ax,*cost_axes]
    for ax in timeline_axes:
        ax.set_xlim(0,10)
        for j,b in enumerate(selected_blocks):
            ax.axvspan(j,j+1,facecolor=chart_style.PURPLE if b['client_snapshot'] in BAM else chart_style.TEAL,alpha=.055,zorder=0)
            ax.axvline(j,color=chart_style.GRID,lw=.8,zorder=0)
        ax.axvline(10,color=chart_style.GRID,lw=.8)
    for j,b in enumerate(selected_blocks):
        client=chart_style.DISPLAY_CLIENT.get(b['client_snapshot'],b['client_snapshot'])
        leader_ax.text(j+.5,.5,f'{b["slot"]}\n{client}\nleader {b["leader_identity"][:8]}… · {int(b["slot_transaction_count"]):,} tx',
                       ha='center',va='center',fontsize=8.7,color=chart_style.PURPLE if client in ['AgaveBAM','FireBAM'] else chart_style.INK)
    leader_ax.set(ylim=(0,1),yticks=[])
    leader_ax.spines[['left','bottom']].set_visible(False)
    event_ax.set(ylim=(-.65,2*len(active_programs)-1.2),yticks=[2*(len(active_programs)-1)-2*i for i in range(len(active_programs))],yticklabels=active_programs)
    for pi,program in enumerate(active_programs):
        for kind,dy,color in [('update',.25,chart_style.CORAL),('swap',-.25,chart_style.TEAL)]:
            y=2*(len(active_programs)-1)-2*pi+dy
            rs=[r for r in selected_events if r['program']==program and r['event_kind']==kind]
            event_ax.scatter([x(r) for r in rs],[y]*len(rs),marker='|' if kind=='update' else 'o',
                             s=125 if kind=='update' else 24,color=color,linewidths=1.1,zorder=3)
            event_ax.axhline(y,color=chart_style.GRID,lw=.5,zorder=0)
    event_ax.legend(handles=[Line2D([],[],marker='|',color=chart_style.CORAL,ls='',markersize=10,label='Matching-scope update candidate'),
                             Line2D([],[],marker='o',color=chart_style.TEAL,ls='',label='Verified SOL/USDC swap')],
                    loc='upper left',bbox_to_anchor=(0,1.24),ncol=2,frameon=False,fontsize=10)
    event_ax.set_ylabel('Recorded events')
    annotation_n=0
    for ax,program in zip(cost_axes,active_programs):
        rows=[r for r in selected_legs if r['program']==program and r['signed_taker_cost_bps']]
        missing=[r for r in selected_legs if r['program']==program and not r['signed_taker_cost_bps']]
        values=[float(r['signed_taker_cost_bps']) for r in rows]
        extent=max([abs(v) for v in values]+[1]);ax.set_ylim(-extent*1.75,extent*1.75)
        ax.axhline(0,color=chart_style.GREY,lw=.85)
        ax.grid(axis='y',color=chart_style.GRID,linestyle='--',alpha=.5)
        sorted_rows=sorted(rows,key=lambda r:(x(r),r['invocation_id']))
        per_slot={slot:[r for r in sorted_rows if int(r['slot'])==slot] for slot in slots}
        for i,r in enumerate(sorted_rows):
            xx=x(r);v=float(r['signed_taker_cost_bps']);buy=r['taker_direction']=='buy_base'
            color=chart_style.TEAL if buy else chart_style.PURPLE
            ax.vlines(xx,0,v,color=color,alpha=.5,lw=.8)
            ax.scatter(xx,v,marker='^' if buy else 'v',s=30,color=color,zorder=3)
            group=per_slot[int(r['slot'])];local_i=next(j for j,z in enumerate(group) if z['invocation_id']==r['invocation_id'])
            label_x=int(r['slot'])-start + (.5 if len(group)==1 else .12+.76*local_i/(len(group)-1))
            label_y=(1 if v>=0 else -1)*extent*(1.05+.3*(local_i%2))
            ax.annotate(f'{v:+.2f}',(xx,v),xytext=(label_x,label_y),
                        textcoords='data',ha='center',fontsize=7.5,color=chart_style.INK,
                        arrowprops={'arrowstyle':'-','lw':.35,'color':chart_style.GREY})
            annotation_n+=1
        for r in missing:
            ax.scatter(x(r),0,marker='x',color=chart_style.GREY,s=28)
        ax.set_ylabel(f'{program}\ncost (bps)')
        ax.set_title(f'{program} · {len(rows)} priced swaps · {len(missing)} unavailable',fontsize=10,loc='left',pad=7)
        if not rows and not missing:ax.text(.5,.5,'No verified SOL/USDC swaps',transform=ax.transAxes,ha='center',color=chart_style.GREY)
    for ax in timeline_axes[:-1]:ax.tick_params(axis='x',labelbottom=False,bottom=False)
    cost_axes[-1].set_xticks(np.arange(0,10,.25),['0' if abs(v%1)<1e-9 else ('50%' if abs(v%1-.5)<1e-9 else '') for v in np.arange(0,10,.25)])
    fig.legend(handles=[Line2D([],[],marker='^',color=chart_style.TEAL,ls='',label='Buy SOL'),
                                 Line2D([],[],marker='v',color=chart_style.PURPLE,ls='',label='Sell SOL'),
                                 Line2D([],[],marker='x',color=chart_style.GREY,ls='',label='BBO / side unavailable')],
                         loc='lower left',bbox_to_anchor=(.075,.08),ncol=3,frameon=False,fontsize=9)
    chart_style.add_title(fig, 'BBO, Updates and Swap Execution',
                    'BisonFi · SOL/USDC · 10 consecutive slots')
    fig.text(.04,.014,'BBO cost: last receipt ≤ integer-second blockTime, age ≤ 1 s; side-adjusted, negative = better than reference mid. Labels show each signed swap invocation.\n'
             'Update = successful signed update-shape candidate touching an observed swap scope; not a proven quote write. Scorch uses shared-state proxy.\n'
             'The upper receipt-time axis is separate from the slot / TX-order axis. No measured intrablock tick timestamps; these are not tick-time BBO costs.',fontsize=9,color=chart_style.GREY)
    fig.subplots_adjust(left=.075,right=.98,top=.88,bottom=.21)
    for ext in ['png','pdf','svg']:fig.savefig(OUT/f'ten_slots_order_bbo.{ext}',dpi=180,bbox_inches='tight',facecolor='white')
    validation=dict(status='PASS',selection=chosen,candidate_window_n=len(candidates),selection_rule='Earliest consecutive 10-slot window: core clients only; 3–7 BAM slots; 12–28 signed BisonFi swaps; >=6 Bison update+signed-swap slots; all 10 block anchors BBO-covered; >=2 distinct BBO price levels between first/last blockTime. No execution-cost magnitude used.',
                    displayed_programs=active_programs,event_invocations=len(selected_events),verified_swap_invocations=len(selected_legs),signed_swap_annotations=annotation_n,
                    ticks_available=False,intrablock_utc_available=False,BBO_timestamp='local receipt UTC',cost_anchor='integer-second blockTime',
                    source_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths+[Path(__file__).resolve(),ROOT/'scripts/style.py']})
    (OUT/'validation.json').write_text(json.dumps(validation,indent=2)+'\n')


if __name__=='__main__':main()
