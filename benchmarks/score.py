import argparse,csv,json,statistics
from pathlib import Path

def main():
    p=argparse.ArgumentParser(); p.add_argument('file',type=Path); a=p.parse_args()
    with a.file.open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f))
    report={}
    for condition in ('quiet','noisy','weak'):
        trials=[r for r in rows if r['condition']==condition and r['outcome'] in ('correct','wrong','miss')]; lat=[float(r['latency_ms']) for r in trials if r['outcome']=='correct' and r['latency_ms'].strip()]; n=len(trials)
        report[condition]=dict(trials=n,correct=sum(r['outcome']=='correct' for r in trials),wrong=sum(r['outcome']=='wrong' for r in trials),miss=sum(r['outcome']=='miss' for r in trials),accuracy_pct=100*sum(r['outcome']=='correct' for r in trials)/n if n else None,median_correct_latency_ms=statistics.median(lat) if lat else None)
    print(json.dumps(report,indent=2))
if __name__=='__main__': main()
