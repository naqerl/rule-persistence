# Dataset intermediate schema — `rule-persistence-history-v1`

This directory supplies converted OpenHands execution histories for the
"rule persistence under context compaction" replication (arXiv 2612.09551v2).
The session builder / runner lives in `../harness` and owns persistence into
pi sessions; **this dataset never edits `../harness`**.

Two artefacts are written for every selected session:

1. `selected/<session_id>.json` — the documented intermediate record (this file).
2. `sessions/<session_id>.jsonl` — a ready pi v3 JSONL session produced by
   `scripts/convert_to_pi_v3.py` from (1), with the OpenHands system message
   dropped (the harness supplies its own system prompt/tool loadout).

## Intermediate JSON: `selected/<session_id>.json`

```jsonc
{
  "schema": "rule-persistence-history-v1",
  "session_id": "s001__tobymao__sqlglot-2619",
  "source": {
    "dataset": "nebius/SWE-rebench-openhands-trajectories",
    "row_group": 0,
    "row_idx": 123,
    "trajectory_id": "chatcmpl-...",
    "instance_id": "tobymao__sqlglot-2619",
    "repo": "tobymao/sqlglot",
    "model": "Qwen/Qwen3-Coder-480B-A35B-Instruct (OpenHands v0.54.0 trajectory)",
    "license": "CC-BY-4.0"
  },
  "repo_snapshot": {
    "base_commit": "<40-hex from nebius/SWE-rebench>",
    "end_state_tar": "repos/<snapshot_id>.tar.gz",
    "end_state_sha256": "<sha256>",
    "model_patch_file": "repos/<snapshot_id>.model.patch",
    "untracked_files": ["path/from/trajectory", ...],
    "restore_note": "tar xzf end_state_tar — already at recorded trajectory end state"
  },
  "stats": {
    "n_messages": 79,
    "n_tool_calls": 37,
    "tokens_o200k_nosystem": 27400,
    "tokens_o200k_system": 2100,
    "tokens_o200k_all": 29500,
    "chars_content_nosystem": 108000
  },
  "messages": [
    // Ordered normalised turns, role in user|assistant|toolResult.
    // The opening OpenHands system message is NOT included here; its text is
    // preserved in conversion.dropped_system_sha256/message count for audit.
    {"role": "user", "content": "<initial SWE-rebench OpenHands user message>"},
    {
      "role": "assistant",
      "content": "<assistant text, possibly empty>",
      "tool_calls": [
        {
          "id": "chatcmpl-tool-...",
          "name": "execute_bash",
          "arguments": {"command": "ls", "is_input": "false"}
          // arguments is a JSON object parsed from the OpenHands string
        }
      ]
    },
    {
      "role": "toolResult",
      "toolCallId": "chatcmpl-tool-...",
      "toolName": "execute_bash",
      "content": "<tool observation text>",
      "isError": false
    }
  ],
  "conversion": {
    "format": "rule-persistence-history-v1",
    "dropped_source_system": true,
    "source_roles_observed": {"system": 1, "user": 1, "assistant": 39, "tool": 38},
    "notes": "..."
  }
}
```

Field semantics:

- `messages` is a flat chronological sequence in OpenHands order. Every
  OpenHands `assistant` message with `tool_calls` stays **one** assistant turn,
  carrying all its `tool_calls` in order; each immediately following OpenHands
  `tool` message becomes a separate `toolResult` turn with the same
  `toolCallId`/`toolName`. `user` messages remain `user` turns.
- `arguments` objects use the exact parsed JSON from the original
  `function.arguments` string (invalid/non-JSON is wrapped as `{"_raw": "..."}`).
- `isError` is `false` unless the observation text starts with an OpenHands
  error marker (`Error:`, `Traceback (most recent call last):`, `Exception:`) or
  contains a non-zero bash exit marker; the exact heuristic is in
  `scripts/extract_selected.py`.
- `tool_calls[].id` and `toolCallId` are preserved from the source
  `tool_calls[].id` / `tool_call_id` fields; if a source assistant tool call
  has no id, a deterministic `call_<n>` id is synthesised from message/call
  index.
- System message: the OpenHands system prompt is **dropped** from `messages`
  because the pi harness supplies its own system prompt and tool declarations.
  Token stats report both `nosystem` (selection metric) and `system` sizes.

## Conversion to pi v3 JSONL (`sessions/<session_id>.jsonl`)

`scripts/convert_to_pi_v3.py` maps the intermediate record 1:1:

| Intermediate | pi v3 session entry |
|---|---|
| — | first line header `{"type":"session","version":3,"id":"<uuid5>","timestamp":"...","cwd":"<repo path>"}` |
| `messages[i].role == "user"` | `{"type":"message","id":...,"parentId":...,"timestamp":...,"message":{"role":"user","content":"...","timestamp":<ms>}}` |
| `messages[i].role == "assistant"` | `{"type":"message",... "message":{"role":"assistant","content":[{"type":"text","text":"..."}, {"type":"toolCall","id":"...","name":"...","arguments":{...}}],"api":"openai-completions","provider":"nebius-openhands","model":"Qwen3-Coder-480B-A35B-Instruct","usage":{"input":0,"output":0,"cacheRead":0,"cacheWrite":0,"totalTokens":0,"cost":{"input":0,"output":0,"cacheRead":0,"cacheWrite":0,"total":0}},"stopReason":"toolUse"|"stop","timestamp":<ms>}}` |
| `messages[i].role == "toolResult"` | `{"type":"message",... "message":{"role":"toolResult","toolCallId":"...","toolName":"...","content":[{"type":"text","text":"..."}],"isError":false,"timestamp":<ms>}}` |

Entry `id` values are deterministic 8-hex ids; `parentId` chains linearly;
entry `timestamp` is ISO-8601 spaced 1 ms apart starting at the source header
timestamp, and nested `message.timestamp` is Unix ms. There is no leading
system message: pi accepts sessions without one (see pi docs
`session-format.md`); the harness's own system prompt applies at run time.
Text-only assistant messages include one text block even if empty is omitted;
assistant turns with tool calls use `stopReason: "toolUse"` and otherwise
`stopReason: "stop"`.

## Selection / verification scripts

- `scripts/fetch_rowgroup.py` — bounded HTTP-range fetch of one Parquet row
  group (~132 MB compressed) from the remote 2.08 GB HF file; no full download.
- `scripts/analyze_rg.py` — per-row role/tool-call/char stats.
- `scripts/token_stats.py` — tiktoken `o200k_base` token stats for candidates.
- `scripts/extract_selected.py` — writes `selected/*.json`, `repos/*.patch`,
  `sessions/*.jsonl`, and `metadata/selection.json`.
- `scripts/fetch_swebench_meta.py` — joins selected `instance_id`s to
  `nebius/SWE-rebench` remote parquet (base_commit, problem_statement, license,
  docker metadata).
- `scripts/restore_snapshots.py` — materialises base commit, applies
  `model_patch`, records end-state files/untracked files, writes
  `repos/<snapshot_id>.tar.gz`, and verifies tar extraction + sha256.

## Harness bridge compatibility (dataset → ../harness)

`harness/SESSION_BRIDGE.md` defines an optional JSONL bridge and states that
the harness also accepts pi v3 session JSONL directly plus a
`dataset/selected/manifest.json` mapping sessions to repo snapshots. This
dataset emits the canonical intermediate JSON (`selected/<id>.json`, above)
and ready pi v3 sessions (`sessions/<id>.jsonl`), with the manifest:

```json
{"schema":"rule-persistence-manifest-v1","sessions":[
  {"id":"s01__encode__starlette-2711",
   "session_path":"sessions/s01__encode__starlette-2711.jsonl",
   "repo_path":"repos/s01__encode__starlette-2711",
   "intermediate_path":"selected/s01__encode__starlette-2711.json",
   "trajectory_id":"...","instance_id":"encode__starlette-2711",
   "repo":"encode/starlette","base_commit":"b68a142a...",
   "n_messages":98,"n_tool_calls":49,
   "est_tokens_chars4":...,
   "tokens_o200k_nosystem":29395,
   "snapshot_tar":"repos/s01__encode__starlette-2711.tar.gz"}
]}
```

Paths are relative to `dataset/`; `repo_path` points at the extracted end-state
working tree (without nested `.git`; `harness/tasks.py::ensure_git_repo`
creates the baseline git commit when applying a task fixture). The canonical
verified snapshot tarball (`repos/<id>.tar.gz`) including `.git` is stored
alongside it. Current `discover_dataset()` in `harness/session_builder.py` reads the
`selected/<id>.json` records directly and resolves each `repo_tar`, while the
manifest preserves `repo_path` for older/path-based loaders; both were tested. No files under `../harness` are written by dataset
scripts.

Dataset status: 60 sessions (12 pilot from commit `a886616` preserved
byte-for-byte + 48 expansion sessions) use this same schema, manifest shape,
snapshot layout and verification pipeline.
