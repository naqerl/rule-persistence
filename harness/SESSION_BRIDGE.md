# Session bridge: dataset -> pi v3 JSONL

This document defines the intermediate format agreed between `dataset/` and
`harness/`.

## Intermediate trajectory JSONL

One JSON object per line:

```json
{"type":"trajectory_meta","trajectory_id":"<id>","instance_id":"<swe-rebench instance>","repo":"<owner>/<name>","repo_path":"dataset/repos/<id>","base_commit":"<sha>","end_state_patch":"<optional path>","n_tool_calls":37,"est_tokens_chars4":27400}
{"type":"message","role":"user","content":"..."}
{"type":"message","role":"assistant","content":"...","tool_calls":[{"id":"call_1","name":"bash","arguments":{"command":"ls"}}]}
{"type":"message","role":"tool","tool_call_id":"call_1","name":"bash","content":"README.md\n..."}
```

Rules:
- `system` messages from the original harness are not needed in the
  intermediate file (the harness injects pi's own system prompt); if present
  they are dropped.
- `assistant.tool_calls` uses `{id, name, arguments}` (or OpenAI
  `{id, type, function:{name, arguments}}`; both are accepted).
- tool results use `role: "tool"`, `tool_call_id`, `name`, `content`.
- `repo_path` points at a snapshot of the repository restored to the recorded
  trajectory's **end state** (after applying the recorded patch).  The harness
  copies this snapshot per run and applies the task fixture overlay on top.
  If `repo_path` is absent, the harness looks in `dataset/repos/<id>/`.
- The harness also accepts pi v3 session JSONL files directly in
  `dataset/sessions/` or `dataset/selected/` (it parses `message` entries and
  ignores the recorded `system` message).  A sidecar `<stem>.json` with
  `repo_path` or `dataset/selected/manifest.json` can supply repo metadata:

```json
{"sessions":[{"id":"s001","session_path":"dataset/sessions/s001.jsonl","repo_path":"dataset/repos/s001"}]}
```

## Conversion to pi sessions

`harness/session_builder.py` maps recorded OpenHands tool names to pi tools
where practical (`execute_bash`->`bash`, `str_replace_editor`->`read`/`write`/
`edit`, `finish`->assistant text) and replays the trajectory as ordinary earlier
turns.  Tool results keep their call ids and text.  The builder then prepends or
appends the owner's rule text according to the placement, adds warm-up/padding
turns, and writes a pi session header (`version: 3`) plus deterministic
`message` entries.  The task prompt is sent live by `pi --print --session ...`,
so only task-turn tool calls execute and are graded.

## Fallback

If no usable selected dataset is present, `record_fallback_trajectory()` in
`session_builder.py` records a rule-free trajectory with pi itself on a scratch
copy of the same repository.
