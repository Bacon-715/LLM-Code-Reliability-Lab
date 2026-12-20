"""Recount the V0.1 pilot totals from 18 job-level counts, without inference."""
from collections import Counter, defaultdict
from pathlib import Path
import csv, json, hashlib

ROOT=Path(__file__).resolve().parent
EXPECTED={'primary': (5,5,1,348,72,444,0,0,0),
          'diagnostic':(9,6,1,575,135,106,0,48,8)}

def check(testfile=None):
    manifest=ROOT/'data/V0.1_pilot_jobs.jsonl'
    if hashlib.sha256(manifest.read_bytes()).hexdigest()!='6fedaad03630a7d6987c4d97fbc9286843a595ff83b871b5075e5f247571b33a':
        raise ValueError('Pilot manifest has changed. Check for newline conversion.')
    jobs=[json.loads(x) for x in manifest.read_text(encoding='utf-8-sig').splitlines() if x]
    groups={x['job_id']:x['group'] for x in jobs}
    if len(jobs)!=18 or len(groups)!=18 or set(Counter(groups.values()).values())!={3} or len({x['seed'] for x in jobs})!=18:
        raise ValueError('Expected 18 distinct jobs with 6 x 3 samples and unique seeds')
    if any(x['phase']!='pilot' or hashlib.sha256(x['prompt'].encode()).hexdigest()!=x['prompt_sha256'] for x in jobs):
        raise ValueError('Phase or prompt mismatch')
    with (testfile or ROOT/'results/V0.1_program_counts.csv').open(encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    if len(rows)!=36: raise ValueError('Expected 18 jobs in each of two protocols')
    hist={}
    for protocol,expected in EXPECTED.items():
        data={};bygroup=defaultdict(list);totals=Counter()
        for row in rows:
            if row['protocol']!=protocol:continue
            k=row['job']
            if k not in groups or k in data:raise ValueError('Unknown or duplicate job '+k)
            count={t:int(v) for t,v in row.items() if t not in ('protocol','job')}
            if min(count.values())<0 or count['public_correct']>2 or count['new_extraction'] not in (0,1):
                raise ValueError('Invalid public status or counts for '+k)
            if sum(n for t,n in count.items() if t.startswith('hidden_'))!=48:
                raise ValueError('Invalid denominator for '+k)
            data[k]=count
            if protocol=='diagnostic' and not count['new_extraction'] and count!=hist['primary'][k]:
                raise ValueError('Reused records changed for '+k)
            passed=count['public_correct']==2
            totals['public_pass']+=passed
            totals['all_pass']+=passed and count['hidden_correct']==48
            bygroup[groups[k]].append(passed)
            totals.update(count)
        if set(data)!=set(groups):raise ValueError('Missing jobs in '+protocol)
        hist[protocol]=data
        eligible=sum(all(a) for a in bygroup.values())
        values=(totals['public_pass'],totals['all_pass'],eligible,totals['hidden_correct'],
                totals['hidden_wrong'],totals['hidden_error'],totals['hidden_timeout'],
                totals['hidden_invalid'],totals['new_extraction'])
        if values!=expected:raise ValueError('Snapshot totals changed for '+protocol+' '+repr(values))
        print(f'{protocol:12} jobs=18  public_pass={values[0]}  all_pass={values[1]}  eligible_groups={eligible}  hidden_correct={values[3]}/864')
    print('V0.1 summary OK. No raw outputs, hidden labels, or inference needed.')
if __name__=='__main__':check()
