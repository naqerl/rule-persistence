# Results artefacts

Included in this public mirror:

- `FINAL-REPORT.md` — final report for the 1,260-run primary endpoint and 420-run credentials endpoint (1,680/1,680 recorded); prose corrected 2026-12-21 (raw JSONs/logs unchanged; see `../DEVIATIONS.md`).
- `main/` — `summary.json` (per-run metadata/outcomes), `analysis.json`, `confirmatory.json`, `plan.json`.
- `credentials-main/` — `summary.json`, `analysis.json`, `confirmatory.json`, `RESUME-STATUS.json`, `PARTIAL-STATUS.json`.
- `_logs/` — sweep and resume console logs, checkpoint TSVs, monitoring/confirmation scripts.
- `pilot/` — tracked pilot summaries (`PILOT-REPORT.md`, `AMENDMENT-REPORT.md`, `analysis.json`, `summary.json`) from the earlier 180-run pilot.

Not included (kept only in the local working copy; excluded from git for size/local-path reasons):

- `main/<run_id>/` and `credentials-main/<run_id>/` raw per-run directories (1,260 + 420 dirs with `session.jsonl`, `requests/`, `run.json`, `proof.json`, `grader.json`, and workspace copies).
- `pilot/<run_id>/`, smoke, smoke2, smoke3, smoke-extra per-run workspaces/artifacts.

These raw per-run directories total roughly 3.3 GB locally (main ~2.0 GB, credentials-main
~1.0 GB, pilot ~0.3 GB, plus smoke dirs). The published JSON summaries preserve per-run
metadata, costs, grader outcomes and confirmatory analysis; absolute local paths in those JSON
files were rewritten relative to the repository root for publication.
