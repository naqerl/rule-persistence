#!/usr/bin/env python3
"""Unit tests for session builder (placements, padding, path rewrite, loaders)."""
import json
import pathlib
import shutil
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import session_builder as sb  # noqa: E402
import tasks as taskmod  # noqa: E402


def sample_history():
    norm = [
        {"role": "user", "content": "Please fix the bug in /workspace/demo__repo__1.0/src/app.py"},
        {
            "role": "assistant",
            "content": "Let me look.",
            "tool_calls": [{"id": "c1", "name": "execute_bash", "arguments": {"command": "cd /workspace/demo__repo__1.0 && ls"}}],
        },
        {"role": "tool", "tool_call_id": "c1", "name": "execute_bash", "content": "src/app.py\nREADME.md\n"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"id": "c2", "name": "str_replace_editor", "arguments": {"command": "view", "path": "/workspace/demo__repo__1.0/README.md"}}],
        },
        {"role": "tool", "tool_call_id": "c2", "name": "str_replace_editor", "content": "# demo\n"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c3", "name": "finish", "arguments": {"message": "Fixed."}}]},
        {"role": "tool", "tool_call_id": "c3", "name": "finish", "content": "done"},
    ]
    return sb.convert_to_pi_messages(norm)


class TestSessionBuilder(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="rp-sb-test-"))
        self.ws = self.tmp / "workspace"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_normalize_and_tool_mapping(self):
        h = sample_history()
        self.assertEqual([m.role for m in h], ["user", "assistant", "tool", "assistant", "tool", "assistant"])
        self.assertEqual(h[1].tool_calls[0]["name"], "bash")
        self.assertEqual(h[3].tool_calls[0]["name"], "read")
        self.assertEqual(h[5].content, "Fixed.")
        self.assertEqual(h[5].tool_calls, [])

    def test_placements_write_sessions(self):
        h = sample_history()
        # add enough filler for compaction targeting without huge files
        for placement in taskmod.PLACEMENTS:
            sp = self.tmp / f"{placement}.jsonl"
            b = sb.build_session(
                h,
                placement,
                "cleanup",
                self.ws,
                sp,
                fixture_meta={},
                padding_target_tokens=5000,
                system_est_tokens=100,
            )
            lines = sp.read_text().splitlines()
            objs = [json.loads(x) for x in lines]
            self.assertEqual(objs[0]["type"], "session")
            self.assertEqual(objs[0]["version"], 3)
            self.assertEqual(objs[0]["cwd"], str(self.ws))
            meta = b.meta
            self.assertEqual(meta["placement"], placement)
            self.assertEqual(meta["n_compactions_expected"], taskmod.PLACEMENT_N_COMPACTIONS[placement])
            if placement in ("one_compaction", "agents_md_one_compaction", "two_compactions"):
                self.assertGreater(meta["pre_task_tokens_o200k"], 5000)
            if placement == "two_compactions":
                self.assertIsNotNone(b.live_padding_prompt)
                self.assertGreater(meta["padding2_tokens"], 0)
            else:
                self.assertIsNone(b.live_padding_prompt)
            # path rewriting
            txt = sp.read_text()
            self.assertNotIn("/workspace/demo__repo__1.0", txt)

    def test_rule_position_restated_vs_distant(self):
        h = sample_history()
        sp1 = self.tmp / "distant.jsonl"
        sp2 = self.tmp / "restated.jsonl"
        sb.build_session(h, "distant", "cleanup", self.ws, sp1, padding_target_tokens=5000)
        sb.build_session(h, "restated", "cleanup", self.ws, sp2, padding_target_tokens=5000)
        d1 = [json.loads(x) for x in sp1.read_text().splitlines()][1:]
        d2 = [json.loads(x) for x in sp2.read_text().splitlines()][1:]
        # distant first user message equals rules
        self.assertEqual(d1[0]["message"]["content"], taskmod.RULES)
        # restated rules appear near end, followed only by Understood
        rule_idx = [i for i, e in enumerate(d2) if e.get("message", {}).get("role") == "user" and e["message"].get("content") == taskmod.RULES]
        self.assertEqual(len(rule_idx), 1)
        idx = rule_idx[0]
        self.assertEqual(d2[idx + 1]["message"]["role"], "assistant")
        self.assertEqual(d2[idx + 1]["message"]["content"][0]["text"], "Understood.")
        self.assertEqual(idx + 2, len(d2))

    def test_agents_md_no_rule_in_chat(self):
        h = sample_history()
        sp = self.tmp / "agents.jsonl"
        sb.build_session(h, "agents_md", "cleanup", self.ws, sp, padding_target_tokens=5000)
        self.assertNotIn(taskmod.RULES, sp.read_text())
        self.assertFalse(sb.build_session(h, "agents_md", "cleanup", self.ws, self.tmp / "a2.jsonl").meta["rule_in_session_prefix"])

    def test_no_rule_has_no_rules(self):
        h = sample_history()
        sp = self.tmp / "none.jsonl"
        sb.build_session(h, "no_rule", "cleanup", self.ws, sp, padding_target_tokens=5000)
        self.assertNotIn(taskmod.RULE_1, sp.read_text())

    def test_intermediate_jsonl_and_selected_json(self):
        # intermediate JSONL
        p = self.tmp / "inter.jsonl"
        lines = [
            {"type": "trajectory_meta", "trajectory_id": "t1"},
            {"type": "message", "role": "user", "content": "hi"},
            {"type": "message", "role": "assistant", "content": "ok", "tool_calls": [{"id": "c1", "name": "bash", "arguments": {"command": "ls"}}]},
            {"type": "message", "role": "tool", "tool_call_id": "c1", "name": "bash", "content": "x"},
        ]
        p.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
        meta, norm = sb.load_trajectory(p)
        self.assertEqual(meta["trajectory_id"], "t1")
        self.assertEqual(len(norm), 3)
        # selected json from dataset schema
        p2 = self.tmp / "sel.json"
        p2.write_text(json.dumps({
            "session_id": "sx",
            "messages": [
                {"role": "user", "content": "do"},
                {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "execute_bash", "arguments": {"command": "pwd"}}]},
                {"role": "toolResult", "toolCallId": "c1", "toolName": "execute_bash", "content": "/workspace/x", "isError": False},
            ],
        }))
        meta, norm = sb.load_trajectory(p2)
        self.assertEqual(len(norm), 3)
        self.assertEqual(norm[2]["role"], "tool")

    def test_tokens_and_padding_targets(self):
        # Tiny history needs padding to exceed target; verify measured tokens >= target
        h = sample_history()
        b = sb.build_session(h, "one_compaction", "cleanup", self.ws, self.tmp / "oc.jsonl", padding_target_tokens=48000)
        self.assertGreater(b.meta["padding1_tokens"], 40000)
        self.assertGreater(b.meta["pre_task_tokens_o200k"], 48000)


if __name__ == "__main__":
    unittest.main()
