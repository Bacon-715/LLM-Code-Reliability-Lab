"""V0.2. Recalculate group-level totals offline. No raw code, prompts or hidden keys needed."""
from pathlib import Path
from collections import Counter
import json,sys
from src.candidate_agreement import vote,verdict,extract,arithmetic_check

def verify(data):
    arithmetic_check()
    counts=data['groups']
    if len(counts)!=36:raise ValueError('missing or duplicate group')
    expect={f'{t}{i}-{m}' for t in 'gcp' for i in [2,3,4] for m in ['qwen','yi']}
    for pr in ['strict','functional']:
        subset=[r for r in counts if r['protocol']==pr]
        assert {g['group'] for g in subset}==expect and len(subset)==18
        total=data['programs'][pr]
        assert 0<=total['all50']<=total['public_both']<=54
        assert sum(g['passed'] for g in subset)==total['public_both']
        assert sum(total[k] for k in ['correct','wrong','compile','exception','timeout','invalid','infra'])==2592
        for label,src in [('eligible',[g for g in subset if g['passed']==3]),('all_groups',subset)]:
            c=Counter()
            for g in src:
                assert 0<=g['passed']<=3
                assert sum(g[k] for k in ['same_correct','same_wrong','split_correct','split_wrong','incomplete'])==48
                assert all(type(g[k]) is int and g[k]>=0 for k in ['same_correct','same_wrong','split_correct','split_wrong','incomplete'])
                c.update({k:g[k] for k in ['same_correct','same_wrong','split_correct','split_wrong','incomplete']})
            valid=len(src)*48-c['incomplete']
            votes=c['same_wrong']+c['split_wrong']
            single=3*c['same_wrong']+2*c['split_wrong']+c['split_correct']
            assert (len(src),valid,votes)==tuple(data['checks'][pr][label])
            print(pr,label,'groups',len(src),'valid',valid,'unanimous errors',c['same_wrong'],'split errors',c['split_wrong'],'vote error',f'{votes/valid:.2%}' if valid else 'N/A','avg individual error',f'{single/(3*valid):.2%}' if valid else 'N/A')
    print('V0.2 summary verified. Group counts are not independent defect counts.')

if __name__=='__main__':
    if not __debug__:raise SystemExit('Use ordinary Python without -O')
    path=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent/'results/V0.2_counts.json'
    verify(json.loads(path.read_text(encoding='utf8')))
