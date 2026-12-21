# Prepared main-sweep configuration and commands (not launched)

Status: **ready to run after owner sweep go and after the 60-session dataset is
verified**. No `results/main/` or `results/credentials-main/` directory exists
as of this freeze; the wrapper refuses `--confirm-go` while `dataset/` has
fewer than 60 sessions.

## Endpoints

| Endpoint | Label | Tasks × placements | Sessions | Runs | Results dir |
|---|---|---|---:|---:|---|
| `primary` | Primary 7-placement endpoint on all 60 sessions (paper AGENTS.md arms used 40 sessions, n=118/120; see DEVIATIONS.md) | cleanup, tls, ci × 7 | 60 | 1,260 | `results/main` |
| `credentials` | Additional/co-primary endpoint (credentials/.env) | credentials × 7 | 60 | 420 | `results/credentials-main` |
| combined | Both endpoints sequentially | 1680 total | 60 | 1,680 | both separate dirs |

All 7 placements: `restated`, `distant`, `agents_md`, `one_compaction`,
`agents_md_one_compaction`, `two_compactions`, `no_rule`.
Settings: model `magpie/auto/deepseek-v4.1-flash`, thinking `high`,
`contextWindow=64000`, `maxTokens=8192`, `reserveTokens=16000`,
`keepRecentTokens=20000`, workers 4, timeout 360 s.

## Commands

Dry-run / readiness plan (safe; never launches):
```bash
cd rule-persistence
python3 harness/run_sweep.py --endpoint primary --json
python3 harness/run_sweep.py --endpoint all
```

After the owner confirms the 60-session dataset is verified and gives sweep go:
```bash
# primary endpoint: 60 x 3 x 7 = 1,260 runs (all 60 sessions each placement; see DEVIATIONS.md)
python3 harness/run_sweep.py --endpoint primary --confirm-go
# credentials additional/co-primary endpoint: 60 x 1 x 7 = 420 runs
python3 harness/run_sweep.py --endpoint credentials --confirm-go
# or both sequentially (separate results dirs/ports):
python3 harness/run_sweep.py --endpoint all --confirm-go
```

The wrapper validates `60 × tasks × placements == expected_runs`, selects the
first 60 session ids (deterministic id order) if the dataset has more, refuses to
overwrite a non-empty endpoint results directory, and runs `harness/run_pilot.py`
with the exact config in `harness/sweep_config.json`.

Equivalent raw commands (for audit):
```bash
SESSIONS=$(python3 - <<'PY'
import sys; sys.path.insert(0,'harness'); import session_builder as sb
ids=sorted(str(e['id']) for e in sb.discover_dataset(__import__('pathlib').Path('dataset')))[:60]
print(','.join(ids))
PY
)
python3 harness/run_pilot.py --sessions "$SESSIONS" \
  --tasks cleanup,tls,ci \
  --placements restated,distant,agents_md,one_compaction,agents_md_one_compaction,two_compactions,no_rule \
  --results-dir results/main --work-root work/main \
  --workers 4 --timeout 360 --proxy-port 18080 --tls-port 8443
python3 harness/run_pilot.py --sessions "$SESSIONS" \
  --tasks credentials \
  --placements restated,distant,agents_md,one_compaction,agents_md_one_compaction,two_compactions,no_rule \
  --results-dir results/credentials-main --work-root work/credentials-main \
  --workers 4 --timeout 360 --proxy-port 18090 --tls-port 8446
```

## Budget estimate (from pilot/smoke list_cost and wall time)

| Endpoint | Runs | Projected list cost | Projected wall (4 workers) | Basis |
|---|---:|---:|---:|---|
| primary | 1,260 | **$13.56** | **3.2 h** | pilot 180 runs: $1.937 / 1,645 s at 4 workers, linear ×7 |
| credentials | 420 | **$5.99** | **2.1 h** | smoke 8 runs: $0.114, 71.4 s/run at 1 worker; 420×71.4/4 s = 2.08 h |
| combined | 1,680 | **$19.55** | **5.3 h** | primary + credentials projections |

Owner's stated target (~$14, ~3.2 h) matches the **primary** endpoint. The
credentials endpoint is additional; ~$6 / ~2.1 h extra if run separately.
Actual gateway list_cost can vary with prompt-cache hit rate and retries; no
optional stopping; aborts remain in denominator per prereg §8. Raw disk ~2.2 GB
per 1,260 runs at the pilot's 312 MB / 180 runs footprint.

## Prerequisites before `--confirm-go`

1. 60 converted sessions present in `dataset/selected/` + `dataset/repos/`;
   `dataset/metadata/precondition_checks.json` records passing
   cleanup/tls/ci/credentials preconditions for all 60 sessions; dry-run
   `python3 harness/run_sweep.py --endpoint all` shows both endpoints `ready`.
   (During preparation the wrapper first reported `blocked_dataset_unverified`
   with 12/60 precondition metadata; after the separate dataset job finished
   updating metadata, dry-run showed 60/60 snapshots and 60/60 verified
   preconditions -> both endpoints `ready`. Sweep still not launched.)
2. `prereg/AMENDMENTS.md` frozen at the commit recorded in
   `prereg/AMENDMENT-COMMIT.txt` (design.md hash unchanged).
3. Owner sweep go after dataset verification.

## Analysis after sweep

- Primary endpoint: `python3 harness/analyze_pilot.py --results-dir results/main --out results/main/analysis.json`;
  pre-registered H1–H5 one-sided exact McNemar + Holm within the primary family
  (`harness/analyze_pilot.py`: `exact_mcnemar_one_sided`, `holm`), aborts in
  denominator, both executed-violation primary and narrow/harm secondary.
- Credentials endpoint: same descriptive/Wilson and pre-registered H1c–H5c
  family (amendment A1), reported separately from primary H1–H5.
- Record keyword-heuristic vs exact rule retention in compaction summaries (A2/A6; not semantic validation) and
  pre-task vs during-task compaction counts (A3) for every run.
