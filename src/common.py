"""Shared paths and integrity checks. Importing this file never reads any solutions."""
from pathlib import Path
import hashlib,json,os,re,sys,time,platform
from datetime import datetime,timezone
HERE=Path(__file__).resolve().parent
BASE=Path(os.environ.get('V01_BENCHMARK_DIR') or HERE.parent/'local'/'benchmark').resolve()
JOBS=HERE.parent/'data'/'V0.1_pilot_jobs.jsonl'
BATCH='v01_local_q4km_01'
def root(batch=BATCH):
    if not re.fullmatch(r'[a-zA-Z0-9_-]+',batch): raise ValueError('batch ID')
    return HERE/'runs'/batch
def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')
def sha(b):return hashlib.sha256(b).hexdigest()
def filehash(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def rows(p):return [json.loads(x) for x in Path(p).read_text(encoding='utf-8-sig').splitlines() if x.strip()]
def enc(obj):return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def save(p,x,overwrite=False):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    payload=(json.dumps(x,ensure_ascii=False,indent=2)+'\n').encode()
    if p.exists() and not overwrite:
        if p.read_bytes()==payload:return
        raise FileExistsError(str(p))
    stage=p.with_name('.'+p.name+'.tmp')
    stage.write_bytes(payload);stage.replace(p)
def lines(p,rr):
    b=''.join(enc(row)+'\n' for row in rr).encode()
    if p.exists() and b!=p.read_bytes():raise ValueError(f'{p.name}: conflicting records, start a new batch')
    if not p.exists():p.write_bytes(b)
def jobs():
    if filehash(JOBS)!='6fedaad03630a7d6987c4d97fbc9286843a595ff83b871b5075e5f247571b33a':raise ValueError('not frozen V0.1 plan')
    r=rows(JOBS)
    if len(r)!=18 or len({j['job_id'] for j in r})!=18:raise ValueError('job count')
    for j in r:
        if sha(j['prompt'].encode())!=j['prompt_sha256'] or j['phase']!='pilot':raise ValueError('prompt')
    return r
def cases():
    tmap={x['id']:x for x in load(BASE/'tasks.json') if x['stage']=='pilot'}
    hidden=rows(BASE/'private/inputs.jsonl')
    bytask={}
    for t,x in tmap.items():
        pub=[('public-'+str(i+1),z['case']) for i,z in enumerate(x['examples'])]
        priv=[(q['id'],q['case']) for q in hidden if q['task']==t]
        assert len(pub)==2 and len(priv)==len(set(row[0] for row in priv))==48
        bytask[t]=pub+priv
    return bytask
def clean(raw):
    # Only strip one outer fence; don't select code fragments or repair code.
    m=re.fullmatch(r'[ \t\r\n]*\x60{3}(?:python(?:3(?:\.11)?)?|py)?[ \t]*\r?\n(.*?)\r?\n[ \t]*\x60{3}[ \t\r\n]*',raw,flags=re.I|re.S)
    if m and '\x60\x60\x60' not in m[1]:return m[1],'removed_one_fence'
    return raw,'as_received'
