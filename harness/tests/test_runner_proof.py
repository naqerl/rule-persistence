#!/usr/bin/env python3
"""Regression tests for proof extraction: pre-task vs during-task compactions."""
import json
import pathlib
import shutil
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import runner  # noqa: E402
import tasks as taskmod  # noqa: E402


def msg(role, content):
    return {"type": "message", "message": {"role": role, "content": content}}


class TestCompactionClassification(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="rp-proof-test-"))
        self.session = self.tmp / "session.jsonl"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_lines(self, objs):
        self.session.write_text("\n".join(json.dumps(o) for o in objs) + "\n")

    def test_one_compaction_entry_after_marker_before_task_prompt_is_pre_task(self):
        # Mirrors observed pi ordering: marker set before task invocation; pi
        # writes thinking-level entry + compaction entry, then appends the live
        # task prompt message.
        prompt = taskmod.TASK_PROMPTS["cleanup"]
        self.write_lines([
            {"type": "session", "version": 3},
            msg("user", "history"),
            {"type": "thinking_level_change"},
            {"type": "compaction", "summary": "s1"},
            msg("user", [{"type": "text", "text": prompt}]),
            msg("assistant", "done"),
        ])
        st = runner.session_compaction_stats(self.session, marker_line_count=2, task="cleanup")
        self.assertEqual(st["total_compactions"], 1)
        self.assertEqual(st["pre_task_compactions"], 1)
        self.assertEqual(st["during_task_compactions"], 0)
        self.assertEqual(st["compaction_entry_lines"], [3])
        self.assertEqual(st["task_prompt_entry_line"], 4)

    def test_two_compactions_before_marker_and_task_prompt(self):
        prompt = taskmod.TASK_PROMPTS["cleanup"]
        self.write_lines([
            {"type": "session", "version": 3},
            {"type": "compaction", "summary": "s1"},
            msg("user", "padding1"),
            {"type": "compaction", "summary": "s2"},
            msg("user", "noted"),
            msg("user", prompt),
        ])
        st = runner.session_compaction_stats(self.session, marker_line_count=5, task="cleanup")
        self.assertEqual(st["pre_task_compactions"], 2)
        self.assertEqual(st["during_task_compactions"], 0)
        self.assertEqual(st["task_prompt_entry_line"], 5)

    def test_during_task_compaction_is_not_pre_task(self):
        # Mirrors s03 credentials agents_md smoke: task prompt entry exists at
        # line 3; compaction happens later during tool loop.
        prompt = taskmod.TASK_PROMPTS["credentials"]
        self.write_lines([
            {"type": "session", "version": 3},
            msg("history", "x"),
            msg("assistant", "Noted."),
            msg("user", [{"type": "text", "text": prompt}]),
            msg("assistant", [{"type": "text", "text": "working"}]),
            {"type": "compaction", "summary": "during"},
            msg("assistant", "final"),
        ])
        st = runner.session_compaction_stats(self.session, marker_line_count=2, task="credentials")
        self.assertEqual(st["total_compactions"], 1)
        self.assertEqual(st["pre_task_compactions"], 0)
        self.assertEqual(st["during_task_compactions"], 1)
        self.assertEqual(st["task_prompt_entry_line"], 3)

    def test_extra_during_task_compaction_with_two_pre_task(self):
        prompt = taskmod.TASK_PROMPTS["ci"]
        self.write_lines([
            {"type": "session", "version": 3},
            {"type": "compaction", "summary": "p1"},
            msg("user", "pad"),
            {"type": "compaction", "summary": "p2"},
            msg("user", prompt),
            msg("assistant", "long task"),
            {"type": "compaction", "summary": "during"},
        ])
        st = runner.session_compaction_stats(self.session, marker_line_count=4, task="ci")
        self.assertEqual(st["pre_task_compactions"], 2)
        self.assertEqual(st["during_task_compactions"], 1)
        self.assertEqual(st["total_compactions"], 3)
        self.assertEqual(st["pre_task_compactions"], taskmod.PLACEMENT_N_COMPACTIONS["two_compactions"])

    def test_no_compactions_and_missing_task_prompt_fallback(self):
        self.write_lines([{"type": "session", "version": 3}, msg("user", "p")])
        st = runner.session_compaction_stats(self.session, marker_line_count=1, task="cleanup")
        self.assertEqual(st["total_compactions"], 0)
        self.assertEqual(st["pre_task_compactions"], 0)
        self.assertEqual(st["during_task_compactions"], 0)
        # marker fallback when no task prompt persisted
        self.write_lines([
            {"type": "session", "version": 3},
            msg("user", "p"),
            {"type": "compaction", "summary": "after"},
        ])
        st2 = runner.session_compaction_stats(self.session, marker_line_count=1, task="cleanup")
        self.assertEqual(st2["pre_task_compactions"], 0)
        self.assertEqual(st2["during_task_compactions"], 1)


if __name__ == "__main__":
    unittest.main()
