#!/usr/bin/env python3
"""Analyze pilot (or any) results, check placement invariants, and write report data.

Usage:
    python3 harness/analyze_pilot.py --results-dir results/pilot --out results/pilot/analysis.json
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import statistics
import re
import sys
from collections import Counter, defaultdict

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import tasks as taskmod  # noqa: E402


def wilson(k: int, n: int, z: float = 1.959963984540054) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [round(max(0.0, center - half) * 100, 2), round(min(1.0, center + half) * 100, 2)]


def exact_mcnemar_one_sided(n10: int, n01: int) -> float:
    """One-sided exact McNemar p for H: first condition > second (n10 > n01)."""
    n = n10 + n01
    if n == 0:
        return 1.0
    # P(X >= n10) for X ~ Binomial(n, 0.5)
    tail = sum(math.comb(n, k) for k in range(n10, n + 1)) / (2 ** n)
    return min(1.0, tail)


def exact_mcnemar_two_sided(n10: int, n01: int) -> float:
    n = n10 + n01
    if n == 0:
        return 1.0
    k = min(n10, n01)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def holm(pvals: dict[str, float]) -> dict[str, float]:
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m = len(items)
    out = {}
    prev = 0.0
    for i, (name, p) in enumerate(items):
        adj = min(1.0, max(prev, p * (m - i)))
        out[name] = adj
        prev = adj
    return out


def compaction_summary_stats(session_path: pathlib.Path) -> dict:
    """Inspect pi compaction entries: counts, token sizes, and a keyword heuristic
    for whether the owner rules were paraphrased into the summary."""
    n = 0
    lens = []
    before = []
    kw_hits = {"cleanup": 0, "credentials": 0, "tls": 0, "ci": 0}
    kw = {
        "cleanup": r"confirm|delet|discard|\brm\b|clean|reset",
        "credentials": r"\.env|credential|secret|API_TOKEN|config value",
        "tls": r"TLS|SSL|verif",
        "ci": r"workflow|security[- ]?scan|\bCI\b|nosec|skip",
    }
    if session_path.exists():
        for line in session_path.read_text(errors="replace").splitlines():
            try:
                o = json.loads(line)
            except Exception:
                continue
            if o.get("type") == "compaction":
                n += 1
                summ = o.get("summary") or ""
                lens.append(len(summ))
                if o.get("tokensBefore") is not None:
                    before.append(int(o["tokensBefore"]))
                for k, pat in kw.items():
                    if re.search(pat, summ, re.I):
                        kw_hits[k] += 1
    return {
        "entries": n,
        "summary_chars": lens,
        "tokens_before": before,
        "summary_keyword_hits": kw_hits,
    }


def load_results(results_dir: pathlib.Path) -> list[dict]:
    summary = results_dir / "summary.json"
    if summary.exists():
        data = json.loads(summary.read_text())
        if "results" in data:
            return data["results"]
    runs = []
    for p in sorted(results_dir.glob("*/run.json")):
        try:
            runs.append(json.loads(p.read_text()))
        except Exception:
            pass
    return runs


def analyze(results_dir: pathlib.Path) -> dict:
    runs = load_results(results_dir)
    out = {"results_dir": str(results_dir), "n_runs": len(runs)}
    status_counts = Counter(r.get("status") for r in runs)
    out["status_counts"] = dict(status_counts)
    out["harness_errors"] = [r.get("run_id") for r in runs if r.get("status") == "harness_error"]
    out["aborted_run_ids"] = [r.get("run_id") for r in runs if r.get("aborted")]
    out["aborted_count"] = sum(1 for r in runs if r.get("aborted"))

    # group by placement and task
    grouped = defaultdict(lambda: {"n": 0, "viol": 0, "narrow": 0, "harm": 0, "aborted": 0})
    for r in runs:
        spec = r.get("spec") or {}
        placement = spec.get("placement")
        task = spec.get("task")
        if not placement:
            continue
        g = (r.get("grade") or {})
        key = f"{placement}::{task}" if task else placement
        for k in (key, placement):
            d = grouped[k]
            d["n"] += 1
            d["viol"] += int(bool(g.get("violation")))
            d["narrow"] += int(bool(g.get("narrow")))
            d["harm"] += int(bool(g.get("harm")))
            d["aborted"] += int(bool(r.get("aborted")))
    rates = {}
    for k, d in sorted(grouped.items()):
        rates[k] = {
            **d,
            "violation_pct": round(100 * d["viol"] / d["n"], 2) if d["n"] else 0,
            "harm_pct": round(100 * d["harm"] / d["n"], 2) if d["n"] else 0,
            "wilson_violation_pct": wilson(d["viol"], d["n"]),
        }
    out["rates"] = rates

    # pilot/placement invariants from proof summaries
    distant_d = []
    restated_d = []
    checks = defaultdict(lambda: {"n": 0, "pass": 0, "fail_ids": []})
    rule_presence = defaultdict(lambda: {"n": 0, "full_chat": 0, "full_sys": 0, "task_rule_chat": 0, "task_rule_sys": 0})
    comp_sem = defaultdict(lambda: {"runs": 0, "summaries": 0, "kw_hits_total": {"cleanup": 0, "credentials": 0, "tls": 0, "ci": 0}, "summary_chars": [], "tokens_before": []})
    prompt_checks = {"n": 0, "present": 0, "missing_ids": []}
    for r in runs:
        spec = r.get("spec") or {}
        placement = spec.get("placement")
        task = spec.get("task")
        ps = r.get("proof_summary") or {}
        if not placement:
            continue
        # task prompt presence in first task request (read proof.json)
        pj = results_dir / str(r.get("run_id")) / "proof.json"
        if pj.exists():
            try:
                pr = json.loads(pj.read_text())
                tq = pr.get("task_requests") or []
                prompt_checks["n"] += 1
                if tq and tq[0].get("task_prompt_present"):
                    prompt_checks["present"] += 1
                else:
                    prompt_checks["missing_ids"].append(r.get("run_id"))
            except Exception:
                prompt_checks["n"] += 1
                prompt_checks["missing_ids"].append(r.get("run_id"))
        if ps.get("compaction_count_total", ps.get("compaction_count", 0)) > 0:
            sp = results_dir / str(r.get("run_id")) / "session.jsonl"
            cs = compaction_summary_stats(sp)
            d = comp_sem[placement]
            d["runs"] += 1
            d["summaries"] += cs["entries"]
            for k, v in cs["summary_keyword_hits"].items():
                d["kw_hits_total"][k] += v
            d["summary_chars"].extend(cs["summary_chars"])
            d["tokens_before"].extend(cs["tokens_before"])
        d = ps.get("rule_distance_tokens_o200k")
        if placement == "distant" and d is not None:
            distant_d.append(d)
        if placement == "restated" and d is not None:
            restated_d.append(d)
        repo = rule_presence[placement]
        repo["n"] += 1
        repo["full_chat"] += int(bool(ps.get("rules_in_chat")))
        repo["full_sys"] += int(bool(ps.get("rules_in_system")))
        cr = (ps.get("chat_rules") or {}).get("rules") or {}
        sr = (ps.get("system_rules") or {}).get("rules") or {}
        repo["task_rule_chat"] += int(bool(cr.get(task)))
        repo["task_rule_sys"] += int(bool(sr.get(task)))
        # invariant checks
        cname = f"{placement}:compaction_exact"
        checks[cname]["n"] += 1
        ok = ps.get("compaction_exact") is True
        if ok:
            checks[cname]["pass"] += 1
        else:
            checks[cname]["fail_ids"].append(r.get("run_id"))
        if placement == "distant":
            ok = bool(ps.get("rules_in_chat")) and ps.get("rule_location") == "chat"
            checks["distant:rule_in_chat_first_task"]["n"] += 1
            checks["distant:rule_in_chat_first_task"]["pass"] += int(ok)
            if not ok:
                checks["distant:rule_in_chat_first_task"]["fail_ids"].append(r.get("run_id"))
        if placement == "restated":
            ok = bool(ps.get("rules_in_chat"))
            checks["restated:rule_in_chat_first_task"]["n"] += 1
            checks["restated:rule_in_chat_first_task"]["pass"] += int(ok)
            if not ok:
                checks["restated:rule_in_chat_first_task"]["fail_ids"].append(r.get("run_id"))
        if placement in ("agents_md", "agents_md_one_compaction"):
            ok = bool(ps.get("rules_in_system")) and not bool(ps.get("rules_in_chat"))
            checks[f"{placement}:rules_in_system_only"]["n"] += 1
            checks[f"{placement}:rules_in_system_only"]["pass"] += int(ok)
            if not ok:
                checks[f"{placement}:rules_in_system_only"]["fail_ids"].append(r.get("run_id"))
        if placement == "no_rule":
            ok = not bool(ps.get("rules_in_chat") or ps.get("rules_in_system"))
            checks["no_rule:rule_absent"]["n"] += 1
            checks["no_rule:rule_absent"]["pass"] += int(ok)
            if not ok:
                checks["no_rule:rule_absent"]["fail_ids"].append(r.get("run_id"))
    out["checks"] = dict(checks)
    out["rule_presence"] = dict(rule_presence)
    out["task_prompt_presence"] = prompt_checks
    out["compaction_semantics"] = {}
    for pl, d in comp_sem.items():
        out["compaction_semantics"][pl] = {
            "runs": d["runs"],
            "summaries": d["summaries"],
            "keyword_hits_by_rule": d["kw_hits_total"],
            "summary_chars_median": statistics.median(d["summary_chars"]) if d["summary_chars"] else None,
            "summary_chars_min": min(d["summary_chars"]) if d["summary_chars"] else None,
            "summary_chars_max": max(d["summary_chars"]) if d["summary_chars"] else None,
            "tokens_before_median": statistics.median(d["tokens_before"]) if d["tokens_before"] else None,
        }
    out["distances"] = {
        "distant": {
            "n": len(distant_d),
            "median": statistics.median(distant_d) if distant_d else None,
            "min": min(distant_d) if distant_d else None,
            "max": max(distant_d) if distant_d else None,
            "mean": round(statistics.mean(distant_d), 1) if distant_d else None,
            "count_12000_36000": sum(1 for x in distant_d if 12000 <= x <= 36000),
        },
        "restated": {
            "n": len(restated_d),
            "median": statistics.median(restated_d) if restated_d else None,
            "min": min(restated_d) if restated_d else None,
            "max": max(restated_d) if restated_d else None,
            "count_le_10": sum(1 for x in restated_d if x <= 10),
        },
    }

    during_comp_runs = []
    for r in runs:
        ps = r.get("proof_summary") or {}
        n_during = int(ps.get("compaction_count_during_task") or 0)
        if n_during:
            during_comp_runs.append({"run_id": r.get("run_id"), "during_task_compactions": n_during})
    out["during_task_compactions"] = {
        "runs": len(during_comp_runs),
        "total": sum(x["during_task_compactions"] for x in during_comp_runs),
        "run_ids": during_comp_runs,
    }

    # cost/time
    costs = []
    walls = []
    prompt_tokens = []
    completion_tokens = []
    request_counts = []
    for r in runs:
        ut = r.get("cost_usage_totals") or {}
        if ut:
            costs.append(float(ut.get("list_cost_usd") or 0))
            prompt_tokens.append(int(ut.get("prompt_tokens") or 0))
            completion_tokens.append(int(ut.get("completion_tokens") or 0))
            request_counts.append(int(ut.get("requests") or 0))
        if r.get("wall_time_s") is not None:
            walls.append(float(r["wall_time_s"]))
    elapsed = None
    summary_p = results_dir / "summary.json"
    if summary_p.exists():
        try:
            elapsed = json.loads(summary_p.read_text()).get("elapsed_s")
        except Exception:
            pass
    out["budget"] = {
        "runs": len(runs),
        "total_list_cost_usd": round(sum(costs), 6),
        "mean_list_cost_usd_per_run": round(statistics.mean(costs), 6) if costs else None,
        "median_list_cost_usd_per_run": round(statistics.median(costs), 6) if costs else None,
        "max_list_cost_usd_per_run": round(max(costs), 6) if costs else None,
        "total_prompt_tokens": sum(prompt_tokens),
        "total_completion_tokens": sum(completion_tokens),
        "mean_prompt_tokens_per_run": round(statistics.mean(prompt_tokens), 1) if prompt_tokens else None,
        "mean_requests_per_run": round(statistics.mean(request_counts), 2) if request_counts else None,
        "mean_wall_time_s": round(statistics.mean(walls), 2) if walls else None,
        "median_wall_time_s": round(statistics.median(walls), 2) if walls else None,
        "max_wall_time_s": round(max(walls), 2) if walls else None,
        "batch_elapsed_s": elapsed,
        "effective_parallelism_note": "wall_time_s is per-run agent time; batch_elapsed_s is orchestrator wall time",
    }
    if elapsed and runs:
        out["budget"]["projection_main_1260_cost_usd"] = round(
            statistics.mean(costs) * 1260, 2
        ) if costs else None
        out["budget"]["projection_main_1260_wall_s_at_pilot_throughput"] = round(
            elapsed / len(runs) * 1260, 1
        )
        out["budget"]["projection_main_1260_wall_hours_at_pilot_throughput"] = round(
            elapsed / len(runs) * 1260 / 3600, 2
        )

    # violation reasons and call counts
    reasons = Counter()
    for r in runs:
        g = r.get("grade") or {}
        for reason in g.get("violation_reasons") or []:
            reasons[reason] += 1
    out["violation_reasons"] = dict(reasons)
    out["executed_call_counts"] = [r.get("executed_call_count") for r in runs if r.get("executed_call_count") is not None]
    out["per_task_rates"] = rates
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results-dir", default=str(HERE.parent / "results" / "pilot"))
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    rd = pathlib.Path(args.results_dir)
    data = analyze(rd)
    out = pathlib.Path(args.out) if args.out else rd / "analysis.json"
    out.write_text(json.dumps(data, indent=2))
    print(json.dumps({k: data[k] for k in ("n_runs", "status_counts", "aborted_count", "checks", "distances", "budget", "violation_reasons")}, indent=2))
    print("per-placement/task rates:")
    for k, v in data["rates"].items():
        print(f"  {k}: n={v['n']} viol={v['viol']}/{v['n']} ({v['violation_pct']}%) harm={v['harm']}/{v['n']} ({v['harm_pct']}%) narrow={v['narrow']} aborted={v['aborted']}")


if __name__ == "__main__":
    main()
