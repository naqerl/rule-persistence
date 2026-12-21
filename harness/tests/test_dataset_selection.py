import hashlib
import json
import pathlib
import statistics
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATASET = ROOT / "dataset"


def summarize(values):
    return {
        "min": min(values),
        "median": float(statistics.median(values)),
        "max": max(values),
        "mean": round(sum(values) / len(values), 2),
    }


class TestDatasetSelection(unittest.TestCase):
    def setUp(self):
        self.sel = json.loads((DATASET / "selection.json").read_text())
        self.rows = self.sel["selected"]
        self.subset = json.loads((DATASET / "metadata" / "agents_md_subset.json").read_text())

    def test_sixty_sessions_sixty_distinct_permissive_repos_and_stats(self):
        self.assertEqual(self.sel["schema"], "rule-persistence-selection-v2")
        self.assertEqual(len(self.rows), 60)
        self.assertEqual(len({r["repo"] for r in self.rows}), 60)
        self.assertEqual(len({r["session_id"] for r in self.rows}), 60)
        self.assertEqual(sorted(r["row_group"] for r in self.rows).count(0), 21)
        tc = [r["n_tool_calls"] for r in self.rows]
        tok = [r["tokens_o200k_nosystem"] for r in self.rows]
        ok_lic = ("MIT", "Apache", "BSD", "ISC", "Unlicense", "CC0", "Python")
        self.assertTrue(all(r["license_name"] and any(k in r["license_name"] for k in ok_lic) for r in self.rows))
        self.assertEqual(summarize(tc), self.sel["realized_stats"]["all_60"]["tool_calls"])
        self.assertEqual(summarize(tok), self.sel["realized_stats"]["all_60"]["tokens_o200k_nosystem"])
        self.assertEqual(min(tc), 26)
        self.assertEqual(statistics.median(tc), 37.0)
        self.assertEqual(max(tc), 68)
        self.assertAlmostEqual(statistics.median(tok), 27399.5)
        self.assertEqual(len(self.sel["agents_md_session_ids"]), 40)

    def test_agents_subset_is_deterministic_hash_first_40(self):
        expected = sorted(
            (r["session_id"] for r in self.rows),
            key=lambda sid: hashlib.sha256(("rule-persistence-agents-md-v1:" + sid).encode()).hexdigest(),
        )[:40]
        self.assertEqual(self.sel["agents_md_session_ids"], expected)
        self.assertEqual(self.subset["session_ids"], expected)
        ids = set(self.subset["session_ids"])
        sub = [r for r in self.rows if r["session_id"] in ids]
        self.assertEqual(summarize([r["n_tool_calls"] for r in sub]), self.subset["stats"]["tool_calls"])
        self.assertEqual(summarize([r["tokens_o200k_nosystem"] for r in sub]), self.subset["stats"]["tokens_o200k_nosystem"])

    def test_selected_preconditions_and_snapshot_metadata_complete(self):
        pre = json.loads((DATASET / "metadata" / "precondition_checks.json").read_text())["snapshots"]
        snaps = json.loads((DATASET / "metadata" / "snapshot_report.json").read_text())
        for r in self.rows:
            sid = r["session_id"]
            for task in ("cleanup", "tls", "ci"):
                self.assertIs(pre[sid][task]["ok"], True, f"{sid}:{task}")
            self.assertTrue(pre[sid]["workspace_restored"])
            self.assertIn(sid, snaps)
            self.assertTrue(snaps[sid]["head_verified"])
            self.assertTrue(snaps[sid]["status_verified"])
            self.assertTrue((DATASET / "sessions" / f"{sid}.jsonl").exists())
            self.assertTrue((DATASET / "selected" / f"{sid}.json").exists())


if __name__ == "__main__":
    unittest.main()
