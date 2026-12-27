"""Synthetic fixtures test the evaluator, not the accuracy of real datasets."""

import unittest

import numpy as np
import pandas as pd

from src.localization.evaluation import evaluate_end_to_end, match_detected_incidents
from src.localization.ranking import rank_incidents


SCORE_COLS = ["window_start", "caller", "callee", "anomaly_score", "is_anomaly"]
TRUTH_COLS = ["incident_id", "start_time", "end_time", "root_cause_service"]
EPISODE_COLS = ["incident_id", "start_time", "end_time"]
TOPOLOGY = {("A", "B"), ("B", "C")}


def scores(rows):
    return pd.DataFrame(rows, columns=SCORE_COLS)


def truth(rows):
    return pd.DataFrame(rows, columns=TRUTH_COLS)


class EndToEndTests(unittest.TestCase):
    def setUp(self):
        self.scores = scores([
            (0, "A", "B", .2, 0), (0, "B", "C", .1, 0),
            (10, "A", "B", 1., 0), (10, "B", "C", 4., 1),
            (20, "A", "B", 1., 0), (20, "B", "C", 5., 1),
            (30, "A", "B", .2, 0), (30, "B", "C", .1, 0),
            (40, "A", "B", 6., 1), (40, "B", "C", 1., 0),
            (50, "A", "B", .2, 0), (50, "B", "C", .1, 0),
        ])
        self.truth = truth([("F1", 12, 38, "C"), ("F2", 50, 60, "C")])

    def evaluate(self, data=None, labels=None, **kwargs):
        return evaluate_end_to_end(
            self.scores if data is None else data,
            self.truth if labels is None else labels,
            TOPOLOGY, window_ms=10, **kwargs
        )

    def test_miss_and_fp_are_counted_in_denominators(self):
        result = self.evaluate()
        self.assertEqual(result.episodes.shape[0], 2)
        self.assertEqual(result.detections.match_status.tolist(), ["matched", "false_positive"])
        for row in result.summary.itertuples(index=False):
            self.assertEqual(row.n_truth_incidents, 2)
            self.assertEqual(row.n_matched_incidents, 1)
            self.assertEqual(row.n_missed_incidents, 1)
            self.assertEqual(row.n_false_positive_episodes, 1)
            self.assertEqual(row.detection_precision, .5)
            self.assertEqual(row.detection_recall, .5)
            self.assertEqual(row.end_to_end_top1, .5)
            self.assertEqual(row.end_to_end_top3, .5)
            self.assertEqual(row.end_to_end_mrr, .5)
            self.assertEqual(row.localization_top1_given_detected, 1)
            self.assertEqual(row.candidate_recall_all_truth, .5)
            self.assertEqual(row.candidate_recall_given_detected, 1)
            self.assertEqual(row.mean_detection_delay_ms, 8)  # closes at 20, not 10

    def test_incomplete_labels_no_precision_or_inferred_false_positives(self):
        result = self.evaluate(complete_truth=False)
        self.assertEqual(result.detections.match_status.tolist(), ["matched", "unmatched_incomplete_truth"])
        self.assertTrue(result.summary.detection_precision.isna().all())
        self.assertTrue(result.summary.n_false_positive_episodes.isna().all())
        self.assertTrue(result.summary.n_unmatched_episodes.eq(1).all())

    def test_predictions_cannot_see_future_rows_or_labels(self):
        calls = []
        def spy(frame, intervals, topology, alpha):
            calls.append(frame.window_start.unique().tolist())
            self.assertEqual(len(intervals), 1)
            self.assertEqual(frame.window_start.nunique(), 1)
            return rank_incidents(frame, intervals, topology, alpha)
        a = self.evaluate(ranker=spy)
        b = self.evaluate(labels=truth([("OTHER", 2, 35, "B")]))
        # Changing labels changes matching and scoring, not predictions.
        pd.testing.assert_frame_equal(a.episodes, b.episodes)
        pd.testing.assert_frame_equal(a.rankings, b.rankings)
        self.assertEqual(calls, [[10], [40]])

    def test_prior_episode_not_credited_for_later_fault(self):
        data = scores([(0, "A", "B", 4, 1), (10, "A", "B", 5, 1),
                       (20, "A", "B", 4, 1)])
        result = self.evaluate(data=data, labels=truth([("F", 11, 30, "B")]))
        self.assertEqual(result.detections.match_status.tolist(), ["false_positive"])
        self.assertTrue(result.summary.n_missed_incidents.eq(1).all())
        self.assertTrue(result.summary.end_to_end_top3.eq(0).all())

    def test_matching_uses_one_to_one_earliest_deadline_for_overlaps(self):
        # Both faults contain t=10, only long fault contains the t=30 alert.
        ep = pd.DataFrame([("D2", 20, 30), ("D1", 0, 10)], columns=EPISODE_COLS)
        labels = truth([("LONG", 1, 35, "B"), ("SHORT", 2, 15, "C")])
        result = match_detected_incidents(ep, labels, 10)
        self.assertEqual(result.truth_incident_id.tolist(), ["SHORT", "LONG"])
        reversed_result = match_detected_incidents(ep.iloc[::-1], labels.iloc[::-1], 10)
        pd.testing.assert_frame_equal(result, reversed_result)

    def test_second_episode_same_fault_is_unmatched(self):
        ep = pd.DataFrame([("D2", 20, 30), ("D1", 0, 10)], columns=EPISODE_COLS)
        result = match_detected_incidents(ep, truth([("F", 1, 30, "B")]), 10)
        self.assertEqual(result.match_status.tolist(), ["matched", "false_positive"])

    def test_missing_candidate_is_zero_even_if_detected(self):
        result = self.evaluate(labels=truth([("F", 11, 30, "ABSENT")]))
        self.assertTrue(result.incident_details.status.eq("matched_root_absent").all())
        self.assertTrue(result.summary.detection_recall.eq(1).all())
        self.assertTrue(result.summary.localization_top3_given_detected.eq(0).all())
        self.assertTrue(result.summary.candidate_recall_given_detected.eq(0).all())

    def test_missing_scores_not_normal_and_missing_horizon_not_dropped(self):
        data = scores([(0, "A", "B", np.nan, pd.NA),
                       (10, "A", "B", 0.1, 0)]).assign(is_scored=[False, True])
        result = self.evaluate(data=data, labels=truth([("F1", 0, 10, "B"), ("F2", 20, 40, "B")]))
        self.assertEqual(result.coverage["n_observed_rows"], 2)
        self.assertEqual(result.coverage["n_scored_rows"], 1)
        self.assertSetEqual(set(result.incident_details.status), {"missed_no_scores", "missed_no_observation"})
        self.assertTrue(result.summary.n_missed_incidents.eq(2).all())
        self.assertTrue(result.summary.end_to_end_top3.eq(0).all())
        self.assertTrue(result.summary.localization_top3_given_detected.isna().all())

    def test_empty_scores_and_empty_truth_are_valid(self):
        result = self.evaluate(data=scores([]))
        self.assertEqual(len(result.episodes), 0)
        self.assertTrue(result.summary.end_to_end_top3.eq(0).all())
        self.assertTrue(result.summary.detection_precision.isna().all())
        result = self.evaluate(labels=truth([]))
        self.assertTrue(result.summary.detection_recall.isna().all())
        self.assertTrue(result.summary.n_false_positive_episodes.eq(2).all())

    def test_bad_input_rejected(self):
        duplicate = pd.concat([self.scores, self.scores.iloc[:1]])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.evaluate(data=duplicate)
        mixed = self.scores.assign(service=["one", "two"] * (len(self.scores) // 2))
        with self.assertRaisesRegex(ValueError, "ambiguous service"):
            self.evaluate(data=mixed)
        corrupt = self.scores.copy()
        corrupt.loc[0, "anomaly_score"] = np.nan
        with self.assertRaisesRegex(ValueError, "finite"):
            self.evaluate(data=corrupt)


if __name__ == "__main__":
    unittest.main()
