"""Build an offline pilot report. Embedded program and response text is never executable."""
from common import *
import argparse,html
from itertools import groupby
def audit_replays(run):
    comparisons=[]
    for f in sorted((run/'rechecks').glob('*/*/comparison.json')):
        comparisons.append(load(f))
    return comparisons
def report(run):
    ana=run/'analysis'
    m=load(ana/'metrics.json');rowsj=load(ana/'programs.json');gs=load(ana/'groups.json')
    ref=load(HERE/'checks/reference_checks.json')
    checks=load(HERE/'checks/isolation_checks.json')
    rechecks=audit_replays(run)
    bycase={x['id']:x['case'] for x in rows(BASE/'private/inputs.jsonl') if x['task'] in ['g1','c1','p1']}
    witnesses={x['id']:x.get('witness') for x in rows(BASE/'private/key.jsonl') if x['id'] in bycase}
    plans={x['job_id']:x['prompt'] for x in jobs()}
    for it in rowsj:
        d=run/'candidates'/it['id']
        it['prompt']=plans[it['id']]
        it['source']=(d/'source.py.txt').read_bytes().decode('utf8')
        it['raw']=(d/'reply.txt').read_bytes().decode('utf8')
        it['logs']=load(run/'execution'/(it['id']+'.json'))['logs']
        it['utc']=load(d/'record.json')['received_utc']
    extra=run/'notes.txt'
    narrative=extra.read_text(encoding='utf8') if extra.exists() else ''
    data=dict(m=m,programs=rowsj,groups=gs,cases=bycase,witnesses=witnesses,rechecks=rechecks,notes=narrative,ref=ref['groups'],
              calibrated=sum(len(x) for x in checks['controls'].values()),n_guards=len(checks['guards']))
    if (run/'format_check/result.json').is_file():
        data['alt']=load(run/'format_check/result.json')
        for it in rowsj:
            path=run/'format_check'/(it['id']+'.py.txt')
            it['extracted']=path.read_bytes().decode('utf8') if path.exists() else it['source']
    encoded=enc(data).replace('&','\\u0026').replace('<','\\u003c').replace('>','\\u003e').replace('\u2028','\\u2028').replace('\u2029','\\u2029')
    document=(HERE/'view.html.template').read_text(encoding='utf8').replace('__PAYLOAD__',encoded)
    (run/'V0.1_联调报告.html').write_text(document,encoding='utf8')
    print('offline report',len(document),'characters')
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--batch',default=BATCH)
    report(root(ap.parse_args().batch))
