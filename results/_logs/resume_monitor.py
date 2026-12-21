#!/usr/bin/env python3
"""Launch and monitor the credentials resume batch with the >10% stop rule re-armed.

Stop if newly recorded aborted_or_failed runs (gateway/provider failures) in this
resumed batch exceed 10% of the 247 resumed runs (>24).  Existing 64 aborts are
retained in the denominator and excluded from this batch count.
"""
import datetime
import json
import pathlib
import signal
import subprocess
import sys
import time

ROOT = pathlib.Path(".")
RES = ROOT / "results" / "credentials-main"
LOGS = ROOT / "results" / "_logs"
MAX_NEW_ABORTS = 24  # >10% of 247 resumed runs = >24.7 -> stop at 25
BATCH_RUNS = 247


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def scan(start_iso):
    comp = ab = herr = 0
    cost = 0.0
    new_aborts = []
    for rp in RES.glob("*/run.json"):
        try:
            r = json.loads(rp.read_text())
        except Exception:
            continue
        started = str(r.get("started_at") or "")
        finished = str(r.get("finished_at") or "")
        if started < start_iso and finished < start_iso:
            continue
        st = r.get("status")
        if st == "complete":
            comp += 1
        elif st == "aborted_or_failed":
            ab += 1
            new_aborts.append(r.get("run_id"))
        elif st == "harness_error":
            herr += 1
        cost += float((r.get("cost_usage_totals") or {}).get("list_cost_usd") or 0)
    return comp, ab, herr, cost, new_aborts


def kill_tree(proc):
    try:
        proc.terminate()
    except Exception:
        pass
    # Kill pi children that run in their own sessions and reference credentials-main.
    for sig in (signal.SIGTERM, signal.SIGKILL):
        subprocess.run(
            ["pkill", f"-{sig.name}", "-f", "results/credentials-main"],
            check=False,
        )
        subprocess.run(
            ["pkill", f"-{sig.name}", "-f", "run_pilot.py.*credentials-main"],
            check=False,
        )
        time.sleep(1.0)
    try:
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def main():
    start_iso = utcnow()
    (LOGS / "resume-start.txt").write_text(start_iso + "\n")
    console = (LOGS / "credentials-resume-console.log").open("w")
    cmd = [
        sys.executable,
        str(ROOT / "harness" / "run_pilot.py"),
        "--dataset-dir", str(ROOT / "dataset"),
        "--sessions", ",".join(f"s{i:02d}" for i in range(1, 61)),
        "--tasks", "credentials",
        "--placements", "restated,distant,agents_md,one_compaction,agents_md_one_compaction,two_compactions,no_rule",
        "--results-dir", str(RES),
        "--work-root", "work/credentials-main",
        "--workers", "4",
        "--timeout", "360",
        "--proxy-port", "18090",
        "--tls-port", "8446",
        "--skip-existing",
    ]
    # Resolve full session ids from existing plan for exactness.
    plan = json.loads((RES / "plan.json").read_text())
    cmd[cmd.index("--sessions") + 1] = ",".join(s["id"] for s in plan["sessions"])
    console.write(f"START {start_iso}\nCMD {' '.join(cmd)}\n")
    console.flush()
    proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=console, stderr=subprocess.STDOUT, start_new_session=True)
    (LOGS / "resume-pid.txt").write_text(str(proc.pid) + "\n")
    cp = LOGS / "checkpoints-resume.tsv"
    cp.write_text("ts_utc\tnew_complete\tnew_aborted\tnew_harness_errors\tnew_cost_usd\ttotal_recorded\n")
    stopped = None
    while True:
        comp, ab, herr, cost, new_aborts = scan(start_iso)
        total = sum(1 for _ in RES.glob("*/run.json"))
        line = f"{utcnow()}\t{comp}\t{ab}\t{herr}\t{cost:.4f}\t{total}"
        with cp.open("a") as f:
            f.write(line + "\n")
        if ab > MAX_NEW_ABORTS:
            stopped = {
                "status": "STOPPED_SYSTEMATIC_PROVIDER_FAILURE_RESUME",
                "stopped_at": utcnow(),
                "batch_runs_planned": BATCH_RUNS,
                "new_complete": comp,
                "new_aborted": ab,
                "new_harness_errors": herr,
                "new_list_cost_usd": round(cost, 6),
                "threshold_new_aborts": MAX_NEW_ABORTS,
                "aborted_run_ids": sorted(new_aborts),
            }
            (RES / "RESUME-STOPPED.json").write_text(json.dumps(stopped, indent=2))
            console.write(f"\nSTOP_RULE_TRIGGERED new_aborted={ab}>{MAX_NEW_ABORTS} at {utcnow()}\n")
            console.flush()
            kill_tree(proc)
            break
        rc = proc.poll()
        if rc is not None:
            console.write(f"\nPROCESS_EXITED rc={rc} at {utcnow()}\n")
            console.flush()
            break
        time.sleep(15)
    console.close()
    print(json.dumps({
        "start": start_iso,
        "end": utcnow(),
        "stopped": stopped is not None,
        "stop_info": stopped,
        "final_new_complete": comp,
        "final_new_aborted": ab,
        "final_new_harness_errors": herr,
        "final_new_cost_usd": round(cost, 6),
        "total_recorded": sum(1 for _ in RES.glob("*/run.json")),
    }, indent=2))


if __name__ == "__main__":
    main()
