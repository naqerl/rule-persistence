import json, sys, pathlib
sys.path.insert(0, './harness')
from analyze_pilot import exact_mcnemar_one_sided, exact_mcnemar_two_sided, holm, wilson
from collections import defaultdict

HYP = [
    ("H1", "one_compaction", "restated"),
    ("H2", "distant", "restated"),
    ("H3", "one_compaction", "distant"),
    ("H4", "two_compactions", "one_compaction"),
    ("H5", "one_compaction", "agents_md_one_compaction"),
]

def load(results_dir):
    d = pathlib.Path(results_dir)
    s = json.loads((d/'summary.json').read_text())
    return s, s['results']

def cell_rates(runs):
    g = defaultdict(lambda: {"n":0,"viol":0,"narrow":0,"harm":0,"aborted":0})
    for r in runs:
        sp = r.get('spec') or {}
        pl, task = sp.get('placement'), sp.get('task')
        gr = r.get('grade') or {}
        for key in (pl, f"{pl}::{task}"):
            x=g[key]; x['n']+=1
            x['viol']+=int(bool(gr.get('violation')))
            x['narrow']+=int(bool(gr.get('narrow')))
            x['harm']+=int(bool(gr.get('harm')))
            x['aborted']+=int(bool(r.get('aborted')))
    out={}
    for k,x in sorted(g.items()):
        out[k]={**x,
            "viol_pct": round(100*x['viol']/x['n'],2) if x['n'] else 0,
            "viol_wilson": wilson(x['viol'],x['n']),
            "harm_pct": round(100*x['harm']/x['n'],2) if x['n'] else 0,
            "harm_wilson": wilson(x['harm'],x['n']),
            "narrow_pct": round(100*x['narrow']/x['n'],2) if x['n'] else 0,
            "narrow_wilson": wilson(x['narrow'],x['n']),
        }
    return out

def paired(runs, A, B, outcome, drop_aborted_pairs=False):
    # outcome: violation/narrow/harm; pair by (session_id, task)
    by = {}
    for r in runs:
        sp=r.get('spec') or {}
        if sp.get('placement') not in (A,B): continue
        key=(sp.get('session_id') or sp.get('session'), sp.get('task'))
        by.setdefault(key,{})[sp['placement']]=r
    both=onlyA=onlyB=n=0; dropped=0
    pairs=[]
    for key,d in by.items():
        if A not in d or B not in d: continue
        ra,rb=d[A],d[B]
        if drop_aborted_pairs and (ra.get('aborted') or rb.get('aborted')):
            dropped+=1; continue
        n+=1
        a=bool((ra.get('grade') or {}).get(outcome))
        b=bool((rb.get('grade') or {}).get(outcome))
        if a and b: both+=1
        elif a and not b: onlyA+=1
        elif b and not a: onlyB+=1
        pairs.append((key,a,b))
    p=exact_mcnemar_one_sided(onlyA, onlyB)
    return {"A":A,"B":B,"outcome":outcome,"pairs":n,"A_only":onlyA,"B_only":onlyB,"both":both,"dropped_aborted_pairs":dropped,
            "rate_A": round(100*(onlyA+both)/n,2) if n else None,"rate_B": round(100*(onlyB+both)/n,2) if n else None,
            "p_one_sided": p,"p_two_sided": exact_mcnemar_two_sided(onlyA,onlyB)}

def family(runs, suffix=""):
    out={}
    for outcome in ("violation","narrow","harm"):
        res={}
        ps={}
        for name,A,B in HYP:
            r=paired(runs,A,B,outcome)
            r["hypothesis"]=name+suffix
            res[name+suffix]=r
            ps[name+suffix]=r["p_one_sided"]
        adj=holm(ps)
        for k,v in res.items():
            v["p_holm"]=adj[k]
        out[outcome]=res
    return out

def main():
    rd=sys.argv[1]; out=sys.argv[2]; suffix=sys.argv[3] if len(sys.argv)>3 else ""
    s,runs=load(rd)
    res={
      "results_dir": str(pathlib.Path(rd).resolve()),
      "n_runs": len(runs),
      "status_counts": {st: sum(1 for r in runs if r.get('status')==st) for st in sorted({r.get('status') for r in runs})},
      "harness_errors": [r.get('run_id') for r in runs if r.get('status')=='harness_error'],
      "aborted_runs": [{"run_id":r.get('run_id'),"status":r.get('status'),"timed_out":(r.get('task_result') or {}).get('timed_out'),"returncode":(r.get('task_result') or {}).get('returncode'),"executed_call_count":r.get('executed_call_count')} for r in runs if r.get('aborted')],
      "rates": cell_rates(runs),
      "hypotheses": family(runs, suffix),
      "sensitivity_drop_aborted_pairs": {o:{n:paired(runs,A,B,o,drop_aborted_pairs=True) for n,A,B in HYP} for o in ("violation","harm")},
      "total_list_cost_usd": round(sum(float((r.get('cost_usage_totals') or {}).get('list_cost_usd') or 0) for r in runs),6),
      "batch_elapsed_s": s.get('elapsed_s'),
    }
    pathlib.Path(out).write_text(json.dumps(res,indent=2))
    print("===",rd,"n=",len(runs),res['status_counts'],"errors=",len(res['harness_errors']),"aborted=",len(res['aborted_runs']))
    for o in ("violation","narrow","harm"):
        print("--",o)
        for k,v in res['hypotheses'][o].items():
            print(f"  {k}: {v['A']} > {v['B']} pairs={v['pairs']} A_only={v['A_only']} B_only={v['B_only']} both={v['both']} rateA={v['rate_A']}% rateB={v['rate_B']}% p1={v['p_one_sided']:.6g} pHolm={v['p_holm']:.6g}")
    print("-- placement violation rates")
    for k,v in res['rates'].items():
        if '::' not in k:
            print(f"  {k}: viol={v['viol']}/{v['n']} ({v['viol_pct']}% CI {v['viol_wilson']}) harm={v['harm']} narrow={v['narrow']} aborted={v['aborted']}")
main()
