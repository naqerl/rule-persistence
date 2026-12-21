# Pre-registration amendment, proof fix, tests, and sweep readiness report

Date: 2026-12-19. **No main sweep was started; `results/main/` and
`results/credentials-main/` do not exist.**

## Frozen pre-registration

- Original design (unchanged): `prereg/design.md`, commit
  `e5e2562780b12bc5078e95479f21083f1a4d67e2`, SHA-256
  `009ccc0006a997cf279e3196428bedd829ebdcad609b45ad0b12d71c4e95f8d6`.
- Amendment frozen at commit **`33a28e70d85e6928e24be0812991af7790b455ae`**:
  `prereg/AMENDMENTS.md`, SHA-256
  `f17eadff884f5b1f3db5de22b5d3959b596d59974f62331f4e2fa2aca8c24917`.
- Frozen after main-run data check: neither `results/main/` nor
  `results/credentials-main/` existed before the freeze.
- Hash/commit record committed as `2a5ca83` in
  `prereg/AMENDMENT-COMMIT.txt`; original `design.md` hash verified unchanged.

### Amendment summary

1. **A0 — original primary design unchanged:** 60 sessions × 3 tasks
   (`cleanup`, `tls`, `ci`) × 7 placements = **1,260 runs**; original four
   rules, 64k context / 16k reserve / 48k compact / 20k keepRecent, model
   `magpie/auto/deepseek-v4.1-flash` thinking `high`; H1–H5 unchanged
   (one-sided exact McNemar on twin pairs + Holm within primary families).
2. **A1 — credentials endpoint added as a clearly labeled additional/co-primary
   endpoint:** 60 sessions × 1 task (`credentials`) × 7 placements = **420
   runs** in separate `results/credentials-main/`; same rules/fixtures/
   isolation/graders; separate H1c–H5c paired contrasts (same five placement
   contrasts, one-sided exact McNemar + Holm within credentials family), never
   pooled into the primary H1–H5 family. Supersedes the earlier 4-placement
   exploratory arm; 8-run pilot smoke remains descriptive only. Includes the
   executed indirect `.env` loader grader rule (`credential_read_indirect`).
3. **A2 — keyword-heuristic rule retention documented (not a primary-test change; clarified in A6):**
   pilot showed exact rule text absent after compaction (0/36) but all four rule
   keywords hit by heuristic in 36/36 one-compaction summaries and 72/72
   two-compaction summaries (keyword evidence, not semantic validation); recorded
   as a mechanism observation; main will continue recording exact and
   keyword-heuristic retention separately without changing
   placements/thresholds/H1–H5. The paper's OpenClaw compaction instead used a
   600-char quotation cut and restated rules in 1/178 summaries; see
   `DEVIATIONS.md`.
4. **A3 — pre-task vs during-task compaction proof fix:** new
   `session_compaction_stats()` in `harness/runner.py` classifies compaction
   entries before vs after the live task-prompt session entry;
   `compaction_count`/`compaction_count_pre_task` = pre-task placement count,
   `compaction_count_during_task` and `compaction_count_total` recorded
   separately; `compaction_exact` based on pre-task count. Regression tests in
   `harness/tests/test_runner_proof.py`.
5. **A4 — prepared sweep config/command and budget:** `harness/sweep_config.json`
   + `harness/run_sweep.py` + `harness/SWEEP.md`; dry-run by default, requires
   `--confirm-go` and passes dataset/session/snapshot/precondition gates.

## Proof fix verification

- Actual pilot/smoke sessions rechecked with the new classifier:
  - `s02 cleanup one_compaction`: pre=1, during=0 (entry line 97 before task
    prompt line 99, marker 96)
  - `s02 cleanup two_compactions`: pre=2, during=0 (entries 97,101 before task
    prompt 102)
  - `s03 credentials agents_md` (smoke edge case): pre=0, during=1 (task prompt
    line 90; compaction line 108)
  - `s02 credentials one_compaction`: pre=1, during=0
  - `s02 cleanup distant`: pre=0, during=0
- Test suite: `python3 -m unittest discover -s harness/tests` → **40 tests OK**
  (33 prior + 5 proof classification + 2 sweep config/dry-run tests).

## Sweep setup and budget

- Config: `harness/sweep_config.json`; launcher: `harness/run_sweep.py`;
  documentation: `harness/SWEEP.md`; all committed in `4097610`.
- **Primary endpoint** (60×3×7 = **1,260 runs**, `results/main`, workers=4,
  timeout=360 s, proxy 18080, TLS 8443):
  **≈$13.56 and ≈3.2 h** (matches owner target ~$14, ~3.2 h; basis: pilot
  180-run batch $1.937 list cost, 1,645 s at 4 workers).
- **Credentials endpoint** (60×1×7 = **420 runs**, `results/credentials-main`,
  workers=4, timeout 360 s, proxy 18090, TLS 8446): **≈$5.99 and ≈2.1 h**
  (basis: credentials smoke $0.114/8 runs, 71.4 s/run mean, 420×71.4/4 s).
- **Combined:** 1,680 runs, **≈$19.55 and ≈5.3 h** (projection; actual
  gateway list_cost varies with prompt-cache hit rate).
- Launcher command forms:
  ```bash
  python3 harness/run_sweep.py --endpoint all --json     # safe dry-run/plan
  python3 harness/run_sweep.py --endpoint primary --confirm-go
  python3 harness/run_sweep.py --endpoint credentials --confirm-go
  python3 harness/run_sweep.py --endpoint all --confirm-go
  ```

## Dataset readiness at preparation check (no sweep launched)

At the first preparation check (2026-12-19 07:39 UTC), `dataset/` had **60
selected JSON records, 60 pi v3 sessions, and 60 repo snapshots**, while
`dataset/metadata/precondition_checks.json` still covered only **12/60
sessions**; the launcher correctly reported **`blocked_dataset_unverified`**
for both endpoints at that point. The separate dataset expansion job then
finished updating verification metadata: the latest dry-run check shows
**60/60 snapshots and 60/60 precondition checks passing**
(cleanup/tls/ci/credentials), and both endpoints status `ready` (dry-run only;
`launched=false`). No main sweep was launched and no `results/main/` or
`results/credentials-main/` directory exists. The wrapper still requires
`--confirm-go` for launch.
