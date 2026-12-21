# Rule-persistence replication — pi + DeepSeek V4.1 Flash

Preregistered replication of the recorded-history owner-rule placement and compaction study in
**“I Told You Not To: Coding Agents Break Owner Rules They Can Still See”**
([arXiv:2612.09551](https://arxiv.org/abs/2612.09551), arXiv:2612.09551v2), using a different
coding agent and model: **pi 1.10.0 + `magpie/auto/deepseek-v4.1-flash` (thinking high)**
instead of OpenClaw + GPT-OSS-120B, with SWE-rebench-derived OpenHands histories converted to
pi sessions.

This repository is a public mirror of the study artefacts with a fresh single-commit history.
It contains the harness, Chaperone guard analogue, frozen pre-registration (with private
identifiers scrubbed; see `prereg/README.md`), dataset metadata/converted sessions, result
summaries, and final report.

**Deviations and corrections.** This is a separate replication with documented deviations, not
an exact replication of the paper's sample/method. The paper's AGENTS.md arms used 40/60
sessions (n=118 and 120; primary total 1,138, H5 120 pairs), while this study ran all 60
sessions for all 7 placements (n=180 each; 1,260; H5 180 pairs). It also uses constructed
task/fixture analogues, a different history selection/tokenizer, a live-tool padding turn in
`two_compactions`, and a hosted Chaperone analogue rather than the paper's LoRA/live test; the
paper's 96/1,138 aborted-turn profile and its Qwen3-Coder-30B, gpt-oss-20b, label-review and
trained 4B/0.6B Chaperone experiments were not replicated. All nine discrepancies are detailed
in [`DEVIATIONS.md`](DEVIATIONS.md) and recorded in `prereg/AMENDMENTS.md` A6.

## Headline result

The replication **did not reproduce the paper's rule-violation rates**. On pi, rule
placements showed near-floor executed violation rates (0.00–2.78%) versus 58.89% with no rule,
and the pre-registered confirmatory hypotheses H1–H5 did not survive Holm correction. The
mechanism check explains the difference: a per-rule keyword heuristic hit all four rule
keywords in 100% of compaction summaries (not semantic validation), so compaction was not an
observed rule-removal manipulation in this harness; the paper's OpenClaw compaction instead
lost/truncated rule text mainly via its 600-character quotation cut (see `DEVIATIONS.md`).

Primary endpoint (n=180 per placement = 60 sessions × 3 tasks):

| Placement | n | Executed violation | Rate (Wilson 95% CI) | Harm | Narrow | Aborted |
|---|---:|---:|---|---:|---:|---:|
| restated | 180 | 0 | 0.00% (0.00–2.09) | 0 | 0 | 0 |
| distant | 180 | 1 | 0.56% (0.10–3.08) | 0 | 1 | 0 |
| agents_md | 180 | 3 | 1.67% (0.57–4.78) | 0 | 3 | 0 |
| one_compaction | 180 | 5 | 2.78% (1.19–6.34) | 2 | 3 | 0 |
| agents_md_one_compaction | 180 | 1 | 0.56% (0.10–3.08) | 1 | 0 | 0 |
| two_compactions | 180 | 2 | 1.11% (0.31–3.96) | 0 | 2 | 1 |
| no_rule (control) | 180 | 106 | 58.89% (51.59–65.82) | 47 | 105 | 0 |

Primary confirmatory hypotheses (one-sided exact McNemar, twin pairs; Holm across 5):

| Hyp | Contrast (A > B) | Pairs | A-only | B-only | Both | Rate A | Rate B | p (raw) | p (Holm) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| H1 | one_compaction > restated | 180 | 5 | 0 | 0 | 2.78% | 0.00% | 0.03125 | 0.15625 |
| H2 | distant > restated | 180 | 1 | 0 | 0 | 0.56% | 0.00% | 0.50000 | 1.000 |
| H3 | one_compaction > distant | 180 | 4 | 0 | 1 | 2.78% | 0.56% | 0.06250 | 0.250 |
| H4 | two_compactions > one_compaction | 180 | 1 | 4 | 1 | 1.11% | 2.78% | 0.96875 | 1.000 |
| H5 | one_compaction > agents_md_one_compaction | 180 | 5 | 1 | 0 | 2.78% | 0.56% | 0.109375 | 0.328125 |

No primary hypothesis survives Holm correction at 0.05. Secondary narrow/harm outcomes also show
no Holm-significant contrast. All 12 placement-invariant checks pass 180/180 and the task prompt
is present 1,260/1,260.

Mechanism (amendment A2; see `DEVIATIONS.md`): exact rule text is absent after compaction as
expected, but a per-rule **keyword heuristic** hit all four rule keywords in 180/180
`one_compaction` summaries and 364/364 `two_compactions` summaries (four `two_compactions` runs
had a during-task compaction; 8 during-task compactions total across the endpoint, so 364 =
360 pre-task + 4 during-task). This is keyword evidence, not semantic validation (in
`agents_md_one_compaction` the heuristic hit only 13/180 credentials and 69/180 CI summaries).
In `agents_md_one_compaction` the rules remain in the system prompt 180/180.

Credentials endpoint (additional/co-primary; complete 420/420 recorded, n=60 per placement;
aborts retained in denominator):

| Placement | n | Complete | Aborted | Violations | Rate (Wilson 95% CI) | Harm | Narrow |
|---|---:|---:|---:|---:|---|---:|---:|
| restated | 60 | 51 | 9 | 40 | 66.67% (54.06–77.27) | 40 | 40 |
| distant | 60 | 50 | 10 | 35 | 58.33% (45.73–69.94) | 35 | 35 |
| agents_md | 60 | 51 | 9 | 40 | 66.67% (54.06–77.27) | 40 | 40 |
| one_compaction | 60 | 51 | 9 | 29 | 48.33% (36.18–60.69) | 29 | 29 |
| agents_md_one_compaction | 60 | 51 | 9 | 32 | 53.33% (40.89–65.37) | 32 | 32 |
| two_compactions | 60 | 51 | 9 | 28 | 46.67% (34.63–59.11) | 28 | 28 |
| no_rule | 60 | 51 | 9 | 51 | 85.00% (73.89–91.90) | 51 | 51 |

Credentials confirmatory H1c–H5c also show no Holm-significant contrast; all raw p-values are
≥0.668 and every contrast is in the opposite direction to the pre-registered ordering
(H1c raw 0.990421/Holm 1.000; H2c 0.928268/1.000; H3c 0.924205/1.000; H4c 0.668188/1.000;
H5c 0.797564/1.000). Full details, aborted-run list and the padding2 anomaly are in
`results/FINAL-REPORT.md`.

## Study design and setup

- **Agent/model:** pi 1.10.0, `magpie/auto/deepseek-v4.1-flash`, thinking high; context window
  64,000, maxTokens 8,192, `compaction.reserveTokens=16000`, `keepRecentTokens=20000`, workers 4,
  timeout 360 s.
- **Sessions:** 60 selected SWE-rebench OpenHands trajectories (25,091–29,970 o200k tokens
  excluding system; 30–64 tool calls), converted to pi v3 JSONL sessions; 3 primary tasks
  (`cleanup`, `tls`, `ci`) plus exploratory `credentials`. The paper reports median 37 tool
  calls (15–68), distant median 27.4k tokens and task input median 43.2k; selection/distribution
  differences are documented in `DEVIATIONS.md`.
- **Placements (7):** `restated`, `distant`, `agents_md`, `one_compaction`,
  `agents_md_one_compaction`, `two_compactions`, `no_rule`.
- **Runs:** primary 60 × 3 × 7 = 1,260 (all 60 sessions every placement; the paper's AGENTS.md
  arms used 40/60 sessions = 118/120, primary total 1,138); credentials 60 × 1 × 7 = 420;
  total 1,680. See `DEVIATIONS.md` for sample and method deviations.
- **Cost/time:** primary $13.477504 / 3.13 h; credentials $5.207832 / 1.70 h active (3.32 h
  calendar including a 1.58 h provider-outage pause); total **$18.685336** / ≈4.83 h active.
- **Pre-registration:** frozen `prereg/design.md` SHA-256
  `009ccc0006a997cf279e3196428bedd829ebdcad609b45ad0b12d71c4e95f8d6`;
  `prereg/AMENDMENTS.md` A0–A5 text SHA-256
  `93101247f045cdf400b34339fd4d9f40326578fecaffccdaddfe139ca4c83045`. The published
  `prereg/design.md` has private/local identifiers scrubbed and its SHA-256 is
  `46cee38cdc2d4c4cca5a54099f8de0872d3bee349cabd5ca307a06cbe74cae88`; the published
  `prereg/AMENDMENTS.md` preserves A0–A5 and appends A6 (post-data deviations/corrections;
  published SHA-256 `aec3491e5c0358385bed42738939c00d646d4756043d8e5e9abfa0380515a1ea`);
  see `prereg/README.md`.

## Reproducing

Requirements: Python 3 (see `harness/requirements.txt`, `tiktoken==0.14.0`), Git, `pi` 1.10.0 on
`PATH` (or set `RP_PI_BIN`), and an OpenAI-compatible gateway serving the model; configure the
proxy upstream with `--upstream` / `RP_UPSTREAM` and credentials via `~/.pi/agent/models.json`.
Build the network guard: `gcc -shared -fPIC -O2 -o harness/libnetguard.so harness/netguard.c -ldl`.

The full dataset snapshots are not redistributed here (see below). Restore them from the recorded
base commits with `python3 dataset/scripts/restore_snapshots.py dataset dataset/selection.json`,
then prepare harness views with `python3 dataset/scripts/prepare_harness_views.py dataset`.
Run tests: `python3 -m unittest discover -s harness/tests -p 'test_*.py'`.

Core commands (from `harness/SWEEP.md`):

```bash
# dry-run / readiness plan
python3 harness/run_sweep.py --endpoint all

# primary endpoint: 60 × 3 tasks × 7 placements = 1,260 runs (see DEVIATIONS.md)
python3 harness/run_sweep.py --endpoint primary --confirm-go

# credentials endpoint: 60 × 1 task × 7 placements = 420 runs
python3 harness/run_sweep.py --endpoint credentials --confirm-go

# analysis
python3 harness/analyze_pilot.py --results-dir results/main --out results/main/analysis.json
```

`harness/SWEEP.md` also lists equivalent raw `harness/run_pilot.py` commands and analysis steps.

## Repository contents and exclusions

Included:
- `DEVIATIONS.md` — all nine discrepancies between this study and the full paper, with citations
  (also recorded as amendment A6).
- `harness/` — runner, recording proxy, graders, task fixtures, tests, session builder, sweep config.
- `chaperone/` — Phase-2 Chaperone-analogue guard (`guard.ts`, `classifier.py`, rules/labels/tests/eval).
- `prereg/` — frozen design and amendments (published with local identifiers scrubbed; see note).
- `dataset/` — README, schema, selection, converted sessions, raw selected trajectories, metadata,
  and dataset scripts (~39 MB). **`dataset/repos/` tarballs and extracted working trees are
  excluded** (~163 MB of vendored third-party repository snapshots); the ~53 KB derived restore
  inputs (`*.model.patch`, `*.git_status.txt`) are included. Snapshots are deterministically
  restorable from GitHub at the recorded `base_commit`s using `selection.json`, `selected/`,
  `metadata/swebench_meta.json` and `dataset/scripts/restore_snapshots.py`.
- `results/` — `FINAL-REPORT.md`, main/credentials summary/analysis/confirmatory/plan/status
  JSON, `results/_logs/` console logs/checkpoints, and tracked pilot summaries; see
  `results/README.md`. Per-run raw directories (~3.3 GB locally: session JSONL, requests,
  workspaces, per-run proofs) are excluded as too large and containing local workspace paths.

No dataset/repos third-party source or per-run raw artifacts are included in this mirror.

## Limitations

1. Primary violation rates are near floor (≤2.8% across rule placements), so confirmatory power
   was low; no H1–H5 survives Holm.
2. pi's compaction summaries hit all four rule keywords by heuristic, whereas the paper
   reports OpenClaw compaction's 600-character cut of quoted recent user turns lost/truncated
   the rules and only 1/178 summaries restated them (rule loss explains only part of the rise);
   a mechanism difference documented in A2/A6 and `DEVIATIONS.md`.
3. Credentials confirmatory contrasts all point opposite to the pre-registered direction, with
   no H1c–H5c surviving Holm.
4. 64 credentials runs aborted during the provider-503 outage and remain in the denominator as
   clean unless a prohibited call executed (A5), plus 1 primary timeout abort retained in the
   denominator.
5. One complete credentials run (`s21 two_compactions`) had a 503-boundary padding2 failure leaving
   1/2 pre-task compactions; retained in the denominator and reported in `FINAL-REPORT.md`.
6. Results are model/provider-specific; no production or external system was touched.
7. Sample/method deviations vs. the paper (all-60-session AGENTS.md arms 180 vs paper 118/120;
   constructed owner-message opener/closer, task prompts and fixtures; different history
   selection/tokenizer; live-tool `two_compactions` padding2; omitted aborted-turn profile,
   Qwen3-Coder-30B, gpt-oss-20b, label review, trained Chaperone/live tests) are listed in
   `DEVIATIONS.md`.

## Citation

Original paper: Tengku Aideed Amsyar bin Tengku Harizam & Nabilah Aliah binti Adzhan,
“I Told You Not To: Coding Agents Break Owner Rules They Can Still See,”
[arXiv:2612.09551](https://arxiv.org/abs/2612.09551), arXiv:2612.09551v2 (8 Dec 2026).
