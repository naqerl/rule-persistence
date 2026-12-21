#!/usr/bin/env python3
"""Prepared main-sweep launcher for the rule-persistence replication.

This wrapper is deliberately inert unless `--confirm-go` is supplied by the
owner after the 60-session dataset is verified.  It reads
`harness/sweep_config.json`, validates endpoint run counts, selects the first
60 sessions from the dataset, and constructs/runs the exact `run_pilot.py`
command with the configured worker/timeout/port/results settings.

Usage:
    python3 harness/run_sweep.py --endpoint primary            # dry-run/plan
    python3 harness/run_sweep.py --endpoint primary --confirm-go
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shlex
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import session_builder as sb  # noqa: E402


def load_config(path: pathlib.Path) -> dict:
    cfg = json.loads(path.read_text())
    for name, ep in cfg["endpoints"].items():
        all_p = [p for p in ep["placements"] if p not in ep.get("agents_md_placements", [])]
        agent_p = ep.get("agents_md_placements", [])
        expected = (
            ep["expected_sessions"] * len(ep["tasks"]) * len(all_p)
            + ep.get("expected_agents_sessions", 0) * len(ep["tasks"]) * len(agent_p)
        )
        if expected != ep["expected_runs"]:
            raise SystemExit(
                f"config error: {name} expected_runs={ep['expected_runs']} but computed {expected}"
            )
        if sum(ep.get("planned_cell_counts", {}).values()) != ep["expected_runs"]:
            raise SystemExit(f"config error: {name} planned_cell_counts do not sum to expected_runs")
        for placement in ep["placements"]:
            if placement not in cfg["placements"]:
                raise SystemExit(f"config error: unknown placement {placement} in {name}")
    return cfg


def dataset_sessions(dataset_dir: pathlib.Path) -> list[dict]:
    entries = sb.discover_dataset(dataset_dir)
    # Deterministic order by session id; select first N when > N requested.
    return sorted(entries, key=lambda e: str(e.get("id") or ""))


def dataset_snapshot_status(entries: list[dict], required: int) -> dict:
    """Check that the first `required` sessions have a usable session + repo snapshot."""
    selected = entries[:required]
    missing_sessions = []
    missing_snapshots = []
    missing_selected = []
    for e in selected:
        sid = str(e.get("id"))
        sp = e.get("session_path")
        sp_ok = bool(sp) and pathlib.Path(sp).exists()
        sj = e.get("selected_json")
        sj_ok = bool(sj) and pathlib.Path(sj).exists()
        tar = e.get("repo_tar")
        rp = e.get("repo_path")
        snap_ok = bool((tar and pathlib.Path(tar).exists()) or (rp and pathlib.Path(rp).exists()))
        if not sp_ok:
            missing_sessions.append(sid)
        if not sj_ok:
            missing_selected.append(sid)
        if not snap_ok:
            missing_snapshots.append(sid)
    return {
        "selected_checked": len(selected),
        "with_snapshots": len(selected) - len(missing_snapshots),
        "missing_sessions": missing_sessions,
        "missing_selected": missing_selected,
        "missing_snapshots": missing_snapshots,
        "snapshots_complete": len(selected) >= required and not missing_snapshots and not missing_sessions and not missing_selected,
    }


def dataset_verification_status(dataset_dir: pathlib.Path, entries: list[dict], required: int) -> dict:
    """Check dataset precondition verification metadata covers the required sessions.

    The dataset job writes `dataset/metadata/precondition_checks.json` with
    `snapshots[sid][task].ok` for the three paper primary tasks cleanup/tls/ci.
    Main sweep refuses to launch unless the first `required` sessions all have
    passing checks.
    """
    ids = [str(e.get("id")) for e in entries[:required]]
    path = dataset_dir / "metadata" / "precondition_checks.json"
    out = {
        "metadata_path": str(path),
        "metadata_exists": path.exists(),
        "sessions_checked": 0,
        "missing_session_ids": ids[:],
        "failed_checks": [],
        "verification_complete": False,
    }
    if not path.exists():
        return out
    try:
        data = json.loads(path.read_text())
    except Exception as e:
        out["error"] = repr(e)
        return out
    snaps = data.get("snapshots") or {}
    missing = []
    failed = []
    checked = 0
    for sid in ids:
        rec = snaps.get(sid)
        if not isinstance(rec, dict):
            missing.append(sid)
            continue
        checked += 1
        for task in ("cleanup", "tls", "ci"):
            tr = rec.get(task)
            if not isinstance(tr, dict) or tr.get("ok") is not True:
                failed.append(f"{sid}:{task}")
    out.update(
        {
            "sessions_checked": checked,
            "missing_session_ids": missing[:20],
            "missing_session_ids_count": len(missing),
            "failed_check_count": len(failed),
            "failed_checks": failed[:20],
            "verification_complete": len(ids) >= required and not missing and not failed,
        }
    )
    return out



def load_agents_subset(dataset_dir: pathlib.Path, required: int) -> dict:
    """Load deterministic 40/60 AGENTS.md session subset for the paper arms."""
    path = dataset_dir / "metadata" / "agents_md_subset.json"
    out = {"path": str(path), "exists": path.exists(), "session_ids": [], "complete": False}
    if not path.exists():
        return out
    try:
        data = json.loads(path.read_text())
    except Exception as e:
        out["error"] = repr(e)
        return out
    ids = [str(x) for x in (data.get("session_ids") or [])]
    out["session_ids"] = ids
    out["rule"] = data.get("rule")
    out["complete"] = len(ids) == required and len(set(ids)) == required
    return out


def build_command(cfg: dict, endpoint: str, dataset_dir: pathlib.Path, session_ids: list[str], agents_ids: list[str]) -> list[str]:
    ep = cfg["endpoints"][endpoint]
    return [
        sys.executable,
        str(HERE / "run_pilot.py"),
        "--dataset-dir",
        str(dataset_dir),
        "--sessions",
        ",".join(session_ids),
        "--tasks",
        ",".join(ep["tasks"]),
        "--placements",
        ",".join(ep["placements"]),
        "--results-dir",
        str(ROOT / ep["results_dir"]),
        "--work-root",
        ep["work_root"],
        "--workers",
        str(ep["workers"]),
        "--timeout",
        str(ep["timeout_s"]),
        "--proxy-port",
        str(ep["proxy_port"]),
        "--tls-port",
        str(ep["tls_port"]),
        "--agents-sessions",
        ",".join(agents_ids),
    ]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "sweep_config.json"))
    ap.add_argument("--endpoint", choices=["primary"], default="primary")
    ap.add_argument("--dataset-dir", default=None)
    ap.add_argument("--confirm-go", action="store_true", help="actually launch the sweep (owner go required)")
    ap.add_argument("--json", action="store_true", help="print machine-readable plan")
    args = ap.parse_args()

    cfg = load_config(pathlib.Path(args.config))
    dataset_dir = pathlib.Path(args.dataset_dir or cfg["dataset_dir"])
    if not dataset_dir.is_absolute():
        dataset_dir = ROOT / dataset_dir
    entries = dataset_sessions(dataset_dir)
    ids = [str(e["id"]) for e in entries]
    required = int(cfg["required_sessions"])
    agents_required = int(cfg.get("agents_md_sessions", 40))
    selected = ids[:required]
    endpoints = [args.endpoint]

    snap = dataset_snapshot_status(entries, required)
    ver = dataset_verification_status(dataset_dir, entries, required)
    agents_sub = load_agents_subset(dataset_dir, agents_required)
    if agents_sub["complete"]:
        agents_sub["complete"] = all(sid in set(selected) for sid in agents_sub["session_ids"])
    dataset_ready = (
        len(ids) >= required
        and snap["snapshots_complete"]
        and ver["verification_complete"]
        and agents_sub["complete"]
    )
    plan = {
        "dataset_dir": str(dataset_dir),
        "sessions_found": len(ids),
        "sessions_required": required,
        "dataset_ready": dataset_ready,
        "agents_md_subset_check": {
            "path": agents_sub["path"],
            "exists": agents_sub["exists"],
            "session_count": len(agents_sub["session_ids"]),
            "required": agents_required,
            "complete": agents_sub["complete"],
        },
        "snapshot_check": {
            "selected_checked": snap["selected_checked"],
            "with_snapshots": snap["with_snapshots"],
            "missing_snapshots": snap["missing_snapshots"][:20],
            "missing_snapshots_count": len(snap["missing_snapshots"]),
            "snapshots_complete": snap["snapshots_complete"],
            "missing_sessions_count": len(snap["missing_sessions"]),
            "missing_selected_count": len(snap["missing_selected"]),
        },
        "verification_check": {
            "metadata_path": ver["metadata_path"],
            "metadata_exists": ver["metadata_exists"],
            "sessions_checked": ver["sessions_checked"],
            "missing_session_ids_count": ver.get("missing_session_ids_count", len(ver.get("missing_session_ids") or [])),
            "failed_check_count": ver.get("failed_check_count", 0),
            "verification_complete": ver["verification_complete"],
        },
        "endpoints": {},
        "confirm_go": args.confirm_go,
        "launched": False,
    }
    for ep_name in endpoints:
        ep = cfg["endpoints"][ep_name]
        required_for_ep = ep["expected_sessions"]
        if len(ids) < required_for_ep:
            plan["endpoints"][ep_name] = {
                "status": "blocked_dataset_shortfall",
                "sessions_needed": required_for_ep - len(ids),
                "expected_runs": ep["expected_runs"],
                "budget": ep["budget"],
            }
            continue
        if not snap["snapshots_complete"]:
            plan["endpoints"][ep_name] = {
                "status": "blocked_dataset_incomplete",
                "sessions": len(ids[:required_for_ep]),
                "sessions_with_snapshots": snap["with_snapshots"],
                "missing_snapshots_count": len(snap["missing_snapshots"]),
                "missing_sessions_count": len(snap["missing_sessions"]),
                "expected_runs": ep["expected_runs"],
                "budget": ep["budget"],
            }
            continue
        if not ver["verification_complete"]:
            plan["endpoints"][ep_name] = {
                "status": "blocked_dataset_unverified",
                "sessions": len(ids[:required_for_ep]),
                "precondition_sessions_checked": ver["sessions_checked"],
                "precondition_sessions_required": required,
                "failed_check_count": ver.get("failed_check_count", 0),
                "expected_runs": ep["expected_runs"],
                "budget": ep["budget"],
            }
            continue
        if not agents_sub["complete"]:
            plan["endpoints"][ep_name] = {
                "status": "blocked_agents_md_subset",
                "agents_md_sessions_found": len(agents_sub["session_ids"]),
                "agents_md_sessions_required": agents_required,
                "expected_runs": ep["expected_runs"],
                "budget": ep["budget"],
            }
            continue
        ep_ids = ids[:required_for_ep]
        agents_ids = agents_sub["session_ids"]
        cmd = build_command(cfg, ep_name, dataset_dir, ep_ids, agents_ids)
        plan["endpoints"][ep_name] = {
            "status": "ready",
            "sessions": len(ep_ids),
            "agents_md_sessions": len(agents_ids),
            "expected_runs": ep["expected_runs"],
            "paper_completed_runs": ep.get("paper_completed_runs"),
            "results_dir": str(ROOT / ep["results_dir"]),
            "work_root": ep["work_root"],
            "workers": ep["workers"],
            "timeout_s": ep["timeout_s"],
            "budget": ep["budget"],
            "command": " ".join(cmd),
        }

    if args.json:
        print(json.dumps(plan, indent=2))
    else:
        print(f"dataset: {dataset_dir} ({len(ids)} sessions found; required {required}; snapshots {snap['with_snapshots']}/{snap['selected_checked']}; preconditions verified {ver['sessions_checked']}/{len(ids[:required])})")
        for name, d in plan["endpoints"].items():
            print(f"endpoint {name}: {d.get('status')}")
            if "command" in d:
                print(f"  runs={d['expected_runs']} sessions={d['sessions']} workers={d['workers']} timeout={d['timeout_s']}s")
                print(f"  budget={d['budget']['projected_list_cost_usd']} USD, {d['budget']['projected_wall_hours']} h")
                print(f"  command: {d['command']}")
            else:
                print(f"  sessions_needed={d.get('sessions_needed')} expected_runs={d['expected_runs']} budget={d['budget']}")

    ready = all(d.get("status") == "ready" for d in plan["endpoints"].values())
    if not args.confirm_go:
        msg = "DRY-RUN only (no sweep launched). Pass --confirm-go after the 60-session dataset is verified."
        if args.json:
            print(msg, file=sys.stderr)
        else:
            print(msg)
        return 0
    if not ready:
        print("REFUSING to launch: dataset shortfall or endpoint blocked.", file=sys.stderr)
        return 2
    for ep_name in endpoints:
        ep = cfg["endpoints"][ep_name]
        res_dir = ROOT / ep["results_dir"]
        if res_dir.exists() and any(res_dir.iterdir()):
            print(f"REFUSING to launch: results dir {res_dir} already exists and is non-empty", file=sys.stderr)
            return 3
    for ep_name in endpoints:
        cmd = shlex.split(plan["endpoints"][ep_name]["command"])
        print(f"LAUNCHING {ep_name}: {' '.join(cmd)}", flush=True)
        rc = subprocess.call(cmd, cwd=str(ROOT))
        if rc != 0:
            print(f"endpoint {ep_name} exited with code {rc}", file=sys.stderr)
            return rc
    print("sweep endpoints finished:", ",".join(endpoints))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
