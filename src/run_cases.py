"""Evaluate sealed sources, one fresh CPython-WASI instance per (job,input)."""
from common import *
from isolation import Runner,CPU,WALL,MEM,ZIP_SHA
from collect_local import verified,render,request_data,MODELS
import argparse,concurrent.futures as cf,multiprocessing as mp
from collections import Counter
def seal(run,j):
    p=run/'candidates'/j['job_id']
    if not verified(p,j):raise RuntimeError('missing response for '+j['job_id'])
    tag=j['group'].split('-')[1]
    r=load(p/'record.json')
    assert r['model']==tag and r['weights_sha256']==MODELS[tag]['sha256']
    assert filehash(p/'response.json')==r['response_sha256'] and filehash(p/'request.json')==r['request_sha256']
    req=load(p/'request.json')
    assert req['rendered']==render(tag,j['prompt'])
    assert request_data(j,req['request']['prompt'])==req['request']
    raw=(p/'reply.txt').read_bytes().decode()
    src,handling=clean(raw)
    assert src.encode()==(p/'source.py.txt').read_bytes() and handling==r['handling']
    return dict(job_id=j['job_id'],record_sha256=filehash(p/'record.json'),source_sha256=r['source_sha256'],code_sha256=r['code_sha256'])
def init():
    global guest
    guest=Runner()
def work(args):
    job,source,key,case=args
    r=guest.run(source,case)
    return dict(job_id=job,id=key,input_sha256=sha(enc(case).encode()),**r)
def freeze(run,plan):
    seals=[seal(run,j) for j in plan]
    report=load(HERE/'checks/isolation_checks.json')
    if report['runner']!=filehash(HERE/'isolation.py') or report['calibration_source']!=filehash(HERE/'calibrate.py'):
        raise ValueError('run calibration after runner changes')
    if sum(len(x) for x in report['controls'].values())!=150 or len(report['guards'])!=13:
        raise ValueError('missing calibration records')
    save(run/'frozen.json',dict(manifest=filehash(JOBS),inputs=filehash(BASE/'private/inputs.jsonl'),
        tasks=filehash(BASE/'tasks.json'),runner=filehash(HERE/'isolation.py'),cpu_limit_s=CPU,wall_limit_s=WALL,
        guest_linear_memory=MEM,interpreter=ZIP_SHA,candidates=seals))
def outcomes(run,plan,logs):
    d={}
    for x in logs:
        key=(x['job_id'],x['id'])
        assert key not in d
        d[key]=x.get('value') if x['status']=='ok' else x['status']
    out=[]
    inputs=cases()
    for j in plan:
        job=j['job_id']
        ids=[k for k,v in inputs[j['task']]]
        r=load(run/'candidates'/job/'record.json')
        out.append(dict(job_id=job,source_sha256=r['source_sha256'],public=[d[job,k] for k in ids[:2]],hidden={k:d[job,k] for k in ids[2:]}))
    assert len(d)==len(plan)*50
    return out
def evaluate(run,workers,repeat_group=None):
    plan=jobs();freeze(run,plan)
    inputs=cases()
    if repeat_group:
        plan=[j for j in plan if j['group']==repeat_group]
        assert len(plan)==3
        path=run/'rechecks'/repeat_group/str(time.time_ns())
    else:path=run/'execution'
    path.mkdir(exist_ok=True,parents=True)
    all_logs=[];units=[]
    for j in plan:
        name=j['job_id']
        logfile=path/(name+'.json')
        if logfile.exists():
            logs=load(logfile)['logs']
            all_logs.extend(logs);continue
        src=(run/'candidates'/name/'source.py.txt').read_bytes().decode()
        for k,case in inputs[j['task']]:units.append((name,src,k,case))
    if units:
        per_job={};start=time.perf_counter()
        with cf.ProcessPoolExecutor(max_workers=workers,mp_context=mp.get_context('spawn'),initializer=init) as pool:
            for row in pool.map(work,units,chunksize=1):
                name=row['job_id'];bag=per_job.setdefault(name,[]);bag.append(row)
                if len(bag)==50:
                    save(path/(name+'.json'),dict(created_utc=now(),workers=workers,job_id=name,logs=bag))
                    all_logs+=bag
                    print(name,dict(Counter(z['status'] for z in bag)),round(time.perf_counter()-start,2),'s')
    for j in plan:
        name=j['job_id'];log=[z for z in all_logs if z['job_id']==name]
        assert [(r['id'],r['input_sha256']) for r in log]==[(k,sha(enc(v).encode())) for k,v in inputs[j['task']]]
    out=outcomes(run,plan,all_logs)
    if repeat_group:
        orig={r['job_id']:r for r in rows(run/'pilot_outcomes.jsonl')}
        mismatched=[]
        for r in out:
            prev=orig[r['job_id']]
            if prev!=r:mismatched.append(r['job_id'])
        save(path/'comparison.json',dict(group=repeat_group,cases=150,nonidentical_jobs=mismatched))
        print('repeat group',repeat_group,'jobs with any difference',mismatched)
    else:
        lines(run/'pilot_outcomes.jsonl',out)
        save(run/'execution_lock.json',dict(outcomes_sha256=filehash(run/'pilot_outcomes.jsonl'),
           frozen_sha256=filehash(run/'frozen.json'),logs={f.name:filehash(f) for f in sorted(path.glob('*.json'))}))
        print('sealed',len(out),'jobs',len(all_logs),'cases')
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--batch',default=BATCH);a.add_argument('--workers',type=int,default=3,choices=(1,2,3,4))
    a.add_argument('--repeat-group');a.add_argument('--wait',type=int,default=0)
    opt=a.parse_args()
    if not __debug__:raise SystemExit('do not disable integrity checks')
    run=root(opt.batch);end=time.monotonic()+opt.wait
    if opt.wait:print('Waiting for 18 sealed records')
    while not all((run/'candidates'/x['job_id']/'record.json').exists() for x in jobs()) and time.monotonic()<end:time.sleep(3)
    evaluate(run,opt.workers,opt.repeat_group)
