"""Post-hoc format sensitivity. Does not modify main results or choose by correctness."""
from common import *
from run_cases import init, work, seal
import argparse, concurrent.futures as cf, multiprocessing as mp, copy
from collections import Counter
def single(raw):
    if raw.count('\x60\x60\x60')!=2:return None
    found=re.search(r'(?im)^[ \t]*\x60{3}(?:python(?:3(?:\.11)?)?|py)?[ \t]*\r?\n([\s\S]*?)\r?\n[ \t]*\x60{3}[ \t]*\r?$',raw)
    return found[1] if found else None
def sensitivity(run):
    assert filehash(run/'pilot_outcomes.jsonl')==load(run/'execution_lock.json')['outcomes_sha256']
    frozen=load(run/'frozen.json')
    assert filehash(HERE/'isolation.py')==frozen['runner']
    assert frozen['candidates']==[seal(run,j) for j in jobs()]
    out=run/'format_check';out.mkdir(exist_ok=True)
    frozen_outcomes=rows(run/'pilot_outcomes.jsonl')
    answers=copy.deepcopy(frozen_outcomes)
    tasks=cases();units=[];changed={}
    for j in jobs():
        k=j['job_id'];p=run/'candidates'/k
        raw=(p/'reply.txt').read_bytes().decode()
        block=single(raw)
        if block is None or block.encode()==(p/'source.py.txt').read_bytes():continue
        change=dict(job_id=k,raw_sha256=sha(raw.encode()),extracted_sha256=sha(block.encode()))
        changed[k]=change
        f=out/(k+'.py.txt')
        if f.exists():assert f.read_bytes()==block.encode()
        else:f.write_bytes(block.encode())
        if not (out/(k+'.json')).exists():
            for id,case in tasks[j['task']]:units.append((k,block,id,case))
    save(out/'method.json',dict(post_hoc=True,rule='only one unambiguous complete Python/untagged fence, preserve bytes inside, no source edits; reuse other primary outcomes',jobs=list(changed.values())))
    if units:
        bag={}
        with cf.ProcessPoolExecutor(max_workers=3,mp_context=mp.get_context('spawn'),initializer=init) as pool:
            for r in pool.map(work,units):
                k=r['job_id'];q=bag.setdefault(k,[]);q.append(r)
                if len(q)==50:
                    save(out/(k+'.json'),dict(**changed[k],logs=q))
                    print(k,dict(Counter(v['status'] for v in q)))
    for item in answers:
        k=item['job_id']
        if k not in changed:continue
        sub=load(out/(k+'.json'))
        assert sub['extracted_sha256']==changed[k]['extracted_sha256']
        for r in sub['logs']:
            value=r['value'] if r['status']=='ok' else r['status']
            if r['id'].startswith('public-'):item['public'][int(r['id'][-1])-1]=value
            else:item['hidden'][r['id']]=value
    lines(out/'alternative_outcomes.jsonl',answers)
    sys.path.append(str(BASE))
    import trial
    truth={r['id']:r['expected'] for r in rows(BASE/'private/key.jsonl')}
    spec={z['id']:[x['expected'] for x in z['examples']] for z in trial.tasks()}
    groups=trial.outcome(answers,'pilot')
    detail={}
    for a in answers:
        k=a['job_id']
        counts=Counter('correct' if v is truth[id] else 'wrong' if type(v) is bool else v for id,v in a['hidden'].items())
        assert sum(counts.values())==48
        pub=sum(u is v for u,v in zip(spec[k[:2]],a['public'],strict=True))
        detail[k]=dict(extracted=k in changed,public_ok=pub,full_pass=(pub==2 and counts['correct']==48),hidden=dict(counts))
    total=Counter()
    for x in detail.values():total.update(x['hidden'])
    alt=dict(exploratory=True,changed=len(changed),extra_runs=len(changed)*50,public_pass=sum(q['public_ok']==2 for q in detail.values()),
             full_pass=sum(q['full_pass'] for q in detail.values()),hidden=dict(total),groups=groups['groups'],
             eligible_groups=groups['eligible_groups'],common_wrong=sum(len(q.get('wrong_inputs',[])) for q in groups['groups'].values()) if groups['eligible_groups'] else None,
             programs=detail)
    save(out/'result.json',alt)
    print({k:v for k,v in alt.items() if k not in ('groups','programs')})
    assert rows(run/'pilot_outcomes.jsonl')==frozen_outcomes
if __name__=='__main__':
    if not __debug__:raise SystemExit('assertions required')
    a=argparse.ArgumentParser();a.add_argument('--batch',default=BATCH)
    sensitivity(root(a.parse_args().batch))
