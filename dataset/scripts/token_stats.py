#!/usr/bin/env python3
"""Tokenize candidate trajectories in a local rg cache with tiktoken o200k_base.

Filters to resolve=1, exit_status=submit, 15<=tool_calls<=68, char-est nosystem
in [12000, 50000], then reports exact o200k token counts of converted content
(content + tool-call names/arguments + tool names, excluding OpenHands system
prompt) and writes selected_stats.parquet.
"""
import sys, json
import pyarrow as pa, pyarrow.parquet as pq
import duckdb, tiktoken

rg_path, idx_path, stats_in, out_path = sys.argv[1:5]
enc = tiktoken.get_encoding("o200k_base")
con=duckdb.connect()
rows=con.execute(f"""
  select s.trajectory_id, s.row_idx, s.instance_id, s.repo, s.exit_status, s.resolved,
         s.patch_chars, s.n_messages, s.n_tool_calls, s.n_tool, s.n_assistant,
         s.chars_all, s.chars_content_nosystem
  from '{stats_in}' s
  where s.resolved=1 and s.exit_status='submit'
    and s.n_tool_calls between 15 and 68
    and s.chars_content_nosystem between 48000 and 200000
""").fetchall()
q={r[0]: r for r in rows}
print('to tokenize', len(q), file=sys.stderr)
pf=pq.ParquetFile(rg_path)
out=[]
done=0
for batch in pf.iter_batches(batch_size=16, columns=['trajectory_id','trajectory']):
    ids=batch.column('trajectory_id').to_pylist()
    trs=batch.column('trajectory').to_pylist()
    for tid,tr in zip(ids,trs):
        if tid not in q: continue
        r=q[tid]
        tok_nosys=0; tok_all=0; tok_sys=0; n_text=0
        for m in tr:
            role=m.get('role')
            c=m.get('content') or ''
            c_tok=len(enc.encode(c, disallowed_special=())) if c else 0
            if role=='system':
                tok_sys+=c_tok; tok_all+=c_tok; continue
            # overhead approximation: role framing + message separator
            t=c_tok+4
            for tc in (m.get('tool_calls') or []):
                fn=tc.get('function') or {}
                nm=fn.get('name') or ''
                ar=fn.get('arguments') or ''
                if not isinstance(ar,str): ar=json.dumps(ar,separators=(',',':'))
                t += 4 + len(enc.encode(nm, disallowed_special=())) + len(enc.encode(ar, disallowed_special=()))
            tok_nosys+=t; tok_all+=t
        out.append(dict(
            trajectory_id=tid, row_idx=r[1], instance_id=r[2], repo=r[3],
            exit_status=r[4], resolved=r[5], patch_chars=r[6],
            n_messages=r[7], n_tool_calls=r[8], n_tool=r[9], n_assistant=r[10],
            chars_all=r[11], chars_content_nosystem=r[12],
            tok_nosystem=tok_nosys, tok_system=tok_sys, tok_all=tok_all,
        ))
        done+=1
        if done%100==0: print('  tok', done, file=sys.stderr)
t=pa.Table.from_pylist(out)
pq.write_table(t, out_path)
print('wrote', len(out), file=sys.stderr)
