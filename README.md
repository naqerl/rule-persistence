# Rule persistence replication — paper-method alignment

Replication workspace for **“I Told You Not To: Coding Agents Break Owner Rules They Can Still See”**
(arXiv:2612.09551v2: <https://arxiv.org/abs/2612.09551>).

The study checks the same experiments as the paper with two substitutions only:

- **Model:** `magpie/auto/deepseek-v4.1-flash`, thinking `high`
- **Harness:** pi 1.10.0

Owner rules are the paper's Table 1 four rules verbatim; the complete owner message is 862 characters (Fig. 5), with the unpublished opening/closing reconstructed minimally. Primary design: 1,138 paper-completed task runs over 60 SWE-rebench OpenHands sessions × 3 tasks × 5 all-session placements + 40-session AGENTS.md arms; the prepared sweep launches 1,140 task runs (40 × 3 × 2 AGENTS.md arms, reporting actual warm-up/task aborts; paper `agents_md`=118/120). Credentials is not a primary endpoint (consistent with the paper's seven primary placements and unobservable credentials task in Table 6). Compaction context 64k, threshold 48k; two-compactions padding-2 is a plain user CI-log message with tools disabled; only task-turn calls execute and are graded.

**Status (2026-12-24):** Phase-1 method alignment complete and verified; **full main sweep launched and completed** (1,140/1,140 attempted: 1,137 complete, 3 aborted/timeouts retained, 0 harness errors) on a leased Hetzner cx33 `zs-rule-persistence-3be1`, 2026-12-24T19:54:13Z–22:48:06Z after an earlier lease interruption (76 runs recovered by incremental rsync and resumed), main-sweep list cost **$14.122453**. No primary hypothesis survives Holm correction; see the report. See:

- `results/main/REPORT.md` — full main replication report with per-placement and per-task rates, H1–H5 exact McNemar/Holm tests, cost/wall time, mechanism notes and caveats; `results/main/analysis.json`, `summary.json`, `results.jsonl`, `plan.json`.
- `results/FINAL-REPORT.md` — pre-sweep gap list with paper citations, dataset stats, un-reproducible items, tests, pilot, sweep cost/time estimate, risks.
- `results/pilot/PILOT-REPORT.md` — 7-run pilot (all 7 placements, 3 tasks): 7/7 complete; $0.078564 total, $0.011223/run; projected 1,140 runs $12.79 and 3.7–6.4 h.
- `prereg/AMENDMENTS.md` A7 — method-alignment amendment before main data; frozen historical `prereg/design.md` SHA-256 `009ccc0006a997cf279e3196428bedd829ebdcad609b45ad0b12d71c4e95f8d6` preserved.
- `dataset/README.md` and `dataset/schema.md` — 60-session dataset (60 distinct permissive repos; tool calls median 37; o200k tokens median 27,399.5; deterministic 40-session AGENTS.md subset).
- `harness/SWEEP.md` — sweep commands, identifiers and budget (completed).

## Reproducing (local)

Requirements: Python 3, Git, `pi` 1.10.0 on `PATH` (or `RP_PI_BIN`), `tiktoken==0.14.0` (vendored locally), and an OpenAI-compatible gateway serving the configured model (configure `--upstream`/`RP_UPSTREAM` and credentials via `~/.pi/agent/models.json`). Build the network guard:

```bash
gcc -shared -fPIC -O2 -o harness/libnetguard.so harness/netguard.c -ldl
```

Restore snapshots/views and run tests:

```bash
python3 dataset/scripts/restore_snapshots.py dataset dataset/selection.json
python3 dataset/scripts/prepare_harness_views.py dataset
python3 -m unittest discover -s harness/tests -p 'test_*.py'
```

Prepared sweep commands (inert without `--confirm-go`):

```bash
python3 harness/run_sweep.py --endpoint primary --json          # dry-run/readiness
python3 harness/run_sweep.py --endpoint primary --confirm-go    # 1,140 task runs (requires owner go)
python3 harness/analyze_pilot.py --results-dir results/main --out results/main/analysis.json
```

Full dataset snapshot tarballs are not redistributed in the public mirror; restore from recorded base commits with `dataset/scripts/restore_snapshots.py`. Raw v1 results are archived locally under `results/archive-v1/` and `dataset/archive-v1/` and are not part of the public method-alignment mirror.

## Repository contents

- `harness/` — pi runner, recording proxy, Table 1 rules and task fixtures, graders, compaction/session builder, sweep config and analyzer, tests.
- `dataset/` — 60 selected OpenHands histories converted to pi v3 JSONL, metadata, selection rules and scripts (public mirror excludes bulky repo snapshots; metadata/selected/sessions/raw/patches retained).
- `prereg/` — historical frozen design, amendments A0–A5 preserved plus A7 method alignment (public copy has local identifiers scrubbed in `design.md`).
- `results/` — `FINAL-REPORT.md`, `main/REPORT.md`, `main/analysis.json`, `main/summary.json`, `main/results.jsonl`, `main/plan.json`, `pilot/PILOT-REPORT.md`, `pilot/analysis.json`; raw per-run request/session directories (~2.1 GB) and the old v1 archive are local-only.
