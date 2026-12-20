"""V0.2 dual extraction and three-program decisions. This module never runs candidates."""
import re
from .common import clean

def extract(raw):
    # V0.1: one complete outer Markdown fence. No code rewriting or selection.
    s,mode=clean(raw)
    if mode=='removed_one_fence':return s,s,mode,'outer_fence'
    n=raw.count('\x60\x60\x60')
    if n==2:
        hit=re.search(r'(?im)^[ \t]*\x60{3}(?:python(?:3(?:\.11)?)?|py)?[ \t]*\r?\n([\s\S]*?)\r?\n[ \t]*\x60{3}[ \t]*\r?$',raw)
        if hit:return s,hit[1],mode,'single_block'
    return s,s,mode,('no_fence' if n==0 else 'ambiguous_fence')
def vote(v):
    if len(v)!=3 or any(type(x) is not bool for x in v):return 'incomplete',None
    return ('same' if len(set(v))==1 else 'split'),sum(v)>=2
def verdict(v,truth):
    kind,major=vote(v)
    if major is None:return 'incomplete'
    return kind+('_correct' if major is truth else '_wrong')
def arithmetic_check():
    from itertools import product
    for x in product([True,False],repeat=3):
        for y in (True,False):
            wrong=sum(z!=y for z in x)
            assert verdict(x,y)==('same_correct','split_correct','split_wrong','same_wrong')[wrong]
    for bad in (0,1,None,'candidate_timeout','candidate_error','invalid_output','missing','infra_error'):
        assert vote([True,True,bad])==('incomplete',None)
    f='\x60'*3
    source='def solve(case): return True'
    block=f+'python\n'+source+'\n'+f
    assert extract(source)[:2]==(source,source)
    assert extract(block)[:2]==(source,source)
    assert extract('abc\n'+block)[:2]==('abc\n'+block,source)
    assert extract(block+'\n'+block)[:2]==(block+'\n'+block,)*2
    assert extract(f+'js\n1\n'+f)[3]=='ambiguous_fence'
