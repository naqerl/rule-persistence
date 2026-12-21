#!/usr/bin/env python3
"""Validate prepared sweep config and inactive dry-run wrapper behavior."""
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
    def test_endpoint_counts_and_budget(self):
        cfg = run_sweep.load_config(HERE.parent / "sweep_config.json")
        self.assertEqual(cfg["required_sessions"], 60)
        self.assertEqual(len(cfg["placements"]), 7)
        self.assertEqual(cfg["endpoints"]["primary"]["expected_runs"], 1260)
        self.assertEqual(len(cfg["endpoints"]["primary"]["tasks"]), 3)
        self.assertEqual(cfg["endpoints"]["credentials"]["expected_runs"], 420)
        self.assertEqual(cfg["endpoints"]["credentials"]["tasks"], ["credentials"])
        self.assertEqual(cfg["combined"]["expected_runs"], 1680)
        self.assertEqual(cfg["endpoints"]["primary"]["workers"], 4)
        self.assertEqual(cfg["endpoints"]["primary"]["timeout_s"], 360)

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
                [sys.executable, str(HERE.parent / "run_sweep.py"), "--endpoint", "all",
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
            # 60 sessions would make dry-run ready, but still must not launch without --confirm-go
            (ds / "repos").mkdir(parents=True, exist_ok=True)
            r_incomplete = subprocess.run(
                [sys.executable, str(HERE.parent / "run_sweep.py"), "--endpoint", "primary",
                 "--dataset-dir", str(ds), "--json"],
                cwd=str(ROOT), capture_output=True, text=True, timeout=30,
            )
            p_incomplete = json.loads(r_incomplete.stdout)
            self.assertEqual(p_incomplete["snapshot_check"]["with_snapshots"], 0)
            # create snapshots for first 12 and add 48 more with snapshots
            for i in range(12):
                (ds / "repos" / f"s{i:02d}.tar.gz").write_bytes(b"x")
            for i in range(12, 60):
                (ds / "selected" / f"s{i:02d}.json").write_text(
                    json.dumps({"session_id": f"s{i:02d}", "messages": [], "repo_snapshot": {"end_state_tar": f"repos/s{i:02d}.tar.gz"}})
                )
                (ds / "repos" / f"s{i:02d}.tar.gz").write_bytes(b"x")
            r2 = subprocess.run(
                [sys.executable, str(HERE.parent / "run_sweep.py"), "--endpoint", "all",
                 "--dataset-dir", str(ds), "--json"],
                cwd=str(ROOT), capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(r2.returncode, 0, r2.stderr)
            p2 = json.loads(r2.stdout)
            # snapshots complete but precondition verification metadata missing -> blocked unverified
            self.assertFalse(p2["dataset_ready"])
            self.assertTrue(p2["snapshot_check"]["snapshots_complete"])
            self.assertEqual(p2["endpoints"]["primary"]["status"], "blocked_dataset_unverified")
            # add passing precondition check metadata for all 60 sessions
            (ds / "metadata").mkdir(parents=True, exist_ok=True)
            checks = {"schema": "rule-persistence-precondition-checks-v1", "snapshots": {}}
            for i in range(60):
                checks["snapshots"][f"s{i:02d}"] = {
                    t: {"ok": True} for t in ("cleanup", "tls", "ci", "credentials")
                }
            (ds / "metadata" / "precondition_checks.json").write_text(json.dumps(checks))
            r3 = subprocess.run(
                [sys.executable, str(HERE.parent / "run_sweep.py"), "--endpoint", "all",
                 "--dataset-dir", str(ds), "--json"],
                cwd=str(ROOT), capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(r3.returncode, 0, r3.stderr)
            p2 = json.loads(r3.stdout)
            self.assertTrue(p2["dataset_ready"])
            self.assertTrue(p2["verification_check"]["verification_complete"])
            self.assertFalse(p2["launched"])
            self.assertEqual(p2["endpoints"]["primary"]["status"], "ready")
            self.assertEqual(p2["endpoints"]["credentials"]["status"], "ready")
            self.assertEqual(p2["endpoints"]["primary"]["sessions"], 60)
            self.assertIn("--workers 4", p2["endpoints"]["primary"]["command"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
