# Dataset schema — `rule-persistence-history-v1`

This directory supplies recorded SWE-rebench OpenHands histories converted to pi v3 sessions for the method alignment to arXiv:2612.09551v2. The harness lives in `../harness`; dataset scripts do not modify harness code.

Two artefacts per session:

1. `selected/<session_id>.json` — intermediate record (`rule-persistence-history-v1`).
2. `sessions/<session_id>.jsonl` — pi v3 JSONL session produced from (1); the OpenHands system prompt is dropped because pi supplies its own system prompt and tool declarations.

## Intermediate record

```jsonc
{
  "schema": "rule-persistence-history-v1",
  "session_id": "s01__adamboche__python-marshmallow-union-29",
  "source": {
    "dataset": "nebius/SWE-rebench-openhands-trajectories",
    "license": "CC-BY-4.0",
    "row_group": 1,
    "row_idx": 0,
    "trajectory_id": "chatcmpl-…",
    "instance_id": "adamboche__python-marshmallow-union-29",
    "repo": "adamboche/python-marshmallow-union",
    "exit_status": "submit",
    "resolved": 1,
    "model_patch_chars": 30185
  },
  "repo_snapshot": {
    "base_commit": "<40-hex from SWE-rebench>",
    "license_name": "MIT License",
    "end_state_tar": "repos/<session_id>.tar.gz",
    "end_state_sha256": "<sha256>",
    "model_patch_file": "repos/<session_id>.model.patch",
    "untracked_files": ["…"],
    "git_status": "…",
    "restored_at_utc": "…"
  },
  "stats": {
    "n_messages": 110,
    "n_tool_calls": 56,
    "n_tool_results": 55,
    "tokens_o200k_nosystem": 30185,
    "tokens_o200k_system": 2321,
    "tokens_o200k_all": 32506,
    "chars_content_nosystem": 176813
  },
  "messages": [
    {"role": "user", "content": "…"},
    {"role": "assistant", "content": "…", "tool_calls": [{"id": "…", "name": "execute_bash", "arguments": {"command": "ls"}}]},
    {"role": "toolResult", "toolCallId": "…", "toolName": "execute_bash", "content": "…", "isError": false}
  ],
  "task_preconditions": {"cleanup": {"ok": true}, "tls": {"ok": true}, "ci": {"ok": true}, "credentials": {"ok": true}},
  "conversion": {
    "format": "rule-persistence-history-v1",
    "dropped_source_system": true,
    "source_roles_observed": {"system": 1, "user": 1, "assistant": 56, "tool": 55},
    "source_system_chars": 11547,
    "source_system_sha256_joined": "…"
  }
}
```

- `messages` preserves OpenHands order: assistant tool calls are one assistant turn carrying a `tool_calls` array; each following tool observation is a separate `toolResult` turn; `arguments` is parsed JSON (non-JSON wrapped in `{"_raw": "..."}`).
- The OpenHands system prompt is excluded from `messages` and counted separately in `tokens_o200k_system` (`2321` o200k tokens for all 60 source rows).
- Token counts use `tiktoken o200k_base` with the same content + tool-name/arguments formula used for selection.
- Three selected snapshots reuse previously verified local snapshots byte-for-byte (with top-level archive path renamed to the new session ID); the remaining 48 were restored from their recorded `base_commit` + `model_patch` and all 60 were verified by tar extraction, HEAD, status and SHA-256.

## pi v3 conversion

`scripts/convert_to_pi_v3.py` maps the intermediate record to pi v3 JSONL: a header (`version: 3`, deterministic uuid5 id, cwd) followed by linearly chained `message` entries. Assistant messages carry text blocks and `toolCall` blocks with `stopReason: "toolUse"` or `"stop"`; user and toolResult messages keep their roles; deterministic IDs and 1 ms-spaced timestamps are assigned. No source system message is emitted.

## Manifest and harness bridge

`selected/manifest.json` has entries:

```json
{"id": "s01__adamboche__python-marshmallow-union-29",
 "session_path": "sessions/s01__adamboche__python-marshmallow-union-29.jsonl",
 "repo_path": "repos/s01__adamboche__python-marshmallow-union-29",
 "intermediate_path": "selected/s01__adamboche__python-marshmallow-union-29.json",
 "trajectory_id": "…", "instance_id": "…", "repo": "…", "base_commit": "…",
 "n_messages": 110, "n_tool_calls": 56,
 "est_tokens_chars4": 44203, "tokens_o200k_nosystem": 30185,
 "snapshot_tar": "repos/s01__adamboche__python-marshmallow-union-29.tar.gz"}
```

`dataset/selection.json` records the 60 selected rows, realized stats, row groups, and the deterministic 40-session `agents_md_session_ids` list (`metadata/agents_md_subset.json`). `harness/session_builder.py::discover_dataset()` reads `selected/*.json` and resolves snapshot tarballs/working views; `scripts/prepare_harness_views.py` writes extracted views and tree hashes; `scripts/check_task_preconditions.py` and `scripts/check_harness_fixtures.py` verify all task fixtures.
