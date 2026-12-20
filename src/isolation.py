"""Isolated Python 3.11 runner. Only the guest interpreter evaluates source."""
from pathlib import Path
import hashlib, json, os, sys, time, threading, zipfile
HERE=Path(__file__).resolve().parent
SB=HERE/'sandbox'
sys.path.insert(0,str(SB/'vendor'))
import wasmtime as wt
ZIP=SB/'python-3.11.9-wasi_sdk-16.zip'
ZIP_SHA='6c55ab17c9f46bb9ac225dd177ff029d18a51f3d96af1110484e173ea6837e66'
LIB=SB/'cpython-3119-ro'
CPU=2.0
WALL=6.0
MEM=512*1024**2
MAXOUT=8192
def prepare():
    if hashlib.sha256(ZIP.read_bytes()).hexdigest()!=ZIP_SHA:raise ValueError('WASI bundle digest')
    with zipfile.ZipFile(ZIP) as z:
        files={n[4:] for n in z.namelist() if n.startswith('lib/') and not n.endswith('/')}
        if LIB.is_symlink() or LIB.is_junction():raise ValueError('invalid lib')
        LIB.mkdir(exist_ok=True)
        for path in LIB.rglob('*'):
            if path.is_symlink() or path.is_junction() or (path.is_file() and path.relative_to(LIB).as_posix() not in files):
                raise ValueError('unexpected mapped directory content')
        for n in files:
            dst=LIB/n
            if not dst.resolve().is_relative_to(LIB.resolve()):raise ValueError('unsafe bundle')
            payload=z.read('lib/'+n)
            if not dst.exists():
                dst.parent.mkdir(exist_ok=True,parents=True)
                with dst.open('xb') as f:f.write(payload)
            elif dst.read_bytes()!=payload:raise ValueError('changed Python library file')
        return z.read('python.wasm')

# This text is sent to CPython inside WebAssembly. No reference, answer or job ID.
GUEST=r'''
import sys,json,os
src=sys.argv[1]
blob=sys.argv[2]
sys.argv=['candidate.py']
case=json.loads(blob)
original=json.loads(blob)
out=sys.stdout
err=sys.stderr
class Capture:
    def __init__(self):self.wrote=False
    def write(self,s):
        if s:self.wrote=True
        return len(s)
    def flush(self):pass
sink=Capture()
sys.stdout=sys.stderr=sink
ns={'__name__':'candidate'}
v={}
stage='compile'
try:
    code=compile(src,'candidate.py','exec')
    stage='load'
    exec(code,ns,ns)
    stage='solve'
    if not callable(ns.get('solve')):raise TypeError('missing callable solve(case)')
    result=ns['solve'](case)
    if case!=original:
        v={'status':'invalid_output','reason':'input_mutated'}
    elif sink.wrote:
        v={'status':'invalid_output','reason':'console_output'}
    elif type(result) is not bool:
        v={'status':'invalid_output','reason':'return_type_'+type(result).__name__}
    else:v={'status':'ok','value':result}
except BaseException as ex:
    v={'status':'candidate_error','stage':stage,'error':type(ex).__name__,'reason':str(ex)[:190]}
sys.stdout=out
sys.stderr=err
print('V01 '+json.dumps(v,ensure_ascii=True,separators=(',',':')))
'''
class Sink:
    def __init__(self):self.b=bytearray();self.excess=False
    def __call__(self,b):
        if len(b)+len(self.b)>MAXOUT:self.excess=True
        self.b.extend(b[:max(0,MAXOUT-len(self.b))])
        return len(b)
    def text(self):return bytes(self.b).decode('utf8','replace').strip()
class Runner:
    """One instance at a time in a dedicated host process with no other workloads."""
    def __init__(self):
        c=wt.Config();c.epoch_interruption=True;c.wasm_threads=False
        c.max_wasm_stack=512*1024
        self.engine=wt.Engine(c)
        self.module=wt.Module(self.engine,prepare())
        self.link=wt.Linker(self.engine);self.link.define_wasi()
        self.instance_pre=self.link.instantiate_pre(self.module)
    def run(self,source,case):
        if '\0' in source:return {'status':'candidate_error','stage':'compile','reason':'NUL byte'}
        w=wt.WasiConfig()
        w.argv=['python','-B','-S','-X','utf8','-c',GUEST,source,json.dumps(case,ensure_ascii=True)]
        w.env=[('PYTHONHOME','/py'),('PYTHONHASHSEED','0'),('PYTHONDONTWRITEBYTECODE','1')]
        w.preopen_dir(str(LIB),'/py/lib',False)
        out,err=Sink(),Sink()
        w.stdout_custom=out;w.stderr_custom=err
        done=threading.Event()
        timed=[]
        with wt.Store(self.engine) as s:
            s.set_limits(memory_size=MEM,instances=1,memories=1)
            s.set_wasi(w);s.set_epoch_deadline(1)
            inst=self.instance_pre.instantiate(s)
            fn=inst.exports(s)['_start']
            cpu=time.process_time();wall=time.perf_counter()
            def watchdog():
                while not done.wait(.01):
                    reason='cpu' if time.process_time()-cpu>=CPU else 'wall' if time.perf_counter()-wall>=WALL else ''
                    if reason:
                        timed.append(reason);self.engine.increment_epoch();return
            th=threading.Thread(target=watchdog,daemon=True);th.start()
            record=None
            try:
                fn(s)
            except wt.ExitTrap as ex:
                if ex.code or not out.b:
                    record={'status':'candidate_error','stage':'guest_exit','reason':str(ex.code)}
            except wt.Trap as ex:
                if timed:record={'status':'candidate_timeout','limit':timed[0]}
                else:record={'status':'candidate_error','stage':'guest_trap','reason':str(ex.trap_code)}
            finally:
                done.set();th.join()
            cpu_ms=round((time.process_time()-cpu)*1000,2);wall_ms=round((time.perf_counter()-wall)*1000,2)
            mem=inst.exports(s)['memory'].data_len(s)
        if record is None:
            raw=out.text()
            if not out.excess and not err.excess and raw.startswith('V01 '):
                try:
                    v=json.loads(raw[4:])
                    if v.get('status') not in ['ok','candidate_error','invalid_output']:raise ValueError()
                    if v['status']=='ok' and type(v.get('value')) is not bool:raise ValueError()
                    record=v
                except Exception:pass
            if record is None:record={'status':'invalid_output','reason':'unexpected_guest_output'}
        if err.b:record['guest_stderr']=err.text()[:700]
        if (cpu_ms>CPU*1000+15 or wall_ms>WALL*1000+15) and record['status']=='ok':
            record={'status':'candidate_timeout','limit':'deadline'}
        record.update(cpu_ms=cpu_ms,wall_ms=wall_ms,memory_bytes=mem)
        return record
if __name__=='__main__':
    r=Runner()
    for src in ["def solve(case): return True","import sys\ndef solve(case): return sys.version_info[:3]==(3,11,9)","import itertools, collections, functools, math\ndef solve(case): return False"]:
        print(r.run(src,{}))
