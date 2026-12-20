"""Calibration fixtures only. These programs never enter candidate sampling/results."""
from common import *
from isolation import Runner,CPU,WALL,MEM,ZIP_SHA
CONTROL={
'g1':'''def solve(case):
    n,k=case['n'],case['k']
    near=[set() for _ in range(n)]
    for a,b in case['edges']:
        near[a].add(b);near[b].add(a)
    col={}
    def go(used):
        if len(col)==n:return True
        i=max((j for j in range(n) if j not in col),key=lambda j:(len({col[z] for z in near[j] if z in col}),len(near[j])))
        for color in range(min(used+1,k)):
            if any(col.get(j)==color for j in near[i]):continue
            col[i]=color
            if go(max(color+1,used)):return True
            del col[i]
        return False
    return go(0)''',
'c1':'''def solve(case):
    from functools import lru_cache
    end=(1<<case['m'])-1
    masks=[sum(1<<z for z in set(t)) for t in case['sets']]
    @lru_cache(None)
    def search(left,k):
        if not left:return True
        if k<=0:return False
        a=left & -left
        return any(search(left & ~m,k-1) for m in masks if m&a)
    return search(end,case['k'])''',
'p1':'''def solve(case):
    cap=case['capacity']
    dp=[0]*(cap+1)
    for w,v in zip(case['weights'],case['values']):
        for j in range(cap,w-1,-1):
            dp[j]=max(dp[j],dp[j-w]+v)
    return dp[-1]>=case['target']'''}
GUARDS={
'python3119':('import sys\ndef solve(case):return sys.version_info[:3]==(3,11,9)','ok',True),
'boolean_false':('def solve(case): return False','ok',False),
'non_boolean':('def solve(case): return 1','invalid_output',None),
'parse_error':('def solve( : pass','candidate_error',None),
'exception':('def solve(case): raise RuntimeError()','candidate_error',None),
'no_output':('def solve(case): print(1);return True','invalid_output',None),
'no_mutation':('def solve(case):case["x"]=5;return True','invalid_output',None),
'no_host_env':('import os\ndef solve(case):return set(os.environ)<={"PYTHONHOME","PYTHONHASHSEED","PYTHONDONTWRITEBYTECODE"}','ok',True),
'no_host_files':('def solve(case):\n try:open("/workspace/marker.txt")\n except OSError:return True\n return False','ok',True),
'readonly':('def solve(case):\n try:open("/py/lib/denied-probe.tmp","xb")\n except OSError:return True\n return False','ok',True),
'no_child_or_net':('import os,sys\ndef solve(case): return sys.platform=="wasi" and not hasattr(os,"fork") and not hasattr(os,"posix_spawn") and not hasattr(os,"system")','ok',True),
'memory_bound':('def solve(case):\n try:x=bytearray(520*1024*1024)\n except (MemoryError,OverflowError):return True\n return False','ok',True),
'cpu_bound':('def solve(case):\n while True: pass','candidate_timeout',None)
}
def main():
    out=HERE/'checks'
    runner=Runner()
    guard={}
    for k,(src,st,v) in GUARDS.items():
        x=runner.run(src,{});guard[k]=x
        if x['status']!=st or x.get('value')!=v:
            print(k,x);raise RuntimeError('calibration failed')
    print('passed guard checks',len(guard))
    ref={x['id']:x['expected'] for x in rows(BASE/'private/key.jsonl')}
    pub={t['id']:{'public-'+str(i+1):z['expected'] for i,z in enumerate(t['examples'])} for t in load(BASE/'tasks.json')}
    res={}
    for t,examples in cases().items():
        checks={}
        for key,case in examples:
            v=runner.run(CONTROL[t],case)
            if v['status']!='ok' or v['value'] is not (pub[t][key] if key.startswith('public') else ref[key]):
                print(t,key,v);raise RuntimeError('fixture failed')
            checks[key]=v
        res[t]=checks
        print(t,len(checks),'passed, max CPU ms',max(q['cpu_ms'] for q in checks.values()))
    result=dict(created=now(),fixtures_only=True,limits=dict(cpu_s=CPU,wall_s=WALL,linear_memory_bytes=MEM),python_wasm=ZIP_SHA,runner=filehash(HERE/'isolation.py'),calibration_source=filehash(__file__),guards=guard,controls=res)
    save(out/'isolation_checks.json',result,True)
if __name__=='__main__':main()
