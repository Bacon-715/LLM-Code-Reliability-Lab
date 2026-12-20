"""Independent reference audit (host CPython + SciPy), never called by collector."""
from common import *
sys.path.insert(0,str(BASE))
import scipy,numpy
import milp_check
from build_pool import valid_witness
from collections import Counter
def audit():
    ref={x['id']:x for x in rows(BASE/'private/key.jsonl')}
    pub={t['id']:{'public-'+str(i+1):z['expected'] for i,z in enumerate(t['examples'])} for t in load(BASE/'tasks.json')}
    labels={}
    for t,queries in cases().items():
        checks=[]
        for id,c in queries:
            value=milp_check.check(c,t[0])
            if id.startswith('public'):
                assert value is pub[t][id]
            else:
                assert value is ref[id]['expected']
                if value:assert valid_witness(t,c,ref[id]['witness'])
            checks.append(value)
        labels[t]=dict(public=len(checks[:2]),hidden=len(checks[2:]),hidden_true=sum(checks[2:]),hidden_false=len(checks[2:])-sum(checks[2:]))
    report=dict(utc=now(),numpy=numpy.__version__,scipy=scipy.__version__,independent_solver='scipy.optimize.milp (HiGHS)',groups=labels,
      fingerprints={p:filehash(BASE/p) for p in ['private/inputs.jsonl','private/key.jsonl','private/verifier.jsonl','milp_check.py','tasks.json','trial.py','pilot_jobs.jsonl']})
    save(HERE/'checks/reference_checks.json',report,True)
    print(labels)
if __name__=='__main__':audit()
