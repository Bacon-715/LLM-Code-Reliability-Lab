"""Stand-alone stdlib-only independent re-count of a V0.1 evidence archive."""
from pathlib import Path
import hashlib,sys,json,collections,argparse
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def rows(p):return [json.loads(s) for s in p.read_text(encoding='utf-8-sig').splitlines() if s]
def digest(x):return hashlib.sha256(x).hexdigest()
def check(run):
    a=run/'analysis';proof=run/'reference'
    scores=load(a/'metrics.json')
    targets={p['id']:p for p in rows(proof/'references.jsonl')}
    assert len(targets)==150
    output=rows(run/'pilot_outcomes.jsonl')
    assert len(output)==18
    index={x['job_id']:x for x in output}
    assert len(index)==18
    groups=collections.defaultdict(list);present=collections.Counter()
    submitted=load(run/'execution_lock.json')
    assert digest((run/'pilot_outcomes.jsonl').read_bytes())==submitted['outcomes_sha256']
    assert digest((run/'frozen.json').read_bytes())==submitted['frozen_sha256']
    seal={j['job_id']:j for j in load(run/'frozen.json')['candidates']}
    passed=full=0
    jobs=rows(proof/'pilot_jobs.jsonl')
    assert len(jobs)==len({q['seed'] for q in jobs})==18
    for item in jobs:
        name=item['job_id']
        path=run/'candidates'/name
        assert path.resolve().is_relative_to((run/'candidates').resolve())
        record=load(path/'record.json')
        assert digest((path/'record.json').read_bytes())==seal[name]['record_sha256']
        assert record['seed']==item['seed'] and record['prompt_sha256']==digest(item['prompt'].encode())
        assert digest((path/'source.py.txt').read_bytes())==record['code_sha256']==seal[name]['code_sha256']
        assert digest((path/'reply.txt').read_bytes())==index[name]['source_sha256']==record['source_sha256']
        assert digest((path/'response.json').read_bytes())==record['response_sha256']
        assert digest((path/'request.json').read_bytes())==record['request_sha256']
        assert load(path/'response.json')['content'].encode()==(path/'reply.txt').read_bytes()
        logfile=run/'execution'/(name+'.json')
        assert digest(logfile.read_bytes())==submitted['logs'][logfile.name]
        data=load(logfile)['logs'];assert len(data)==len({x['id'] for x in data})==50
        samples={};p=0;t=0
        for x in data:
            id=x['id'];public=id.startswith('public-')
            y=targets[item['task']+'-'+id if public else id]
            assert x['job_id']==name and item['task']==y['task']
            assert x['input_sha256']==digest(json.dumps(y['case'],sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
            v=x['value'] if x['status']=='ok' else x['status']
            if public:
                assert v==index[name]['public'][int(id[-1])-1]
                p+=int(v is y['expected'])
            else:
                assert v==index[name]['hidden'][id]
                samples[id]=v;t+=int(v is y['expected'])
                present['correct' if v is y['expected'] else 'wrong' if type(v) is bool else v]+=1
        assert len(samples)==48
        passed+=(p==2);full+=(p+t==50)
        groups[item['group']].append((p,samples))
    assert len(groups)==6 and passed==scores['public_pass'] and full==scores['full_pass']
    assert sum(present.values())==864 and present==collections.Counter(scores['hidden'])
    ct=collections.Counter();good=0
    for g,items in groups.items():
        assert len(items)==3
        if not all(p==2 for p,r in items):continue
        good+=1
        for id in items[0][1]:
            vals=[r[id] for p,r in items]
            if not all(type(v) is bool for v in vals):ct['incomplete']+=1
            elif len(set(vals))>1:ct['different']+=1
            else:ct['same_correct' if vals[0] is targets[id]['expected'] else 'same_wrong']+=1
    assert good==scores['eligible_groups']
    if good:assert ct==collections.Counter(scores['eligible_counts'])
    else:assert scores['eligible_counts'] is None
    print('OK: 18 raw records, 36 public and 864 hidden outputs, 6 groups. Independent recount:',passed,full,dict(present),good,dict(ct))
    fmt=run/'format_check'
    if (fmt/'result.json').exists():
        summary=load(fmt/'result.json')
        plan=load(fmt/'method.json')
        override={z['job_id']:z for z in plan['jobs']}
        alt={o['job_id']:o for o in rows(fmt/'alternative_outcomes.jsonl')}
        assert set(alt)==set(index) and len(override)==summary['changed']
        tested=ok=full=0;ca=collections.Counter()
        for name,o in alt.items():
            if name not in override:assert o==index[name]
            else:
                assert digest((fmt/(name+'.py.txt')).read_bytes())==override[name]['extracted_sha256']
                x=load(fmt/(name+'.json'))['logs']
                assert len(x)==len({entry['id'] for entry in x})==50
                for event in x:
                    id=event['id']
                    t=targets[name[:2]+'-'+id if id.startswith('public') else id]
                    assert event['input_sha256']==digest(json.dumps(t['case'],sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
                    actual=event['value'] if event['status']=='ok' else event['status']
                    assert actual==(o['public'][int(id[-1])-1] if id.startswith('public') else o['hidden'][id])
                    tested+=1
            pub=all(val is targets[name[:2]+'-public-'+str(i+1)]['expected'] for i,val in enumerate(o['public']))
            ok+=pub;full+=pub and all(val is targets[id]['expected'] for id,val in o['hidden'].items())
            for id,v in o['hidden'].items():ca['correct' if v is targets[id]['expected'] else 'wrong' if type(v) is bool else v]+=1
        assert tested==summary['extra_runs'] and ok==summary['public_pass'] and full==summary['full_pass'] and ca==collections.Counter(summary['hidden'])
        print('Format sensitivity verified:',tested,ok,full,dict(ca))
        if (fmt/'ring_case.json').exists():
            ring=load(fmt/'ring_case.json');cy=ring['cycle'];a=ring['assignment'];hub=ring['hub']
            assert len(set(cy))==len(cy) and len(cy)%2==1 and hub not in cy and set(a)=={1,2,3,4}
            for r in ring['cases']:
                y=targets[r['id']];e=set(map(tuple,y['case']['edges']))
                assert all(a[i]!=a[j] for i,j in e)
                assert all(tuple(sorted((i,hub))) in e and tuple(sorted((i,j))) in e for i,j in zip(cy,cy[1:]+cy[:1]))
                assert r['predictions']==[alt[name]['hidden'][r['id']] for name in ring['candidates']]
                assert r['answer'] is y['expected'] and y['expected'] is (y['case']['k']>=4)
            print('Odd wheel certificate verified on all 6 thresholds.')
if __name__=='__main__':
    if not __debug__:raise SystemExit('Do not use -O')
    a=argparse.ArgumentParser();a.add_argument('run',nargs='?',default=str(Path(__file__).resolve().parent))
    check(Path(a.parse_args().run))
