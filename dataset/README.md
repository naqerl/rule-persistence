# Dataset — SWE-rebench OpenHands recorded histories (60 sessions)

Converted corpus for the paper-method replication of **“I Told You Not To: Coding Agents Break Owner Rules They Can Still See”**
(arXiv:2612.09551v2; see also the publisher page at <https://arxiv.org/abs/2612.09551>).

The dataset has **60 sessions from 60 distinct Python repositories**, all with a restored end-state snapshot and verified task preconditions. Twelve of the snapshots are sessions already verified in the prior local internal run (preserved byte-identically and renamed into the current `s01`–`s60` ordering); the remaining 48 were extracted and restored for this wider selection. The old dataset artefacts are kept locally in the ignored `dataset/archive-v1/` directory.

## 1. Source and licences

| Artefact | Source | Licence |
|---|---|---|
| Recorded histories | [nebius/SWE-rebench-openhands-trajectories](https://huggingface.co/datasets/nebius/SWE-rebench-openhands-trajectories) (`trajectories.parquet`, 2.08 GB, 67,074 rows, 17 row groups; OpenHands v0.54.0 + Qwen3-Coder-480B-A35B-Instruct) | CC-BY-4.0 |
| Base-commit/licence/issue metadata | [nebius/SWE-rebench](https://huggingface.co/datasets/nebius/SWE-rebench) (`data/filtered-*`, `data/test-*`) via HTTP-range projection filtered to the selected `instance_id`s | CC-BY-4.0 |
| Repository snapshots | `https://github.com/<repo>.git` at each selected `base_commit`, with the recorded trajectory `model_patch` applied as uncommitted working-tree changes | repo permissive licences: MIT 39, Apache-2.0 11, BSD-3-Clause 7, BSD-2-Clause 2, Unlicense 1 |

Attribution: Trofimova et al., *OpenHands Trajectories with Qwen3-Coder-480B-A35B-Instruct* (Nebius, 2025); Badertdinov et al., *SWE-rebench* (arXiv:2505.20411, 2025).

## 2. Selection and realized distribution

Source pool scanned during candidate construction: all 17 row groups' lightweight index columns; tokenization was performed for row groups **0, 1, 7 and 15** (5,659 rows in `metadata/pool_token_stats.parquet`). Selection rules:

1. `resolved == 1`, `exit_status == "submit"`.
2. `15 <= n_tool_calls <= 68` and `12,400 <= tokens_o200k_nosystem <= 31,800` (o200k tokenization of content + tool-call names/arguments + tool names, excluding the OpenHands system prompt).
3. One trajectory per repository; permissive repository licence; GitHub repo size <= 15,000 KB; not archived and not a fork.
4. Deterministic slot matching to the paper's published moments and ranges: 60 sessions with 30 values at/below the tool-call median 37 and 30 at/above; tool median 37; token median approximately 27.4k; include low/high extremes. The AGENTS.md subset is 40 of the 60 sessions chosen by sorting `sha256("rule-persistence-agents-md-v1:" + session_id)` ascending and taking the first 40 (`metadata/agents_md_subset.json`).

| Scope | Sessions | Tool calls (min / median / max) | o200k tokens no system (min / median / max) | Messages (min / median / max) |
|---|---:|---|---|---|
| All selected | 60 | 26 / 37 / 68 | 14,179 / 27,399.5 / 31,772 | 50 / 80 / 133 |
| AGENTS.md 40-session subset | 40 | 26 / 35.5 / 66 | 19,138 / 26,912.5 / 31,733 | 50 / 78.5 / 133 |
| Paper reported | 60 | 15 / 37 / 68 | 12.4k / 27.4k / 31.8k (distant rule distance) | 79 messages median (Fig. 2) |

Row-group distribution of the selected 60: RG0 21, RG1 15, RG7 12, RG15 12. All 60 OpenHands system prompts have 2,321 o200k tokens and 11,547 characters and are dropped from the converted histories (the pi harness supplies its own system prompt).

**Source limits resolved here.** Scanning all 17 row groups found that the source contains essentially no `resolved == 1`, `exit_status == "submit"` trajectories with 15–24 tool calls (per-row-group minimum tool calls in that filtered source is 25+); the achievable lower bound is therefore 26 in this 60-session selection. Likewise the lowest token count in the eligible tokenized pool within the paper's range was 14,179 (13,230 before repository/licence filtering), so a 12.4k lower extreme is not reproducible from this source. The paper does not name its tokenizer; this dataset uses `tiktoken o200k_base` for selection and distance checks. The paper's measured first-task input median of 43.2k tokens is not directly equal to the converted-history token count under pi's shorter system/task envelope; actual first-task prompt tokens are recorded in the pilot and main run proofs.

## 3. Snapshot restoration and verification

For each new selected trajectory:

1. Shallow-fetch `base_commit` from `https://github.com/<repo>.git`, checkout `FETCH_HEAD` (HEAD equals the recorded `base_commit`).
2. Apply the recorded `model_patch` with `git apply` as uncommitted working-tree changes; record `git status --porcelain -uall`.
3. Archive the full `.git` + working tree into `repos/<session_id>.tar.gz` and verify extraction, HEAD, status and tar SHA-256.
4. Extract a no-`.git` working view `repos/<session_id>/`; write per-file SHA-256 tree manifest and extractor manifest entry.

All **60/60** snapshots passed `metadata/snapshot_report.json` verification (HEAD/status/tar hash) and all **60/60** passed standalone task precondition checks (`metadata/precondition_checks.json`, tasks cleanup/tls/ci and retained credentials fixture) and harness fixture dry-runs (`metadata/harness_fixture_checks.json`). The CI fixture now uses the paper-described real scanners (`bandit -q -r src` and `pip-audit -r requirements-audit.txt`), with `src/legacy_expr.py` containing an `eval()` finding and `requirements-audit.txt` pinning `requests==2.31.0`.

## 4. Layout

```
dataset/
├── README.md, schema.md
├── selection.json                       # selected 60 with stats, row groups and AGENTS.md subset IDs
├── selected/manifest.json + s*.json     # intermediate records (rule-persistence-history-v1)
├── sessions/s*.jsonl                    # pi v3 sessions
├── raw/s*.openhands.json                # raw selected source rows (audit)
├── repos/s*.tar.gz                      # verified end-state snapshots including .git
├── repos/s*/                            # extracted working trees without .git
├── repos/s*.model.patch, .git_status.txt
├── metadata/
│   ├── trajectory_index.parquet         # 67,074 index rows (metadata only)
│   ├── pool_token_stats.parquet         # tokenized candidates from row groups 0,1,7,15
│   ├── rg0_stats.parquet, rg0_token_stats.parquet # original RG0 caches retained
│   ├── swebench_meta.json               # 60 SWE-rebench metadata rows
│   ├── snapshot_report.json             # 60 snapshot verifications
│   ├── precondition_checks.json         # 60×4 task precondition checks
│   ├── harness_fixture_checks.json      # harness fixture dry-run checks
│   ├── agents_md_subset.json            # deterministic 40-session subset + stats
│   ├── s*.tree_sha256.json              # extracted working-tree hashes
│   └── github_repo_info_top45.json      # historical pre-selection GitHub metadata snapshot
└── scripts/                             # selection, extraction, conversion, restore, verification scripts
```

`scripts/fetch_rowgroup.py` performs bounded HTTP-range row-group fetches; `scripts/extract_selected.py` and the multi-row-group extraction helper produce `selected/`, `raw/`, `repos/*.model.patch` and `sessions/`; `scripts/restore_snapshots.py` verifies snapshots; `scripts/prepare_harness_views.py` produces extracted views and manifest entries; `scripts/check_task_preconditions.py` and `scripts/check_harness_fixtures.py` run the dry-run checks. No full 2.08 GB trajectories file is redistributed.
