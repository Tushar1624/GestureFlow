"""Observe an existing process tree without controlling the desktop."""
import argparse, csv, json, statistics, time
from pathlib import Path
import psutil

def main():
    p=argparse.ArgumentParser(); p.add_argument('--pid',type=int,required=True); p.add_argument('--scenario',choices=['idle','gesture','voice','combined'],required=True); p.add_argument('--seconds',type=int,default=60); p.add_argument('--run',type=int,required=True); a=p.parse_args()
    if a.seconds<2 or a.run<1: p.error('positive run and at least two seconds required')
    root=psutil.Process(a.pid); identity=root.create_time(); cpus=psutil.cpu_count() or 1
    def snapshot():
        if not root.is_running() or root.create_time()!=identity: raise RuntimeError('root exited')
        result={}
        for proc in [root,*root.children(recursive=True)]:
            try:
                t=proc.cpu_times(); result[(proc.pid,proc.create_time())]=(t.user+t.system,proc.memory_info().rss)
            except psutil.NoSuchProcess: continue
        return result
    out=Path('benchmarks/results'); out.mkdir(parents=True,exist_ok=True); base=out/f'{a.scenario}-{a.run}'
    if base.with_suffix('.csv').exists() or base.with_suffix('.json').exists(): raise SystemExit('Run already exists; choose another --run')
    rows=[]; start=last=time.monotonic(); prev=snapshot(); complete=False
    try:
        for _ in range(a.seconds):
            time.sleep(1); now=time.monotonic(); cur=snapshot(); delta=sum(max(0,v[0]-prev[k][0]) for k,v in cur.items() if k in prev); rows.append(dict(elapsed_s=round(now-start,3),rss_mib=sum(v[1] for v in cur.values())/1048576,cpu_machine_pct=100*delta/(now-last)/cpus,processes=len(cur))); prev=cur; last=now
        complete=True
    finally:
        with base.with_suffix('.csv').open('x',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=['elapsed_s','rss_mib','cpu_machine_pct','processes']); w.writeheader(); w.writerows(rows)
        summary=dict(scenario=a.scenario,run=a.run,complete=complete,samples=len(rows),logical_cpus=cpus)
        for k in ['rss_mib','cpu_machine_pct']:
            if rows: summary[k]={'median':statistics.median(r[k] for r in rows),'peak':max(r[k] for r in rows)}
        base.with_suffix('.json').write_text(json.dumps(summary,indent=2),encoding='utf-8'); print(json.dumps(summary,indent=2))
if __name__=='__main__': main()
