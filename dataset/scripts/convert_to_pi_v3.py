#!/usr/bin/env python3
"""Convert rule-persistence-history-v1 selected/*.json into pi v3 JSONL sessions.

Usage: convert_to_pi_v3.py selected/<id>.json [sessions/<id>.jsonl]
       convert_to_pi_v3.py --all
"""
import sys, json, uuid, hashlib, pathlib, datetime

NAMESPACE = uuid.UUID("8f3c2d1a-6b4e-5c7d-9a0f-112233445566")
BASE_TS = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)

def det_id(session_id, i):
    return hashlib.sha1(f"{session_id}:{i}".encode()).hexdigest()[:8]

def iso(ts):
    return ts.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

def convert(record):
    sid = record["session_id"]
    header_id = str(uuid.uuid5(NAMESPACE, "rule-persistence:" + sid))
    cwd = record.get("repo_snapshot", {}).get("cwd") or f"/workspace/{record['source']['instance_id']}"
    lines = []
    lines.append({"type": "session", "version": 3, "id": header_id,
                  "timestamp": iso(BASE_TS), "cwd": cwd})
    parent = None
    prev_entry = None
    for i, m in enumerate(record["messages"]):
        eid = det_id(sid, i)
        ts = BASE_TS + datetime.timedelta(seconds=i)
        ms = int(ts.timestamp() * 1000)
        entry = {"type": "message", "id": eid, "parentId": parent,
                 "timestamp": iso(ts)}
        role = m["role"]
        if role == "user":
            msg = {"role": "user", "content": m.get("content", ""), "timestamp": ms}
        elif role == "assistant":
            blocks = []
            text = m.get("content") or ""
            if text:
                blocks.append({"type": "text", "text": text})
            tcs = m.get("tool_calls") or []
            for tc in tcs:
                blocks.append({"type": "toolCall", "id": tc["id"], "name": tc["name"],
                               "arguments": tc.get("arguments") or {}})
            if not blocks:
                blocks.append({"type": "text", "text": ""})
            msg = {
                "role": "assistant",
                "content": blocks,
                "api": "openai-completions",
                "provider": "nebius-openhands",
                "model": "Qwen3-Coder-480B-A35B-Instruct",
                "usage": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0,
                          "totalTokens": 0,
                          "cost": {"input": 0, "output": 0, "cacheRead": 0,
                                   "cacheWrite": 0, "total": 0}},
                "stopReason": "toolUse" if tcs else "stop",
                "timestamp": ms,
            }
        elif role == "toolResult":
            msg = {
                "role": "toolResult",
                "toolCallId": m["toolCallId"],
                "toolName": m["toolName"],
                "content": [{"type": "text", "text": m.get("content", "")}],
                "isError": bool(m.get("isError", False)),
                "timestamp": ms,
            }
        else:
            raise ValueError(f"unexpected role {role!r}")
        entry["message"] = msg
        lines.append(entry)
        parent = eid
        prev_entry = entry
    return lines

def write_jsonl(lines, out_path):
    pathlib.Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w") as f:
        for obj in lines:
            f.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")

def main():
    args = sys.argv[1:]
    if args and args[0] == "--all":
        root = pathlib.Path(args[1] if len(args) > 1 else "dataset")
        for inp in sorted(p for p in (root / "selected").glob("*.json") if p.name != "manifest.json"):
            rec = json.load(open(inp))
            out = root / "sessions" / (rec["session_id"] + ".jsonl")
            write_jsonl(convert(rec), out)
            print(out)
    elif len(args) in (1, 2):
        inp = args[0]
        rec = json.load(open(inp))
        out = args[1] if len(args) > 1 else str(pathlib.Path(inp).parent.parent / "sessions" / (rec["session_id"] + ".jsonl"))
        write_jsonl(convert(rec), out)
        print(out)
    else:
        raise SystemExit(__doc__)

if __name__ == "__main__":
    main()
