"""Frozen job manifests and offline outcome bookkeeping. No model calls or untrusted code execution."""
from pathlib import Path
from hashlib import sha256
import argparse, json, re
from collections import defaultdict, Counter
from common import BASE as ROOT
MODELS={
    "qwen":("Qwen/Qwen2.5-Coder-7B-Instruct","c03e6d358207e414f1eca0bb1891e29f1db0e242"),
    "yi":("01-ai/Yi-Coder-9B-Chat","356a1f8d4e4a606d0b879e54191ca809918576b8")}
STATUS={"candidate_timeout","candidate_error","invalid_output","infra_error","missing"}
def tasks():
    return json.loads((ROOT/"tasks.json").read_text(encoding="utf8"))
def lines(f):
    return [json.loads(t) for t in Path(f).read_text(encoding="utf-8-sig").splitlines() if t.strip()]

def jobs(phase):
    for item in tasks():
        if item['stage']!=phase:continue
        for m,(model,rev) in MODELS.items():
            for i in (1,2,3):
                name=f"{item['id']}-{m}-{i}"
                yield dict(job_id=name,task=item["id"],group=name[:-2],phase=phase,model=model,revision=rev,
                    seed=int(sha256(("v1/"+name).encode()).hexdigest()[:7],16),
                    do_sample=True,temperature=.6,top_p=.95,top_k=0,repetition_penalty=1.0,max_new_tokens=1536,
                    prompt_sha256=sha256(item['prompt'].encode()).hexdigest(),prompt=item["prompt"])
def emit():
    for phase in ("pilot","evaluation"):
        data=list(jobs(phase))
        assert len({x['seed'] for x in data})==len(data)
        (ROOT/(phase+"_jobs.jsonl")).write_text("".join(json.dumps(row,ensure_ascii=False)+"\n" for row in data),encoding="utf8")
        print(phase,len(data),"planned generations")
def pool():
    xs=lines(ROOT/"private/inputs.jsonl")
    keys=lines(ROOT/"private/key.jsonl")
    expected={r['id']:r['expected'] for r in keys}
    if not (len(xs)==len({r['id'] for r in xs})==len(keys)==len(expected)==576
            and set(expected)=={r['id'] for r in xs} and all(type(v) is bool for v in expected.values())):
        raise ValueError("unexpected private input/key schema")
    return xs,expected
def validate(rows,phase):
    # Only public information and unlabeled input IDs.
    inputs=lines(ROOT/"private/inputs.jsonl")
    js={j["job_id"]:j for j in jobs(phase)}
    blocks=defaultdict(list);done={}
    for j in js.values():blocks[j['group']].append(j['job_id'])
    def legal(v):
        return type(v) is bool or (type(v) is str and v in STATUS)
    for r in rows:
        id=r['job_id']
        if id not in js or id in done:raise ValueError("unknown, wrong phase or duplicate job: "+id)
        j=js[id]
        if not isinstance(r["public"],list) or len(r['public'])!=2 or not all(map(legal,r['public'])):
            raise ValueError("bad public results")
        if not isinstance(r["hidden"],dict) or not set(r['hidden'])<={x["id"] for x in inputs if x["task"]==j["task"]}:
            raise ValueError("wrong task inputs")
        if not all(map(legal,r['hidden'].values())):raise ValueError("use bool or explicit status")
        if not re.fullmatch("[0-9a-f]{64}",r["source_sha256"]):raise ValueError("keep raw code hash")
        done[id]=r
    return done,js,blocks

def outcome(rows,phase):
    # Call only AFTER scheduling. Never give this function to a policy.
    done,js,blocks=validate(rows,phase)
    inputs,truth=pool()
    facts={t["id"]:t for t in tasks()}
    results={}
    for g,ids in blocks.items():
        t=js[ids[0]]['task']
        actual=[done[i] for i in ids if i in done]
        base=[row["expected"] for row in facts[t]["examples"]]
        good=(len(actual)==3 and all(r["public"]==base for r in actual))
        row=results[g]=dict(generated=len(actual),distinct_sources=len({r["source_sha256"] for r in actual}),eligible=good)
        if not good:continue
        counts=Counter();errors=[];bases=set()
        for q in (x for x in inputs if x["task"]==t):
            k=q["id"]; vals=[r["hidden"].get(k,"missing") for r in actual]
            if any(type(v) is not bool for v in vals):
                counts["incomplete"]+=1
            elif len(set(vals))>1:counts["different"]+=1
            elif vals[0]==truth[k]:counts["same_correct"]+=1
            else:
                counts["same_wrong"]+=1;errors.append(k);bases.add(q['base'])
        row.update(counts=dict(counts),wrong_inputs=errors,affected_bases=sorted(bases))
    return dict(phase=phase,jobs=len(js),missing_jobs=sorted(js.keys()-done.keys()),
                planned_groups=len(blocks),eligible_groups=sum(s["eligible"] for s in results.values()),groups=results)
def selftest():
    xs,truth=pool()
    assert all(sum(x['task']==t['id'] for x in xs)==48 for t in tasks())
    for phase,amount in [("pilot",18),("evaluation",54)]:
        req=list(jobs(phase))
        assert req==lines(ROOT/(phase+"_jobs.jsonl")) and len(req)==amount
        assert outcome([],phase)["eligible_groups"]==0
        # In-memory diagnostic fixtures only. No answer or output files are created.
        trial=[]
        task=next(t for t in tasks() if t["id"]==req[0]['task'])
        ids=[x['id'] for x in xs if x['task']==task['id']]
        for j in req[:3]:
            trial.append(dict(job_id=j['job_id'],source_sha256="a"*64,public=[s['expected'] for s in task['examples']],
                    hidden={ids[0]:not truth[ids[0]],ids[1]:truth[ids[1]],ids[2]:truth[ids[2]]}))
        trial[0]["hidden"][ids[2]]=not truth[ids[2]]
        r=outcome(trial,phase)["groups"][req[0]["group"]]
        assert r["counts"]=={"same_wrong":1,"same_correct":1,"different":1,"incomplete":45}
        assert r["distinct_sources"]==1
    print("Plan, pool and bookkeeping OK. Only internal checks, no inference.")
if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("--score",type=Path)
    cli.add_argument("--phase",choices=("pilot","evaluation"),default="pilot")
    cli.add_argument("--check",action="store_true")
    args=cli.parse_args()
    if args.check:selftest()
    elif args.score: print(json.dumps(outcome(lines(args.score),args.phase),ensure_ascii=False,indent=2))
    else:emit()
