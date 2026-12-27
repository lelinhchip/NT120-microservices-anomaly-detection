"""Behavioral tests for RCA V2, independent of the labeled benchmark."""
import unittest

import numpy as np
import pandas as pd

from src.localization.ranking import rank_incidents
from src.localization.ranking_v2 import (
    V2_METHODS, compute_graph_coverage, graph_components_v2,
    rank_incidents_v2, temporal_edge_evidence,
)

WINDOW = 5_000


def scored(rows):
    return pd.DataFrame(
        rows, columns=["window_start", "caller", "callee", "anomaly_score", "is_anomaly"]
    )


def episodes(start=0, end=3 * WINDOW):
    return pd.DataFrame(
        [("I", start, end)], columns=["incident_id", "start_time", "end_time"]
    )


class TestRCARankingV2(unittest.TestCase):
    def setUp(self):
        self.scores = scored([
            (0, "A", "B", 10, 1),
            (WINDOW, "A", "B", 0, 0),
            (2 * WINDOW, "A", "B", 0, 0),
            (0, "B", "C", 8, 1),
            (WINDOW, "B", "C", 8, 1),
            (2 * WINDOW, "B", "C", 8, 1),
            (0, "A", "D", 0, 0),
            (WINDOW, "A", "D", 0, 0),
            (2 * WINDOW, "A", "D", 0, 0),
        ])
        self.topology = {("A", "B"), ("B", "C"), ("A", "D")}

    def test_temporal_prefers_persistence_over_spike(self):
        edge = temporal_edge_evidence(self.scores).set_index(["caller", "callee"])
        self.assertAlmostEqual(edge.loc[("A", "B"), "s"], .5 + .25*(10/3)/8 + .25/3)
        self.assertAlmostEqual(edge.loc[("B", "C"), "s"], .5*.8 + .25 + .25)
        self.assertGreater(edge.loc[("B", "C"), "s"], edge.loc[("A", "B"), "s"])

    def test_missing_is_not_normal(self):
        edge = temporal_edge_evidence(
            self.scores.loc[~self.scores.index.isin([1, 2])]
        ).set_index(["caller", "callee"])
        self.assertEqual(edge.loc[("A", "B"), "alert_fraction"], 1)
        self.assertEqual(edge.loc[("A", "B"), "observed_windows"], 1)
        coverage = compute_graph_coverage(edge.reset_index(), self.topology, 3).set_index("service_id")
        self.assertAlmostEqual(coverage.loc["B", "incoming_coverage"], 1/3)
        self.assertEqual(coverage.loc["B", "incoming_edge_coverage"], 1.0)

    def test_structural_leaf_and_missing_expected_edge(self):
        evidence = temporal_edge_evidence(self.scores)
        topology = self.topology | {("B", "E"), ("B", "F")}
        component, _ = graph_components_v2(evidence, topology, 3)
        x = component.set_index("service_id")
        self.assertTrue(x.loc["C", "structural_leaf"])
        self.assertEqual(x.loc["C", "outgoing_coverage"], 1)
        self.assertFalse(x.loc["B", "structural_leaf"])
        self.assertEqual(x.loc["B", "expected_out_edges"], 3)
        self.assertEqual(x.loc["B", "observed_out_edges"], 1)
        self.assertAlmostEqual(x.loc["B", "outgoing_coverage"], 1/3)
        sparse = temporal_edge_evidence(self.scores[self.scores["caller"].eq("A")])
        x, _ = graph_components_v2(sparse, topology, 3)
        b = x.set_index("service_id").loc["B"]
        self.assertEqual(b["observed_out_edges"], 0)
        self.assertEqual(b["outgoing_coverage"], 0)
        self.assertGreater(b["difference"], 0)
        self.assertAlmostEqual(b["P"], .5*b["support"]*b["incoming_coverage"])

    def test_candidates_and_rank_order_when_full_coverage(self):
        v1 = rank_incidents(self.scores, episodes(), self.topology)
        v2 = rank_incidents_v2(self.scores, episodes(), self.topology, window_ms=WINDOW)
        self.assertEqual(set(v2["method"]), set(V2_METHODS))
        candidates = set(v1[v1["method"].eq("baseline")]["service_id"])
        for _, rows in v2.groupby("method"):
            self.assertEqual(set(rows["service_id"]), candidates)
            self.assertEqual(rows["rank"].tolist(), list(range(1, len(rows)+1)))
            self.assertTrue(rows["score"].between(0, 1).all())
        graph = v1[v1["method"].eq("graph")].reset_index(drop=True)
        coverage = v2[v2["method"].eq("v2_coverage")].reset_index(drop=True)
        self.assertEqual(coverage["service_id"].tolist(), graph["service_id"].tolist())
        np.testing.assert_allclose(coverage["score"], graph["score"])
        a = v2[v2["method"].eq("v2_temporal")].reset_index(drop=True)
        b = v2[v2["method"].eq("v2_combined")].reset_index(drop=True)
        self.assertEqual(a["service_id"].tolist(), b["service_id"].tolist())
        np.testing.assert_allclose(a["score"], b["score"])

    def test_alpha_one_coverage_only_is_v1_baseline(self):
        v1 = rank_incidents(self.scores, episodes(), self.topology)
        v2 = rank_incidents_v2(self.scores, episodes(), self.topology, alpha=1, window_ms=WINDOW)
        a = v1[v1["method"].eq("baseline")].reset_index(drop=True)
        b = v2[v2["method"].eq("v2_coverage")].reset_index(drop=True)
        self.assertEqual(a["service_id"].tolist(), b["service_id"].tolist())
        np.testing.assert_allclose(a["score"], b["score"])

    def test_off_topology_candidates_retained_not_graph(self):
        topology = {("A", "B"), ("B", "A"), ("B", "B")}  # cycle + self-loop
        v2 = rank_incidents_v2(self.scores, episodes(), topology, window_ms=WINDOW)
        for _, rows in v2.groupby("method"):
            self.assertEqual(set(rows["service_id"]), {"A", "B", "C", "D"})
            c = rows.set_index("service_id").loc["C"]
            self.assertEqual(c["P"], 0)
            self.assertGreater(c["A"], 0)
            self.assertFalse(c["reference_node"])
            self.assertFalse(c["structural_leaf"])
            self.assertEqual(c["incoming_coverage"], 1)
            self.assertEqual(c["outgoing_coverage"], 1)

    def test_no_alert_and_ties(self):
        empty = rank_incidents_v2(
            self.scores.assign(is_anomaly=0), episodes(), self.topology, window_ms=WINDOW
        )
        self.assertTrue(empty.empty)
        self.assertIn("incoming_coverage", empty.columns)
        scores = self.scores.assign(anomaly_score=1, is_anomaly=1)
        a = rank_incidents_v2(scores, episodes(), set(), window_ms=WINDOW)
        b = rank_incidents_v2(scores.sample(frac=1, random_state=12), episodes(), set(), window_ms=WINDOW)
        pd.testing.assert_frame_equal(a, b)
        for _, rows in a.groupby("method"):
            self.assertEqual(rows["service_id"].tolist(), sorted(rows["service_id"]))

    def test_only_full_contained_windows_used(self):
        scores = scored([
            (0, "A", "B", 1, 1),
            (WINDOW, "C", "D", 1, 1),
            (2 * WINDOW, "E", "F", 1, 1),
        ])
        result = rank_incidents_v2(scores, episodes(1, 2*WINDOW+1), set(), window_ms=WINDOW)
        self.assertEqual(set(result["service_id"]), {"C", "D"})
        self.assertTrue(
            rank_incidents_v2(scores, episodes(1, WINDOW+1), set(), window_ms=WINDOW).empty
        )

    def test_rank_change_retains_missing_cases(self):
        from scripts.evaluate_rca_v2 import _rank_change
        frame = pd.DataFrame([
            ("missing", "test", "median_mad", "graph", None),
            ("missing", "test", "median_mad", "v2_combined", None),
            ("observed", "test", "median_mad", "graph", 2),
            ("observed", "test", "median_mad", "v2_combined", 1),
        ], columns=["incident_id", "split", "detector", "method", "root_rank"])
        result = _rank_change(frame).set_index("incident_id")
        self.assertEqual(result.loc["missing", "rank_change"], "both_unranked")
        self.assertEqual(result.loc["observed", "rank_change"], "improved")

    def test_unlabeled_top3_agreement_compares_sets_not_accuracy(self):
        from scripts.evaluate_rca_v2 import METHODS, top3_agreement
        rows = [
            ("app", "test", "mad", "I", method, i + 1, service)
            for method in METHODS
            for i, service in enumerate("ABC" if method == "graph" else "ACD")
        ]
        ranks = pd.DataFrame(rows, columns=[
            "app_scope", "split", "detector", "incident_id", "method", "rank", "service_id"
        ])
        result = top3_agreement(ranks).set_index("method")
        self.assertEqual(result.loc["graph", "top3_set_changed_count"], 0)
        self.assertEqual(result.loc["v2_combined", "top3_set_changed_count"], 1)
        self.assertAlmostEqual(result.loc["v2_combined", "mean_top3_jaccard"], .5)

    def test_input_validation(self):
        for alpha in [-1, 1.1, np.nan, np.inf]:
            with self.assertRaises(ValueError):
                rank_incidents_v2(self.scores, episodes(), self.topology, alpha, window_ms=WINDOW)
        for weights in [(0, 0, 0), (1, -1, 1), (1, 0), (np.nan, 1, 0)]:
            with self.assertRaises(ValueError):
                temporal_edge_evidence(self.scores, weights)
        with self.assertRaises(ValueError):
            temporal_edge_evidence(pd.concat([self.scores, self.scores.iloc[:1]]))
        with self.assertRaises(ValueError):
            temporal_edge_evidence(self.scores.assign(anomaly_score=np.nan))
        with self.assertRaises(ValueError):
            rank_incidents_v2(self.scores, episodes(), None, window_ms=WINDOW)
        with self.assertRaises(ValueError):
            rank_incidents_v2(self.scores, episodes(), self.topology, window_ms=1.5)


if __name__ == "__main__":
    unittest.main()
