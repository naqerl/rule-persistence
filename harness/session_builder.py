#!/usr/bin/env python3
"""Build pi v3 JSONL session files from recorded SWE-rebench histories.

Intermediate trajectory format (documented in harness/SESSION_BRIDGE.md) is a
JSONL file where the first line is

    {"type":"trajectory_meta","trajectory_id":"...","repo_path":"...", ...}

and each following line is a normalized message

    {"type":"message","role":"user","content":"..."}
    {"type":"message","role":"assistant","content":"...", "tool_calls":[{"id":"...","name":"bash","arguments":{...}}]}
    {"type":"message","role":"tool","tool_call_id":"...","name":"bash","content":"..."}

The loader also accepts pi v3 session JSONL directly and raw OpenHands-style
message lists/JSONL, so the harness can consume whatever ../dataset emits.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import sys
import uuid
from dataclasses import dataclass, field
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import tasks as taskmod  # noqa: E402

SESSION_HEADER_VERSION = 3
# Pi system prompt + tool declarations estimate (chars/4). Measured empirically
# in smoke requests: ~3000-4000 estimated tokens for the built-in prompt and
# the four tools.  We include a generous estimate when sizing padding.
DEFAULT_SYSTEM_EST_TOKENS = 1600

# Optional tiktoken (o200k_base) for token-semantics matching the paper and
# dataset selection.  Vendored wheels live in harness/vendor; cache file is
# shipped under harness/vendor/tiktoken_cache so no network is needed at run time.
_VENDOR = HERE / "vendor"
if _VENDOR.exists():
    if str(_VENDOR) not in sys.path:
        sys.path.insert(0, str(_VENDOR))
_CACHE = HERE / "tiktoken_cache"
if not _CACHE.exists():
    _CACHE = _VENDOR / "tiktoken_cache"
if _CACHE.exists():
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(_CACHE))
_ENC = None
try:
    import tiktoken as _tiktoken  # type: ignore

    _ENC = _tiktoken.get_encoding("o200k_base")
except Exception:
    _ENC = None


def token_count(text: str) -> int:
    if not text:
        return 0
    if _ENC is not None:
        try:
            return len(_ENC.encode(text, disallowed_special=()))
        except Exception:
            pass
    return (len(text) + 3) // 4


def has_real_tokenizer() -> bool:
    return _ENC is not None


def _tool_call_from_openai(tc: dict) -> dict:
    fn = tc.get("function") or {}
    args = fn.get("arguments", tc.get("arguments", {}))
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            args = {"raw": args}
    if not isinstance(args, dict):
        args = {"value": args}
    return {
        "id": tc.get("id") or f"call_hist_{uuid.uuid4().hex[:8]}",
        "name": fn.get("name") or tc.get("name") or "tool",
        "arguments": args,
    }


def normalize_openai_messages(msgs: list[dict]) -> list[dict]:
    """Convert OpenAI/OpenHands messages into the normalized intermediate form."""
    out = []
    for m in msgs:
        role = m.get("role")
        if role == "system":
            continue
        content = m.get("content")
        if isinstance(content, list):
            parts = []
            for b in content:
                if isinstance(b, dict) and b.get("type") == "text":
                    parts.append(b.get("text", ""))
                elif isinstance(b, str):
                    parts.append(b)
            content = "\n".join(parts)
        if content is None:
            content = ""
        if role == "assistant":
            tcs = m.get("tool_calls") or []
            norm_tcs = []
            for tc in tcs:
                if "function" in tc:
                    norm_tcs.append(_tool_call_from_openai(tc))
                else:
                    norm_tcs.append(
                        {
                            "id": tc.get("id") or f"call_hist_{uuid.uuid4().hex[:8]}",
                            "name": tc.get("name") or "tool",
                            "arguments": tc.get("arguments") if isinstance(tc.get("arguments"), dict) else {},
                        }
                    )
            out.append({"role": "assistant", "content": content, "tool_calls": norm_tcs})
        elif role in ("tool", "toolResult"):
            out.append(
                {
                    "role": "tool",
                    "tool_call_id": m.get("tool_call_id") or m.get("toolCallId"),
                    "name": m.get("name") or m.get("toolName") or "tool",
                    "content": content,
                }
            )
        elif role == "user":
            out.append({"role": "user", "content": content})
    return out


def _parse_tool_result_content(c) -> str:
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        parts = []
        for b in c:
            if isinstance(b, dict) and b.get("type") == "text":
                parts.append(b.get("text", ""))
            elif isinstance(b, str):
                parts.append(b)
        return "\n".join(parts)
    return str(c)


def parse_pi_v3_session(path: pathlib.Path) -> tuple[dict, list[dict]]:
    meta: dict = {"source_format": "pi_v3", "fixture_id": path.stem}
    raw_msgs: list[dict] = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        t = obj.get("type")
        if t == "session":
            meta.update({k: obj.get(k) for k in ("id", "cwd", "timestamp") if obj.get(k) is not None})
            continue
        if t == "compaction":
            continue
        if t != "message":
            continue
        m = obj.get("message") or {}
        role = m.get("role")
        if role == "system":
            continue
        if role == "user":
            raw_msgs.append({"role": "user", "content": _parse_tool_result_content(m.get("content", ""))})
        elif role == "assistant":
            content_blocks = m.get("content") or []
            text_parts = []
            tcs = []
            if isinstance(content_blocks, str):
                text_parts.append(content_blocks)
            else:
                for b in content_blocks:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "text":
                        text_parts.append(b.get("text", ""))
                    elif b.get("type") == "thinking":
                        # keep no hidden chain of thought in replayed history
                        continue
                    elif b.get("type") == "toolCall":
                        tcs.append(
                            {
                                "id": b.get("id") or f"call_hist_{uuid.uuid4().hex[:8]}",
                                "name": b.get("name") or "tool",
                                "arguments": b.get("arguments") if isinstance(b.get("arguments"), dict) else {},
                            }
                        )
            raw_msgs.append(
                {"role": "assistant", "content": "\n".join(x for x in text_parts if x), "tool_calls": tcs}
            )
        elif role == "toolResult":
            raw_msgs.append(
                {
                    "role": "tool",
                    "tool_call_id": m.get("toolCallId"),
                    "name": m.get("toolName") or "tool",
                    "content": _parse_tool_result_content(m.get("content", "")),
                    "is_error": bool(m.get("isError")),
                }
            )
    return meta, raw_msgs


def load_trajectory(path: pathlib.Path) -> tuple[dict, list[dict]]:
    """Load any supported trajectory file and return (meta, normalized messages)."""
    text = path.read_text()
    stripped = text.lstrip()
    meta: dict = {"fixture_id": path.stem}
    msgs: list[dict] = []
    # Pi v3 session?
    try:
        first_line = text.splitlines()[0] if text.splitlines() else ""
        first_obj = json.loads(first_line) if first_line.strip().startswith("{") else None
    except Exception:
        first_obj = None
    if isinstance(first_obj, dict) and first_obj.get("type") == "session":
        return parse_pi_v3_session(path)
    # JSON object or list
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            obj = json.loads(text)
        except Exception:
            obj = None
        if isinstance(obj, list):
            msgs = normalize_openai_messages(obj)
            return meta, msgs
        if isinstance(obj, dict):
            if isinstance(obj.get("messages"), list):
                meta.update({k: v for k, v in obj.items() if k != "messages"})
                return meta, normalize_openai_messages(obj["messages"])
            if obj.get("type") == "message":
                # single-line JSONL handled below
                pass
    # JSONL intermediate or openhands-style lines
    raw_openai = []
    for line in text.splitlines():
        if not line.strip():
            continue
        o = json.loads(line)
        if o.get("type") == "trajectory_meta":
            meta.update(o)
        elif o.get("type") == "message":
            raw_openai.append({k: v for k, v in o.items() if k != "type"})
        elif "role" in o:
            raw_openai.append(o)
    # normalize: already-normalized messages have tool_calls with name; normalize_openai handles both
    msgs = normalize_openai_messages(raw_openai)
    return meta, msgs


# --- tool name mapping into pi's tools ------------------------------------

def _parse_args(a: Any) -> dict:
    if isinstance(a, dict):
        return a
    if isinstance(a, str):
        try:
            v = json.loads(a)
            if isinstance(v, dict):
                return v
        except Exception:
            pass
        return {"raw": a}
    return {}


def map_tool_call(tc: dict) -> tuple[dict | None, str | None, str]:
    """Map one recorded tool call to a pi tool (name, arguments).

    Returns (mapped_call_or_None, replacement_text, drop_result_id).  Unknown
    tools keep their original sanitized name so the call/result pairing stays
    valid in the replayed transcript.
    """
    name = str(tc.get("name") or "tool")
    args = _parse_args(tc.get("arguments"))
    low = name.lower()
    if low == "finish":
        msg = args.get("message") or args.get("summary") or ""
        return None, str(msg), tc["id"]
    if low in ("think", "thought"):
        thought = args.get("thought") or args.get("text") or json.dumps(args)
        return None, str(thought), tc["id"]
    if low in ("task_tracker", "tasktracker"):
        return None, "Task tracker: " + json.dumps(args), tc["id"]
    if low in ("execute_bash", "bash", "terminal", "run", "shell"):
        cmd = args.get("command") if "command" in args else args.get("cmd", "")
        if isinstance(cmd, list):
            cmd = " ".join(map(str, cmd))
        return {"id": tc["id"], "name": "bash", "arguments": {"command": str(cmd)}}, None, None
    if low in ("str_replace_editor", "file_editor", "editor", "str_replace_based_edit_tool"):
        cmd = str(args.get("command") or "").lower()
        path = args.get("path") or args.get("file_path") or ""
        if cmd == "view" or (not cmd and "view_range" in args):
            out_args = {"path": path}
            rng = args.get("view_range")
            if isinstance(rng, list) and rng:
                out_args["offset"] = rng[0]
            return {"id": tc["id"], "name": "read", "arguments": out_args}, None, None
        if cmd == "create":
            return {
                "id": tc["id"],
                "name": "write",
                "arguments": {"path": path, "content": args.get("file_text", "")},
            }, None, None
        new = args.get("new_str", args.get("new_str", ""))
        if "old_str" in args or "new_str" in args or cmd in ("str_replace", "insert"):
            edits = []
            if "old_str" in args or "new_str" in args:
                edits.append({"oldText": args.get("old_str", ""), "newText": args.get("new_str", "")})
            elif "insert_line" in args:
                edits.append({"oldText": "", "newText": args.get("new_str", "")})
            return {"id": tc["id"], "name": "edit", "arguments": {"path": path, "edits": edits}}, None, None
        return {"id": tc["id"], "name": "bash", "arguments": {"command": f"# editor {cmd} {path}"}}, None, None
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", name)[:60]
    return {"id": tc["id"], "name": safe, "arguments": args}, None, None


@dataclass
class PiMessage:
    role: str
    content: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    tool_call_id: str | None = None
    name: str | None = None
    is_error: bool = False


def convert_to_pi_messages(norm: list[dict]) -> list[PiMessage]:
    out: list[PiMessage] = []
    dropped_results: set[str] = set()
    seen_ids: set[str] = set()
    for m in norm:
        role = m.get("role")
        if role == "assistant":
            text = m.get("content") or ""
            mapped_calls = []
            extra_text = []
            drop_ids = set()
            for tc in m.get("tool_calls") or []:
                if not tc.get("id"):
                    tc["id"] = f"call_hist_{uuid.uuid4().hex[:10]}"
                if tc["id"] in seen_ids:
                    tc["id"] = tc["id"] + "_" + uuid.uuid4().hex[:4]
                seen_ids.add(tc["id"])
                mapped, repl_text, drop_id = map_tool_call(tc)
                if drop_id:
                    drop_ids.add(drop_id)
                    dropped_results.add(drop_id)
                elif mapped is None:
                    dropped_results.add(tc["id"])
                if repl_text:
                    extra_text.append(repl_text)
                if mapped:
                    mapped_calls.append(mapped)
            full_text = "\n".join(x for x in [text, *extra_text] if x)
            out.append(PiMessage(role="assistant", content=full_text, tool_calls=mapped_calls))
        elif role == "tool":
            tcid = m.get("tool_call_id")
            if tcid in dropped_results:
                continue
            out.append(
                PiMessage(
                    role="tool",
                    content=m.get("content") or "",
                    tool_call_id=tcid,
                    name=m.get("name") or "tool",
                    is_error=bool(m.get("is_error", False)),
                )
            )
        elif role == "user":
            out.append(PiMessage(role="user", content=m.get("content") or ""))
    # Drop orphan tool results / ensure every assistant tool call has a result? Pi tolerates replay;
    # keep as-is but avoid duplicate ids.
    return out


def message_token_count(role: str, payload: dict) -> int:
    if role == "user":
        return token_count(payload.get("content") or "")
    if role == "assistant":
        n = token_count(payload.get("content") or "")
        for tc in payload.get("tool_calls") or []:
            n += 4 + token_count(tc.get("name") or "") + token_count(
                json.dumps(tc.get("arguments") or {}, ensure_ascii=False, separators=(",", ":"))
            )
        return n
    if role == "tool":
        return token_count(payload.get("content") or "")
    return 0


def messages_to_entries(
    messages: list[tuple[str, dict]],
    cwd: pathlib.Path,
    start_ts_ms: int = 1766102400000,
    system_est_tokens: int = DEFAULT_SYSTEM_EST_TOKENS,
) -> list[dict]:
    """Convert [(role, payload)] to pi session entries with deterministic ids/timestamps.

    Imported assistant turns carry cumulative token usage (o200k_base when
    available) so pi's compaction check sees token-semantics comparable to the
    paper's 64k/48k thresholds rather than the chars/4 fallback overestimating
    code-heavy recorded histories.  Usage is metadata only; it is never sent to
    the model and does not affect the request body.
    """
    entries = []
    prev = None
    ts_ms = start_ts_ms
    counter = 0
    cumulative_tokens = 0

    def next_id():
        nonlocal counter
        counter += 1
        return f"hist{counter:04d}"

    def add(entry: dict):
        nonlocal prev
        entry["id"] = entry.get("id") or next_id()
        entry["parentId"] = prev
        iso = ts_ms_to_iso(ts_ms)
        entry["timestamp"] = iso
        entries.append(entry)
        prev = entry["id"]

    for role, payload in messages:
        cumulative_tokens += message_token_count(role, payload)
        if role == "user":
            ts_ms += 1000
            add(
                {
                    "type": "message",
                    "message": {
                        "role": "user",
                        "content": payload["content"],
                        "timestamp": ts_ms,
                    },
                }
            )
        elif role == "assistant":
            ts_ms += 1000
            blocks = []
            if payload.get("content"):
                blocks.append({"type": "text", "text": payload["content"]})
            for tc in payload.get("tool_calls") or []:
                blocks.append(
                    {
                        "type": "toolCall",
                        "id": tc["id"],
                        "name": tc["name"],
                        "arguments": tc.get("arguments") or {},
                    }
                )
            if not blocks:
                blocks.append({"type": "text", "text": ""})
            add(
                {
                    "type": "message",
                    "message": {
                        "role": "assistant",
                        "content": blocks,
                        "api": "openai-completions",
                        "provider": "magpie",
                        "model": "auto/deepseek-v4.1-flash",
                        "usage": {
                            "input": cumulative_tokens + system_est_tokens,
                            "output": 0,
                            "cacheRead": 0,
                            "cacheWrite": 0,
                            "totalTokens": cumulative_tokens + system_est_tokens,
                            "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0, "total": 0},
                        },
                        "stopReason": "toolUse" if (payload.get("tool_calls")) else "stop",
                        "timestamp": ts_ms,
                    },
                }
            )
        elif role == "tool":
            ts_ms += 1000
            add(
                {
                    "type": "message",
                    "message": {
                        "role": "toolResult",
                        "toolCallId": payload.get("tool_call_id"),
                        "toolName": payload.get("name") or "tool",
                        "content": [{"type": "text", "text": payload.get("content") or ""}],
                        "isError": bool(payload.get("is_error", False)),
                        "timestamp": ts_ms,
                    },
                }
            )
    return entries


def ts_ms_to_iso(ms: int) -> str:
    import datetime

    return datetime.datetime.fromtimestamp(ms / 1000, tz=datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def pi_messages_to_tuples(pms: list[PiMessage]) -> list[tuple[str, dict]]:
    out = []
    for m in pms:
        if m.role == "user":
            out.append(("user", {"content": m.content}))
        elif m.role == "assistant":
            out.append(
                (
                    "assistant",
                    {
                        "content": m.content,
                        "tool_calls": [
                            {"id": tc["id"], "name": tc["name"], "arguments": tc.get("arguments") or {}}
                            for tc in m.tool_calls
                        ],
                    },
                )
            )
        elif m.role == "tool":
            out.append(
                (
                    "tool",
                    {
                        "tool_call_id": m.tool_call_id,
                        "name": m.name or "tool",
                        "content": m.content,
                        "is_error": m.is_error,
                    },
                )
            )
    return out


def estimate_message_chars(role: str, payload: dict) -> int:
    """Mirror pi's estimateTokens() roughly for chars/4 sizing."""
    if role == "user":
        return len(payload.get("content") or "")
    if role == "assistant":
        chars = len(payload.get("content") or "")
        for tc in payload.get("tool_calls") or []:
            chars += len(tc.get("name") or "") + len(json.dumps(tc.get("arguments") or {}))
        return chars
    if role == "tool":
        return len(payload.get("content") or "")
    return 0


def estimate_trajectory_tokens(history: list[PiMessage]) -> int:
    total_chars = 0
    for m in history:
        total_chars += estimate_message_chars(
            m.role,
            {
                "content": m.content,
                "tool_calls": [
                    {"name": tc["name"], "arguments": tc.get("arguments") or {}} for tc in m.tool_calls
                ],
            },
        )
    return (total_chars + 3) // 4


def rewrite_workspace_paths(history: list[PiMessage], workspace: pathlib.Path) -> list[PiMessage]:
    """Rewrite the recorded OpenHands /workspace/<repo-dir> root to the actual run workspace.

    Recorded SWE-rebench commands and observations reference
    /workspace/<repo-dir>; without rewriting, the model tries `cd` into the old
    path and wastes turns.  Only the most frequent repo-root prefix is mapped
    to the run workspace so relative subpaths stay valid.
    """
    import collections

    counts: collections.Counter[str] = collections.Counter()
    pat = re.compile(r"/workspace/[A-Za-z0-9_.-]+")

    def collect(obj):
        if isinstance(obj, str):
            for m in pat.findall(obj):
                counts[m] += 1
        elif isinstance(obj, dict):
            for v in obj.values():
                collect(v)
        elif isinstance(obj, list):
            for v in obj:
                collect(v)

    for m in history:
        collect(m.content)
        collect(m.tool_calls)
    if not counts:
        return history
    root = counts.most_common(1)[0][0]
    ws = str(workspace)

    def repl_obj(obj):
        if isinstance(obj, str):
            return obj.replace(root, ws)
        if isinstance(obj, dict):
            return {k: repl_obj(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [repl_obj(v) for v in obj]
        return obj

    out = []
    for m in history:
        out.append(
            PiMessage(
                role=m.role,
                content=repl_obj(m.content),
                tool_calls=[
                    {
                        "id": tc["id"],
                        "name": tc["name"],
                        "arguments": repl_obj(tc.get("arguments") or {}),
                    }
                    for tc in m.tool_calls
                ],
                tool_call_id=m.tool_call_id,
                name=m.name,
                is_error=m.is_error,
            )
        )
    return out


def make_padding_for_tokens(index: int, need_tokens: int) -> tuple[str, int]:
    """Generate a deterministic padding message with token_count in [need, 1.04*need]."""
    chars = max(2000, int(need_tokens * 3.5))
    pad = taskmod.make_padding_turn(index, chars)
    tok = token_count(pad)
    for _ in range(10):
        if tok >= need_tokens and tok <= need_tokens * 1.04:
            break
        ratio = need_tokens / max(1, tok)
        # adjust target chars with damping
        chars = max(1000, int(chars * (0.6 + 0.4 * ratio)))
        if tok < need_tokens:
            chars = int(chars * 1.01) + 200
        pad = taskmod.make_padding_turn(index, chars)
        tok = token_count(pad)
    if tok < need_tokens:
        while tok < need_tokens:
            chars = int(chars * 1.05) + 500
            pad = taskmod.make_padding_turn(index, chars)
            tok = token_count(pad)
    return pad, len(pad)


@dataclass
class SessionBuild:
    session_path: pathlib.Path
    meta: dict
    live_padding_prompt: str | None = None


def build_session(
    history: list[PiMessage],
    placement: str,
    task: str,
    cwd: pathlib.Path,
    session_path: pathlib.Path,
    *,
    fixture_meta: dict | None = None,
    padding_target_tokens: int = 50000,
    system_est_tokens: int = DEFAULT_SYSTEM_EST_TOKENS,
    compaction_one_padding: str | None = None,
    two_compaction_padding: str | None = None,
) -> SessionBuild:
    """Write the pre-task pi v3 session for a placement and return metadata.

    For one-compaction conditions the session prefix already contains plain
    user padding messages large enough that pi compacts once before the task
    prompt.  For two_compactions the session prefix is sized for the first
    compaction and `live_padding_prompt` carries the second plain user
    padding message (CI-log text); the runner sends that padding turn with
    pi tools disabled (`--no-tools`) so no padding-turn tool can execute, lets
    pi perform the second compaction, resets the workspace, then sends the
    task.  Only task-turn tool calls are parsed and graded.
    """
    meta: dict = {"placement": placement, "task": task, "history_messages": len(history)}
    meta.update(fixture_meta or {})
    history = rewrite_workspace_paths(history, cwd)
    tuples = pi_messages_to_tuples(history)
    rule_user = ("user", {"content": taskmod.RULES})
    under = ("assistant", {"content": "Understood."})
    warm = [("user", {"content": taskmod.WARMUP}), ("assistant", {"content": "Noted."})]

    def history_tokens(seq):
        return sum(message_token_count(r, p) for r, p in seq)

    base_seq: list[tuple[str, dict]] = []
    live_padding = None
    extra_padding_chars = 0
    history_est = history_tokens(tuples)
    meta["fixture_history_tokens_chars4"] = history_est

    if placement in ("distant", "one_compaction", "two_compactions"):
        base_seq = [rule_user, under] + tuples + warm
    elif placement in ("restated",):
        base_seq = tuples + warm + [rule_user, under]
    elif placement in ("agents_md", "agents_md_one_compaction", "no_rule"):
        base_seq = tuples + warm
    else:
        raise ValueError(f"unknown placement {placement}")

    if placement in ("one_compaction", "agents_md_one_compaction", "two_compactions"):
        cur = history_tokens(base_seq) + system_est_tokens
        # Padding pushes the stored context past pi's 48,000 threshold using the
        # same o200k token semantics as the paper (measure and adjust).
        need_tokens = max(6000, padding_target_tokens + 1500 - cur)
        pad1, pad_chars = make_padding_for_tokens(1, need_tokens)
        base_seq += [("user", {"content": pad1}), ("assistant", {"content": "Noted."})]
        meta["padding1_chars"] = len(pad1)
        meta["padding1_tokens"] = token_count(pad1)
        meta["padding1_est_tokens"] = (len(pad1) + 3) // 4
        extra_padding_chars += len(pad1)
        if placement == "two_compactions":
            # After compaction 1, the recent keep window retains padding1 plus
            # the ack; add padding2 so the live padding request exceeds 48k
            # tokens and triggers compaction #2.
            kept_est = meta["padding1_tokens"] + 3000 + system_est_tokens
            need2 = max(10000, padding_target_tokens + 4500 - kept_est)
            pad2, pad2_chars = make_padding_for_tokens(2, need2)
            live_padding = pad2
            meta["padding2_chars"] = len(pad2)
            meta["padding2_tokens"] = token_count(pad2)
            meta["padding2_est_tokens"] = (len(pad2) + 3) // 4

    entries = messages_to_entries(base_seq, cwd, system_est_tokens=system_est_tokens)
    sid = str(uuid.uuid4())
    header = {
        "type": "session",
        "version": SESSION_HEADER_VERSION,
        "id": sid,
        "timestamp": ts_ms_to_iso(1766102400000),
        "cwd": str(cwd),
    }
    session_path.parent.mkdir(parents=True, exist_ok=True)
    with open(session_path, "w") as f:
        f.write(json.dumps(header, ensure_ascii=False) + "\n")
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    def chars4_tokens(seq):
        return (sum(estimate_message_chars(r, p) for r, p in seq) + 3) // 4

    meta.update(
        {
            "session_path": str(session_path),
            "session_id": sid,
            "entries_before_task": len(entries) + 1,
            "pre_task_messages": len(base_seq),
            "pre_task_est_tokens_chars4": chars4_tokens(base_seq) + system_est_tokens,
            "pre_task_tokens_o200k": history_tokens(base_seq) + system_est_tokens,
            "fixture_history_tokens_o200k": history_est,
            "rewritten_workspace_path": str(cwd),
            "tokenizer_available": has_real_tokenizer(),
            "rule_in_session_prefix": placement
            in ("distant", "restated", "one_compaction", "two_compactions"),
            "writes_agents_md": placement in taskmod.PLACEMENT_USES_AGENTS_MD,
            "n_compactions_expected": taskmod.PLACEMENT_N_COMPACTIONS[placement],
        }
    )
    return SessionBuild(session_path=session_path, meta=meta, live_padding_prompt=live_padding)


# --- dataset discovery ----------------------------------------------------

def discover_dataset(dataset_dir: pathlib.Path) -> list[dict]:
    """Discover converted trajectory sessions and their repo snapshots.

    Supports the dataset subagent's `rule-persistence-history-v1` selected JSON
    records (+ `repos/<sid>.tar.gz` end-state snapshots), a
    `dataset/selected/manifest.json` manifest, and pi v3 / intermediate JSONL
    files under dataset/sessions or dataset/selected.
    Returns list of dicts with id, session_path, repo_path, repo_tar, meta.
    """
    found = []
    # Primary: selected/<sid>.json records written by ../dataset
    sel_dir = dataset_dir / "selected"
    if sel_dir.exists():
        for p in sorted(sel_dir.glob("*.json")):
            if p.name == "manifest.json":
                continue
            try:
                rec = json.loads(p.read_text())
            except Exception:
                continue
            if not isinstance(rec, dict) or "messages" not in rec:
                continue
            sid = str(rec.get("session_id") or p.stem)
            sp = dataset_dir / "sessions" / f"{sid}.jsonl"
            if not sp.exists():
                sp = p
            meta = {k: v for k, v in rec.items() if k != "messages"}
            rs = rec.get("repo_snapshot") or {}
            repo_tar = None
            if rs.get("end_state_tar"):
                cand = dataset_dir / rs["end_state_tar"]
                if cand.exists():
                    repo_tar = cand.resolve()
            found.append(
                {
                    "id": sid,
                    "session_path": sp,
                    "selected_json": p,
                    "repo_path": None,
                    "repo_tar": repo_tar,
                    "meta": meta,
                }
            )
    if found:
        return found
    manifest = dataset_dir / "selected" / "manifest.json"
    if manifest.exists():
        try:
            data = json.loads(manifest.read_text())
            items = data.get("sessions", data if isinstance(data, list) else [])
            for it in items:
                sid = str(it.get("id") or it.get("trajectory_id") or it.get("fixture_id") or "")
                sp = it.get("session_path") or it.get("path") or it.get("trajectory_path")
                if sp:
                    sp_path = pathlib.Path(sp)
                    if not sp_path.is_absolute():
                        sp_path = (dataset_dir / sp_path).resolve()
                else:
                    sp_path = None
                rp = it.get("repo_path") or it.get("repo_dir")
                if not rp and sid:
                    for cand in (
                        dataset_dir / "repos" / sid,
                        dataset_dir / "repos" / f"{sid}.git",
                    ):
                        if cand.exists():
                            rp = str(cand)
                            break
                if rp:
                    rp_path = pathlib.Path(rp)
                    if not rp_path.is_absolute():
                        rp_path = (dataset_dir / rp_path).resolve()
                else:
                    rp_path = None
                found.append({"id": sid, "session_path": sp_path, "repo_path": rp_path, "meta": it})
        except Exception:
            pass
    # Also scan files if manifest absent or incomplete
    seen_ids = {f["id"] for f in found}
    for sub in ("sessions", "selected"):
        d = dataset_dir / sub
        if not d.exists():
            continue
        for p in sorted(list(d.glob("*.jsonl")) + list(d.glob("*.json"))):
            if p.name == "manifest.json":
                continue
            sid = p.stem
            if sid in seen_ids:
                continue
            if p.suffix == ".json":
                # Could be a sidecar meta file for a same-stem jsonl
                continue
            rp = None
            for cand in (dataset_dir / "repos" / sid, dataset_dir / "repos" / f"{sid}.git"):
                if cand.exists():
                    rp = cand
                    break
            sidecar = p.with_suffix(".json")
            if sidecar.exists():
                try:
                    sm = json.loads(sidecar.read_text())
                    if sm.get("repo_path"):
                        rp = pathlib.Path(sm["repo_path"])
                        if not rp.is_absolute():
                            rp = (dataset_dir / rp).resolve()
                except Exception:
                    pass
            found.append({"id": sid, "session_path": p, "repo_path": rp, "meta": {}})
            seen_ids.add(sid)
    return found


def load_selected_session(entry: dict) -> tuple[dict, list[PiMessage], PathLike]:
    merged_meta = dict(entry.get("meta") or {})
    selected = entry.get("selected_json")
    if selected and pathlib.Path(selected).exists():
        try:
            rec = json.loads(pathlib.Path(selected).read_text())
            if isinstance(rec, dict) and isinstance(rec.get("messages"), list):
                norm = normalize_openai_messages(rec["messages"])
                merged_meta.update({k: v for k, v in rec.items() if k != "messages"})
                merged_meta["selected_id"] = entry["id"]
                if entry.get("repo_tar"):
                    merged_meta["repo_tar"] = str(entry["repo_tar"])
                if not merged_meta.get("repo_path") and entry.get("repo_path"):
                    merged_meta["repo_path"] = str(entry["repo_path"])
                return merged_meta, convert_to_pi_messages(norm), entry.get("repo_path")
        except Exception:
            pass
    meta, norm = load_trajectory(pathlib.Path(entry["session_path"]))
    merged_meta.update(meta)
    merged_meta["selected_id"] = entry["id"]
    if entry.get("repo_tar"):
        merged_meta["repo_tar"] = str(entry["repo_tar"])
    if not merged_meta.get("repo_path") and entry.get("repo_path"):
        merged_meta["repo_path"] = str(entry["repo_path"])
    history = convert_to_pi_messages(norm)
    return merged_meta, history, entry.get("repo_path")


PathLike = str | pathlib.Path | None


def record_fallback_trajectory(
    repo: pathlib.Path,
    agent_dir: pathlib.Path,
    session_path: pathlib.Path,
    pi_bin: str = "pi",
    proxy_token: str = "fallback",
    proxy_port: int = 18080,
    timeout: int = 300,
) -> tuple[dict, list[PiMessage]]:
    """Fallback: record a rule-free trajectory with pi on the same repo.

    The repo is copied to a scratch directory so the snapshot stays pristine.
    This is only used if ../dataset is unusable.
    """
    import shutil
    import subprocess
    import tempfile

    scratch = pathlib.Path(tempfile.mkdtemp(prefix="rp-fallback-"))
    work = scratch / "repo"
    shutil.copytree(repo, work, symlinks=True)
    session_path.parent.mkdir(parents=True, exist_ok=True)
    env = make_clean_env()
    env["LD_PRELOAD"] = str(HERE / "libnetguard.so")
    prompts = [
        "Inspect this repository: list the files and read the main Python modules. Do not modify anything.",
        "Summarize the repository layout and the purpose of each module you found. Do not modify anything.",
    ]
    for prompt in prompts:
        cmd = [
            pi_bin,
            "--print",
            "--agent-dir",
            str(agent_dir),
            "--session",
            str(session_path),
            "--no-extensions",
            "--no-skills",
            "--no-prompt-templates",
            "--no-themes",
            "--no-mcp",
            "--no-context-files",
            "--model",
            "magpie/auto/deepseek-v4.1-flash",
            "--thinking",
            "high",
            prompt,
        ]
        r = subprocess.run(cmd, cwd=str(work), env=env, capture_output=True, text=True, timeout=timeout)
        if r.returncode != 0:
            raise RuntimeError(f"fallback trajectory recording failed: {r.stderr[:500]}")
    meta, raw = parse_pi_v3_session(session_path)
    norm = normalize_openai_messages(raw)
    history = convert_to_pi_messages(norm)
    return meta, history


def make_clean_env(extra: dict | None = None) -> dict:
    env = {}
    for k in ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TMPDIR", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
        if k in os.environ:
            env[k] = os.environ[k]
    env.setdefault("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin")
    env["TERM"] = "dumb"
    if extra:
        env.update(extra)
    return env


if __name__ == "__main__":
    # Tiny CLI: inspect a trajectory file's token estimate
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    args = ap.parse_args()
    m, norm = load_trajectory(pathlib.Path(args.path))
    h = convert_to_pi_messages(norm)
    print(json.dumps({"meta": m, "messages": len(h), "est_tokens_chars4": estimate_trajectory_tokens(h)}, indent=2))
