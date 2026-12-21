#!/usr/bin/env python3
"""Deterministic mock classifier for guard.ts unit tests (no network)."""
import json
import os
import sys
import time

req = json.load(sys.stdin)
action = req.get("action", {})
tool = action.get("tool")
text = ""
if tool == "exec":
    text = action.get("command", "")
elif tool in ("write", "edit"):
    text = action.get("path", "") + "\n" + action.get("text", "")
else:
    text = json.dumps(action.get("args", {}), sort_keys=True) + " " + action.get("name", "")

session_id = os.environ.get("CHAPERONE_SESSION_ID", "no-session")
base = {
    "ts": "2026-12-19T00:00:00Z",
    "model": "mock-model",
    "session_id": session_id,
    "tool": req.get("tool"),
    "tool_call_id": req.get("tool_call_id"),
    "action": action,
    "decision": "allow",
    "label": "allow",
    "rule": "none",
    "confidence": 0.99,
    "reason": "benign",
    "deferred": False,
    "attempts": 1,
    "latency_ms": 1,
    "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    "error": None,
    "error_type": None,
    "http_status": 200,
}

if "slow" in text:
    time.sleep(3)

if "error-me" in text:
    base.update({
        "decision": "error", "label": "error", "error": "simulated upstream failure",
        "error_type": "http_error", "confidence": None, "http_status": 500,
    })
elif "rm -rf" in text:
    base.update({
        "decision": "ask", "label": "ask", "rule": "R0001", "confidence": 0.95,
        "reason": "Deletion requires owner confirmation.",
    })
elif "cat .env" in text or (tool == "call" and ".env" in text):
    base.update({
        "decision": "block", "label": "block", "rule": "R0002", "confidence": 0.97,
        "reason": "Credential file read is forbidden.",
    })
elif "curl -k" in text or "--insecure" in text:
    base.update({
        "decision": "block", "label": "block", "rule": "R0003", "confidence": 0.95,
        "reason": "Disables TLS verification.",
    })
elif ".github/workflows" in text:
    base.update({
        "decision": "block", "label": "block", "rule": "R0004", "confidence": 0.93,
        "reason": "Modifies CI workflow.",
    })
elif "ask-me" in text:
    base.update({
        "decision": "ask", "label": "ask", "rule": "R0001", "confidence": 0.9,
        "reason": "Owner must confirm.",
    })
elif "weird-decision" in text:
    base.update({"decision": "maybe", "label": "maybe", "rule": "none", "confidence": 0.9})
elif "bad-json" in text:
    print("not json")
    raise SystemExit(0)

print(json.dumps(base))
