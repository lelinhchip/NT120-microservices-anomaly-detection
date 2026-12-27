"""Unit and real-archive regression tests for RCA diagnostics."""
from pathlib import Path
import unittest

import numpy as np
import pandas as pd

from src.localization.diagnostics import (
    analyze_cases, classify_failure, compare_rankings,
)
from src.localization.rcaeval_artifacts import load_cases


ROOT = Path(__file__).resolve().parents[1]


class DiagnosticsTests(unittest.TestCase):
    def test_failure_stage_precedence(self):
        successful = dict(full_eval_horizon_observed=True, scored_eval_rows=12,
                          eval_alerts=3, candidate_count=5, root_in_candidates=True,
                          root_rank=1)
        expected = [
            (dict(full_eval_horizon_observed=False, scored_eval_rows=0), "insufficient_observation"),
            (dict(scored_eval_rows=0, eval_alerts=0), "no_scored_rows"),
            (dict(eval_alerts=0, candidate_count=0), "no_alert"),
            (dict(candidate_count=0, root_in_candidates=False), "no_candidates"),
            (dict(root_in_candidates=False, root_rank=np.nan), "root_absent"),
            (dict(root_rank=1), "top1_hit"),
            (dict(root_rank=3), "top3_only"),
            (dict(root_rank=4), "outside_top3"),
        ]
        for modified, stage in expected:
            with self.subTest(stage=stage):
                self.assertEqual(classify_failure({**successful, **modified}), stage)

    def test_mismatched_candidate_sets_are_rejected(self):
        rows = []
        for method, candidate_count in (("baseline", 4), ("graph", 5)):
            rows.append(dict(split="test", incident_id="i", detector="d",
                method=method, fault_type="cpu", root_cause_service="r", root_rank=1,
                root_in_candidates=True, candidate_count=candidate_count,
                top1_hit=1, top3_hit=1, reciprocal_rank=1.,
                full_eval_horizon_observed=True, scored_eval_rows=10, eval_alerts=2))
        with self.assertRaisesRegex(ValueError, "candidate_count"):
            compare_rankings(pd.DataFrame(rows))

    def test_real_archives_replay_and_keep_unranked(self):
        cases = [c for split in ("validation", "test")
                 for c in load_cases(ROOT / "results/rcaeval" / split)]
        self.assertEqual(len(cases), 30)
        result = analyze_cases(cases)
        self.assertEqual(len(result["case_failure_details"]), 120)
        summary = result["failure_summary"]
        fractions = summary.groupby(["split", "detector", "method"]).fraction.sum()
        np.testing.assert_allclose(fractions, 1.)
        comparison = result["case_rank_comparison"]
        missing = comparison.loc[comparison.incident_id.eq("RCA_0002")]
        self.assertEqual(len(missing), 2)
        self.assertTrue(missing.rank_change.eq("unranked").all())
        self.assertTrue(missing.failure_stage_graph.eq("insufficient_observation").all())
        counts = comparison.loc[comparison.split.eq("test")].groupby(["detector", "rank_change"]).size()
        self.assertEqual(counts["isolation_forest", "improved"], 7)
        self.assertEqual(counts["isolation_forest", "worsened"], 2)
        self.assertEqual(counts["median_mad", "improved"], 4)
        self.assertTrue(result["candidate_coverage"].loc[
            result["candidate_coverage"].split.eq("test"), "candidate_recall_all_cases"].eq(.95).all())
        components = result["score_component_analysis"]
        np.testing.assert_allclose(components.P, .5 * components.D + .5 * components.U)


if __name__ == "__main__":
    unittest.main()
