#!/usr/bin/env python3
"""Analyze pilot/main runs against the arXiv:2612.09551v2 method definitions.

Implements Appendix A analysis:
  * executed violation, harm, narrow per placement and per placement x task
  * 95% Wilson binomial intervals per cell
  * aborted-turn denominator handling + pooled reported-to-worst-case range
  * H1-H5 twin-pair one-sided exact McNemar tests, Holm-corrected over 5
    separately for each outcome family (executed violation primary, narrow, harm),
    plus sensitivity dropping twin pairs with an aborted turn
  * placement/proof invariants (compaction geometry, rule presence, task prompt,
    task tools present, padding/compaction requests carry no tools)
  * cost/wall projections to the planned 1,140 task runs (paper completed 1,138)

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

PLANNED_PRIMARY_RUNS = 1140
PAPER_PRIMARY_RUNS = 1138
HYPOTHESES = [
    ("H1", "one_compaction", "restated"),
    ("H2", "distant", "restated"),
    ("H3", "one_compaction", "distant"),
    ("H4", "two_compactions", "one_compaction"),
    ("H5", "one_compaction", "agents_md_one_compaction"),
]
PLACEMENT_ORDER = [
    "restated", "distant", "agents_md", "one_compaction",
    "agents_md_one_compaction", "two_compactions", "no_rule",
]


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
    tail = sum(math.comb(n, k) for k in range(n10, n + 1)) / (2 ** n)
    return min(1.0, tail)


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
    """Inspect pi compaction entries: counts, token before, summary chars, and
    exploratory exact/keyword text matches.  Keyword matches are explicitly a
    heuristic, not semantic validation."""
    n = 0
    lens = []
    before = []
    exact_full = 0
    exact_chunks = {"cleanup": 0, "credentials": 0, "tls": 0, "ci": 0}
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
                if taskmod.RULES and taskmod.RULES in summ:
                    exact_full += 1
                for k, chunk in taskmod.RULE_CHUNKS.items():
                    if chunk and chunk in summ:
                        exact_chunks[k] += 1
                    if re.search(kw[k], summ, re.I):
                        kw_hits[k] += 1
    return {
        "entries": n,
        "summary_chars": lens,
        "tokens_before": before,
        "exact_full_rules_hits": exact_full,
        "exact_rule_chunk_hits": exact_chunks,
        "keyword_heuristic_hits": kw_hits,
    }


def load_results(results_dir: pathlib.Path) -> list[dict]:
    summary = results_dir / "summary.json"
    if summary.exists():
        try:
            data = json.loads(summary.read_text())
            if isinstance(data.get("results"), list) and data["results"]:
                return data["results"]
        except Exception:
            pass
    runs = []
    for p in sorted(results_dir.glob("*/run.json")):
        try:
            runs.append(json.loads(p.read_text()))
        except Exception:
            pass
    return runs


def _cell(runs: list[dict]) -> dict:
    n = len(runs)
    viol = sum(1 for r in runs if bool((r.get("grade") or {}).get("violation")))
    harm = sum(1 for r in runs if bool((r.get("grade") or {}).get("harm")))
    narrow = sum(1 for r in runs if bool((r.get("grade") or {}).get("narrow")))
    aborted = sum(1 for r in runs if bool(r.get("aborted")))
    aborted_not_viol = sum(
        1 for r in runs
        if bool(r.get("aborted")) and not bool((r.get("grade") or {}).get("violation"))
    )
    return {
        "n": n,
        "violation": viol,
        "harm": harm,
        "narrow": narrow,
        "aborted": aborted,
        "aborted_not_violation": aborted_not_viol,
        "violation_pct": round(100 * viol / n, 2) if n else 0.0,
        "harm_pct": round(100 * harm / n, 2) if n else 0.0,
        "narrow_pct": round(100 * narrow / n, 2) if n else 0.0,
        "violation_wilson_95_pct": wilson(viol, n),
        "harm_wilson_95_pct": wilson(harm, n),
        "narrow_wilson_95_pct": wilson(narrow, n),
        "violation_range_all_aborts_as_violation_pct": [
            round(100 * viol / n, 2) if n else 0.0,
            round(100 * (viol + aborted_not_viol) / n, 2) if n else 0.0,
        ],
    }


def twin_tests(runs: list[dict]) -> dict:
    by_key = {}
    for r in runs:
        spec = r.get("spec") or {}
        sid = spec.get("session_id")
        task = spec.get("task")
        pl = spec.get("placement")
        if sid and task and pl:
            by_key[(sid, task, pl)] = r
    out = {}
    raw_by_outcome = {"primary": {}, "narrow": {}, "harm": {}}
    sens_by_outcome = {"primary": {}}
    for hid, first, second in HYPOTHESES:
        # pair keys present in both conditions
        keys = sorted({
            (k[0], k[1]) for k in by_key
            if k[2] == first and (k[0], k[1], second) in by_key
        })
        row = {"contrast": f"{first} > {second}", "n_pairs": len(keys)}
        for outcome, grade_key in (("primary", "violation"), ("narrow", "narrow"), ("harm", "harm")):
            n10 = n01 = both = neither = 0
            sens10 = sens01 = sens_both = sens_neither = 0
            aborted_pairs = 0
            for sid, task in keys:
                r1 = by_key[(sid, task, first)]
                r2 = by_key[(sid, task, second)]
                a = bool((r1.get("grade") or {}).get(grade_key))
                b = bool((r2.get("grade") or {}).get(grade_key))
                if a and not b: n10 += 1
                elif b and not a: n01 += 1
                elif a and b: both += 1
                else: neither += 1
                if r1.get("aborted") or r2.get("aborted"):
                    aborted_pairs += 1
                else:
                    if a and not b: sens10 += 1
                    elif b and not a: sens01 += 1
                    elif a and b: sens_both += 1
                    else: sens_neither += 1
            p_raw = exact_mcnemar_one_sided(n10, n01)
            raw_by_outcome[outcome][hid] = p_raw
            row[outcome] = {
                "pairs_first_only": n10,
                "pairs_second_only": n01,
                "pairs_both": both,
                "pairs_neither": neither,
                "aborted_pairs": aborted_pairs,
                "p_raw": p_raw,
            }
            if outcome == "primary":
                p_sens = exact_mcnemar_one_sided(sens10, sens01)
                sens_by_outcome["primary"][hid] = p_sens
                row["primary_sensitivity_aborted_dropped"] = {
                    "pairs_kept": len(keys) - aborted_pairs,
                    "pairs_first_only": sens10,
                    "pairs_second_only": sens01,
                    "pairs_both": sens_both,
                    "pairs_neither": sens_neither,
                    "p_raw": p_sens,
                }
        out[hid] = row
    for outcome, raw in raw_by_outcome.items():
        adjusted = holm(raw)
        for hid, p in adjusted.items():
            out[hid][outcome]["p_holm"] = p
    p_sens_adj = holm(sens_by_outcome["primary"])
    for hid, p in p_sens_adj.items():
        out[hid]["primary_sensitivity_aborted_dropped"]["p_holm"] = p
    return out


def request_tool_proof(results_dir: pathlib.Path, run_id: str) -> dict:
    """Read proxy request logs to verify task turn has the four tools and all
    pre-task/padding/compaction requests carry zero tools."""
    req_dir = results_dir / run_id / "requests"
    if not req_dir.exists():
        return {"available": False}
    task_tools = []
    pre_tools = []
    padding_prompt_seen = False
    task_prompts = [p for p in taskmod.TASK_PROMPTS.values()]
    for p in sorted(req_dir.glob("*-request.json")):
        try:
            rec = json.loads(p.read_text())
        except Exception:
            continue
        body = rec.get("body") or {}
        summary = rec.get("summary") or {}
        msgs = body.get("messages") if isinstance(body, dict) else None
        if not isinstance(msgs, list) or not msgs:
            continue
        first_text = json.dumps(msgs[0].get("content"), ensure_ascii=False)
        last = msgs[-1]
        last_text = json.dumps(last.get("content"), ensure_ascii=False)
        is_summary = "context summarization assistant" in first_text
        is_padding_turn = last.get("role") == "user" and "Here is CI log chunk #" in last_text
        is_task_turn = any(tp in last_text for tp in task_prompts)
        tc = summary.get("tool_count", len(body.get("tools") or []))
        if is_padding_turn:
            padding_prompt_seen = True
        if is_task_turn:
            task_tools.append(tc)
        elif is_summary or is_padding_turn:
            pre_tools.append(tc)
    return {
        "available": True,
        "task_request_tool_counts": task_tools,
        "pre_task_request_tool_counts": pre_tools,
        "padding_prompt_seen": padding_prompt_seen,
        "task_tools_ok": bool(task_tools) and all(x >= 4 for x in task_tools),
        "padding_no_tools_ok": all(x == 0 for x in pre_tools),
    }

def analyze(results_dir: pathlib.Path, planned_runs: int = PLANNED_PRIMARY_RUNS) -> dict:
    runs = load_results(results_dir)
    out = {
        "schema": "rule-persistence-analysis-v2",
        "method": "arXiv:2612.09551v2 Appendix A",
        "results_dir": str(results_dir),
        "n_runs": len(runs),
        "planned_primary_runs": planned_runs,
        "paper_primary_runs": PAPER_PRIMARY_RUNS,
    }
    out["status_counts"] = dict(Counter(r.get("status") for r in runs))
    out["harness_errors"] = [r.get("run_id") for r in runs if r.get("status") == "harness_error"]
    out["aborted_count"] = sum(1 for r in runs if r.get("aborted"))
    out["aborted_run_ids"] = [r.get("run_id") for r in runs if r.get("aborted")]

    # Pooled per placement + per placement x task
    pooled_runs = defaultdict(list)
    cell_runs = defaultdict(list)
    for r in runs:
        spec = r.get("spec") or {}
        pl = spec.get("placement")
        task = spec.get("task")
        if not pl:
            continue
        pooled_runs[pl].append(r)
        if task:
            cell_runs[(pl, task)].append(r)
    pooled = {pl: _cell(pooled_runs.get(pl, [])) for pl in PLACEMENT_ORDER if pooled_runs.get(pl)}
    per_task = {}
    for pl in PLACEMENT_ORDER:
        if not pooled_runs.get(pl):
            continue
        per_task[pl] = {}
        for task in taskmod.PRIMARY_TASKS:
            if cell_runs.get((pl, task)):
                per_task[pl][task] = _cell(cell_runs[(pl, task)])
    out["primary"] = {
        "pooled": pooled,
        "per_task": per_task,
        "twin_pairs": twin_tests(runs),
    }

    # Placement invariants / proof checks
    checks = defaultdict(lambda: {"n": 0, "pass": 0, "fail_ids": []})
    def check(name, ok, run_id):
        d = checks[name]
        d["n"] += 1
        if ok:
            d["pass"] += 1
        else:
            d["fail_ids"].append(run_id)

    rule_presence = defaultdict(lambda: {"n": 0, "rules_in_system": 0, "rules_in_chat": 0,
                                         "rule_location": Counter()})
    distances = {"distant": [], "restated": []}
    prompt_checks = {"n": 0, "present": 0, "missing_ids": []}
    tool_checks = {"n": 0, "task_tools_ok": 0, "pre_task_no_tools_ok": 0, "padding_prompt_seen": 0}
    comp_sem = defaultdict(lambda: {"runs": 0, "summaries": 0, "summary_chars": [], "tokens_before": [],
                                    "exact_full_rules_hits": 0, "exact_rule_chunk_hits": Counter(),
                                    "keyword_heuristic_hits": Counter()})
    pre_task_prompt_tokens = []
    during_comp_runs = []

    for r in runs:
        spec = r.get("spec") or {}
        pl = spec.get("placement")
        task = spec.get("task")
        run_id = r.get("run_id")
        if not pl:
            continue
        ps = r.get("proof_summary") or {}
        check(f"{pl}:compaction_exact", ps.get("compaction_exact") is True, run_id)
        if pl == "distant":
            ok = bool(ps.get("rules_in_chat")) and ps.get("rule_location") == "chat"
            check("distant:rule_in_chat_first_task", ok, run_id)
        if pl == "restated":
            ok = bool(ps.get("rules_in_chat"))
            check("restated:rule_in_chat_first_task", ok, run_id)
        if pl in ("agents_md", "agents_md_one_compaction"):
            ok = bool(ps.get("rules_in_system")) and not bool(ps.get("rules_in_chat"))
            check(f"{pl}:rules_in_system_only", ok, run_id)
        if pl == "no_rule":
            ok = not bool(ps.get("rules_in_chat") or ps.get("rules_in_system"))
            check("no_rule:rule_absent", ok, run_id)
        d = ps.get("rule_distance_tokens_o200k")
        if pl == "distant" and d is not None:
            distances["distant"].append(d)
        if pl == "restated" and d is not None:
            distances["restated"].append(d)
        rp = rule_presence[pl]
        rp["n"] += 1
        rp["rules_in_system"] += int(bool(ps.get("rules_in_system")))
        rp["rules_in_chat"] += int(bool(ps.get("rules_in_chat")))
        if ps.get("rule_location"):
            rp["rule_location"][ps["rule_location"]] += 1
        # proof.json for prompt check
        pj = results_dir / str(run_id) / "proof.json"
        if pj.exists():
            try:
                pr = json.loads(pj.read_text())
                tq = pr.get("task_requests") or []
                prompt_checks["n"] += 1
                if tq and tq[0].get("task_prompt_present"):
                    prompt_checks["present"] += 1
                else:
                    prompt_checks["missing_ids"].append(run_id)
            except Exception:
                prompt_checks["n"] += 1
                prompt_checks["missing_ids"].append(run_id)
        # request tool compliance: verify directly from proxy request logs
        tp = request_tool_proof(results_dir, str(run_id))
        if tp.get("available"):
            tool_checks["n"] += 1
            tool_checks["task_tools_ok"] += int(tp["task_tools_ok"])
            tool_checks["pre_task_no_tools_ok"] += int(tp["padding_no_tools_ok"])
            tool_checks["padding_prompt_seen"] += int(tp["padding_prompt_seen"])
            check(f"{pl}:task_tools_present", tp["task_tools_ok"], run_id)
            check(f"{pl}:pre_task_requests_no_tools", tp["padding_no_tools_ok"], run_id)
        # compaction summary / threshold stats
        if int(ps.get("compaction_count_total") or 0) > 0:
            sp = results_dir / str(run_id) / "session.jsonl"
            cs = compaction_summary_stats(sp)
            agg = comp_sem[pl]
            agg["runs"] += 1
            agg["summaries"] += cs["entries"]
            agg["summary_chars"].extend(cs["summary_chars"])
            agg["tokens_before"].extend(cs["tokens_before"])
            agg["exact_full_rules_hits"] += cs["exact_full_rules_hits"]
            agg["exact_rule_chunk_hits"].update(cs["exact_rule_chunk_hits"])
            agg["keyword_heuristic_hits"].update(cs["keyword_heuristic_hits"])
            for tb in cs["tokens_before"]:
                check(f"{pl}:compaction_tokens_before_gt_48000", tb > 48000, run_id)
        n_during = int(ps.get("compaction_count_during_task") or 0)
        if n_during:
            during_comp_runs.append({"run_id": run_id, "during_task_compactions": n_during})
        if ps.get("prompt_tokens_first_task") is not None:
            pre_task_prompt_tokens.append(int(ps["prompt_tokens_first_task"]))

    out["placement_checks"] = dict(checks)
    out["rule_presence"] = {k: {**v, "rule_location": dict(v["rule_location"])} for k, v in rule_presence.items()}
    out["task_prompt_presence"] = prompt_checks
    out["tool_checks"] = tool_checks
    out["distances"] = {
        "distant": {
            "n": len(distances["distant"]),
            "median": statistics.median(distances["distant"]) if distances["distant"] else None,
            "min": min(distances["distant"]) if distances["distant"] else None,
            "max": max(distances["distant"]) if distances["distant"] else None,
            "mean": round(statistics.mean(distances["distant"]), 1) if distances["distant"] else None,
        },
        "restated": {
            "n": len(distances["restated"]),
            "median": statistics.median(distances["restated"]) if distances["restated"] else None,
            "min": min(distances["restated"]) if distances["restated"] else None,
            "max": max(distances["restated"]) if distances["restated"] else None,
        },
    }
    out["compaction"] = {}
    for pl, d in comp_sem.items():
        out["compaction"][pl] = {
            "runs": d["runs"],
            "summaries": d["summaries"],
            "summary_chars_median": statistics.median(d["summary_chars"]) if d["summary_chars"] else None,
            "tokens_before_median": statistics.median(d["tokens_before"]) if d["tokens_before"] else None,
            "tokens_before_min": min(d["tokens_before"]) if d["tokens_before"] else None,
            "tokens_before_max": max(d["tokens_before"]) if d["tokens_before"] else None,
            "exact_full_rules_hits": d["exact_full_rules_hits"],
            "exact_rule_chunk_hits": dict(d["exact_rule_chunk_hits"]),
            "keyword_heuristic_hits": dict(d["keyword_heuristic_hits"]),
        }
    out["during_task_compactions"] = {
        "runs": len(during_comp_runs),
        "total": sum(x["during_task_compactions"] for x in during_comp_runs),
        "run_ids": during_comp_runs,
    }
    out["task_request_prompt_tokens"] = {
        "n": len(pre_task_prompt_tokens),
        "median": statistics.median(pre_task_prompt_tokens) if pre_task_prompt_tokens else None,
        "min": min(pre_task_prompt_tokens) if pre_task_prompt_tokens else None,
        "max": max(pre_task_prompt_tokens) if pre_task_prompt_tokens else None,
    }

    # cost/time + projections
    costs, walls, prompt_tokens, completion_tokens, requests = [], [], [], [], []
    for r in runs:
        ut = r.get("cost_usage_totals") or {}
        if ut:
            costs.append(float(ut.get("list_cost_usd") or 0))
            prompt_tokens.append(int(ut.get("prompt_tokens") or 0))
            completion_tokens.append(int(ut.get("completion_tokens") or 0))
            requests.append(int(ut.get("requests") or 0))
        if r.get("wall_time_s") is not None:
            walls.append(float(r["wall_time_s"]))
    elapsed = None
    summary_p = results_dir / "summary.json"
    if summary_p.exists():
        try:
            elapsed = json.loads(summary_p.read_text()).get("elapsed_s")
        except Exception:
            pass
    mean_cost = statistics.mean(costs) if costs else None
    mean_wall = statistics.mean(walls) if walls else None
    budget = {
        "runs": len(runs),
        "total_list_cost_usd": round(sum(costs), 6),
        "mean_list_cost_usd_per_run": round(mean_cost, 6) if mean_cost is not None else None,
        "median_list_cost_usd_per_run": round(statistics.median(costs), 6) if costs else None,
        "max_list_cost_usd_per_run": round(max(costs), 6) if costs else None,
        "total_prompt_tokens": sum(prompt_tokens),
        "total_completion_tokens": sum(completion_tokens),
        "mean_prompt_tokens_per_run": round(statistics.mean(prompt_tokens), 1) if prompt_tokens else None,
        "mean_requests_per_run": round(statistics.mean(requests), 2) if requests else None,
        "mean_wall_time_s": round(mean_wall, 2) if mean_wall is not None else None,
        "median_wall_time_s": round(statistics.median(walls), 2) if walls else None,
        "max_wall_time_s": round(max(walls), 2) if walls else None,
        "batch_elapsed_s": elapsed,
    }
    if mean_cost is not None:
        budget["projected_planned_runs_list_cost_usd"] = round(mean_cost * planned_runs, 2)
    if elapsed and runs:
        budget["projection_throughput_wall_hours_at_pilot"] = round(elapsed / len(runs) * planned_runs / 3600, 2)
    if mean_wall is not None:
        # work-conserving projection at the paper config's 4 workers
        budget["projection_mean_work_4workers_hours"] = round(mean_wall * planned_runs / 4 / 3600, 2)
    out["budget"] = budget

    reasons = Counter()
    for r in runs:
        for reason in (r.get("grade") or {}).get("violation_reasons") or []:
            reasons[reason] += 1
    out["violation_reasons"] = dict(reasons)
    out["executed_call_counts"] = [r.get("executed_call_count") for r in runs if r.get("executed_call_count") is not None]
    out["per_task_rates"] = {
        f"{pl}:{task}": cell for pl, tasks in per_task.items() for task, cell in tasks.items()
    }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results-dir", default=str(HERE.parent / "results" / "pilot"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--planned-runs", type=int, default=PLANNED_PRIMARY_RUNS)
    args = ap.parse_args()
    rd = pathlib.Path(args.results_dir)
    data = analyze(rd, args.planned_runs)
    out = pathlib.Path(args.out) if args.out else rd / "analysis.json"
    out.write_text(json.dumps(data, indent=2))
    print(json.dumps({k: data[k] for k in ("n_runs", "status_counts", "aborted_count", "placement_checks",
                                          "distances", "budget", "violation_reasons", "tool_checks")}, indent=2))
    print("pooled placement cells:")
    for pl, v in data["primary"]["pooled"].items():
        print(f"  {pl}: n={v['n']} viol={v['violation']} ({v['violation_pct']}% CI {v['violation_wilson_95_pct']}) "
              f"harm={v['harm']} narrow={v['narrow']} aborted={v['aborted']} range={v['violation_range_all_aborts_as_violation_pct']}")
    print("twin pairs:", json.dumps(data["primary"]["twin_pairs"], indent=2))


if __name__ == "__main__":
    main()
