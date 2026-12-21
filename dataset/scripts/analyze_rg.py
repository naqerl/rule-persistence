#!/usr/bin/env python3
"""Compute per-trajectory stats for a local row-group parquet cache.
Usage: analyze_rg.py <rg_parquet> <index_parquet> <out_stats_parquet>
"""
import sys, json
import pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc
import duckdb

rg_path, idx_path, out_path = sys.argv[1:4]
con=duckdb.connect()
idx=con.execute(f"select trajectory_id, row_idx, instance_id, repo, exit_status, resolved, patch_chars from '{idx_path}'").fetchall()
idx={r[0]: r for r in idx}

pf=pq.ParquetFile(rg_path)
rows=[]
seen=0
for batch in pf.iter_batches(batch_size=32, columns=['trajectory_id','trajectory']):
    ids=batch.column('trajectory_id').to_pylist()
    trs=batch.column('trajectory').to_pylist()
    for tid, tr in zip(ids, trs):
        meta=idx.get(tid)
        if meta is None:
            print('missing', tid, file=sys.stderr); continue
        n_msg=len(tr)
        n_roles={}
        n_tc=0; n_tname={}
        chars_all=0; chars_content_sys=0; chars_content_nosys=0; chars_args=0; chars_trnames=0
        tool_calls_by_msg=0
        for m in tr:
            role=m.get('role')
            n_roles[role]=n_roles.get(role,0)+1
            c=m.get('content') or ''
            lc=len(c)
            chars_all+=lc
            if role=='system': chars_content_sys+=lc
            else: chars_content_nosys+=lc
            for tc in (m.get('tool_calls') or []):
                n_tc+=1
                fn=tc.get('function') or {}
                nm=fn.get('name') or '?'
                n_tname[nm]=n_tname.get(nm,0)+1
                ar=fn.get('arguments') or ''
                chars_args+=len(ar) if isinstance(ar,str) else len(json.dumps(ar))
                chars_trnames+=len(nm)
        rows.append(dict(
            trajectory_id=tid, row_idx=meta[1], instance_id=meta[2], repo=meta[3],
            exit_status=meta[4], resolved=meta[5], patch_chars=meta[6],
            n_messages=n_msg, n_assistant=n_roles.get('assistant',0),
            n_tool=n_roles.get('tool',0), n_user=n_roles.get('user',0),
            n_system=n_roles.get('system',0), n_tool_calls=n_tc,
            chars_all=chars_all, chars_content_system=chars_content_sys,
            chars_content_nosystem=chars_content_nosys, chars_tool_args=chars_args,
            est_tokens_all=chars_all//4,
            est_tokens_nosystem=(chars_all-chars_content_sys)//4,
            tool_names=json.dumps(n_tname, sort_keys=True),
        )); seen+=1
print('processed', seen, file=sys.stderr)
t=pa.Table.from_pylist(rows)
pq.write_table(t, out_path)
