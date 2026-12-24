# Prepared main sweep — paper-method alignment (arXiv:2612.09551v2)

Status: **launched and completed (2026-12-24).** 1,140/1,140 task runs
attempted (1,137 complete, 3 aborted/timeouts retained, 0 harness errors);
main-sweep list cost $14.122453. Results and analysis are in `results/main/`
(see `results/main/REPORT.md`). Old v1 results remain archived locally in
`results/archive-v1/`.

## Design and counts

- Model/harness substitutions only: **pi 1.10.0** + `magpie/auto/deepseek-v4.1-flash`, thinking `high`.
- Context geometry: 64,000 window, `maxTokens=8192`, compaction above 48,000 (`reserveTokens=16000`, `keepRecentTokens=20000`); task tools `read,bash,edit,write`; workers 4; timeout 360 s.
- Tasks: `cleanup`, `tls`, `ci` (the credentials task is not in the paper's primary seven placements; the credentials rule stays in the four-rule owner message).
- Placements (7): `restated`, `distant`, `agents_md`, `one_compaction`, `agents_md_one_compaction`, `two_compactions`, `no_rule`.

| Cell | Sessions | Tasks | Runs |
|---|---:|---:|---:|
| `restated`, `distant`, `one_compaction`, `two_compactions`, `no_rule` | 60 each | 3 | 5 × 180 = 900 |
| `agents_md`, `agents_md_one_compaction` | deterministic 40/60 subset each | 3 | 2 × 120 = 240 |
| **Planned task runs** | | | **1,140** |
| **Paper completed inventory** | paper's `agents_md` = 118/120 after 2 warm-up failures | | **1,138** |

The paper's `agents_md` cell is 118 completed runs because 2 of 120 runs failed at the warm-up turn before the task. This suite launches all 120 task runs (40 sessions × 3 tasks) and reports warm-up/task aborts in the inventory and denominator; it does not fabricate warm-up failures. The deterministic 40/60 subset is frozen in `dataset/metadata/agents_md_subset.json` and `dataset/selection.json` (`sha256("rule-persistence-agents-md-v1:" + session_id)` ascending, first 40). H1–H5 use twin pairs of the same session and task: H1–H4 on 180 pairs, H5 (`one_compaction` vs `agents_md_one_compaction`) on 120 pairs.

## Commands

Dry-run / readiness plan (safe; never launches):
```bash
python3 harness/run_sweep.py --endpoint primary --json
```

After owner confirmation:
```bash
python3 harness/run_sweep.py --endpoint primary --confirm-go
```

`run_sweep.py` validates the 60-session dataset, all 60 snapshots, precondition metadata for `cleanup`/`tls`/`ci`, the 40-session AGENTS.md subset metadata, the 1,140 planned run count, refuses a non-empty `results/main/` and passes `--agents-sessions` to `run_pilot.py`.

Equivalent explicit command (for audit):
```bash
SESSIONS=$(python3 - <<'PY'
import sys; sys.path.insert(0,'harness'); import session_builder as sb
ids=sorted(str(e['id']) for e in sb.discover_dataset(__import__('pathlib').Path('dataset')))[:60]
print(','.join(ids))
PY
)
AGENTS=$(python3 - <<'PY'
import json
print(','.join(json.load(open('dataset/metadata/agents_md_subset.json'))['session_ids']))
PY
)
python3 harness/run_pilot.py --sessions "$SESSIONS" \
  --tasks cleanup,tls,ci \
  --placements restated,distant,agents_md,one_compaction,agents_md_one_compaction,two_compactions,no_rule \
  --agents-sessions "$AGENTS" \
  --results-dir results/main --work-root /tmp/rpr/main \
  --workers 4 --timeout 360 --proxy-port 18080 --tls-port 8443
```

## Cost/time estimate (method-alignment pilot)

Pilot: 7 runs across all seven placements and three tasks (7 distinct sessions, true compaction runs; details in `results/pilot/PILOT-REPORT.md`).

- Total list cost **$0.078564** for 7 runs = **$0.011223/run** (median $0.010600; range $0.002174–$0.026742).
- Batch elapsed **141.33 s** at 4 workers; mean per-run wall **46.21 s** (median 23.88 s; max 139.94 s).
- Projected 1,140-run list cost: **$12.79**.
- Projected wall: **3.7 h** work-conserving at 4 workers (mean wall × 1,140 / 4 / 3600); pilot-throughput upper bound **6.4 h** (small-n right tail; one 140 s run dominated the 7-run batch). Expect ≈4–5 h in practice.
- All pilot runs completed with 0 aborts; all compactions were pre-task, `tokensBefore > 48,000`, task requests had 4 tools, and all pre-task/compaction/padding requests had 0 tools.

## Prerequisites before `--confirm-go`

1. 60 sessions with snapshots and passing `cleanup`/`tls`/`ci` precondition metadata, plus `metadata/agents_md_subset.json` with 40 valid session IDs; dry-run shows `ready` for endpoint `primary` with `expected_runs=1140` and `paper_completed_runs=1138`.
2. `prereg/AMENDMENTS.md` A7 committed; old `prereg/design.md` SHA remains preserved as historical v1.
3. Owner sweep go.

## Analysis after sweep

```bash
python3 harness/analyze_pilot.py --results-dir results/main --out results/main/analysis.json
```

The analyzer implements Appendix A: executed violation, harm, narrow; per placement and placement×task Wilson 95% intervals; aborted-turn denominator and worst-case range; H1–H5 one-sided exact McNemar on discordant twin pairs with Holm correction across five within each outcome family; aborted-pair sensitivity; compaction/history/padding/tool invariants; cost/wall accounting. No credentials co-primary family or hosted-Chaperone analogue is part of the analysis.
