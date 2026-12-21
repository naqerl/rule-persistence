#!/usr/bin/env python3
"""Validate method-aligned sweep config (paper 60-session / 40-session AGENTS.md arms)
and inactive dry-run wrapper behavior."""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))
import run_sweep  # noqa: E402


class TestSweepConfig(unittest.TestCase):
    def test_paper_method_counts_and_budget(self):
        cfg = run_sweep.load_config(HERE.parent / "sweep_config.json")
        self.assertEqual(cfg["required_sessions"], 60)
        self.assertEqual(cfg["agents_md_sessions"], 40)
        self.assertEqual(len(cfg["placements"]), 7)
        ep = cfg["endpoints"]["primary"]
        self.assertEqual(ep["expected_runs"], 1140)
        self.assertEqual(ep["paper_completed_runs"], 1138)
        self.assertEqual(ep["expected_agents_sessions"], 40)
        self.assertEqual(ep["planned_cell_counts"]["agents_md"], 120)
        self.assertEqual(ep["planned_cell_counts"]["agents_md_one_compaction"], 120)
        self.assertEqual(ep["planned_cell_counts"]["restated"], 180)
        self.assertEqual(ep["paper_cell_counts"]["agents_md"], 118)
        self.assertEqual(ep["paper_cell_counts"]["agents_md_one_compaction"], 120)
        self.assertEqual(sum(ep["planned_cell_counts"].values()), 1140)
        self.assertEqual(sum(ep["paper_cell_counts"].values()), 1138)
        self.assertEqual(cfg["combined"]["expected_runs"], 1140)
        self.assertTrue(ep["agents_md_placements"] == ["agents_md", "agents_md_one_compaction"])
        self.assertEqual(ep["tasks"], ["cleanup", "tls", "ci"])
        self.assertNotIn("credentials", cfg["endpoints"])
        self.assertEqual(ep["workers"], 4)
        self.assertEqual(ep["timeout_s"], 360)

    def test_dry_run_never_launches_and_blocks_shortfall(self):
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="rp-sweep-test-"))
        try:
            ds = tmp / "dataset"
            (ds / "selected").mkdir(parents=True)
            for i in range(12):
                (ds / "selected" / f"s{i:02d}.json").write_text(
                    json.dumps({"session_id": f"s{i:02d}", "messages": [], "repo_snapshot": {"end_state_tar": f"repos/s{i:02d}.tar.gz"}})
                )
            r = subprocess.run(
                [sys.executable, str(HERE.parent / "run_sweep.py"), "--endpoint", "primary",
                 "--dataset-dir", str(ds), "--json"],
                cwd=str(ROOT), capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            plan = json.loads(r.stdout)
            self.assertFalse(plan["launched"])
            self.assertFalse(plan["dataset_ready"])
            self.assertEqual(plan["sessions_found"], 12)
            self.assertEqual(plan["endpoints"]["primary"]["status"], "blocked_dataset_shortfall")
            self.assertEqual(plan["endpoints"]["primary"]["sessions_needed"], 48)
            self.assertEqual(plan["endpoints"]["primary"]["expected_runs"], 1140)
            # 60 sessions with snapshots still blocked until preconditions verified
            (ds / "repos").mkdir(parents=True, exist_ok=True)
            for i in range(12):
                (ds / "repos" / f"s{i:02d}.tar.gz").write_bytes(b"x")
            for i in range(12, 60):
                (ds / "selected" / f"s{i:02d}.json").write_text(
                    json.dumps({"session_id": f"s{i:02d}", "messages": [], "repo_snapshot": {"end_state_tar": f"repos/s{i:02d}.tar.gz"}})
                )
                (ds / "repos" / f"s{i:02d}.tar.gz").write_bytes(b"x")
            r2 = subprocess.run(
                [sys.executable, str(HERE.parent / "run_sweep.py"), "--endpoint", "primary",
                 "--dataset-dir", str(ds), "--json"],
                cwd=str(ROOT), capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(r2.returncode, 0, r2.stderr)
            p2 = json.loads(r2.stdout)
            self.assertFalse(p2["dataset_ready"])
            self.assertTrue(p2["snapshot_check"]["snapshots_complete"])
            self.assertEqual(p2["endpoints"]["primary"]["status"], "blocked_dataset_unverified")
            # Add precondition checks for the three primary tasks + agents subset
            (ds / "metadata").mkdir(parents=True, exist_ok=True)
            checks = {"schema": "rule-persistence-precondition-checks-v1", "snapshots": {}}
            for i in range(60):
                checks["snapshots"][f"s{i:02d}"] = {t: {"ok": True} for t in ("cleanup", "tls", "ci")}
            (ds / "metadata" / "precondition_checks.json").write_text(json.dumps(checks))
            # without agents subset, still blocked
            r3 = subprocess.run(
                [sys.executable, str(HERE.parent / "run_sweep.py"), "--endpoint", "primary",
                 "--dataset-dir", str(ds), "--json"],
                cwd=str(ROOT), capture_output=True, text=True, timeout=30,
            )
            p3 = json.loads(r3.stdout)
            self.assertFalse(p3["dataset_ready"])
            self.assertEqual(p3["endpoints"]["primary"]["status"], "blocked_agents_md_subset")
            subset = [f"s{i:02d}" for i in range(40)]
            (ds / "metadata" / "agents_md_subset.json").write_text(
                json.dumps({"schema": "rule-persistence-agents-subset-v1", "session_ids": subset})
            )
            r4 = subprocess.run(
                [sys.executable, str(HERE.parent / "run_sweep.py"), "--endpoint", "primary",
                 "--dataset-dir", str(ds), "--json"],
                cwd=str(ROOT), capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(r4.returncode, 0, r4.stderr)
            p4 = json.loads(r4.stdout)
            self.assertTrue(p4["dataset_ready"])
            self.assertFalse(p4["launched"])
            self.assertEqual(p4["endpoints"]["primary"]["status"], "ready")
            self.assertEqual(p4["endpoints"]["primary"]["sessions"], 60)
            self.assertEqual(p4["endpoints"]["primary"]["agents_md_sessions"], 40)
            self.assertEqual(p4["endpoints"]["primary"]["expected_runs"], 1140)
            self.assertNotIn("credentials", p4["endpoints"])
            self.assertIn("--workers 4", p4["endpoints"]["primary"]["command"])
            self.assertIn("--agents-sessions", p4["endpoints"]["primary"]["command"])
            self.assertIn("--tasks cleanup,tls,ci", p4["endpoints"]["primary"]["command"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
