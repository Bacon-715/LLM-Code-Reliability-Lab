"""Fetch only the two pinned Q4_K_M weights. A complete SHA-256 check gates use."""
import concurrent.futures as cf, hashlib, json, os, subprocess, time, threading
from pathlib import Path
D=Path(__file__).resolve().parent
MODELS=json.loads((D/'weights.json').read_text(encoding='utf8'))
DIR=D/'runtime'/'weights'
def sha(p):
    with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def download(spec):
    DIR.mkdir(exist_ok=True,parents=True)
    f=DIR/spec['file']
    if f.exists():
        if sha(f)!=spec['sha256']:raise RuntimeError('existing weight digest mismatch')
        print('verified',f.name);return
    partial=f.with_suffix('.partial')
    step=32*1024**2
    chunks=f.with_suffix('.parts')
    chunks.mkdir(exist_ok=True)
    starts=range(0,spec['size'],step)
    lock=threading.Lock()
    def fetch(i):
        k=chunks/f'{i}.bin'
        n=min(step,spec['size']-i)
        if k.is_file() and k.stat().st_size==n:return
        tmp=k.with_suffix('.tmp')
        for attempt in range(5):
            url=spec['url' if attempt<3 else 'hf_url']
            args=['curl.exe','-fsSL','--proto','=https','--proto-redir','=https','--range',f'{i}-{i+n-1}','--max-filesize',str(n),'--connect-timeout','12','--max-time','150','--speed-limit','32768','--speed-time','25','-o',str(tmp),'-w','%{response_code}',url]
            cp=subprocess.run(args,capture_output=True)
            if cp.returncode==0 and cp.stdout==b'206' and tmp.is_file() and tmp.stat().st_size==n:
                tmp.replace(k)
                with lock:
                    count=sum(1 for _ in chunks.glob('*.bin'))
                    if count%10==0 or count==len(starts) or count==1:print(time.strftime('%H:%M:%S'),f.name,count,'/',len(starts))
                return
            print('retry',i,cp.returncode,cp.stdout[:4])
            time.sleep(1+attempt)
        raise IOError(f'cannot fetch {i}')
    with cf.ThreadPoolExecutor(max_workers=6) as pool:list(pool.map(fetch,starts))
    h=hashlib.sha256()
    with partial.open('wb') as out:
        for i in starts:
            data=(chunks/f'{i}.bin').read_bytes()
            h.update(data);out.write(data)
    if h.hexdigest()!=spec['sha256']:raise IOError('digest mismatch, will not load')
    partial.rename(f)
    for i in starts:(chunks/f'{i}.bin').unlink()
    chunks.rmdir()
    print('verified',f.name,h.hexdigest())
if __name__=='__main__':
    for m in MODELS.values():download(m)
