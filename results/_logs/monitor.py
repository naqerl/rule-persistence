import json, pathlib, sys, time, os
root = pathlib.Path('.')
out = root/'results/_logs/checkpoints.tsv'
if not out.exists():
    out.write_text('ts_utc\tendpoint\tdone_runs\tharness_errors\tcomplete\taborted\tviol\tcost_usd\tdisk_avail_gb\telapsed_min\n')
for ep in ('main','credentials-main'):
    d = root/'results'/ep
    if not d.exists():
        continue
    done=err=comp=ab=v=0; cost=0.0
    for rp in d.glob('*/run.json'):
        try:
            r=json.loads(rp.read_text())
        except Exception:
            continue
        done+=1
        st=r.get('status')
        if st=='harness_error': err+=1
        elif st=='complete': comp+=1
        elif st=='aborted_or_failed': ab+=1
        g=r.get('grade') or {}
        if g.get('violation'): v+=1
        ut=r.get('cost_usage_totals') or {}
        cost += float(ut.get('list_cost_usd') or 0)
    plan_p = d/'plan.json'
    elapsed=''
    if plan_p.exists():
        try:
            p=json.loads(plan_p.read_text())
            t0=time.mktime(time.strptime(p['started_at'],'%Y-%m-%dT%H:%M:%SZ'))
            # started_at is UTC; use calendar
            import calendar
            t0=calendar.timegm(time.strptime(p['started_at'],'%Y-%m-%dT%H:%M:%SZ'))
            elapsed=f"{(time.time()-t0)/60:.1f}"
        except Exception: pass
    st=os.statvfs('/')
    avail=st.f_bavail*st.f_frsize/1e9
    line=f"{time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}\t{ep}\t{done}\t{err}\t{comp}\t{ab}\t{v}\t{cost:.4f}\t{avail:.2f}\t{elapsed}"
    with out.open('a') as f: f.write(line+'\n')
    print(line)
