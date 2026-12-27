"""Controlled ablation invariants and real-archive result checks."""
from pathlib import Path
import unittest

import numpy as np
import pandas as pd

from src.localization.ablation import (
    evaluate_selected_alpha, rank_ablation, run_alpha_ablation,
    run_component_ablation, select_validation_alpha,
)
from src.localization.rcaeval_artifacts import load_cases

ROOT = Path(__file__).resolve().parents[1]


class AblationTests(unittest.TestCase):
    def test_endpoints_and_ties(self):
        x = pd.DataFrame({
            "service_id": ["z", "a", "b"], "A": [.5, .5, .2],
            "D": [.2, .6, .8], "U": [.2, .6, .8], "P": [.2, .6, .8],
        })
        a = rank_ablation(x, "full", 1.)
        b = rank_ablation(x, "A_only", 1.)
        pd.testing.assert_frame_equal(a, b)
        self.assertEqual(a.service_id.tolist(), ["a", "z", "b"])
        self.assertEqual(rank_ablation(x, "full", 0.).service_id.tolist(), ["b", "a", "z"])
        self.assertTrue(rank_ablation(x.iloc[:0], "full", .6).empty)
        for alpha in (float("nan"), -.1, 1.1):
            with self.assertRaises(ValueError):
                rank_ablation(x, "full", alpha)

    def test_selection_rejects_test(self):
        fake = pd.DataFrame({"split": ["test"], "experiment": ["alpha_sweep"]})
        with self.assertRaisesRegex(ValueError, "validation"):
            select_validation_alpha(fake)

    def test_real_controlled_ablation(self):
        validation = list(load_cases(ROOT / "results/rcaeval/validation"))
        test = list(load_cases(ROOT / "results/rcaeval/test"))
        with self.assertRaisesRegex(ValueError, "validation"):
            run_alpha_ablation(test)
        details, metrics = run_alpha_ablation(validation)
        self.assertEqual(len(details), 120)
        self.assertTrue(metrics.n_cases.eq(10).all())
        self.assertEqual(set(metrics.alpha), {0., .2, .4, .6, .8, 1.})
        selected = select_validation_alpha(metrics)
        self.assertEqual(selected, {"median_mad": 0., "isolation_forest": .8})
        comp_details, comp = run_component_ablation(validation + test)
        self.assertEqual(len(comp_details), 360)
        self.assertTrue(comp_details.groupby(["incident_id", "detector"]).candidate_count.nunique().eq(1).all())
        details, summary = evaluate_selected_alpha(test, selected)
        self.assertEqual(len(details), 120)
        self.assertTrue(summary.n_cases.eq(20).all())
        missing = details.loc[details.incident_id.eq("RCA_0002")]
        self.assertEqual(len(missing), 6)
        self.assertTrue(missing.reciprocal_rank.eq(0).all())
        reported = summary.set_index(["detector", "method"])
        self.assertAlmostEqual(reported.loc[("median_mad", "frozen_graph_v1"), "MRR"], .545)
        self.assertAlmostEqual(reported.loc[("isolation_forest", "frozen_graph_v1"), "MRR"], .505)
        self.assertAlmostEqual(reported.loc[("median_mad", "validation_selected_graph"), "Top3"], .70)


if __name__ == "__main__":
    unittest.main()
