"""Loopback-only, one model at a time. Does not open private data or score outputs."""
from common import *
import argparse,subprocess,urllib.request,urllib.error,contextlib,threading,socket,secrets,tempfile,shutil,ctypes
from download import MODELS,DIR
EXE=HERE/'runtime/llama/llama-server.exe'
CTX=3072
CONFIG=['--host','127.0.0.1','--offline','--no-webui','--no-slots','--no-context-shift','--no-cache-prompt',
        '--device','Vulkan0','--split-mode','none','--parallel','1','--ctx-size',str(CTX),
        '--threads','8','--threads-batch','8','--batch-size','256','--ubatch-size','128',
        '--flash-attn','on','--cache-ram','0','--fit','off']
HIDE=getattr(subprocess,'CREATE_NO_WINDOW',0)
def render(tag,prompt):
    sysmsg='<|im_start|>system\nYou are Qwen, created by Alibaba Cloud. You are a helpful assistant.<|im_end|>\n' if tag=='qwen' else ''
    return sysmsg+'<|im_start|>user\n'+prompt+'<|im_end|>\n<|im_start|>assistant\n'
def request_data(j,ids):
    return dict(prompt=ids,stream=False,n_predict=j['max_new_tokens'],seed=j['seed'],
       temperature=j['temperature'],top_p=j['top_p'],top_k=0,min_p=0.0,repeat_penalty=1.0,
       cache_prompt=False,samplers=['temperature','top_p'],stop=['<|im_end|>','<|endoftext|>'])
def rec_peak(proc):
    if os.name!='nt':return None
    vals=(ctypes.c_size_t*12)()
    size=ctypes.sizeof(vals)
    if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(int(proc._handle)),ctypes.byref(vals),size):
        return {'peak_rss':int(vals[1]),'rss':int(vals[2])}
def telemetry(stop,samples,holder):
    # Device-wide memory includes Windows and other applications.
    with subprocess.Popen(['nvidia-smi','--query-gpu=memory.used,memory.free,utilization.gpu','--format=csv,noheader,nounits','-lms','500'],
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,creationflags=HIDE) as stats:
        try:
            for line in stats.stdout:
                if stop.is_set():break
                try:
                    used,free,load=map(int,line.strip().split(','))
                    m=rec_peak(holder[0]) if holder else None
                    samples.append(dict(utc=now(),used_mib=used,free_mib=free,gpu_percent=load,server=m))
                except (OSError,ValueError):continue
        finally:stats.terminate()
@contextlib.contextmanager
def server(spec,tag,path,layers):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    secret=secrets.token_hex(24)
    path.mkdir(parents=True,exist_ok=True)
    token=DIR/('.token-'+secrets.token_hex(6))
    args=CONFIG+['--gpu-layers',str(layers),'-m',spec['file']]
    def api(endpoint,payload=None,timeout=180):
        body=enc(payload).encode() if payload is not None else None
        req=urllib.request.Request(f'http://127.0.0.1:{port}/'+endpoint,data=body,headers={'Authorization':'Bearer '+secret,'Content-Type':'application/json'})
        try:
            with op.open(req,timeout=timeout) as r:return json.load(r)
        except urllib.error.HTTPError as ex:
            raise RuntimeError(f'HTTP {ex.code}: '+ex.read(512).decode(errors='replace')) from None
    stop=threading.Event();samples=[];holder=[]
    th=threading.Thread(target=telemetry,args=(stop,samples,holder),daemon=True)
    th.start()
    t=time.perf_counter()
    token.write_text(secret+'\n',encoding='ascii')
    proc=None
    try:
        env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','TEMP','TMP','LOCALAPPDATA','APPDATA','USERPROFILE','WINDIR','PROGRAMDATA')}
        with (path/'server.log').open('xb') as log:
            proc=subprocess.Popen([str(EXE),*args,'--port',str(port),'--api-key-file',token.name],
                                 cwd=DIR,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,creationflags=HIDE,env=env)
            holder.append(proc)
            last=''
            while time.perf_counter()-t<220:
                if proc.poll() is not None:raise RuntimeError((path/'server.log').read_text(encoding='utf8',errors='replace')[-850:])
                try:
                    if api('health',timeout=3).get('status')=='ok':break
                except Exception as e:last=str(e)
                time.sleep(.4)
            else:raise RuntimeError('server did not start: '+last[:300])
            elapsed=time.perf_counter()-t
            print(tag,'ready',round(elapsed,2),'s')
            props=api('props')
            save(path/'runtime.json',dict(model=tag,startup_s=elapsed,version=subprocess.check_output([str(EXE),'--version'],stderr=subprocess.STDOUT,creationflags=HIDE).decode(errors='replace')[:800],args=args,props=props))
            yield api,samples
    finally:
        stop.set();th.join(3)
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:proc.wait(8)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(3)
        token.unlink(missing_ok=True)
        save(path/'memory.json',samples)
def validate_settings(j,res):
    flags=[];actual=res.get('generation_settings',{})
    for a,b in [('temperature','temperature'),('seed','seed'),('top_k','top_k'),('top_p','top_p'),('repetition_penalty','repeat_penalty')]:
        if b not in actual or abs(actual[b]-j[a])>1e-5:flags.append(f'check {b}: {actual.get(b)}')
    if actual.get('min_p')!=0:flags.append('min_p')
    if actual.get('samplers')!=['temperature','top_p']:flags.append('samplers')
    if res.get('tokens_predicted',0)>j['max_new_tokens']:flags.append('output_length')
    return flags
def verified(path,j):
    if not (path/'record.json').exists():return False
    r=load(path/'record.json')
    assert r['job_id']==j['job_id'] and r['seed']==j['seed'] and r['prompt_sha256']==j['prompt_sha256']
    assert filehash(path/'reply.txt')==r['source_sha256'] and filehash(path/'source.py.txt')==r['code_sha256']
    assert load(path/'response.json')['content'].encode()==(path/'reply.txt').read_bytes()
    return True
def collect(tag,run,layers,wait_s):
    spec=MODELS[tag]
    js=[j for j in jobs() if j['group'].endswith('-'+tag)]
    assert len(js)==9
    model=DIR/spec['file']
    until=time.monotonic()+wait_s
    if not model.exists() and wait_s:print('waiting for verified file',model.name)
    while not model.exists() and time.monotonic()<until:time.sleep(4)
    if not model.exists() or filehash(model)!=spec['sha256']:raise RuntimeError('model file not verified: '+model.name)
    records=run/'candidates'
    remaining=[j for j in js if not verified(records/j['job_id'],j)]
    if not remaining:print(tag,'9 already archived');return
    save(run/(tag+'_configuration.json'),dict(model=spec,planned_model=js[0]['model'],planned_revision=js[0]['revision'],
        precision='GGUF Q4_K_M',base_revision_equivalence='unverified',layers=layers,manifest_sha256=filehash(JOBS),
        server_sha256=filehash(EXE),server_impl_sha256=filehash(EXE.with_name('llama-server-impl.dll')),config=CONFIG,
        sampling='temperature then top_p; no top_k, min_p, repetition or prompt-cache reuse',context=CTX))
    session=run/'sessions'/(tag+'-'+str(time.time_ns()))
    with server(spec,tag,session,layers) as (api,samples):
        def tokenize(s):
            return api('tokenize',dict(content=s,add_special=False,parse_special=True))['tokens']
        start=tokenize('<|im_start|>');end=tokenize('<|im_end|>')
        if len(start)!=1 or len(end)!=1:raise RuntimeError('unexpected chat tokens')
        for j in remaining:
            p=records/j['job_id']
            p.mkdir(parents=True,exist_ok=True)
            prompt=render(tag,j['prompt'])
            ids=tokenize(prompt)
            assert ids[0]==start[0] and len(ids)+j['max_new_tokens']<=CTX
            req=request_data(j,ids)
            save(p/'request.json',dict(rendered=prompt,request=req,template='planned snapshot, single user turn, no tools, no added BOS'))
            if not (p/'response.json').exists():
                attempt=p/('attempt-'+str(time.time_ns())+'.json')
                meta=dict(issued_utc=now(),session=session.name,input_tokens=len(ids),job_id=j['job_id'])
                save(attempt,meta)
                pos=len(samples);t=time.perf_counter()
                try:
                    reply=api('completion',req,timeout=420)
                except Exception as e:
                    save(attempt,{**meta,'failed_utc':now(),'error':str(e)[:600]},True)
                    raise
                save(p/'response.json',reply)
                used=[s['used_mib'] for s in samples[pos:]]
                save(attempt,{**meta,'received_utc':now(),'elapsed_s':time.perf_counter()-t,'peak_gpu_used_mib':max(used,default=None)},True)
            else:print('recovering archived response',j['job_id'])
            res=load(p/'response.json')
            meta=load(sorted(p.glob('attempt-*.json'))[-1])
            txt=res['content'];src,handling=clean(txt)
            for name,s in [('reply.txt',txt),('source.py.txt',src)]:
                dest=p/name
                if dest.exists() and dest.read_bytes()!=s.encode():raise ValueError('archive mismatch')
                if not dest.exists():dest.write_bytes(s.encode())
            flags=validate_settings(j,res)
            n=res.get('tokens_predicted')
            row=dict(**meta,model=tag,batch=run.name,weights_sha256=spec['sha256'],seed=j['seed'],prompt_sha256=j['prompt_sha256'],
                     source_sha256=sha(txt.encode()),code_sha256=sha(src.encode()),handling=handling,
                     response_sha256=filehash(p/'response.json'),request_sha256=filehash(p/'request.json'),
                     output_tokens=n,stop_type=res.get('stop_type'),settings_flags=flags)
            save(p/'record.json',row)
            print(j['job_id'],len(ids),n,row['stop_type'],str(flags)[:100],round(meta.get('elapsed_s',0),2))
    print(tag,'archived',sum(verified(records/j['job_id'],j) for j in js))
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--batch',default=BATCH);ap.add_argument('--model',choices=('qwen','yi','both'),default='both')
    ap.add_argument('--wait',type=int,default=0);ap.add_argument('--layers',type=int,default=99)
    opt=ap.parse_args()
    for m in (MODELS if opt.model=='both' else [opt.model]):collect(m,root(opt.batch),opt.layers,opt.wait)
