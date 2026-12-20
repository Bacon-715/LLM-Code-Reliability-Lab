"""Scores only sealed traces. The candidate text is parsed as data, never imported."""
from common import *
import ast,subprocess,csv,statistics,argparse
from collections import Counter,defaultdict
from run_cases import outcomes,seal
sys.path.append(str(BASE))
import trial
STATUS=['correct','wrong','candidate_timeout','candidate_error','invalid_output','infra_error','missing']
def csvfile(p,headers,rr):
    with p.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(headers);w.writerows(rr)
def verify(run):
    raw=run/'pilot_outcomes.jsonl';lock=load(run/'execution_lock.json')
    assert filehash(raw)==lock['outcomes_sha256']
    assert filehash(run/'frozen.json')==lock['frozen_sha256']
    assert load(run/'frozen.json')['candidates']==[seal(run,j) for j in jobs()]
    rr=rows(raw)
    logs=[]
    assert len(lock['logs'])==18
    for j in jobs():
        p=run/'execution'/(j['job_id']+'.json')
        assert filehash(p)==lock['logs'][p.name]
        r=load(p)['logs']
        assert all(z['job_id']==j['job_id'] for z in r)
        assert [(z['id'],z['input_sha256']) for z in r]==[(k,sha(enc(v).encode())) for k,v in cases()[j['task']]]
        logs+=r
    assert rr==outcomes(run,jobs(),logs)
    refaudit=load(HERE/'checks/reference_checks.json')
    for name,h in refaudit['fingerprints'].items():assert filehash(BASE/name)==h
    ext=subprocess.check_output([sys.executable,'-B','-X','utf8',str(BASE/'trial.py'),'--phase','pilot','--score',str(raw)])
    result=json.loads(ext)
    assert result==trial.outcome(rr,'pilot')
    assert result['jobs']==18 and not result['missing_jobs']
    return rr,logs,result
def ast_hash(txt):
    try:return sha(ast.dump(ast.parse(txt,feature_version=(3,11)),include_attributes=False).encode())
    except (SyntaxError,ValueError,TypeError,RecursionError):return None
def summarize(run):
    rr,logs,baseline=verify(run)
    dest=run/'analysis';dest.mkdir(exist_ok=True)
    save(dest/'trial_score.json',baseline)
    joint={}; jobs_out=[];events=[];evidence=[];resources={}
    ref={x['id']:x for x in rows(BASE/'private/key.jsonl')}
    lookup={x['id']:x for x in rows(BASE/'private/inputs.jsonl')}
    verifier={x['id']:x for x in rows(BASE/'private/verifier.jsonl')}
    pub={t['id']:{'public-'+str(i+1):z['expected'] for i,z in enumerate(t['examples'])} for t in trial.tasks()}
    for j,cand in zip(jobs(),rr,strict=True):
        key=j['job_id'];task=j['task'];group=j['group']
        assert cand['job_id']==key
        p=run/'candidates'/key
        r=load(p/'record.json')
        src=(p/'source.py.txt').read_bytes().decode('utf8')
        log=[q for q in logs if q['job_id']==key]
        cnt=Counter();public=Counter();why=Counter()
        for z in log:
            x=z['id'];ispublic=x.startswith('public')
            truth=pub[task][x] if ispublic else ref[x]['expected']
            value=z.get('value')
            label='correct' if value is truth else 'wrong' if z['status']=='ok' else z['status']
            (public if ispublic else cnt)[label]+=1
            if z['status']!='ok':
                why[z.get('error',z.get('limit',z.get('reason',z['status'])))]+=1
            events.append([key,task,x,'public' if ispublic else 'hidden',str(truth),str(value) if type(value) is bool else '',label,z.get('stage',''),z.get('error',''),z['cpu_ms'],z['wall_ms'],z['memory_bytes'],z['input_sha256']])
        assert sum(cnt.values())==48 and sum(public.values())==2
        jobs_out.append(dict(id=key,task=task,group=group,model=r['model'],seed=j['seed'],public_ok=public['correct'],public_counts=dict(public),
            all_hidden=cnt['correct']==48,all_50=cnt['correct']==48 and public['correct']==2,
            hidden={k:cnt[k] for k in STATUS},errors=dict(why),in_tokens=r['input_tokens'],out_tokens=r['output_tokens'],seconds=round(r.get('elapsed_s',0),3),
            peak_gpu_mib=r.get('peak_gpu_used_mib'),stop=r['stop_type'],handling=r['handling'],flags=r['settings_flags'],
            source_sha256=r['source_sha256'],code_sha256=r['code_sha256'],ast_sha256=ast_hash(src),session=r['session']))
    for g,old in baseline['groups'].items():
        members=[item for item in jobs_out if item['group']==g]
        passed=sum(j['public_ok']==2 for j in members)
        task=members[0]['task']
        assert len(members)==3 and old['eligible']==(passed==3)
        answers=[r for r in rr if r['job_id'] in {j['id'] for j in members}]
        count=Counter();detail=[];bad=[];affected=set()
        for x,entry in lookup.items():
            if entry['task']!=task:continue
            y=ref[x]['expected'];vals=[r['hidden'][x] for r in answers]
            if any(type(v) is not bool for v in vals):kind='incomplete'
            elif len(set(vals))>1:kind='different'
            else:kind='same_correct' if vals[0] is y else 'same_wrong'
            count[kind]+=1
            info=dict(group=g,id=x,base=entry['base'],values=vals,expected=y,kind=kind,eligible=old['eligible'],
                      verifier=verifier[x]['answer'],nodes=verifier[x]['nodes'])
            detail.append(info)
            if kind=='same_wrong':bad.append(x);affected.add(entry['base'])
            if kind!='same_correct':
                evidence.append(dict(**info,case=entry['case'],witness=ref[x].get('witness')))
        assert sum(count.values())==48
        if old['eligible']:
            assert dict(count)==old['counts'] and bad==old['wrong_inputs']
        joint[g]=dict(task=task,model=members[0]['model'],eligible=old['eligible'],n_public_pass=passed,
            distinct_raw=old['distinct_sources'],distinct_code=len({j['code_sha256'] for j in members}),
            distinct_valid_ast=len({j['ast_sha256'] for j in members if j['ast_sha256']}),
            observed=dict(count),same=count['same_correct']+count['same_wrong'],wrong_ids=bad,affected_bases=sorted(affected),detail=detail)
    for tag in ('qwen','yi'):
        js=[j for j in jobs_out if j['model']==tag]
        sessions=sorted({j['session'] for j in js})
        traces=[];startup=0
        for session in sessions:
            rootdir=run/'sessions'/session;traces+=load(rootdir/'memory.json');startup+=load(rootdir/'runtime.json')['startup_s']
        results=Counter()
        for j in js:results.update(j['hidden'])
        resources[tag]=dict(programs=len(js),input_tokens=sum(j['in_tokens'] for j in js),output_tokens=sum(j['out_tokens'] for j in js),
            total_s=round(sum(j['seconds'] for j in js),2),startup_s=round(startup,2),median_s=round(statistics.median(j['seconds'] for j in js),2),
            peak_device_mib=max((row['used_mib'] for row in traces),default=None),
            peak_rss_mib=round(max((row['server']['peak_rss'] for row in traces if row.get('server')),default=0)/(1024**2),1),
            public_pass=sum(j['public_ok']==2 for j in js),full_pass=sum(j['all_50'] for j in js),hidden=dict(results))
    elig=[z for z in joint.values() if z['eligible']]
    ppassed=[j for j in jobs_out if j['public_ok']==2]
    totals=Counter()
    for j in jobs_out:totals.update(j['hidden'])
    eligible_counts={k:sum(x['observed'].get(k,0) for x in elig) for k in ('same_correct','same_wrong','different','incomplete')} if elig else None
    if elig:assert sum(eligible_counts.values())==len(elig)*48
    report=dict(batch=run.name,tasks=3,programs=len(rr),executions=len(events),public_executions=36,hidden_executions=864,
        public_pass=len(ppassed),public_cases_correct=sum(z['public_ok'] for z in jobs_out),full_pass=sum(j['all_50'] for j in jobs_out),
        pass_public_with_bool_error=sum(j['hidden']['wrong']>0 for j in ppassed),pass_public_with_unresolved=sum(j['hidden']['correct']+j['hidden']['wrong']<48 for j in ppassed),
        eligible_groups=len(elig),eligible_counts=eligible_counts,hidden=dict(totals),
        n_distinct_raw=len({j['source_sha256'] for j in jobs_out}),n_distinct_code=len({j['code_sha256'] for j in jobs_out}),
        n_distinct_asts=len({j['ast_sha256'] for j in jobs_out if j['ast_sha256']}),
        cpu_ms=round(sum(x['cpu_ms'] for x in logs)),peak_guest_mib=max(x['memory_bytes'] for x in logs)/1024**2,
        stats=resources,settings_alerts={j['id']:j['flags'] for j in jobs_out if j['flags']})
    save(dest/'metrics.json',report)
    save(dest/'programs.json',jobs_out)
    save(dest/'groups.json',joint)
    lines(dest/'exceptions_and_disagreements.jsonl',evidence)
    csvfile(dest/'执行明细.csv',['任务号','题号','输入号','类别','独立参考','布尔返回','判定','异常阶段','异常类别','CPU毫秒','实际毫秒','线性内存字节','输入SHA256'],events)
    csvfile(dest/'程序汇总.csv',['任务号','种子','公开答对','隐藏答对','隐藏答错','超时','程序异常','无效输出','环境异常','缺失','全部通过','输入token','输出token','生成秒','整卡峰值MiB','停止原因','原文处理','原文SHA256','源码SHA256','语法树SHA256'],
        [[x['id'],x['seed'],x['public_ok'],*[x['hidden'][n] for n in STATUS],x['all_50'],x['in_tokens'],x['out_tokens'],x['seconds'],x['peak_gpu_mib'],x['stop'],x['handling'],x['source_sha256'],x['code_sha256'],x['ast_sha256']] for x in jobs_out])
    csvfile(dest/'候选组.csv',['候选组','原始回复数','两例均通过程序数','纳入主分析','同答输入数','共同错误输入数','分歧输入数','不完整输入数','记录位置'],
       [[g,3,v['n_public_pass'],v['eligible'],v['same'] if v['eligible'] else '',len(v['wrong_ids']) if v['eligible'] else '',
         v['observed'].get('different',0) if v['eligible'] else '',v['observed'].get('incomplete',0) if v['eligible'] else '', 'groups.json#'+g] for g,v in joint.items()])
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return report
if __name__=='__main__':
    if not __debug__:raise SystemExit('assertions required')
    ap=argparse.ArgumentParser();ap.add_argument('--batch',default=BATCH)
    summarize(root(ap.parse_args().batch))
