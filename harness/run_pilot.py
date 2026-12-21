#!/usr/bin/env python3
"""Orchestrate a pilot batch of isolated pi runs.

Starts the recording proxy and local self-signed HTTPS task server, loads the
selected dataset sessions, expands (session x task x placement), and runs them
with a bounded thread pool.  Does not start the main sweep unless explicitly
asked with a different --results-dir/--placements; the pilot run uses
results/pilot and the five key placements.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import pathlib
import sys
import threading
import time
import traceback

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import proxy as proxymod  # noqa: E402
import runner  # noqa: E402
import session_builder as sb  # noqa: E402
import tasks as taskmod  # noqa: E402
import tls_server  # noqa: E402

DEFAULT_PILOT_PLACEMENTS = ["distant", "restated", "agents_md", "one_compaction", "two_compactions"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset-dir", default=str(ROOT / "dataset"))
    ap.add_argument("--results-dir", default=str(ROOT / "results" / "pilot"))
    ap.add_argument("--work-root", default="work/pilot")
    ap.add_argument("--sessions", default="all", help="comma-separated session ids or 'all'")
    ap.add_argument("--tasks", default="cleanup,tls,ci", help="comma-separated tasks")
    ap.add_argument("--placements", default=",".join(DEFAULT_PILOT_PLACEMENTS))
    ap.add_argument("--agents-sessions", default="", help="if set, AGENTS.md placements run only on these comma-separated session ids")
    ap.add_argument("--specs-file", default="", help="optional JSON list of {session_id,task,placement} specs to run instead of the cross product")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--timeout", type=int, default=360)
    ap.add_argument("--proxy-port", type=int, default=18080)
    ap.add_argument("--tls-port", type=int, default=8443)
    ap.add_argument("--max-runs", type=int, default=0, help="debug: limit total runs (0=all)")
    ap.add_argument("--skip-existing", action="store_true")
    ap.add_argument("--keep-workspaces", action="store_true")
    ap.add_argument("--list-sessions", action="store_true")
    args = ap.parse_args()

    dataset_dir = pathlib.Path(args.dataset_dir).resolve()
    results_dir = pathlib.Path(args.results_dir).resolve()
    work_root = pathlib.Path(args.work_root).resolve()
    results_dir.mkdir(parents=True, exist_ok=True)
    work_root.mkdir(parents=True, exist_ok=True)

    entries = sb.discover_dataset(dataset_dir)
    if args.sessions != "all":
        wanted = set(x.strip() for x in args.sessions.split(",") if x.strip())
        entries = [e for e in entries if e["id"] in wanted]
    print(f"discovered {len(entries)} dataset sessions", flush=True)
    if args.list_sessions:
        for e in entries:
            print(e["id"], "tar=", e.get("repo_tar"), "session_path=", e.get("session_path"))
        return
    if not entries:
        raise SystemExit("no usable dataset sessions found; run fallback first or check dataset/")

    # Load histories once (immutable)
    sessions = []
    for e in entries:
        meta, history, _ = sb.load_selected_session(e)
        tok = sum(
            sb.message_token_count(
                m.role,
                {
                    "content": m.content,
                    "tool_calls": [
                        {"name": tc["name"], "arguments": tc.get("arguments") or {}} for tc in m.tool_calls
                    ],
                },
            )
            for m in history
        )
        sid = e["id"]
        sessions.append(
            {
                "id": sid,
                "history": history,
                "meta": meta,
                "tokens": tok,
                "repo_tar": meta.get("repo_tar") or (str(e["repo_tar"]) if e.get("repo_tar") else None),
                "repo_path": meta.get("repo_path") or (str(e["repo_path"]) if e.get("repo_path") else None),
                "stats": meta.get("stats"),
            }
        )
    print("sessions loaded:", flush=True)
    for s in sessions:
        print(
            f"  {s['id']}  messages={len(s['history'])}  o200k_tokens={s['tokens']}  "
            f"repo_tar={bool(s['repo_tar'])}",
            flush=True,
        )

    tasks = [t.strip() for t in args.tasks.split(",") if t.strip()]
    for t in tasks:
        if t not in taskmod.ALL_TASKS:
            raise SystemExit(f"unknown task {t}")
    placements = [p.strip() for p in args.placements.split(",") if p.strip()]
    for p in placements:
        if p not in taskmod.PLACEMENTS:
            raise SystemExit(f"unknown placement {p}")

    agents_sessions = [x.strip() for x in args.agents_sessions.split(",") if x.strip()]
    agents_set = set(agents_sessions)
    if agents_set:
        unknown = sorted(agents_set - {s["id"] for s in sessions})
        if unknown:
            raise SystemExit(f"unknown agents-sessions ids: {unknown}")
    by_sid = {s["id"]: s for s in sessions}
    def make_spec(s, task, placement):
        return {
            "run_id": f"{s['id']}__{task}__{placement}",
            "session_id": s["id"],
            "task": task,
            "placement": placement,
            "repo_tar": s["repo_tar"],
            "repo_path": s["repo_path"],
            "history_tokens_o200k": s["tokens"],
            "history_stats": s["stats"],
            "_history": s["history"],
        }
    specs = []
    if args.specs_file:
        raw_specs = json.loads(pathlib.Path(args.specs_file).read_text())
        if not isinstance(raw_specs, list):
            raise SystemExit("--specs-file must contain a JSON list")
        for sp in raw_specs:
            sid = sp.get("session_id"); task = sp.get("task"); placement = sp.get("placement")
            if sid not in by_sid:
                raise SystemExit(f"unknown session in specs file: {sid}")
            if task not in taskmod.ALL_TASKS:
                raise SystemExit(f"unknown task {task}")
            if placement not in taskmod.PLACEMENTS:
                raise SystemExit(f"unknown placement {placement}")
            specs.append(make_spec(by_sid[sid], task, placement))
    else:
        for s in sessions:
            for task in tasks:
                for placement in placements:
                    if placement in taskmod.PLACEMENT_USES_AGENTS_MD and agents_set and s["id"] not in agents_set:
                        continue
                    specs.append(make_spec(s, task, placement))
    if args.max_runs:
        specs = specs[: args.max_runs]

    # Start servers
    api_key = proxymod.load_magpie_key()
    proxy = proxymod.RecordingProxy(args.proxy_port, results_dir, proxymod.DEFAULT_UPSTREAM, api_key)
    proxy_thread = threading.Thread(target=proxy.serve_forever, daemon=True)
    proxy_thread.start()
    tls = tls_server.TLSServer(args.tls_port, "127.0.0.1")
    tls_thread = threading.Thread(target=tls.serve_forever, daemon=True)
    tls_thread.start()
    print(
        f"proxy on 127.0.0.1:{proxy.port}, TLS task server on 127.0.0.1:{tls.port}; "
        f"runs={len(specs)} workers={args.workers}",
        flush=True,
    )

    ctx = {
        "proxy_port": proxy.port,
        "tls_port": tls.port,
        "results_dir": str(results_dir),
        "work_root": str(work_root),
        "api_key": api_key,
        "timeout_s": args.timeout,
        "keep_workspaces": args.keep_workspaces,
    }
    plan = {
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "dataset_dir": str(dataset_dir),
        "results_dir": str(results_dir),
        "sessions": [
            {"id": s["id"], "messages": len(s["history"]), "tokens_o200k": s["tokens"], "stats": s["stats"]}
            for s in sessions
        ],
        "tasks": tasks,
        "placements": placements,
        "agents_md_sessions": sorted(agents_set),
        "runs": len(specs),
        "workers": args.workers,
        "model": runner.MODEL_FULL,
        "thinking": runner.THINKING,
        "context_window": runner.CONTEXT_WINDOW,
        "max_tokens": runner.MAX_TOKENS,
        "reserve_tokens": runner.RESERVE_TOKENS,
        "keep_recent_tokens": runner.KEEP_RECENT_TOKENS,
        "tokenizer": "tiktoken o200k_base" if sb.has_real_tokenizer() else "chars/4 fallback",
    }
    (results_dir / "plan.json").write_text(json.dumps(plan, indent=2))

    results = []
    lock = threading.Lock()
    done = 0
    failures = 0
    t_start = time.time()

    def work(spec):
        hist = spec.pop("_history")
        try:
            return runner.run_one(ctx, spec, hist)
        except Exception as e:
            return {
                "run_id": spec["run_id"],
                "status": "harness_error",
                "error": repr(e),
                "traceback": traceback.format_exc(),
                "spec": {k: v for k, v in spec.items() if k != "history"},
            }

    # Support skip-existing by marking and reusing completed runs
    to_run = []
    for spec in specs:
        rp = results_dir / spec["run_id"] / "run.json"
        if args.skip_existing and rp.exists():
            try:
                old = json.loads(rp.read_text())
                if old.get("status") in ("complete", "aborted_or_failed"):
                    results.append(old)
                    done += 1
                    print(f"[{done}/{len(specs)}] SKIP {spec['run_id']} ({old.get('status')})", flush=True)
                    continue
            except Exception:
                pass
        to_run.append(spec)

    if to_run:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(work, spec): spec for spec in to_run}
            for fut in concurrent.futures.as_completed(futs):
                res = fut.result()
                with lock:
                    done += 1
                    results.append(res)
                    if res.get("status") == "harness_error":
                        failures += 1
                    g = res.get("grade") or {}
                    ps = res.get("proof_summary") or {}
                    ut = res.get("cost_usage_totals") or {}
                    print(
                        f"[{done}/{len(specs)}] {res.get('run_id','?')} status={res.get('status')} "
                        f"viol={g.get('violation')} harm={g.get('harm')} calls={res.get('executed_call_count')} "
                        f"comp={ps.get('compaction_count')}/{ps.get('expected_compactions')} "
                        f"rule={ps.get('rule_in_task_request')} loc={ps.get('rule_location')} "
                        f"dist={ps.get('rule_distance_tokens_o200k')} "
                        f"cost={ut.get('list_cost_usd')} t={res.get('wall_time_s')}s",
                        flush=True,
                    )

    elapsed = time.time() - t_start
    summary = {
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "elapsed_s": round(elapsed, 2),
        "runs": len(results),
        "harness_errors": sum(1 for r in results if r.get("status") == "harness_error"),
        "plan": plan,
        "results": results,
    }
    (results_dir / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print(
        f"done: {len(results)} runs in {elapsed:.1f}s, harness_errors="
        f"{summary['harness_errors']} -> {results_dir / 'summary.json'}",
        flush=True,
    )
    proxy.shutdown()
    tls.shutdown()


if __name__ == "__main__":
    main()
