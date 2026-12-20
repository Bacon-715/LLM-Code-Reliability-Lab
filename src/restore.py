"""Restore only pinned Windows x64 dependencies. Never fetch weights implicitly."""
from common import *
import subprocess,zipfile
def main():
    if os.name!='nt' or sys.maxsize<=2**32 or sys.version_info<(3,12):raise SystemExit('Windows x64 host Python 3.12+ required')
    urls=load(HERE/'dependencies.json')
    sums=load(HERE/'environment.json')['download_sha256']
    for name,(url,target) in urls.items():
        f=HERE/name;f.parent.mkdir(exist_ok=True,parents=True)
        if not f.exists():
            tmp=f.with_name(f.name+'.part')
            subprocess.run(['curl.exe','-fsSL','--proto','=https','--proto-redir','=https','--connect-timeout','20','--max-time','450','--retry','2','-o',str(tmp),url],check=True)
            if filehash(tmp)!=sums[name]:raise ValueError('download checksum failed '+name)
            tmp.rename(f)
        if filehash(f)!=sums[name]:raise ValueError('unexpected archive '+name)
        if target:
            folder=HERE/target
            with zipfile.ZipFile(f) as z:
                for n in z.namelist():
                    dst=folder/n
                    if not dst.resolve().is_relative_to(folder.resolve()):raise ValueError(n)
                    if n.endswith('/'):continue
                    data=z.read(n)
                    if not dst.exists():
                        dst.parent.mkdir(exist_ok=True,parents=True)
                        with dst.open('xb') as handle:handle.write(data)
                    elif n=='wasmtime-51.0.0.dist-info/RECORD':continue  # pip rewrites the non-executable installation index
                    elif dst.read_bytes()!=data:raise ValueError('existing dependency differs '+n)
        print('verified',name)
if __name__=='__main__':main()
