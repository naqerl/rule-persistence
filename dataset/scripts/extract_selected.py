#!/usr/bin/env python3
"""Extract selected trajectories from a local row-group cache into:
  selected/<session_id>.json  (intermediate rule-persistence-history-v1)
  raw/<session_id>.openhands.json (raw source row for audit)
  repos/<session_id>.model.patch (trajectory final model patch)
  sessions/<session_id>.jsonl  (pi v3, via convert_to_pi_v3.py)

Usage: extract_selected.py <rg_parquet> [dataset_root] [selection.json]
"""
import sys, json, hashlib, pathlib, re
import pyarrow.parquet as pq
import pyarrow.compute as pc
import duckdb, tiktoken

def sha(b):
    return hashlib.sha256(b).hexdigest()

def is_error_text(text):
    t = (text or "").lstrip()
    if t.startswith(("Error:", "Traceback (most recent call last):", "Exception:")):
        return True
    # OpenHands bash observations often end with "exit code: N"; nonzero is an error
    m = re.search(r"exit code:\s*(-?\d+)", t[-2000:], flags=re.I)
    if m and int(m.group(1)) != 0:
        return True
    return False

def parse_args(raw):
    if isinstance(raw, dict):
        return raw
    if raw is None:
        return {}
    if isinstance(raw, str):
        try:
            v = json.loads(raw)
            return v if isinstance(v, dict) else {"_raw": raw}
        except Exception:
            return {"_raw": raw}
    return {"_raw": str(raw)}

def normalize(openhands_traj, sid):
    msgs = []
    roles_seen = {}
    sys_texts = []
    n_call = 0
    pending_no_id = 0
    for m in openhands_traj:
        role = m.get("role")
        roles_seen[role] = roles_seen.get(role, 0) + 1
        if role == "system":
            sys_texts.append(m.get("content") or "")
            continue
        if role == "user":
            msgs.append({"role": "user", "content": m.get("content") or ""})
        elif role == "assistant":
            tcs_out = []
            for tc in (m.get("tool_calls") or []):
                n_call += 1
                fn = tc.get("function") or {}
                name = fn.get("name") or "unknown_tool"
                cid = tc.get("id")
                if not cid:
                    pending_no_id += 1
                    cid = f"call_{n_call:04d}"
                tcs_out.append({"id": cid, "name": name,
                                "arguments": parse_args(fn.get("arguments"))})
            rec = {"role": "assistant", "content": m.get("content") or ""}
            if tcs_out:
                rec["tool_calls"] = tcs_out
            msgs.append(rec)
        elif role == "tool":
            c = m.get("content") or ""
            msgs.append({
                "role": "toolResult",
                "toolCallId": m.get("tool_call_id") or "",
                "toolName": m.get("name") or "unknown_tool",
                "content": c,
                "isError": bool(is_error_text(c)),
            })
        else:
            msgs.append({"role": "user", "content": f"[{role}] {m.get('content') or ''}"})
    return msgs, roles_seen, sys_texts, n_call

def main():
    rg_path = sys.argv[1]
    root = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else "dataset")
    sel_path = sys.argv[3] if len(sys.argv) > 3 else str(root / "selection.json")
    for d in ("selected", "raw", "repos", "sessions", "metadata"):
        (root / d).mkdir(parents=True, exist_ok=True)
    sel = json.load(open(sel_path))["selected"]
    by_tid = {x["trajectory_id"]: x for x in sel}
    meta = json.load(open(root / "metadata" / "swebench_meta.json"))
    con = duckdb.connect()
    stats = {r[0]: r for r in con.execute(
        "SELECT trajectory_id, row_idx, n_messages, n_tool_calls, n_tool, n_assistant, "
        "chars_all, chars_content_nosystem, tok_nosystem, tok_system, tok_all "
        f"FROM '{root}/metadata/rg0_token_stats.parquet'").fetchall()}
    # Also verify row group index from index parquet
    idx = {}
    for r in con.execute(f"SELECT trajectory_id, row_idx, instance_id, repo, exit_status, resolved, patch_chars FROM '{root}/metadata/trajectory_index.parquet'").fetchall():
        idx[r[0]] = r
    enc = tiktoken.get_encoding("o200k_base")
    found = {}
    pf = pq.ParquetFile(rg_path)
    for batch in pf.iter_batches(batch_size=16, columns=['trajectory_id', 'trajectory', 'model_patch']):
        tids = batch.column('trajectory_id').to_pylist()
        if not any(t in by_tid for t in tids):
            continue
        trs = batch.column('trajectory').to_pylist()
        patches = batch.column('model_patch').to_pylist()
        for tid, tr, patch in zip(tids, trs, patches):
            if tid not in by_tid:
                continue
            cfg = by_tid[tid]
            ex, rv = idx[tid][4], idx[tid][5]
            sid = cfg["session_id"]
            msgs, roles_seen, sys_texts, n_call = normalize(tr, sid)
            sm = meta[cfg["instance_id"]]
            srow = stats[tid]
            rec = {
                "schema": "rule-persistence-history-v1",
                "session_id": sid,
                "source": {
                    "dataset": "nebius/SWE-rebench-openhands-trajectories",
                    "license": "CC-BY-4.0",
                    "url": "https://huggingface.co/datasets/nebius/SWE-rebench-openhands-trajectories",
                    "model": "Qwen/Qwen3-Coder-480B-A35B-Instruct via OpenHands v0.54.0",
                    "trajectory_id": tid,
                    "instance_id": cfg["instance_id"],
                    "repo": cfg["repo"],
                    "row_idx": idx[tid][1],
                    "row_group": idx[tid][1] // 4096,
                    "exit_status": ex,
                    "resolved": int(rv),
                    "model_patch_chars": len(patch or ""),
                },
                "repo_snapshot": {
                    "snapshot_id": sid,
                    "repo": cfg["repo"],
                    "instance_id": cfg["instance_id"],
                    "base_commit": sm["base_commit"],
                    "environment_setup_commit": sm.get("environment_setup_commit"),
                    "license_name": sm.get("license_name"),
                    "docker_image": sm.get("docker_image"),
                    "end_state_tar": f"repos/{sid}.tar.gz",
                    "end_state_sha256": None,
                    "model_patch_file": f"repos/{sid}.model.patch",
                    "untracked_files": [],
                    "cwd": f"/workspace/{cfg['instance_id']}",
                    "restore_note": "tar xzf repos/<sid>.tar.gz into /workspace (git repo at recorded end state); see README.md",
                },
                "stats": {
                    "n_messages": len(msgs),
                    "n_tool_calls": n_call,
                    "n_messages_source_with_system": sum(roles_seen.values()),
                    "n_tool_results": roles_seen.get("tool", 0),
                    "tokens_o200k_nosystem": srow[8],
                    "tokens_o200k_system": srow[9],
                    "tokens_o200k_all": srow[10],
                    "chars_content_nosystem": srow[7],
                },
                "messages": msgs,
                "conversion": {
                    "format": "rule-persistence-history-v1",
                    "dropped_source_system": bool(sys_texts),
                    "source_roles_observed": roles_seen,
                    "source_system_chars": sum(len(x) for x in sys_texts),
                    "source_system_sha256_joined": sha("\n".join(sys_texts).encode()),
                    "notes": "OpenHands system prompt dropped (harness supplies own system prompt); assistant content kept as text; tool_calls.arguments JSON-parsed to object; tool observations are toolResult turns.",
                },
            }
            json.dump(rec, open(root / "selected" / f"{sid}.json", "w"), ensure_ascii=False, indent=1)
            raw = {"trajectory_id": tid, "instance_id": cfg["instance_id"], "repo": cfg["repo"],
                   "exit_status": ex, "resolved": int(rv), "model_patch": patch,
                   "trajectory": tr}
            json.dump(raw, open(root / "raw" / f"{sid}.openhands.json", "w"), ensure_ascii=False)
            # GitHub/OpenHands model_patch omits the final newline; git apply needs it.
            patch_txt = patch or ""
            if patch_txt and not patch_txt.endswith("\n"):
                patch_txt += "\n"
            open(root / "repos" / f"{sid}.model.patch", "w").write(patch_txt)
            found[sid] = rec
            print("extracted", sid, "msgs", len(msgs), "tools", n_call, "patch", len(patch or ""))
    missing = [x["session_id"] for x in sel if x["session_id"] not in found]
    if missing:
        print("MISSING", missing, file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
